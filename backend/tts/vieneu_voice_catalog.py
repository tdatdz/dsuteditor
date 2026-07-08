"""VieNeu-TTS voice catalogue helpers.

VieNeu is optional.  It is only enabled when the package is installed in the
app runtime or vendored inside this project; the app must not reach into a
developer checkout outside the distributable folder.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[2]
APP_VIENEU_CANDIDATES = [
    PROJECT_ROOT / "runtime" / "tts" / "vieneu" / "src",
    PROJECT_ROOT / "runtime" / "tts" / "vieneu",
    PROJECT_ROOT / "runtime" / "vieneu" / "src",
    PROJECT_ROOT / "runtime" / "vieneu",
]


def ensure_vieneu_source_path() -> None:
    for candidate in APP_VIENEU_CANDIDATES:
        candidate_str = str(candidate)
        if candidate.is_dir() and candidate_str not in sys.path:
            sys.path.insert(0, candidate_str)


def list_vieneu_voices_sync() -> list[dict[str, Any]]:
    data: dict[str, Any] = {}
    local_voices = _find_app_local_voices_json()
    if local_voices is not None:
        data = json.loads(local_voices.read_text(encoding="utf-8"))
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


def _find_app_local_voices_json() -> Path | None:
    for candidate in APP_VIENEU_CANDIDATES:
        package_root = candidate / "vieneu"
        voices_json = package_root / "assets" / "voices.json"
        if voices_json.is_file():
            return voices_json
    return None


def _guess_gender(description: str) -> str:
    text = description.lower()
    if "nữ" in text:
        return "Female"
    if "nam" in text:
        return "Male"
    return ""
