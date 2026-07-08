cd /d %~dp0
set "APP_ROOT=%~dp0..\.."
set "FFMPEG=%APP_ROOT%\ffmpeg\bin\ffmpeg.exe"
set "PYTHON=%APP_ROOT%\venv\Scripts\python.exe"
if not exist "%FFMPEG%" (
    echo Bundled ffmpeg not found: %FFMPEG%
    exit /b 2
)
if not exist "%PYTHON%" (
    echo App Python not found: %PYTHON%
    exit /b 3
)
"%FFMPEG%" -i %1 %1.wav
"%FFMPEG%" -i %2 %2.wav
"%PYTHON%" sushi.py --src %1.wav --dst %2.wav --script %3
del /Q /F %1.wav
del /Q /F %2.wav
rem pause
