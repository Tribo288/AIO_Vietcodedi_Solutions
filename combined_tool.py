import ctypes
import json
import queue
import random
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

import pyautogui
from pynput.keyboard import Controller, Key, Listener


BASE_DIR = Path(__file__).resolve().parent
PROMPT_PATH = BASE_DIR / "prompt.txt"
TUTORIAL_PATH = BASE_DIR / "tutorial..txt"
MP3_PATH = BASE_DIR / "universfield-positive-notification-351299 (1).mp3"
STATE_PATH = BASE_DIR / "combined_tool_state.json"
START_DELAY_SECONDS = 3
COUNTDOWN_SECONDS = 10 * 60
TYPING_SPEED_FACTOR = 0.45


class CombinedTool(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Công cụ cuộn + gõ tự động")
        self.geometry("760x640")
        self.minsize(640, 540)

        self.scroll_stop_event = threading.Event()
        self.typing_stop_event = threading.Event()
        self.state_lock = threading.Lock()
        self.audio_lock = threading.Lock()
        self.ui_queue = queue.Queue()
        self.scroll_running = False
        self.typing_running = False
        self.typing_index = 0
        self.typing_burst_remaining = 0
        self.typing_burst_factor = 1.0
        self.timer_remaining = COUNTDOWN_SECONDS
        self.timer_fired = False
        self.timer_running = False
        self.timer_generation = 0
        self.loading_state = False
        self.esc_scroll_selected = tk.BooleanVar(value=True)
        self.esc_typing_selected = tk.BooleanVar(value=False)
        self.keyboard = Controller()
        self.keyboard_listener = None

        self._build_ui()
        self._load_saved_state()
        self._schedule_ui_queue()
        self._start_escape_listener()

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self):
        main = ttk.Frame(self, padding=16)
        main.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            main,
            text="Nội dung cần gõ",
            font=("Segoe UI", 11, "bold"),
        ).pack(anchor=tk.W)

        text_frame = ttk.Frame(main)
        text_frame.pack(fill=tk.X, pady=(6, 12))

        self.text_input = tk.Text(
            text_frame,
            wrap=tk.WORD,
            undo=True,
            font=("Segoe UI", 10),
            height=7,
        )
        scrollbar = ttk.Scrollbar(
            text_frame,
            orient=tk.VERTICAL,
            command=self.text_input.yview,
        )
        self.text_input.configure(yscrollcommand=scrollbar.set)
        self.text_input.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self.text_input.bind("<<Modified>>", self._on_text_modified)

        feature_row = ttk.Frame(main)
        feature_row.pack(fill=tk.X, pady=(0, 12))

        scroll_frame = ttk.LabelFrame(feature_row, text="Cuộn tự động", padding=8)
        scroll_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 6))

        self.scroll_start_button = ttk.Button(
            scroll_frame,
            text="Bắt đầu cuộn",
            command=self._start_scroll,
            width=16,
        )
        self.scroll_start_button.pack()

        typing_frame = ttk.LabelFrame(feature_row, text="Gõ tự động", padding=8)
        typing_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(6, 0))

        self.typing_start_button = ttk.Button(
            typing_frame,
            text="Bắt đầu gõ",
            command=self._start_typing,
            width=16,
        )
        self.typing_start_button.pack()

        escape_frame = ttk.LabelFrame(
            main,
            text="ESC điều khiển (chỉ chọn 1)",
            padding=8,
        )
        escape_frame.pack(fill=tk.X, pady=(0, 12))

        self.esc_scroll_check = ttk.Checkbutton(
            escape_frame,
            text="Cuộn",
            variable=self.esc_scroll_selected,
            command=lambda: self._on_escape_selection("scroll"),
        )
        self.esc_scroll_check.pack(side=tk.LEFT, padx=(0, 16))

        self.esc_typing_check = ttk.Checkbutton(
            escape_frame,
            text="Gõ",
            variable=self.esc_typing_selected,
            command=lambda: self._on_escape_selection("typing"),
        )
        self.esc_typing_check.pack(side=tk.LEFT)

        button_row = ttk.Frame(main)
        button_row.pack(fill=tk.X, pady=(0, 12))

        self.stop_button = ttk.Button(
            button_row,
            text="Dừng cả 2",
            command=self._stop_both,
            state=tk.DISABLED,
            width=14,
        )
        self.copy_prompt_button = ttk.Button(
            button_row,
            text="Copy prompt từ prompt.txt",
            command=self._copy_prompt,
            width=24,
        )

        self.stop_button.pack(side=tk.LEFT, padx=(0, 8))
        self.copy_prompt_button.pack(side=tk.LEFT)

        self.tutorial_button = tk.Button(
            button_row,
            text="ĐỌC HƯỚNG DẪN",
            command=self._show_tutorial,
            bg="#FFC107",
            activebackground="#FFD54F",
            fg="#1A1A1A",
            activeforeground="#1A1A1A",
            font=("Segoe UI", 10, "bold"),
            relief=tk.RAISED,
            bd=2,
            padx=12,
            pady=3,
        )
        self.tutorial_button.pack(side=tk.LEFT, padx=(8, 0))

        timer_frame = ttk.LabelFrame(main, text="Đồng hồ thông báo", padding=10)
        timer_frame.pack(fill=tk.X, pady=(0, 12))

        self.timer_label = ttk.Label(
            timer_frame,
            text="10:00",
            font=("Segoe UI", 24, "bold"),
        )
        self.timer_label.pack(side=tk.LEFT, padx=(0, 12))

        self.timer_start_button = ttk.Button(
            timer_frame,
            text="Bắt đầu bấm giờ",
            command=self._start_timer,
            width=16,
        )
        self.timer_start_button.pack(side=tk.LEFT, padx=(0, 8))

        self.reset_timer_button = ttk.Button(
            timer_frame,
            text="Reset 10 phút",
            command=self._reset_timer,
            width=14,
        )
        self.reset_timer_button.pack(side=tk.LEFT)

        self.status_label = ttk.Label(
            main,
            text="Sẵn sàng.",
            anchor=tk.W,
            foreground="#333333",
        )
        self.status_label.pack(fill=tk.X)

    def _start_escape_listener(self):
        try:
            self.keyboard_listener = Listener(on_press=self._on_global_key_press)
            self.keyboard_listener.start()
        except (OSError, RuntimeError) as error:
            self._set_status(f"Không thể bật phím ESC toàn cục: {error}", error=True)

    def _on_global_key_press(self, key):
        if key == Key.esc:
            self.ui_queue.put(("toggle_escape",))

    def _on_escape_selection(self, selected):
        if selected == "scroll":
            if self.esc_scroll_selected.get():
                self.esc_typing_selected.set(False)
            else:
                self.esc_scroll_selected.set(True)
        else:
            if self.esc_typing_selected.get():
                self.esc_scroll_selected.set(False)
            else:
                self.esc_typing_selected.set(True)

    def _toggle_escape_target(self):
        if self.esc_scroll_selected.get():
            if self.scroll_running:
                self.scroll_stop_event.set()
                self._set_status("Đang dừng cuộn...")
            else:
                self._start_scroll(immediate=True)
        else:
            if self.typing_running:
                self.typing_stop_event.set()
                self._set_status("Đang dừng gõ...")
            else:
                self._start_typing(immediate=True)

    def _on_text_modified(self, _event=None):
        self.text_input.edit_modified(False)
        if self.loading_state:
            return
        self.typing_index = 0
        self._save_state()

    def _load_saved_state(self):
        self.loading_state = True
        try:
            with STATE_PATH.open("r", encoding="utf-8") as state_file:
                state = json.load(state_file)
        except FileNotFoundError:
            self.loading_state = False
            return
        except (OSError, json.JSONDecodeError) as error:
            self.loading_state = False
            self._set_status(f"Không thể đọc trạng thái đã lưu: {error}", error=True)
            return

        text = state.get("text", "")
        typing_index = state.get("typing_index", 0)
        if not isinstance(text, str):
            self.loading_state = False
            self._set_status("Trạng thái đã lưu có nội dung không hợp lệ.", error=True)
            return
        if not isinstance(typing_index, int):
            self.loading_state = False
            self._set_status("Trạng thái đã lưu có vị trí gõ không hợp lệ.", error=True)
            return
        self.text_input.delete("1.0", tk.END)
        self.text_input.insert("1.0", text)
        self.text_input.edit_modified(False)
        self.typing_index = max(0, min(typing_index, len(text)))
        self.loading_state = False
        self._set_status(f"Đã khôi phục vị trí gõ: {self.typing_index}.")

    def _save_state(self, text=None, typing_index=None):
        if text is None:
            text = self.text_input.get("1.0", "end-1c")
        if typing_index is None:
            typing_index = self.typing_index
        state = {
            "text": text,
            "typing_index": typing_index,
        }
        temporary_path = STATE_PATH.with_suffix(".tmp")
        with self.state_lock:
            try:
                with temporary_path.open("w", encoding="utf-8") as state_file:
                    json.dump(state, state_file, ensure_ascii=False, indent=2)
                temporary_path.replace(STATE_PATH)
            except OSError as error:
                self._set_status(
                    f"Không thể lưu trạng thái: {error}",
                    error=True,
                )

    def _start_scroll(self, immediate=False):
        if self.scroll_running:
            return

        self.scroll_stop_event.clear()
        self.scroll_running = True
        self.scroll_start_button.configure(state=tk.DISABLED)
        self.stop_button.configure(state=tk.NORMAL)
        if immediate:
            self._set_status("Đang bắt đầu cuộn...")
        else:
            self._set_status(
                f"Cuộn sẽ bắt đầu sau {START_DELAY_SECONDS} giây..."
            )

        thread = threading.Thread(
            target=self._scroll_worker,
            args=(immediate,),
            daemon=True,
            name="scroll-worker",
        )
        thread.start()

    def _start_typing(self, immediate=False):
        if self.typing_running:
            return

        content = self.text_input.get("1.0", "end-1c")
        if not content:
            messagebox.showwarning(
                "Chưa có nội dung",
                "Hãy nhập đoạn văn cần gõ trước.",
            )
            return

        self.typing_stop_event.clear()
        self.typing_running = True
        self.typing_start_button.configure(state=tk.DISABLED)
        self.stop_button.configure(state=tk.NORMAL)
        self.text_input.configure(state=tk.DISABLED)
        if immediate:
            self._set_status("Đang bắt đầu gõ...")
        else:
            self._set_status(
                f"Gõ sẽ bắt đầu sau {START_DELAY_SECONDS} giây..."
            )

        thread = threading.Thread(
            target=self._typing_worker,
            args=(content, immediate),
            daemon=True,
            name="typing-worker",
        )
        thread.start()

    def _scroll_worker(self, immediate=False):
        try:
            if self.scroll_stop_event.wait(0 if immediate else START_DELAY_SECONDS):
                return
            self._set_status("Đang cuộn tự động...")

            while not self.scroll_stop_event.is_set():
                bursts = random.randint(2, 5)
                for _ in range(bursts):
                    if self.scroll_stop_event.is_set():
                        return
                    step = random.randint(1, 3) * -120
                    pyautogui.scroll(step)
                    if self.scroll_stop_event.wait(random.uniform(0.05, 0.18)):
                        return

                if random.random() < 0.15:
                    if self.scroll_stop_event.wait(random.uniform(0.3, 0.7)):
                        return
                    pyautogui.scroll(random.randint(1, 2) * 120)

                if self.scroll_stop_event.wait(random.uniform(1.2, 3.8)):
                    return
        except Exception as error:
            self._set_status(f"Lỗi cuộn tự động: {error}", error=True)
        finally:
            self._worker_finished("scroll")

    def _typing_worker(self, content, immediate=False):
        index = self.typing_index
        self.typing_burst_remaining = 0
        try:
            if self.typing_stop_event.wait(0 if immediate else START_DELAY_SECONDS):
                return
            self._set_status("Đang gõ tự động...")

            while index < len(content) and not self.typing_stop_event.is_set():
                key, consumed = self._next_input(content, index)
                self.keyboard.press(key)
                if self.typing_stop_event.wait(self._hold_delay()):
                    self.keyboard.release(key)
                    index += consumed
                    self.typing_index = index
                    return
                self.keyboard.release(key)
                index += consumed
                self.typing_index = index

                if self.typing_stop_event.wait(self._rest_delay(key)):
                    return

            if index >= len(content):
                self._set_status("Đã gõ xong nội dung.")
                self._play_mp3()
        except Exception as error:
            self._set_status(f"Lỗi gõ tự động: {error}", error=True)
        finally:
            self._worker_finished("typing", index)

    @staticmethod
    def _next_input(content, index):
        if content.startswith("+++", index):
            return Key.tab, 3
        return content[index], 1

    @staticmethod
    def _hold_delay():
        return max(0.02, min(0.06, random.gauss(0.035, 0.009)))

    def _rest_delay(self, key):
        if self.typing_burst_remaining <= 0:
            self.typing_burst_remaining = random.randint(4, 10)
            self.typing_burst_factor = random.uniform(0.72, 1.28)
        self.typing_burst_remaining -= 1

        if key == Key.tab:
            base_delay = random.uniform(0.16, 0.32)
        elif key in [".", ",", "!", "?", ":", ";"]:
            base_delay = random.gauss(0.34, 0.11)
        elif key in ["\n", "\r"]:
            base_delay = random.gauss(0.48, 0.16)
        elif key == " ":
            base_delay = random.gauss(0.20, 0.065)
        else:
            base_delay = random.gauss(0.155, 0.055)

        delay = max(
            0.035,
            base_delay * self.typing_burst_factor * TYPING_SPEED_FACTOR,
        )

        if random.random() < 0.035:
            delay += random.uniform(0.18, 0.45)
        if random.random() < 0.012:
            delay += random.uniform(0.45, 0.9)

        return delay

    def _worker_finished(self, worker_type, typing_index=None):
        self.ui_queue.put(("worker_finished", worker_type, typing_index))

    def _check_worker_finished(self, worker_type, typing_index=None):
        if worker_type == "scroll":
            self.scroll_running = False
            self.scroll_start_button.configure(state=tk.NORMAL)
        elif worker_type == "typing":
            self.typing_running = False
            self.typing_start_button.configure(state=tk.NORMAL)
            self.text_input.configure(state=tk.NORMAL)
            self._save_state(typing_index=typing_index)

        if not self.scroll_running and not self.typing_running:
            self.stop_button.configure(state=tk.DISABLED)

    def _stop_both(self):
        self.scroll_stop_event.set()
        self.typing_stop_event.set()
        if self.scroll_running or self.typing_running:
            self._set_status("Đang dừng cả hai tác vụ...")

    def _copy_prompt(self):
        try:
            prompt = PROMPT_PATH.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            self._set_status(f"Không thể đọc prompt.txt: {error}", error=True)
            return

        self.clipboard_clear()
        self.clipboard_append(prompt)
        self._set_status("Đã copy nội dung prompt.txt.")

    def _show_tutorial(self):
        try:
            tutorial = TUTORIAL_PATH.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            self._set_status(f"Không thể đọc tutorial..txt: {error}", error=True)
            return

        messagebox.showinfo("Hướng dẫn sử dụng", tutorial)

    def _start_timer(self):
        if self.timer_running:
            return
        if self.timer_remaining <= 0 or self.timer_fired:
            self.timer_remaining = COUNTDOWN_SECONDS
            self.timer_fired = False
            self._update_timer_label()

        self.timer_running = True
        self.timer_start_button.configure(state=tk.DISABLED)
        self.timer_generation += 1
        self._schedule_timer_tick(self.timer_generation)
        self._set_status("Đã bắt đầu bấm giờ 10 phút.")

    def _stop_timer(self):
        if not self.timer_running:
            return
        self.timer_running = False
        self.timer_generation += 1
        self.ui_queue.put(("timer_stop",))

    def _reset_timer(self):
        self.timer_running = False
        self.timer_generation += 1
        self.timer_remaining = COUNTDOWN_SECONDS
        self.timer_fired = False
        self.timer_start_button.configure(state=tk.NORMAL)
        self._update_timer_label()
        self._set_status("Đã reset đồng hồ 10 phút.")

    def _schedule_timer_tick(self, generation):
        self.after(1000, self._tick_timer, generation)

    def _tick_timer(self, generation):
        if generation != self.timer_generation or not self.timer_running:
            return
        if self.timer_remaining > 0:
            self.timer_remaining -= 1
            self._update_timer_label()
            self._schedule_timer_tick(generation)
        elif not self.timer_fired:
            self.timer_fired = True
            self.timer_running = False
            self.timer_start_button.configure(state=tk.NORMAL)
            self._set_status("Hết 10 phút — đang phát âm thanh.")
            threading.Thread(
                target=self._play_mp3,
                daemon=True,
                name="audio-worker",
            ).start()

    def _update_timer_label(self):
        minutes, seconds = divmod(self.timer_remaining, 60)
        self.timer_label.configure(text=f"{minutes:02d}:{seconds:02d}")

    def _play_mp3(self):
        alias = "combined_tool_notification"
        command = f'open "{MP3_PATH}" alias {alias}'
        with self.audio_lock:
            try:
                error_code = self._mci_send(command)
                if error_code:
                    raise RuntimeError(self._mci_error(error_code))
                error_code = self._mci_send(f"play {alias} wait")
                if error_code:
                    raise RuntimeError(self._mci_error(error_code))
            except Exception as error:
                self._set_status(f"Không thể phát âm thanh: {error}", error=True)
            finally:
                self._mci_send(f"close {alias}")

    @staticmethod
    def _mci_send(command):
        return ctypes.windll.winmm.mciSendStringW(
            command,
            None,
            0,
            None,
        )

    @staticmethod
    def _mci_error(error_code):
        buffer = ctypes.create_unicode_buffer(256)
        ctypes.windll.winmm.mciGetErrorStringW(
            error_code,
            buffer,
            len(buffer),
        )
        return buffer.value or f"Mã lỗi MCI {error_code}"

    def _set_status(self, message, error=False):
        self.ui_queue.put(("status", message, error))

    def _schedule_ui_queue(self):
        self.after(100, self._process_ui_queue)

    def _process_ui_queue(self):
        while True:
            try:
                item = self.ui_queue.get_nowait()
            except queue.Empty:
                break

            if item[0] == "status":
                color = "#b00020" if item[2] else "#333333"
                self.status_label.configure(
                    text=item[1],
                    foreground=color,
                )
            elif item[0] == "worker_finished":
                self._check_worker_finished(item[1], item[2])
            elif item[0] == "timer_stop":
                self.timer_start_button.configure(state=tk.NORMAL)
                self.status_label.configure(
                    text="Đã dừng đồng hồ.",
                    foreground="#333333",
                )
            elif item[0] == "toggle_escape":
                self._toggle_escape_target()
        self._schedule_ui_queue()

    def _on_close(self):
        self.scroll_stop_event.set()
        self.typing_stop_event.set()
        self.timer_running = False
        if self.keyboard_listener is not None:
            self.keyboard_listener.stop()
        self._save_state()
        self.destroy()


def main():
    app = CombinedTool()
    app.mainloop()


if __name__ == "__main__":
    main()
