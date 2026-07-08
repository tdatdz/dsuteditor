# App-local runtime plan

Goal: the distributable app must use resources shipped inside the app folder.
It must not depend on developer checkouts outside the distributable folder.

## Required app-local resources

- `ffmpeg/bin/ffmpeg.exe`
- `ffmpeg/bin/ffprobe.exe`
- `backend/models/V5/`
- `models/.paddlex/` when using Paddle/PaddleX cached models
- `models/tts/{vi,en,id}/` for NghiTTS Piper ONNX voices
- `runtime/tts/piper_runtime.py`
- `runtime/tts/.venv/` or `venv/` with `piper-tts` and `onnxruntime`

## TTS policy

- NghiTTS is the local/offline commercial path.
- Edge TTS is online optional and uses the packaged `edge-tts` dependency only.
- VieNeu is optional and is enabled only when its package/runtime is bundled
  inside this app, for example under `runtime/tts/vieneu`.

## Build checklist

1. Install main app dependencies into the app Python runtime from
   `requirements.txt`.
2. Install NghiTTS runtime dependencies from `runtime/tts/requirements.txt`
   into `runtime/tts/.venv` or the bundled app interpreter.
3. Copy ONNX voice pairs into `models/tts/<lang>/`.
4. Run one OCR job and one NghiTTS job before packaging.
5. Package the app folder with `ffmpeg/`, `backend/models/`, `models/`,
   `runtime/tts/`, `.env.example`, and the launcher/exe.
6. Test on a clean Windows machine without global Python, global FFmpeg, or
   developer repos.

## Current decisions

- No code path should insert external developer repos into `sys.path`.
- NghiTTS runtime discovery only accepts Python executables inside the app
  project folder.
- TTS audio utilities prefer bundled FFmpeg binaries before PATH.
