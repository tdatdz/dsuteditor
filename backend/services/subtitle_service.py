"""Subtitle parsing, TXT timing and styled ASS generation for the editor."""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path

from backend.config import APP_ROOT
from backend.services.video_project_state import VideoProjectState


@dataclass
class SubtitleEntry:
    start: float
    end: float
    text: str


_TIME_RE = re.compile(
    r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*"
    r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{3})"
)


def read_subtitle(path: str, duration: float = 0.0) -> list[SubtitleEntry]:
    text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    if Path(path).suffix.lower() == ".txt":
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if not lines:
            return []
        total = duration if duration > 0 else max(3.0, len(lines) * 3.0)
        slot = total / len(lines)
        return [
            SubtitleEntry(index * slot, min(total, (index + 1) * slot), line)
            for index, line in enumerate(lines)
        ]

    entries: list[SubtitleEntry] = []
    normalized = text.replace("\r\n", "\n").strip()
    for block in re.split(r"\n\s*\n", normalized):
        lines = block.splitlines()
        time_index = next(
            (index for index, line in enumerate(lines) if "-->" in line),
            -1,
        )
        if time_index < 0:
            continue
        match = _TIME_RE.search(lines[time_index])
        if not match:
            continue
        values = [int(value) for value in match.groups()]
        start = _seconds(*values[:4])
        end = _seconds(*values[4:])
        content = "\n".join(lines[time_index + 1 :]).strip()
        if content:
            entries.append(SubtitleEntry(start, max(start + 0.05, end), content))
    return entries


def write_srt(entries: list[SubtitleEntry], path: str) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    content = []
    for index, entry in enumerate(entries, 1):
        content.append(
            f"{index}\n{_srt_time(entry.start)} --> {_srt_time(entry.end)}\n"
            f"{entry.text.strip()}\n"
        )
    Path(path).write_text("\n".join(content), encoding="utf-8")
    return path


def import_as_srt(path: str, duration: float = 0.0) -> str:
    if Path(path).suffix.lower() == ".srt":
        return path
    entries = read_subtitle(path, duration)
    digest = hashlib.sha1(os.path.abspath(path).encode("utf-8")).hexdigest()[:10]
    output = os.path.join(
        APP_ROOT, ".runtime", "subtitles", f"{Path(path).stem}_{digest}.srt"
    )
    return write_srt(entries, output)


def subtitle_text_at(path: str | None, current_time: float) -> str:
    if not path or not os.path.isfile(path):
        return ""
    for entry in read_subtitle(path):
        if entry.start <= current_time <= entry.end:
            return entry.text
    return ""


def generate_styled_ass(state: VideoProjectState) -> str:
    if not state.srt_path:
        raise ValueError("Chưa có phụ đề.")
    entries = read_subtitle(state.srt_path)
    width, height = state.output_dimensions()
    width = width or 1920
    height = height or 1080
    style = state.subtitle_style
    x = style.x if style.x >= 0 else width / 2
    y = style.y if style.y >= 0 else height * 0.9
    outline = 2 if style.style in ("outline", "bold") else 0
    shadow = 2 if style.style == "shadow" else 0
    bold = -1 if style.style == "bold" else 0
    italic = -1 if style.style == "italic" else 0
    border_style = 3 if style.background_enabled else 1
    background = _ass_color(style.background_color, style.background_opacity)
    primary = _ass_color(style.color, 100)
    override = (
        f"{{\\pos({x:.1f},{y:.1f})"
        f"\\fscx{style.scale_x * 100:.1f}\\fscy{style.scale_y * 100:.1f}"
        f"\\frz{style.rotation:.2f}}}"
    )
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{style.font},{style.size},{primary},{primary},&H80000000,{background},{bold},{italic},0,0,100,100,0,0,{border_style},{outline},{shadow},2,20,20,20,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    dialogues = []
    for entry in entries:
        text = _escape_ass_text(entry.text)
        dialogues.append(
            f"Dialogue: 0,{_ass_time(entry.start)},{_ass_time(entry.end)},"
            f"Default,,0,0,0,,{override}{text}"
        )
    fingerprint = hashlib.sha1(
        (state.srt_path + repr(style) + str(width) + str(height)).encode("utf-8")
    ).hexdigest()[:12]
    path = os.path.join(APP_ROOT, ".runtime", "subtitles", f"styled_{fingerprint}.ass")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Path(path).write_text(header + "\n".join(dialogues) + "\n", encoding="utf-8-sig")
    return path


def _seconds(hours: int, minutes: int, seconds: int, millis: int) -> float:
    return hours * 3600 + minutes * 60 + seconds + millis / 1000


def _srt_time(value: float) -> str:
    millis = max(0, round(value * 1000))
    hours, millis = divmod(millis, 3_600_000)
    minutes, millis = divmod(millis, 60_000)
    seconds, millis = divmod(millis, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def _ass_time(value: float) -> str:
    centis = max(0, round(value * 100))
    hours, centis = divmod(centis, 360_000)
    minutes, centis = divmod(centis, 6000)
    seconds, centis = divmod(centis, 100)
    return f"{hours:d}:{minutes:02d}:{seconds:02d}.{centis:02d}"


def _ass_color(hex_color: str, opacity_percent: int) -> str:
    value = hex_color.lstrip("#").zfill(6)[-6:]
    red, green, blue = value[0:2], value[2:4], value[4:6]
    alpha = round(255 * (1 - max(0, min(opacity_percent, 100)) / 100))
    return f"&H{alpha:02X}{blue}{green}{red}"


def _escape_ass_text(text: str) -> str:
    return (
        text.replace("\\", r"\\")
        .replace("{", r"\{")
        .replace("}", r"\}")
        .replace("\n", r"\N")
    )
