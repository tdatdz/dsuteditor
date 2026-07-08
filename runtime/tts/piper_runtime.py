"""Separated Piper/NghiTTS runtime.

This file is intentionally executed as a separate process by the main app.
Protocol in server mode: one JSON request per line on stdin, one JSON response
per line on stdout.
"""

from __future__ import annotations

import argparse
import json
import sys
import wave
from pathlib import Path
from typing import Any


def main() -> int:
    parser = argparse.ArgumentParser(description="Local Piper runtime for NghiTTS")
    parser.add_argument("--check-runtime", action="store_true")
    parser.add_argument("--server", action="store_true")
    parser.add_argument("--model")
    parser.add_argument("--config")
    parser.add_argument("--output")
    parser.add_argument("--text")
    parser.add_argument("--text-file")
    parser.add_argument("--speaker-id", type=int, default=0)
    parser.add_argument("--rate", default="+0%")
    parser.add_argument("--volume", default="+0%")
    args = parser.parse_args()

    if args.check_runtime:
        _import_piper()
        print("ok", flush=True)
        return 0

    if args.server:
        return _run_server()

    if not args.model or not args.output:
        parser.error("--model and --output are required outside --server mode")

    text = args.text or ""
    if args.text_file:
        text = Path(args.text_file).read_text(encoding="utf-8")
    engine = PiperRuntime()
    engine.synthesize(
        text=text,
        model_path=Path(args.model),
        config_path=Path(args.config) if args.config else None,
        output_path=Path(args.output),
        speaker_id=args.speaker_id,
        rate=args.rate,
        volume=args.volume,
    )
    print(json.dumps({"ok": True, "output_path": args.output}), flush=True)
    return 0


class PiperRuntime:
    def __init__(self):
        self._voice = None
        self._loaded_key: tuple[str, str | None] | None = None
        self._base_inference: dict[str, Any] = {}

    def synthesize(
        self,
        *,
        text: str,
        model_path: Path,
        config_path: Path | None,
        output_path: Path,
        speaker_id: int,
        rate,
        volume,
    ) -> None:
        voice = self._load_voice(model_path, config_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        syn_config = self._build_synthesis_config(
            speaker_id=speaker_id,
            rate=rate,
            volume=volume,
        )
        with wave.open(str(output_path), "wb") as wav_file:
            voice.synthesize_wav(str(text or ""), wav_file, syn_config)
        if not output_path.is_file() or output_path.stat().st_size <= 0:
            raise RuntimeError(f"Piper runtime did not create audio: {output_path}")

    def _load_voice(self, model_path: Path, config_path: Path | None):
        model_path = model_path.resolve()
        config_path = config_path.resolve() if config_path else None
        key = (str(model_path), str(config_path) if config_path else None)
        if self._voice is not None and self._loaded_key == key:
            return self._voice

        PiperVoice, _ = _import_piper()
        kwargs: dict[str, Any] = {}
        if config_path:
            kwargs["config_path"] = config_path
        self._voice = PiperVoice.load(model_path, **kwargs)
        self._loaded_key = key
        config = getattr(self._voice, "config", None)
        self._base_inference = {
            "length_scale": getattr(config, "length_scale", 1.0),
            "noise_scale": getattr(config, "noise_scale", None),
            "noise_w": getattr(config, "noise_w_scale", None),
        }
        return self._voice

    def _build_synthesis_config(self, *, speaker_id: int, rate, volume):
        _, SynthesisConfig = _import_piper()
        rate_percent = _parse_percent(rate)
        speed = max(0.35, min(2.0, 1.0 + rate_percent / 100.0))
        base_length_scale = float(self._base_inference.get("length_scale") or 1.0)
        length_scale = max(0.35, min(2.5, base_length_scale / speed))

        volume_percent = _parse_percent(volume)
        volume_scale = max(0.05, min(2.0, 1.0 + volume_percent / 100.0))

        return SynthesisConfig(
            speaker_id=speaker_id,
            length_scale=length_scale,
            noise_scale=_optional_float(self._base_inference.get("noise_scale")),
            noise_w_scale=_optional_float(self._base_inference.get("noise_w")),
            normalize_audio=True,
            volume=volume_scale,
        )


def _run_server() -> int:
    runtime = PiperRuntime()
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
            if request.get("cmd") == "shutdown":
                _write_response({"id": request.get("id"), "ok": True})
                return 0
            runtime.synthesize(
                text=str(request.get("text") or ""),
                model_path=Path(str(request["model_path"])),
                config_path=Path(str(request["config_path"]))
                if request.get("config_path")
                else None,
                output_path=Path(str(request["output_path"])),
                speaker_id=int(request.get("speaker_id") or 0),
                rate=request.get("rate", "+0%"),
                volume=request.get("volume", "+0%"),
            )
            _write_response(
                {
                    "id": request.get("id"),
                    "ok": True,
                    "output_path": request.get("output_path"),
                }
            )
        except Exception as exc:
            _write_response(
                {
                    "id": request.get("id") if "request" in locals() else None,
                    "ok": False,
                    "error": str(exc),
                }
            )
    return 0


def _write_response(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _import_piper():
    from piper import PiperVoice, SynthesisConfig

    return PiperVoice, SynthesisConfig


def _parse_percent(value) -> float:
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace("%", "")
    try:
        return float(text)
    except ValueError:
        return 0.0


def _optional_float(value) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


if __name__ == "__main__":
    raise SystemExit(main())
