"""Local NghiTTS/Piper voice catalogue helpers.

Models are discovered from ``models/tts/{vi,en,id}`` in the project root.
Each voice needs a pair of files:

```
model-name.onnx
model-name.onnx.json
```

The actual Piper runtime is loaded only inside the provider/job. Scanning the
catalog stays cheap so the TTS UI can open without initializing ONNX.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from backend.tts.nghitts_runtime import is_nghitts_runtime_available


PROJECT_ROOT = Path(__file__).resolve().parents[2]
NGHITTS_MODEL_ROOT = PROJECT_ROOT / "models" / "tts"

LANGUAGE_LOCALES = {
    "vi": "vi-VN",
    "en": "en-US",
    "id": "id-ID",
}

KNOWN_MODEL_LABELS = {
    "ngochuyennew": "Ngoc Huyen (moi)",
}


def ensure_nghitts_model_dirs() -> None:
    for lang in LANGUAGE_LOCALES:
        (NGHITTS_MODEL_ROOT / lang).mkdir(parents=True, exist_ok=True)


def list_nghitts_voices_sync() -> list[dict[str, Any]]:
    voices: list[dict[str, Any]] = []
    if not NGHITTS_MODEL_ROOT.exists():
        return voices

    metadata = _load_voices_metadata()
    for lang_dir in sorted(p for p in NGHITTS_MODEL_ROOT.iterdir() if p.is_dir()):
        lang = lang_dir.name.lower()
        locale = LANGUAGE_LOCALES.get(lang, lang)
        for model_path in sorted(lang_dir.rglob("*.onnx")):
            if model_path.name.endswith(".onnx.json"):
                continue
            config_path = Path(f"{model_path}.json")
            if not config_path.is_file():
                continue
            try:
                config = json.loads(config_path.read_text(encoding="utf-8"))
            except Exception:
                continue

            model_stem = model_path.stem
            rel_stem = model_path.relative_to(lang_dir).with_suffix("").as_posix()
            meta = metadata.get(model_stem, {})
            speaker_map = config.get("speaker_id_map") or meta.get("speaker_id_map") or {}
            num_speakers = int(config.get("num_speakers") or len(speaker_map) or 1)
            speaker_entries = _speaker_entries(speaker_map, num_speakers)
            base_label = _model_label(model_stem, meta)
            sample_rate = int((config.get("audio") or {}).get("sample_rate") or 0)
            quality = str(meta.get("quality") or "")
            espeak_voice = str((config.get("espeak") or {}).get("voice") or lang)

            for speaker_id, speaker_name in speaker_entries:
                suffix = f" / {speaker_name}" if speaker_name else ""
                voices.append(
                    {
                        "ShortName": make_nghitts_voice_token(
                            lang, rel_stem, speaker_id
                        ),
                        "Locale": locale,
                        "Gender": "",
                        "FriendlyName": f"{base_label}{suffix}",
                        "Provider": "nghitts",
                        "Language": lang,
                        "ModelName": model_stem,
                        "ModelPath": str(model_path),
                        "ConfigPath": str(config_path),
                        "SpeakerId": speaker_id,
                        "SpeakerName": speaker_name,
                        "SampleRate": sample_rate,
                        "Quality": quality,
                        "EspeakVoice": espeak_voice,
                    }
                )

    return sorted(
        voices,
        key=lambda item: (
            0 if str(item.get("Locale", "")).lower().startswith("vi-") else 1,
            str(item.get("Locale", "")),
            str(item.get("ModelName", "")),
            int(item.get("SpeakerId") or 0),
        ),
    )


def make_nghitts_voice_token(lang: str, relative_stem: str, speaker_id: int) -> str:
    clean_lang = lang.strip().replace("\\", "/").strip("/")
    clean_stem = relative_stem.strip().replace("\\", "/").strip("/")
    return f"{clean_lang}/{clean_stem}|{int(speaker_id)}"


def parse_nghitts_voice_token(token: str) -> tuple[Path, Path, int]:
    value = str(token or "").strip()
    if not value:
        raise ValueError("Chua chon giong NghiTTS.")

    path_part, speaker_part = _split_token(value)
    pieces = Path(path_part.replace("\\", "/")).parts
    if len(pieces) < 2 or any(part in ("", ".", "..") for part in pieces):
        raise ValueError(f"Token giong NghiTTS khong hop le: {token}")

    lang = pieces[0]
    relative_stem = Path(*pieces[1:])
    model_path = (NGHITTS_MODEL_ROOT / lang / relative_stem).with_suffix(".onnx")
    model_path = _resolve_inside_model_root(model_path)
    config_path = Path(f"{model_path}.json")
    if not model_path.is_file() or not config_path.is_file():
        raise FileNotFoundError(
            "Khong tim thay cap model NghiTTS "
            f"{model_path.name} va {config_path.name} trong {NGHITTS_MODEL_ROOT}"
        )
    return model_path, config_path, speaker_part


def nghitts_voice_label(voice: dict[str, Any]) -> str:
    name = str(voice.get("FriendlyName") or voice.get("ModelName") or "")
    locale = str(voice.get("Locale") or "")
    sample_rate = int(voice.get("SampleRate") or 0)
    sample = f" - {sample_rate // 1000} kHz" if sample_rate else ""
    return f"{name} - NghiTTS - {locale}{sample}".strip(" -")


def _load_voices_metadata() -> dict[str, dict[str, Any]]:
    metadata_path = NGHITTS_MODEL_ROOT / "voices.json"
    if not metadata_path.is_file():
        return {}
    try:
        data = json.loads(metadata_path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    return {
        str(key): value
        for key, value in data.items()
        if isinstance(value, dict)
    }


def _model_label(model_stem: str, metadata: dict[str, Any]) -> str:
    if model_stem in KNOWN_MODEL_LABELS:
        return KNOWN_MODEL_LABELS[model_stem]
    name = metadata.get("name") or model_stem
    return str(name).replace("_", " ").replace("-", " ").strip().title()


def _speaker_entries(
    speaker_map: dict[str, Any], num_speakers: int
) -> list[tuple[int, str]]:
    if speaker_map:
        entries: list[tuple[int, str]] = []
        for original_name, speaker_id in speaker_map.items():
            try:
                sid = int(speaker_id)
            except (TypeError, ValueError):
                continue
            entries.append((sid, f"Speaker {sid} ({original_name})"))
        if entries:
            return sorted(entries, key=lambda item: item[0])
    return [(0, "")] if num_speakers <= 1 else [
        (speaker_id, f"Speaker {speaker_id}") for speaker_id in range(num_speakers)
    ]


def _split_token(token: str) -> tuple[str, int]:
    if "|" not in token:
        return token, 0
    path_part, speaker_part = token.rsplit("|", 1)
    try:
        speaker_id = int(speaker_part)
    except ValueError:
        speaker_id = 0
    return path_part, max(0, speaker_id)


def _resolve_inside_model_root(path: Path) -> Path:
    root = NGHITTS_MODEL_ROOT.resolve()
    resolved = path.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"Duong dan model nam ngoai {root}: {resolved}") from exc
    return resolved
