"""VieNeu-TTS voice catalogue helpers.

VieNeu ships a small curated Vietnamese preset list in ``voices.json``.  Reading
that file is cheap and safe; initializing the actual model is intentionally left
to the TTS worker so the UI never freezes just by opening the voice dropdown.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any


LOCAL_VIENEU_SRC = r"D:\dat\appGITHUB\VieNeu-TTS\src"
LOCAL_VIENEU_VOICES = Path(LOCAL_VIENEU_SRC) / "vieneu" / "assets" / "voices.json"


def ensure_vieneu_source_path() -> None:
    if os.path.isdir(LOCAL_VIENEU_SRC) and LOCAL_VIENEU_SRC not in sys.path:
        sys.path.insert(0, LOCAL_VIENEU_SRC)


def list_vieneu_voices_sync() -> list[dict[str, Any]]:
    data: dict[str, Any] = {}
    if LOCAL_VIENEU_VOICES.is_file():
        data = json.loads(LOCAL_VIENEU_VOICES.read_text(encoding="utf-8"))
    else:
        try:
            ensure_vieneu_source_path()
            import importlib.resources as resources

            with resources.files("vieneu").joinpath(
                "assets/voices.json"
            ).open("r", encoding="utf-8") as handle:
                data = json.load(handle)
        except Exception:
            return []

    voices = []
    default_voice = data.get("default_voice")
    for voice_id, payload in data.get("presets", {}).items():
        if not isinstance(payload, dict):
            continue
        description = str(payload.get("description") or voice_id)
        if "codes" not in payload:
            continue
        voices.append(
            {
                "ShortName": voice_id,
                "Locale": "vi-VN",
                "Gender": _guess_gender(description),
                "FriendlyName": description,
                "Provider": "vieneu",
                "IsDefault": voice_id == default_voice,
            }
        )
    return sorted(voices, key=lambda item: (not item["IsDefault"], item["ShortName"]))


def vieneu_voice_label(voice: dict[str, Any]) -> str:
    marker = " · mặc định" if voice.get("IsDefault") else ""
    return (
        f"{voice.get('ShortName', '')} · VieNeu · "
        f"{voice.get('FriendlyName', '')}{marker}"
    )


def is_vieneu_available() -> bool:
    try:
        ensure_vieneu_source_path()
        import vieneu  # noqa: F401

        return bool(list_vieneu_voices_sync())
    except Exception:
        return False


def _guess_gender(description: str) -> str:
    text = description.lower()
    if "nữ" in text:
        return "Female"
    if "nam" in text:
        return "Male"
    return ""
