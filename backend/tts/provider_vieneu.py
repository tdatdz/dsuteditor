"""VieNeu-TTS provider adapter for the existing SRT dubbing pipeline."""

from __future__ import annotations

import os
from pathlib import Path

from backend.tts.provider_base import TTSProvider
from backend.tts.vieneu_voice_catalog import ensure_vieneu_source_path


class VieNeuTTSProvider(TTSProvider):
    """Lazy-load VieNeu so opening the app does not download/init a model."""

    def __init__(self, mode: str = "v3turbo"):
        self.mode = mode
        self._engine = None

    def _get_engine(self):
        if self._engine is None:
            ensure_vieneu_source_path()
            try:
                from vieneu import Vieneu
            except Exception as exc:
                raise RuntimeError(
                    "Không import được VieNeu-TTS trong runtime của app. "
                    "Hãy bundle VieNeu vào runtime/tts/vieneu hoặc cài package "
                    "vieneu trong môi trường Python đi kèm app."
                ) from exc
            self._engine = Vieneu(mode=self.mode)
        return self._engine

    def synthesize(self, text, output_path, voice, **kwargs):
        engine = self._get_engine()
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        try:
            audio = engine.infer(text=str(text), voice=str(voice or "Binh"))
            save_path = (
                output_path
                if str(output_path).lower().endswith(".wav")
                else f"{output_path}.wav"
            )
            engine.save(audio, save_path)
            if save_path != output_path:
                os.replace(save_path, output_path)
        except Exception as exc:
            raise RuntimeError(
                f"VieNeu-TTS không tạo được audio với giọng {voice}: {exc}"
            ) from exc
        if not os.path.isfile(output_path) or os.path.getsize(output_path) <= 0:
            raise FileNotFoundError(
                f"VieNeu-TTS không tạo được file audio: {output_path}"
            )
        return output_path

    def close(self) -> None:
        if self._engine is not None and hasattr(self._engine, "close"):
            try:
                self._engine.close()
            except Exception:
                pass
        self._engine = None
