"""NghiTTS provider adapter for the SRT dubbing pipeline.

The Piper runtime is executed out-of-process. This keeps the app-side provider
as a thin protocol client and lets commercial packaging treat the TTS engine as
a separable local runtime component.
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
import time
import uuid
from pathlib import Path

from backend.tts.nghitts_voice_catalog import parse_nghitts_voice_token
from backend.tts.nghitts_runtime import (
    PIPER_RUNTIME_SCRIPT,
    find_nghitts_runtime_python,
)
from backend.tts.provider_base import TTSProvider


class NghiTTSProvider(TTSProvider):
    """Speak to the separated local Piper runtime over JSON lines."""

    def __init__(self, response_timeout_seconds: int = 300):
        self.response_timeout_seconds = response_timeout_seconds
        self._process: subprocess.Popen | None = None
        self._responses: queue.Queue[dict] = queue.Queue()
        self._reader_thread: threading.Thread | None = None

    def synthesize(self, text, output_path, voice, **kwargs):
        model_path, config_path, speaker_id = parse_nghitts_voice_token(str(voice))
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        request_id = uuid.uuid4().hex
        response = self._send_request(
            {
                "id": request_id,
                "text": str(text or ""),
                "model_path": str(model_path),
                "config_path": str(config_path),
                "output_path": str(output_path),
                "speaker_id": speaker_id,
                "rate": kwargs.get("rate", "+0%"),
                "volume": kwargs.get("volume", "+0%"),
            },
            request_id,
        )
        if not response.get("ok"):
            raise RuntimeError(
                f"NghiTTS khong tao duoc audio voi model {model_path.name}: "
                f"{response.get('error') or 'unknown runtime error'}"
            )
        if not Path(output_path).is_file() or Path(output_path).stat().st_size <= 0:
            raise FileNotFoundError(
                f"NghiTTS khong tao duoc file audio: {output_path}"
            )
        return output_path

    def _send_request(self, payload: dict, request_id: str) -> dict:
        process = self._ensure_process()
        if process.stdin is None:
            raise RuntimeError("NghiTTS runtime stdin is not available.")
        try:
            process.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
            process.stdin.flush()
        except Exception as exc:
            self.close()
            raise RuntimeError(f"Khong gui duoc lenh den runtime NghiTTS: {exc}") from exc

        deadline = time.monotonic() + self.response_timeout_seconds
        while True:
            if time.monotonic() > deadline:
                self.close()
                raise TimeoutError(
                    f"Runtime NghiTTS qua {self.response_timeout_seconds}s khong tra loi."
                )
            if process.poll() is not None:
                stderr = self._read_stderr()
                raise RuntimeError(
                    "Runtime NghiTTS da dung dot ngot."
                    + (f" Chi tiet: {stderr}" if stderr else "")
                )
            try:
                response = self._responses.get(timeout=1)
            except queue.Empty:
                continue
            if response.get("id") == request_id:
                return response

    def _ensure_process(self) -> subprocess.Popen:
        if self._process is not None and self._process.poll() is None:
            return self._process

        python_exe = find_nghitts_runtime_python()
        if not python_exe:
            raise RuntimeError(
                "Khong tim thay Python runtime cho NghiTTS trong thu muc app. "
                "Hay bundle runtime vao runtime/tts/.venv hoac chay bang venv "
                "nam trong project."
            )
        if not PIPER_RUNTIME_SCRIPT.is_file():
            raise FileNotFoundError(
                f"Khong tim thay runtime script: {PIPER_RUNTIME_SCRIPT}"
            )

        cmd = [python_exe, "-X", "utf8", str(PIPER_RUNTIME_SCRIPT), "--server"]
        self._process = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        self._reader_thread = threading.Thread(
            target=self._read_stdout_loop,
            daemon=True,
        )
        self._reader_thread.start()
        return self._process

    def _read_stdout_loop(self) -> None:
        process = self._process
        if process is None or process.stdout is None:
            return
        for line in process.stdout:
            try:
                self._responses.put(json.loads(line))
            except json.JSONDecodeError:
                self._responses.put({"id": None, "ok": False, "error": line.strip()})

    def _read_stderr(self) -> str:
        process = self._process
        if process is None or process.stderr is None:
            return ""
        try:
            return process.stderr.read().strip()
        except Exception:
            return ""

    def close(self) -> None:
        process = self._process
        self._process = None
        if process is None:
            return
        if process.poll() is None and process.stdin is not None:
            try:
                process.stdin.write(
                    json.dumps({"id": "shutdown", "cmd": "shutdown"}) + "\n"
                )
                process.stdin.flush()
            except Exception:
                pass
        try:
            process.wait(timeout=5)
        except Exception:
            process.terminate()
            try:
                process.wait(timeout=2)
            except Exception:
                process.kill()
