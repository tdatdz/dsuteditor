@echo off
setlocal EnableExtensions
chcp 65001 >nul

rem Always run relative to this launcher, even when opened from a shortcut.
set "APP_ROOT=%~dp0"
pushd "%APP_ROOT%" || goto :bad_path

rem Keep caches, temporary files and launcher logs beside the project.
set "RUNTIME_DIR=%APP_ROOT%.runtime"
set "TEMP=%RUNTIME_DIR%\temp"
set "TMP=%RUNTIME_DIR%\temp"
set "XDG_CACHE_HOME=%RUNTIME_DIR%\cache"
set "PIP_CACHE_DIR=%RUNTIME_DIR%\pip-cache"
set "HF_HOME=%RUNTIME_DIR%\hf-cache"
set "PADDLEX_HOME=%RUNTIME_DIR%\paddle-cache"
set "PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "IMDSUT_LOG_FILE=%APP_ROOT%logs\app.log"

if not exist "%TEMP%" mkdir "%TEMP%" >nul 2>&1
if not exist "%XDG_CACHE_HOME%" mkdir "%XDG_CACHE_HOME%" >nul 2>&1
if not exist "%HF_HOME%" mkdir "%HF_HOME%" >nul 2>&1
if not exist "%PADDLEX_HOME%" mkdir "%PADDLEX_HOME%" >nul 2>&1
if not exist "%APP_ROOT%logs" mkdir "%APP_ROOT%logs" >nul 2>&1

rem After packaging, the same BAT automatically prefers the executable.
for %%E in (
    "%APP_ROOT%ImDsut.exe"
    "%APP_ROOT%I'm Dsut.exe"
    "%APP_ROOT%dist\ImDsut.exe"
    "%APP_ROOT%dist\ImDsut\ImDsut.exe"
    "%APP_ROOT%dist\I'm Dsut\I'm Dsut.exe"
) do (
    if exist "%%~fE" (
        set "APP_EXE=%%~fE"
        goto :run_exe
    )
)

set "PYTHON=%APP_ROOT%venv\Scripts\python.exe"

if not exist "%APP_ROOT%gui.py" goto :missing_gui
if not exist "%PYTHON%" goto :missing_venv

rem Smoke-test mode is used by maintainers and keeps errors visible.
if "%IMDSUT_SMOKE_TEST%"=="1" (
    "%PYTHON%" "%APP_ROOT%gui.py"
    if errorlevel 1 (
        popd
        exit /b 1
    )
    popd
    exit /b 0
)

rem Use the same interpreter path as the known-good OCR backup.  PaddleOCR
rem and tqdm require real stdout/stderr in spawned workers; pythonw gives
rem them None and makes extraction fail with "'NoneType' ... write".
start "I'm Dsut" /D "%APP_ROOT%" "%PYTHON%" "%APP_ROOT%gui.py"
popd
exit /b 0

:run_exe
start "I'm Dsut" /D "%APP_ROOT%" "%APP_EXE%"
popd
exit /b 0

:missing_venv
echo [I'm Dsut] Khong tim thay Python trong venv:
echo %PYTHON%
echo.
echo Hay tao/copy lai venv cua project, sau do double-click run.bat.
pause
popd
exit /b 2

:missing_gui
echo [I'm Dsut] Khong tim thay gui.py trong:
echo %APP_ROOT%
pause
popd
exit /b 3

:bad_path
echo [I'm Dsut] Khong the truy cap thu muc chua run.bat.
pause
exit /b 4
