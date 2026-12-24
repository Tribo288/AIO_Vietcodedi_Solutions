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
            echo Khong tim thay Python. Hay cai Python truoc.
            pause
            exit /b 1
        )
    )
)

echo Dang cai cac package trong requirements.txt...
if "%PYTHON_CMD%"=="%PYTHON_EXE%" (
    "%PYTHON_CMD%" -m pip install -r "%~dp0requirements.txt"
) else (
    %PYTHON_CMD% -m pip install -r "%~dp0requirements.txt"
)

if errorlevel 1 (
    echo.
    echo Cai dat that bai. Hay kiem tra ket noi mang va thu lai.
    pause
    exit /b 1
)

echo.
echo Cai dat hoan tat.
pause
exit /b 0
