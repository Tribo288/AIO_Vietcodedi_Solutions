import ctypes
import json
import math
import queue
import random
import threading
import time
import tkinter as tk
from dataclasses import dataclass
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
SCROLL_DURATION_SECONDS = 90
SCROLL_ACTIONS_MIN = 2
SCROLL_ACTIONS_MAX = 5
SCROLL_AMOUNT_MAX = 12


@dataclass(frozen=True)
class TypingProfile:
    label: str
    base_flight_median: float
    flight_sigma: float
    hold_median: float
    hold_sigma: float
    pause_scale: float
    thinking_prob_scale: float
    typo_prob: float


TYPING_PROFILES = {
    "natural": TypingProfile(
        label="Tự nhiên cân bằng",
        base_flight_median=0.115,
        flight_sigma=0.45,
        hold_median=0.068,
        hold_sigma=0.28,
        pause_scale=1.0,
        thinking_prob_scale=1.0,
        typo_prob=0.015,
    ),
    "fast": TypingProfile(
        label="Nhanh, vào guồng",
        base_flight_median=0.078,
        flight_sigma=0.40,
        hold_median=0.055,
        hold_sigma=0.25,
        pause_scale=0.65,
        thinking_prob_scale=0.60,
        typo_prob=0.022,
    ),
    "thoughtful": TypingProfile(
        label="Chậm, suy nghĩ nhiều",
        base_flight_median=0.165,
        flight_sigma=0.48,
        hold_median=0.082,
        hold_sigma=0.30,
        pause_scale=1.35,
        thinking_prob_scale=1.45,
        typo_prob=0.012,
    ),
}

QWERTY_FINGERS = {
    "1": ("L", 0), "q": ("L", 0), "a": ("L", 0), "z": ("L", 0), "`": ("L", 0),
    "2": ("L", 1), "w": ("L", 1), "s": ("L", 1), "x": ("L", 1),
    "3": ("L", 2), "e": ("L", 2), "d": ("L", 2), "c": ("L", 2),
    "4": ("L", 3), "5": ("L", 3), "r": ("L", 3), "t": ("L", 3),
    "f": ("L", 3), "g": ("L", 3), "v": ("L", 3), "b": ("L", 3),
    "6": ("R", 4), "7": ("R", 4), "y": ("R", 4), "u": ("R", 4),
    "h": ("R", 4), "j": ("R", 4), "n": ("R", 4), "m": ("R", 4),
    "8": ("R", 5), "i": ("R", 5), "k": ("R", 5), ",": ("R", 5),
    "9": ("R", 6), "o": ("R", 6), "l": ("R", 6), ".": ("R", 6),
    "0": ("R", 7), "-": ("R", 7), "=": ("R", 7), "p": ("R", 7),
    "[": ("R", 7), "]": ("R", 7), ";": ("R", 7), "'": ("R", 7), "/": ("R", 7),
}

QWERTY_NEIGHBORS = {
    "a": "qwsz", "b": "vghn", "c": "xdfv", "d": "serfcx", "e": "wsdr",
    "f": "drtgvc", "g": "ftyhbv", "h": "gyujnb", "i": "ujko", "j": "huikmn",
    "k": "jiolm", "l": "kop", "m": "njk", "n": "bhjm", "o": "iklp",
    "p": "ol", "q": "wa", "r": "edft", "s": "awedxz", "t": "rfgy",
    "u": "yhji", "v": "cfgb", "w": "qase", "x": "zsdc", "y": "tghu",
    "z": "asx",
}

TEMPO_MULTIPLIERS = {
    "fast": 0.62,
    "normal": 1.00,
    "slow": 1.48,
    "hesitant": 2.05,
}

TEMPO_TRANSITIONS = {
    "fast": [("fast", 0.60), ("normal", 0.28), ("slow", 0.09), ("hesitant", 0.03)],
    "normal": [("fast", 0.26), ("normal", 0.48), ("slow", 0.19), ("hesitant", 0.07)],
    "slow": [("fast", 0.12), ("normal", 0.34), ("slow", 0.40), ("hesitant", 0.14)],
    "hesitant": [("fast", 0.10), ("normal", 0.32), ("slow", 0.34), ("hesitant", 0.24)],
}

TEMPO_LABELS = {
    "fast": "flow nhanh",
    "normal": "nhịp đều",
    "slow": "chậm cẩn thận",
    "hesitant": "ngập ngừng",
}

TAB_TOKEN = "<TAB>"
ENTER_TOKEN = "<ENTER>"


class HumanTypingModel:
    """Mô hình nhịp gõ đa tầng (log-normal + Markov + dừng nhận thức)."""

    def __init__(self, profile: TypingProfile, seed=None):
        self.profile = profile
        self.rng = random.Random(seed)
        self.reset()

    def reset(self):
        self.tempo_state = "normal"
        self.drift_factor = 1.0
        self.warmup_chars = 0
        self.chars_since_state_check = 0
        self.next_state_check = self.rng.randint(8, 22)

    def _lognormal(self, median, sigma, lo, hi):
        value = self.rng.lognormvariate(math.log(max(median, 1e-4)), sigma)
        return max(lo, min(hi, value))

    def _weighted_choice(self, options):
        roll = self.rng.random()
        acc = 0.0
        for item, prob in options:
            acc += prob
            if roll <= acc:
                return item
        return options[-1][0]

    def _update_tempo(self, force=False):
        self.chars_since_state_check += 1
        if force or self.chars_since_state_check >= self.next_state_check:
            self.tempo_state = self._weighted_choice(TEMPO_TRANSITIONS[self.tempo_state])
            self.drift_factor = max(
                0.80,
                min(1.28, self.drift_factor + self.rng.gauss(0.0, 0.055)),
            )
            self.chars_since_state_check = 0
            self.next_state_check = self.rng.randint(10, 26)

    def hold_delay(self, token):
        p = self.profile
        median = p.hold_median
        if token == " ":
            median *= 0.88
        elif token in ("\n", "\r", TAB_TOKEN, ENTER_TOKEN):
            median *= 1.15
        tempo_mod = (
            0.88
            if self.tempo_state == "fast"
            else 1.10
            if self.tempo_state in ("slow", "hesitant")
            else 1.0
        )
        return self._lognormal(median * tempo_mod, p.hold_sigma, 0.030, 0.165)

    def maybe_typo_char(self, token):
        if token in (TAB_TOKEN, ENTER_TOKEN) or len(token) != 1:
            return None
        lower = token.lower()
        if lower not in QWERTY_NEIGHBORS:
            return None
        if self.rng.random() >= self.profile.typo_prob:
            return None
        wrong = self.rng.choice(QWERTY_NEIGHBORS[lower])
        return wrong.upper() if token.isupper() else wrong

    def typo_reaction_delay(self):
        return self._lognormal(0.32 * self.profile.pause_scale, 0.35, 0.14, 0.85)

    def typo_recovery_delay(self):
        return self._lognormal(0.14 * self.profile.pause_scale, 0.30, 0.06, 0.35)

    def rest_delay(self, token, prev_token=None):
        p = self.profile
        ps = p.pause_scale
        tp = p.thinking_prob_scale
        event = None
        mult = TEMPO_MULTIPLIERS[self.tempo_state] * self.drift_factor

        if token == TAB_TOKEN:
            self._update_tempo(force=True)
            delay = self._lognormal(0.50 * ps, 0.45, 0.18, 2.0)
            roll = self.rng.random()
            if roll < 0.035 * tp:
                delay += self.rng.uniform(5.0, 18.0) * ps
                event = "tab_switch"
            elif roll < 0.16 * tp:
                delay += self.rng.uniform(0.8, 3.0) * ps
                event = "think_short"
        elif token in ("\n", "\r", ENTER_TOKEN):
            self._update_tempo(force=True)
            delay = self._lognormal(1.10 * ps, 0.50, 0.40, 4.5)
            roll = self.rng.random()
            if roll < 0.045 * tp:
                delay += self.rng.uniform(8.0, 25.0) * ps
                event = "tab_switch"
            elif roll < 0.17 * tp:
                delay += self.rng.uniform(3.2, 9.0) * ps
                event = "think_deep"
            elif roll < 0.44 * tp:
                delay += self.rng.uniform(0.9, 3.2) * ps
                event = "think_short"
        elif token in (".", "!", "?"):
            self._update_tempo(force=True)
            delay = self._lognormal(0.68 * ps, 0.48, 0.24, 3.0)
            roll = self.rng.random()
            if roll < 0.018 * tp:
                delay += self.rng.uniform(7.0, 22.0) * ps
                event = "tab_switch"
            elif roll < 0.075 * tp:
                delay += self.rng.uniform(2.8, 7.5) * ps
                event = "think_deep"
            elif roll < 0.28 * tp:
                delay += self.rng.uniform(0.8, 2.8) * ps
                event = "think_short"
        elif token in (",", ";", ":"):
            self._update_tempo(force=True)
            delay = self._lognormal(0.36 * ps, 0.46, 0.14, 1.8)
            roll = self.rng.random()
            if roll < 0.008 * tp:
                delay += self.rng.uniform(6.0, 16.0) * ps
                event = "tab_switch"
            elif roll < 0.17 * tp:
                delay += self.rng.uniform(0.6, 2.4) * ps
                event = "think_short"
        elif token == " ":
            self._update_tempo(force=(self.rng.random() < 0.30))
            delay = self._lognormal(
                p.base_flight_median * 1.15 * mult,
                p.flight_sigma,
                0.038,
                0.85,
            )
            roll = self.rng.random()
            if roll < 0.0012 * tp:
                delay += self.rng.uniform(7.0, 20.0) * ps
                event = "tab_switch"
            elif roll < 0.005 * tp:
                delay += self.rng.uniform(2.8, 7.5) * ps
                event = "think_deep"
            elif roll < 0.022 * tp:
                delay += self.rng.uniform(0.9, 2.6) * ps
                event = "think_short"
            elif roll < 0.095 * tp:
                delay += self.rng.uniform(0.25, 0.85) * ps
                event = "hesitate"
        else:
            self._update_tempo(force=False)
            # Nạp kế hoạch ở ký tự đầu của từ mới
            if prev_token in (" ", "\n", "\r", TAB_TOKEN):
                mult *= self.rng.uniform(1.08, 1.26)

            # Tương tác cặp phím liên tiếp trên bàn phím QWERTY
            if (
                prev_token
                and prev_token != TAB_TOKEN
                and len(token) == 1
                and len(prev_token) == 1
            ):
                lp, lk = prev_token.lower(), token.lower()
                if lp == lk:
                    mult *= self.rng.uniform(0.78, 0.96)
                elif lp in QWERTY_FINGERS and lk in QWERTY_FINGERS:
                    hp, fp = QWERTY_FINGERS[lp]
                    hk, fk = QWERTY_FINGERS[lk]
                    if fp == fk:
                        mult *= self.rng.uniform(1.22, 1.44)
                    elif hp == hk:
                        mult *= self.rng.uniform(1.04, 1.14)
                    else:
                        mult *= self.rng.uniform(0.80, 0.93)

            # Độ phức tạp của phím (Shift / hàng số / dấu tiếng Việt)
            if token.isupper() or token in "!@#$%^&*()_+{}|:\"<>?~":
                mult *= self.rng.uniform(1.22, 1.50)
            elif token.isdigit():
                mult *= self.rng.uniform(1.18, 1.42)
            elif ord(token) > 127:
                mult *= self.rng.uniform(1.12, 1.38)

            # Hiệu ứng khởi động lại sau khi dừng lâu
            if self.warmup_chars > 0:
                mult *= 1.10 + 0.14 * self.warmup_chars
                self.warmup_chars -= 1

            delay = self._lognormal(
                p.base_flight_median * mult,
                p.flight_sigma,
                0.025,
                0.90,
            )
            if self.rng.random() < 0.012 * tp:
                delay += self.rng.uniform(0.22, 0.78) * ps
                event = "hesitate"

        if delay >= 2.0:
            self.warmup_chars = self.rng.randint(2, 4)

        return delay, event


class CombinedTool(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Công cụ cuộn + gõ tự động")
        self.geometry("760x700")
        self.minsize(640, 600)

        self.scroll_stop_event = threading.Event()
        self.typing_stop_event = threading.Event()
        self.state_lock = threading.Lock()
        self.audio_lock = threading.Lock()
        self.ui_queue = queue.Queue()
        self.scroll_running = False
        self.typing_running = False
        self.typing_index = 0
        self.timer_remaining = COUNTDOWN_SECONDS
        self.timer_fired = False
        self.timer_running = False
        self.timer_generation = 0
        self.loading_state = False
        self.esc_scroll_selected = tk.BooleanVar(value=True)
        self.esc_typing_selected = tk.BooleanVar(value=False)
        self.profile_label_to_key = {p.label: k for k, p in TYPING_PROFILES.items()}
        self.typing_profile_var = tk.StringVar(value=TYPING_PROFILES["natural"].label)
        self.simulate_typos_var = tk.BooleanVar(value=False)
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
            text="Cuộn ngẫu nhiên",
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

        typing_cfg_frame = ttk.LabelFrame(
            main,
            text="Cấu hình nhịp gõ tự nhiên",
            padding=8,
        )
        typing_cfg_frame.pack(fill=tk.X, pady=(0, 12))

        ttk.Label(typing_cfg_frame, text="Chế độ:").pack(side=tk.LEFT, padx=(0, 6))
        self.typing_profile_combo = ttk.Combobox(
            typing_cfg_frame,
            textvariable=self.typing_profile_var,
            values=list(self.profile_label_to_key.keys()),
            state="readonly",
            width=22,
        )
        self.typing_profile_combo.pack(side=tk.LEFT, padx=(0, 16))

        self.typo_check = ttk.Checkbutton(
            typing_cfg_frame,
            text="Mô phỏng gõ nhầm & sửa (Backspace)",
            variable=self.simulate_typos_var,
        )
        self.typo_check.pack(side=tk.LEFT)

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
            text="Copy prompt",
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

        profile_key = self.profile_label_to_key.get(
            self.typing_profile_var.get(),
            "natural",
        )
        profile = TYPING_PROFILES[profile_key]
        simulate_typos = self.simulate_typos_var.get()

        self.typing_stop_event.clear()
        self.typing_running = True
        self.typing_start_button.configure(state=tk.DISABLED)
        self.typing_profile_combo.configure(state=tk.DISABLED)
        self.typo_check.configure(state=tk.DISABLED)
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
            args=(content, profile, simulate_typos, immediate),
            daemon=True,
            name="typing-worker",
        )
        thread.start()

    def _scroll_worker(self, immediate=False):
        try:
            if self.scroll_stop_event.wait(0 if immediate else START_DELAY_SECONDS):
                return
            self._set_status(
                f"Đang cuộn ngẫu nhiên trong {SCROLL_DURATION_SECONDS} giây..."
            )

            started_at = time.monotonic()
            ends_at = started_at + SCROLL_DURATION_SECONDS
            action_times = sorted(
                random.sample(
                    range(1, SCROLL_DURATION_SECONDS),
                    random.randint(SCROLL_ACTIONS_MIN, SCROLL_ACTIONS_MAX),
                )
            )
            for action_time in action_times:
                wait_seconds = started_at + action_time - time.monotonic()
                if wait_seconds > 0 and self.scroll_stop_event.wait(wait_seconds):
                    return
                if self.scroll_stop_event.is_set() or time.monotonic() >= ends_at:
                    return

                direction = -1 if random.random() < 0.8 else 1
                amount = random.randint(1, SCROLL_AMOUNT_MAX)
                pyautogui.scroll(direction * amount)

            remaining = ends_at - time.monotonic()
            if remaining > 0:
                self.scroll_stop_event.wait(remaining)
        except Exception as error:
            self._set_status(f"Lỗi cuộn tự động: {error}", error=True)
        finally:
            self._worker_finished("scroll")

    def _press_and_hold(self, key, duration):
        """Nhấn giữ một phím trong `duration` giây; trả về False nếu bị yêu cầu dừng."""
        self.keyboard.press(key)
        try:
            stopped = self.typing_stop_event.wait(duration)
        finally:
            self.keyboard.release(key)
        return not stopped

    def _typing_worker(self, content, profile, simulate_typos=False, immediate=False):
        index = self.typing_index
        model = HumanTypingModel(profile)
        last_status = None

        if index > 0:
            preceding_content = content[:index]
            if preceding_content.endswith(("[tab]", "+++")):
                prev_token = TAB_TOKEN
            elif preceding_content.endswith(("[enter]", "\n", "\r", "\r\n")):
                prev_token = ENTER_TOKEN
            else:
                prev_token = content[index - 1]
        else:
            prev_token = None

        try:
            if self.typing_stop_event.wait(0 if immediate else START_DELAY_SECONDS):
                return

            while index < len(content) and not self.typing_stop_event.is_set():
                key, consumed = self._next_input(content, index)
                token = (
                    TAB_TOKEN
                    if key == Key.tab
                    else ENTER_TOKEN
                    if key == Key.enter
                    else key
                )

                # Mô phỏng gõ nhầm và sửa bằng Backspace (nếu bật)
                if simulate_typos:
                    wrong_char = model.maybe_typo_char(token)
                    if wrong_char is not None:
                        typo_status = "Đang gõ nhầm — sửa lại (Backspace)..."
                        self._set_status(typo_status)
                        last_status = typo_status
                        if not self._press_and_hold(wrong_char, model.hold_delay(wrong_char)):
                            return
                        if self.typing_stop_event.wait(model.typo_reaction_delay()):
                            return
                        if not self._press_and_hold(Key.backspace, model.hold_delay("\b")):
                            return
                        if self.typing_stop_event.wait(model.typo_recovery_delay()):
                            return

                completed = self._press_and_hold(key, model.hold_delay(token))
                index += consumed
                self.typing_index = index
                if not completed:
                    return

                if index >= len(content):
                    break

                delay, event = model.rest_delay(token, prev_token)
                prev_token = token

                if event == "tab_switch":
                    status_msg = f"Mô phỏng chuyển tab / tra cứu ({delay:.1f}s)..."
                elif event == "think_deep":
                    status_msg = f"Đang dừng suy nghĩ sâu ({delay:.1f}s)..."
                elif event == "think_short":
                    status_msg = f"Đang dừng nghĩ ngắn ({delay:.1f}s)..."
                elif event == "hesitate":
                    status_msg = "Đang ngập ngừng nhẹ..."
                else:
                    status_msg = f"Đang gõ ({TEMPO_LABELS[model.tempo_state]})..."

                if status_msg != last_status:
                    self._set_status(status_msg)
                    last_status = status_msg

                if self.typing_stop_event.wait(delay):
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
        if content[index : index + 7].lower() == "[enter]":
            return Key.enter, 7
        if content[index : index + 5].lower() == "[tab]":
            return Key.tab, 5
        if content.startswith("+++", index):
            return Key.tab, 3
        if content.startswith("\r\n", index):
            return Key.enter, 2
        if content[index] in ("\n", "\r"):
            return Key.enter, 1
        return content[index], 1

    def _worker_finished(self, worker_type, typing_index=None):
        self.ui_queue.put(("worker_finished", worker_type, typing_index))

    def _check_worker_finished(self, worker_type, typing_index=None):
        if worker_type == "scroll":
            self.scroll_running = False
            self.scroll_start_button.configure(state=tk.NORMAL)
        elif worker_type == "typing":
            self.typing_running = False
            self.typing_start_button.configure(state=tk.NORMAL)
            self.typing_profile_combo.configure(state="readonly")
            self.typo_check.configure(state=tk.NORMAL)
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
