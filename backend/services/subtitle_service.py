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
_FLEXIBLE_TIME_LINE_RE = re.compile(
    r"^\s*(\S+)\s*-->\s*(\S+)(?:\s+.*)?$", re.MULTILINE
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


def normalize_srt_content(
    content: str, video_duration: float = 0.0
) -> str:
    """Repair Gemini-style timestamps and emit canonical SRT.

    Gemini occasionally returns ``00:02:00,300`` when it means 2.300 seconds,
    or shortened forms such as ``00:02,300`` / ``00:02:300``.  We keep valid
    conventional SRT timestamps intact, but choose the shifted interpretation
    when the conventional value is impossible for the source video.
    """
    normalized = content.replace("\r\n", "\n").strip()
    blocks = re.split(r"\n\s*\n", normalized)
    entries: list[SubtitleEntry] = []
    previous_end = 0.0

    for block in blocks:
        lines = [line.rstrip() for line in block.splitlines()]
        time_index = next(
            (index for index, line in enumerate(lines) if "-->" in line),
            -1,
        )
        if time_index < 0:
            continue
        match = _FLEXIBLE_TIME_LINE_RE.match(lines[time_index])
        if not match:
            continue
        start = _parse_flexible_srt_time(
            match.group(1), video_duration, previous_end
        )
        end = _parse_flexible_srt_time(
            match.group(2), video_duration, start
        )
        text = "\n".join(lines[time_index + 1 :]).strip()
        if not text:
            continue
        if start < previous_end and previous_end - start < 0.25:
            start = previous_end
        end = max(start + 0.05, end)
        if video_duration > 0:
            start = min(start, max(0.0, video_duration - 0.05))
            end = min(max(start + 0.05, end), video_duration)
        entries.append(SubtitleEntry(start, end, text))
        previous_end = end

    if not entries:
        raise ValueError("Không đọc được timestamp hợp lệ từ SRT.")

    output: list[str] = []
    for index, entry in enumerate(entries, 1):
        output.append(
            f"{index}\n{_srt_time(entry.start)} --> {_srt_time(entry.end)}\n"
            f"{entry.text}"
        )
    return "\n\n".join(output) + "\n"


def _parse_flexible_srt_time(
    token: str, video_duration: float = 0.0, previous: float = 0.0
) -> float:
    token = token.strip().replace(".", ",")
    canonical = re.fullmatch(
        r"(\d{1,3}):(\d{2}):(\d{2}),(\d{1,3})", token
    )
    if canonical:
        hours, minutes, seconds = (
            int(value) for value in canonical.groups()[:3]
        )
        fraction = int(canonical.group(4)) / (10 ** len(canonical.group(4)))
        conventional = hours * 3600 + minutes * 60 + seconds + fraction
        # Wrong but common Gemini layout: HH:seconds:00,mmm. Only use this
        # candidate when normal SRT time cannot belong to the current video.
        shifted = hours * 3600 + minutes + seconds / 1000 + fraction
        if (
            video_duration > 0
            and conventional > video_duration + 1
            and shifted <= video_duration + 1
            and shifted + 1 >= previous
        ):
            return shifted
        return conventional

    shortened = re.fullmatch(r"(\d{1,3}):(\d{2}):(\d{1,3})", token)
    if shortened:
        minutes, seconds, millis_text = shortened.groups()
        millis = int(millis_text) / (10 ** len(millis_text))
        return int(minutes) * 60 + int(seconds) + millis

    minute_second = re.fullmatch(r"(\d{1,3}):(\d{2}),(\d{1,3})", token)
    if minute_second:
        minutes, seconds, millis_text = minute_second.groups()
        millis = int(millis_text) / (10 ** len(millis_text))
        return int(minutes) * 60 + int(seconds) + millis

    second_only = re.fullmatch(r"(\d{1,5}),(\d{1,3})", token)
    if second_only:
        seconds, millis_text = second_only.groups()
        millis = int(millis_text) / (10 ** len(millis_text))
        return int(seconds) + millis

    minute_second_no_fraction = re.fullmatch(r"(\d{1,3}):(\d{2})", token)
    if minute_second_no_fraction:
        minutes, seconds = minute_second_no_fraction.groups()
        return int(minutes) * 60 + int(seconds)

    if re.fullmatch(r"\d{1,5}", token):
        return float(token)

    raise ValueError(f"Timestamp SRT không hợp lệ: {token}")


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
    outline_enabled = bool(
        getattr(style, "outline_enabled", style.style in ("outline", "bold"))
    )
    shadow_enabled = bool(
        getattr(style, "shadow_enabled", style.style == "shadow")
    )
    
    primary = _ass_color(style.color, 100)
    if style.background_enabled:
        border_style = 3
        outline = max(1, _clamp_int(getattr(style, "background_size", 2), 0, 20))
        outline_color = _ass_color(style.background_color, style.background_opacity)
        background = outline_color
    else:
        border_style = 1
        outline = _clamp_int(getattr(style, "outline_width", 2), 0, 20) if outline_enabled else 0
        outline_color = _ass_color(getattr(style, "outline_color", "#000000"), 100)
        background = _ass_color(getattr(style, "shadow_color", "#000000"), 100)
        
    shadow = 0 if style.background_enabled else (
        _clamp_int(getattr(style, "shadow_depth", 4), 0, 20) if shadow_enabled else 0
    )
    bold = -1 if style.style == "bold" else 0
    italic = -1 if style.style == "italic" else 0
    scale_x = _clamp_float(getattr(style, "scale_x", 1.0), 0.25, 5.0)
    scale_y = _clamp_float(getattr(style, "scale_y", 1.0), 0.25, 5.0)
    override = (
        f"{{\\an5\\pos({x:.1f},{y:.1f})"
        f"\\fscx{scale_x * 100:.1f}\\fscy{scale_y * 100:.1f}"
        f"\\frz{style.rotation:.2f}}}"
    )
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{style.font},{style.size},{primary},{primary},{outline_color},{background},{bold},{italic},0,0,100,100,0,0,{border_style},{outline},{shadow},5,20,20,20,1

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


def _clamp_int(value, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = minimum
    return max(minimum, min(maximum, parsed))


def _clamp_float(value, minimum: float, maximum: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        parsed = 1.0
    return max(minimum, min(maximum, parsed))


def _escape_ass_text(text: str) -> str:
    return (
        text.replace("\\", r"\\")
        .replace("{", r"\{")
        .replace("}", r"\}")
        .replace("\n", r"\N")
    )
