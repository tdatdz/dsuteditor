"""Read video metadata with the FFprobe bundled in the repository."""

import json
import os
import subprocess

from backend.config import APP_ROOT
from backend.services.video_project_state import VideoMetadata


def ffprobe_path() -> str:
    bundled = os.path.join(APP_ROOT, "ffmpeg", "bin", "ffprobe.exe")
    return bundled if os.path.isfile(bundled) else "ffprobe"


def probe_video(video_path: str) -> VideoMetadata:
    command = [
        ffprobe_path(),
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        video_path,
    ]
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=15,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or "FFprobe không đọc được tệp."
        raise RuntimeError(detail)

    data = json.loads(result.stdout)
    fmt = data.get("format", {})
    metadata = VideoMetadata(
        filename=os.path.basename(video_path),
        duration=float(fmt.get("duration") or 0),
        filesize=int(fmt.get("size") or 0),
    )

    for stream in data.get("streams", []):
        stream_type = stream.get("codec_type")
        if stream_type == "video" and metadata.width == 0:
            metadata.width = int(stream.get("width") or 0)
            metadata.height = int(stream.get("height") or 0)
            metadata.codec = stream.get("codec_name", "")
            rate = stream.get("avg_frame_rate") or stream.get("r_frame_rate") or "0/1"
            numerator, _, denominator = rate.partition("/")
            metadata.fps = float(numerator or 0) / max(float(denominator or 1), 1)
        elif stream_type == "audio" and not metadata.audio_codec:
            metadata.audio_codec = stream.get("codec_name", "")

    if metadata.width <= 0 or metadata.height <= 0:
        raise RuntimeError("Tệp không chứa luồng video hợp lệ.")
    return metadata


def probe_audio_streams(video_path: str) -> list[dict]:
    command = [
        ffprobe_path(),
        "-v",
        "error",
        "-select_streams",
        "a",
        "-print_format",
        "json",
        "-show_entries",
        "stream=index,codec_name,channels:stream_tags=language,title",
        video_path,
    ]
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=15,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    if result.returncode != 0:
        return []
    streams = json.loads(result.stdout).get("streams", [])
    output = []
    for ordinal, stream in enumerate(streams):
        tags = stream.get("tags") or {}
        output.append(
            {
                "ordinal": ordinal,
                "index": stream.get("index"),
                "codec": stream.get("codec_name") or "?",
                "channels": int(stream.get("channels") or 0),
                "language": tags.get("language") or "und",
                "title": tags.get("title") or "",
            }
        )
    return output
