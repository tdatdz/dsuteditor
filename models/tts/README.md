# Local TTS models

Place Piper/NghiTTS voices here:

```text
models/tts/
  vi/
    voice-name.onnx
    voice-name.onnx.json
  en/
    voice-name.onnx
    voice-name.onnx.json
  id/
    voice-name.onnx
    voice-name.onnx.json
```

The app scans this folder when the TTS dubbing tab opens or when you press the
voice refresh button. Model binaries are ignored by git.

The execution runtime is separate and lives under `runtime/tts`.
