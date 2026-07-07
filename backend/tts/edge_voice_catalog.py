"""Edge TTS voice catalogue helpers.

The app should not hard-code two old Vietnamese voices.  Edge TTS exposes a
large online voice catalogue; this module loads it from the local edge-tts repo
when available, with a small offline fallback so the UI never becomes unusable.
"""

from __future__ import annotations

import asyncio
import os
import sys
from typing import Any


LOCAL_EDGE_TTS_SRC = r"D:\dat\appGITHUB\edge-tts\src"
_ADDED_LOCAL_EDGE_TTS_SRC = False
if os.path.isdir(LOCAL_EDGE_TTS_SRC) and LOCAL_EDGE_TTS_SRC not in sys.path:
    sys.path.insert(0, LOCAL_EDGE_TTS_SRC)
    _ADDED_LOCAL_EDGE_TTS_SRC = True

try:  # pragma: no cover - depends on the user's environment.
    import edge_tts
except Exception:  # pragma: no cover
    if _ADDED_LOCAL_EDGE_TTS_SRC and LOCAL_EDGE_TTS_SRC in sys.path:
        sys.path.remove(LOCAL_EDGE_TTS_SRC)
    try:
        import edge_tts
    except Exception:
        edge_tts = None


FALLBACK_EDGE_VOICES: list[dict[str, Any]] = [
    {
        "ShortName": "vi-VN-HoaiMyNeural",
        "Locale": "vi-VN",
        "Gender": "Female",
        "FriendlyName": "Microsoft HoaiMy Online (Natural) - Vietnamese (Vietnam)",
    },
    {
        "ShortName": "vi-VN-NamMinhNeural",
        "Locale": "vi-VN",
        "Gender": "Male",
        "FriendlyName": "Microsoft NamMinh Online (Natural) - Vietnamese (Vietnam)",
    },
    {
        "ShortName": "en-US-JennyNeural",
        "Locale": "en-US",
        "Gender": "Female",
        "FriendlyName": "Microsoft Jenny Online (Natural) - English (United States)",
    },
    {
        "ShortName": "zh-CN-XiaoxiaoNeural",
        "Locale": "zh-CN",
        "Gender": "Female",
        "FriendlyName": "Microsoft Xiaoxiao Online (Natural) - Chinese (Mainland)",
    },
]


def _normalise_voice(voice: dict[str, Any]) -> dict[str, Any]:
    return {
        "ShortName": str(voice.get("ShortName") or ""),
        "Locale": str(voice.get("Locale") or ""),
        "Gender": str(voice.get("Gender") or ""),
        "FriendlyName": str(voice.get("FriendlyName") or ""),
    }


async def _fetch_voices(timeout_seconds: float) -> list[dict[str, Any]]:
    if edge_tts is None:
        raise RuntimeError("edge-tts is not available")
    voices = await asyncio.wait_for(edge_tts.list_voices(), timeout=timeout_seconds)
    return [_normalise_voice(voice) for voice in voices if voice.get("ShortName")]


def list_edge_voices_sync(timeout_seconds: float = 8.0) -> list[dict[str, Any]]:
    """Return the full Edge voice list, falling back safely when offline."""

    try:
        loop = asyncio.new_event_loop()
        try:
            voices = loop.run_until_complete(_fetch_voices(timeout_seconds))
        finally:
            loop.close()
        if voices:
            return sorted(voices, key=_voice_sort_key)
    except Exception:
        pass
    return sorted(FALLBACK_EDGE_VOICES, key=_voice_sort_key)


def voice_label(voice: dict[str, Any]) -> str:
    short_name = voice.get("ShortName", "")
    locale = voice.get("Locale", "")
    gender = voice.get("Gender", "")
    if locale or gender:
        return f"{short_name} · {locale} · {gender}".strip(" ·")
    return short_name


def _voice_sort_key(voice: dict[str, Any]) -> tuple[int, str, str, str]:
    locale = str(voice.get("Locale") or "")
    return (
        0 if locale.lower().startswith("vi-") else 1,
        locale,
        str(voice.get("Gender") or ""),
        str(voice.get("ShortName") or ""),
    )
