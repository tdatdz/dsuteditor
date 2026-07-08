cd /d %~dp0
set "APP_ROOT=%~dp0..\.."
set "PYTHON=%APP_ROOT%\venv\Scripts\python.exe"
if not exist "%PYTHON%" (
    echo App Python not found: %PYTHON%
    exit /b 3
)
"%PYTHON%" run.py %*
pause
