import os
import subprocess
import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


APP_ROOT = Path(__file__).resolve().parents[2]
BUNDLED_FFMPEG_DIR = APP_ROOT / "ffmpeg" / "bin"


def _media_tool(name):
    executable = f"{name}.exe" if os.name == "nt" else name
    bundled = BUNDLED_FFMPEG_DIR / executable
    return str(bundled) if bundled.is_file() else name


FFMPEG = _media_tool("ffmpeg")
FFPROBE = _media_tool("ffprobe")


def get_audio_duration_ms(audio_path):
    cmd = [
        FFPROBE, "-v", "error", 
        "-show_entries", "format=duration", 
        "-of", "default=noprint_wrappers=1:nokey=1", 
        audio_path
    ]
    try:
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True, creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        duration_s = float(result.stdout.strip())
        return int(duration_s * 1000)
    except Exception as e:
        logger.error(f"Failed to get audio duration for {audio_path}: {e}")
        return 0

def create_silence_wav(duration_ms, output_path, sample_rate=44100):
    duration_s = duration_ms / 1000.0
    cmd = [
        FFMPEG, "-y", "-f", "lavfi", 
        "-i", f"anullsrc=r={sample_rate}:cl=mono", 
        "-t", str(duration_s),
        "-c:a", "pcm_s16le", 
        output_path
    ]
    try:
        subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        return output_path
    except Exception as e:
        logger.error(f"Failed to create silence wav: {e}")
        raise

def convert_to_wav(input_path, output_path, sample_rate=44100):
    cmd = [
        FFMPEG, "-y", "-i", input_path,
        "-ar", str(sample_rate), "-ac", "1",
        "-c:a", "pcm_s16le", output_path
    ]
    try:
        subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        return output_path
    except Exception as e:
        logger.error(f"Failed to convert {input_path} to wav: {e}")
        raise

def change_audio_speed(input_path, output_path, speed_ratio):
    cmd = [
        FFMPEG, "-y", "-i", input_path,
        "-filter:a", f"atempo={speed_ratio}",
        "-c:a", "pcm_s16le", output_path
    ]
    try:
        subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        return output_path
    except Exception as e:
        logger.error(f"Failed to change audio speed for {input_path}: {e}")
        raise

def pad_audio_to_duration(input_path, output_path, target_duration_ms):
    target_s = target_duration_ms / 1000.0
    cmd = [
        FFMPEG, "-y", "-i", input_path,
        "-af", "apad", "-t", str(target_s),
        "-c:a", "pcm_s16le", output_path
    ]
    try:
        subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        return output_path
    except Exception as e:
        logger.error(f"Failed to pad audio {input_path}: {e}")
        raise

def trim_audio_to_duration(input_path, output_path, target_duration_ms):
    target_s = target_duration_ms / 1000.0
    cmd = [
        FFMPEG, "-y", "-i", input_path,
        "-t", str(target_s),
        "-c:a", "pcm_s16le", output_path
    ]
    try:
        subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        return output_path
    except Exception as e:
        logger.error(f"Failed to trim audio {input_path}: {e}")
        raise


def trim_audio_silence(input_path, output_path):
    """Remove transport silence added by TTS while retaining natural pauses."""
    cmd = [
        FFMPEG,
        "-y",
        "-i",
        input_path,
        "-af",
        (
            "silenceremove="
            "start_periods=1:start_duration=0.04:start_threshold=-45dB,"
            "areverse,"
            "silenceremove="
            "start_periods=1:start_duration=0.08:start_threshold=-45dB,"
            "areverse"
        ),
        "-ar",
        "44100",
        "-ac",
        "1",
        "-c:a",
        "pcm_s16le",
        output_path,
    ]
    try:
        subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
            creationflags=(
                subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            ),
        )
        return output_path
    except Exception as e:
        logger.error(f"Failed to trim TTS silence for {input_path}: {e}")
        raise

def concat_audio_files(file_paths, output_path):
    if not file_paths:
        return ""
        
    work_dir = os.path.dirname(output_path)
    concat_txt_path = os.path.join(work_dir, "concat.txt")
    
    with open(concat_txt_path, 'w', encoding='utf-8') as f:
        for p in file_paths:
            p_abs = os.path.abspath(p).replace('\\', '/')
            f.write(f"file '{p_abs}'\n")
            
    cmd = [
        FFMPEG, "-y", "-f", "concat", "-safe", "0",
        "-i", concat_txt_path, "-c", "copy", output_path
    ]
    try:
        subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        return output_path
    except Exception as e:
        logger.error(f"Failed to concat audio files: {e}")
        raise

def merge_voice_with_video(
    video_path,
    voice_path,
    output_path,
    keep_original_audio=False,
    original_volume=0.18,
):
    if keep_original_audio:
        original_volume = max(0.0, min(1.0, float(original_volume)))
        cmd = [
            FFMPEG, "-y", "-i", video_path, "-i", voice_path,
            "-filter_complex",
            (
                f"[0:a]volume={original_volume:.3f}[bg];"
                "[bg][1:a]amix=inputs=2:duration=first:normalize=0[a]"
            ),
            "-map", "0:v", "-map", "[a]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            output_path
        ]
    else:
        cmd = [
            FFMPEG, "-y", "-i", video_path, "-i", voice_path,
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            output_path
        ]
    try:
        subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        return output_path
    except Exception as e:
        logger.error(f"Failed to merge voice with video: {e}")
        raise
