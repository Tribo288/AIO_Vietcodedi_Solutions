@echo off
setlocal

if /i "%~1"=="--apply" goto apply

set "TARGET_DIR=%~dp0"
set "WORK_DIR=%TEMP%\AIO_Vietcodedi_Update_%RANDOM%_%RANDOM%"
set "RUNNER=%WORK_DIR%\auto_update_runner.bat"

where git >nul 2>&1
if errorlevel 1 (
    echo Khong tim thay Git. Hay cai Git va thu lai.
    pause
    exit /b 1
)

md "%WORK_DIR%" >nul 2>&1
if errorlevel 1 (
    echo Khong tao duoc thu muc tam: "%WORK_DIR%"
    pause
    exit /b 1
)

copy /y "%~f0" "%RUNNER%" >nul
if errorlevel 1 (
    echo Khong tao duoc ban chay cap nhat tam thoi.
    rmdir /s /q "%WORK_DIR%" >nul 2>&1
    pause
    exit /b 1
)

call "%RUNNER%" --apply "%TARGET_DIR%" "%WORK_DIR%"
set "UPDATE_RESULT=%ERRORLEVEL%"
rmdir /s /q "%WORK_DIR%" >nul 2>&1

if not "%UPDATE_RESULT%"=="0" (
    echo Cap nhat that bai. Cac file co the chua duoc dong bo day du.
    pause
    exit /b %UPDATE_RESULT%
)

echo Cap nhat thanh cong tu nhanh main.
pause
exit /b 0

:apply
set "TARGET_DIR=%~2"
set "WORK_DIR=%~3"
set "REPO_DIR=%WORK_DIR%\repo"
set "REPO_URL=https://github.com/Tribo288/AIO_Vietcodedi_Solutions.git"

echo Dang clone repository...
git clone --depth 1 --branch main "%REPO_URL%" "%REPO_DIR%"
if errorlevel 1 exit /b 1

echo Dang dong bo file...
robocopy "%REPO_DIR%" "%TARGET_DIR%" /MIR /XD "%REPO_DIR%\.git" /XF "combined_tool_state.json" /R:2 /W:2 /NP
if errorlevel 8 exit /b 1

exit /b 0
