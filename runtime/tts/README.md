# Local TTS runtime

The main app calls `piper_runtime.py` as a separate process. For development,
the project venv can provide the runtime packages. For a commercial/offline
build, package a dedicated Python runtime inside the app folder:

```text
runtime/tts/piper/.venv/Scripts/python.exe
runtime/tts/.venv/Scripts/python.exe
```

Install runtime packages into that Python:

```powershell
python -m pip install -r runtime/tts/requirements.txt
```

Keep the TTS engine license notices with the distributed runtime. The app scans
voice models from `models/tts/{vi,en,id}`.
