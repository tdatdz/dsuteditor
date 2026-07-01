@echo off
cd /d D:\dat\appGITHUB\video-subtitle-extractor
set TMP=D:\dat\tmp
set TEMP=D:\dat\tmp
set PIP_CACHE_DIR=D:\dat\pip-cache
set HF_HOME=D:\dat\hf-cache
set PADDLE_HOME=D:\dat\paddle-cache
set PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True
.venv-gpu\Scripts\python.exe gui.py
pause
