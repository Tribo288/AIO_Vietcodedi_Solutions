@echo off
setlocal
cd /d "%~dp0"

set "PYTHON_EXE=%~dp0env\Scripts\python.exe"

if exist "%PYTHON_EXE%" (
    set "PYTHON_CMD=%PYTHON_EXE%"
) else (
    where py >nul 2>nul
    if not errorlevel 1 (
        set "PYTHON_CMD=py"
    ) else (
        where python >nul 2>nul
        if not errorlevel 1 (
            set "PYTHON_CMD=python"
        ) else (
            echo Khong tim thay Python. Hay cai Python va chon "Add Python to PATH".
            pause
            exit /b 1
        )
    )
)

"%PYTHON_CMD%" -c "import pyautogui, pynput" >nul 2>nul
if errorlevel 1 (
    echo Dang cai cac package can thiet...
    "%PYTHON_CMD%" -m pip install -r "%~dp0requirements.txt"
    if errorlevel 1 (
        echo.
        echo Cai dat that bai. Hay kiem tra ket noi mang va thu lai.
        pause
        exit /b 1
    )
)

"%PYTHON_CMD%" "%~dp0combined_tool.py"
if errorlevel 1 (
    echo.
    echo Chuong trinh da thoat voi loi. Hay kiem tra thong bao o tren.
    pause
    exit /b 1
)

exit /b 0
