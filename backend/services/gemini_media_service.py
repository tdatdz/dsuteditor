"""Gemini helpers for hard-subtitle language detection and video-to-SRT."""

from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import subprocess
import time
import urllib.request
import urllib.error
from pathlib import Path

import cv2
from PySide6.QtCore import QObject, Signal, Slot

from backend.config import APP_ROOT
from backend.services.env_service import get_env_value
from backend.services.subtitle_service import (
    SubtitleEntry,
    normalize_srt_content,
    read_subtitle,
    write_srt,
)
from backend.services.video_metadata_service import probe_video
from backend.services.translation_modes import translation_mode_prompt
from backend.services.gemini_model_router import (
    TASK_AUDIO_TRANSCRIPTION,
    TASK_REASONING,
    TASK_VIDEO_ANALYSIS,
    generate_content as adaptive_generate_content,
)


OCR_LANGUAGE_CODES = {
    "Simplified Chinese": "ch",
    "Traditional Chinese": "chinese_cht",
    "English": "en",
    "Japanese": "japan",
    "Korean": "korean",
    "Arabic": "ar",
    "French": "french",
    "German": "german",
    "Russian": "ru",
    "Spanish": "es",
    "Portuguese": "pt",
    "Italian": "it",
    "Vietnamese": "vi",
    "Hindi": "hi",
    "Thai": "th",
    "Indonesian": "id",
    "Malay": "ms",
    "Turkish": "tr",
    "Polish": "pl",
    "Dutch": "nl",
    "Ukrainian": "uk",
    "Czech": "cs",
    "Swedish": "sv",
    "Danish": "da",
    "Norwegian": "no",
    "Finnish": "fi",
    "Greek": "el",
    "Filipino": "tl",
}


def _api_key() -> str:
    key = get_env_value("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("Chưa có GEMINI_API_KEY trong file .env.")
    return key


def _model() -> str:
    return (
        get_env_value("GEMINI_MEDIA_MODEL")
        or get_env_value("GEMINI_MODEL")
    )


def _urlopen_retry(request, timeout: int):
    last_error = None
    for attempt in range(5):
        try:
            return urllib.request.urlopen(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code != 429 and exc.code < 500:
                raise
            retry_after = exc.headers.get("Retry-After")
            wait_seconds = (
                float(retry_after)
                if retry_after and retry_after.isdigit()
                else min(12, 2 ** attempt)
            )
            time.sleep(wait_seconds)
    raise RuntimeError(
        "Gemini đang giới hạn lượt gọi. Hãy chờ rồi thử lại."
    ) from last_error


def _generate_content(
    parts: list[dict],
    key: str,
    *,
    task: str = TASK_VIDEO_ANALYSIS,
    temperature: float = 0.1,
    estimated_prompt_tokens: int | None = None,
    timeout: int = 600,
) -> str:
    """Generate through the adaptive, quota-aware model router."""
    return adaptive_generate_content(
        parts=parts,
        api_key=key,
        task=task,
        generation_config={"temperature": temperature},
        timeout=timeout,
        preferred_model=_model(),
        estimated_prompt_tokens=estimated_prompt_tokens,
    ).text


class GeminiLanguageDetectionWorker(QObject):
    finished = Signal(str, str)
    failed = Signal(str)

    def __init__(self, frame, crop: tuple[int, int, int, int] | None = None):
        super().__init__()
        self.frame = frame.copy()
        self.crop = crop

    @Slot()
    def run(self) -> None:
        try:
            key = _api_key()
            frame = self.frame
            if self.crop:
                x, y, width, height = self.crop
                frame = frame[y : y + height, x : x + width]
            ok, encoded = cv2.imencode(".jpg", frame)
            if not ok:
                raise RuntimeError("Không thể tạo ảnh mẫu để nhận diện.")
            prompt = (
                "This is a contact sheet of multiple crops from the same subtitle "
                "region in one video. Inspect the actual glyphs in every panel, "
                "ignore people, scenery, logos and panels without captions, then "
                "identify the MAJORITY writing system of the hard-coded subtitles. "
                "Distinguish Chinese Han characters from Latin/English; do not infer "
                "language from the scene. Return JSON only: "
                "{\"language\":\"English name\",\"ocr_code\":\"one code\","
                "\"confidence\":0.0,\"evidence\":\"exact visible glyphs\"}. "
                "Allowed OCR codes: "
                + ", ".join(f"{name}={code}" for name, code in OCR_LANGUAGE_CODES.items())
                + ". If several panels contain Chinese characters, the answer cannot "
                "be English even if a logo contains Latin letters."
            )
            text = _generate_content(
                [
                    {
                        "inline_data": {
                            "mime_type": "image/jpeg",
                            "data": base64.b64encode(encoded).decode("ascii"),
                        }
                    },
                    {"text": prompt},
                ],
                key,
                # Visual script detection is small but critical: use the
                # stronger reasoning chain instead of the cheapest classifier.
                task=TASK_REASONING,
                estimated_prompt_tokens=max(400, len(prompt) // 4 + 300),
            )
            match = re.search(r"\{.*\}", text, re.S)
            result = json.loads(match.group(0) if match else text)
            language = str(result.get("language", "Unknown"))
            code = str(result.get("ocr_code", "")).lower()
            evidence = str(result.get("evidence", ""))
            try:
                confidence = float(result.get("confidence", 0.0))
            except (TypeError, ValueError):
                confidence = 0.0
            if code in {"", "en"} or language.casefold() == "english" or confidence < 0.65:
                challenge_prompt = (
                    "Re-check this same subtitle contact sheet as a script "
                    "classifier. Look ONLY at hard-subtitle glyphs, not logos or "
                    "scene text. If any subtitle panel contains Han/Chinese "
                    "characters, answer Chinese, not English. Return JSON only: "
                    "{\"script\":\"Chinese|Japanese|Korean|Latin|Other\","
                    "\"evidence\":\"exact visible subtitle glyphs\"}."
                )
                challenge = _generate_content(
                    [
                        {
                            "inline_data": {
                                "mime_type": "image/jpeg",
                                "data": base64.b64encode(encoded).decode("ascii"),
                            }
                        },
                        {"text": challenge_prompt},
                    ],
                    key,
                    task=TASK_REASONING,
                    estimated_prompt_tokens=500,
                )
                challenge_match = re.search(r"\{.*\}", challenge, re.S)
                challenge_result = json.loads(
                    challenge_match.group(0) if challenge_match else challenge
                )
                script = str(challenge_result.get("script", ""))
                challenge_evidence = str(challenge_result.get("evidence", ""))
                if re.search(r"[\u3400-\u4dbf\u4e00-\u9fff]", challenge_evidence) or "chinese" in script.casefold():
                    language, code = "Simplified Chinese", "ch"
                    evidence = challenge_evidence or evidence
                elif re.search(r"[\u3040-\u30ff]", challenge_evidence) or "japanese" in script.casefold():
                    language, code = "Japanese", "japan"
                    evidence = challenge_evidence or evidence
                elif re.search(r"[\uac00-\ud7af]", challenge_evidence) or "korean" in script.casefold():
                    language, code = "Korean", "korean"
                    evidence = challenge_evidence or evidence
            # Guard against the exact failure where a model labels visible Han
            # glyphs as English. Evidence is requested verbatim so script
            # detection can be verified deterministically.
            if re.search(r"[\u3040-\u30ff]", evidence):
                language, code = "Japanese", "japan"
            elif re.search(r"[\uac00-\ud7af]", evidence):
                language, code = "Korean", "korean"
            elif re.search(r"[\u3400-\u4dbf\u4e00-\u9fff]", evidence):
                language, code = "Simplified Chinese", "ch"
            if code not in OCR_LANGUAGE_CODES.values():
                code = OCR_LANGUAGE_CODES.get(language, "en")
            self.finished.emit(language, code)
        except Exception as exc:
            self.failed.emit(str(exc))


class GeminiVideoSubtitleWorker(QObject):
    progress = Signal(int, str)
    finished = Signal(str)
    failed = Signal(str)

    def __init__(
        self,
        video_path: str,
        crop: tuple[int, int, int, int],
        target_language: str = "",
        translation_style: str = "",
        source_language: str = "auto",
    ):
        super().__init__()
        self.video_path = video_path
        self.crop = crop
        self.target_language = target_language
        self.translation_style = translation_style
        self.source_language = source_language
        self.timestamp_quantum = 0.001
        self._cancelled = False

    @Slot()
    def cancel(self) -> None:
        self._cancelled = True

    def _check_cancelled(self) -> None:
        if self._cancelled:
            raise RuntimeError("Đã dừng xử lý Gemini.")

    @Slot()
    def run(self) -> None:
        try:
            key = _api_key()
            metadata = probe_video(self.video_path)
            self.timestamp_quantum = 1.0 / max(metadata.fps, 1.0)
            segment_length = 45.0
            overlap = 0.8
            segments = self._segment_ranges(
                metadata.duration, segment_length, overlap
            )
            combined: list[SubtitleEntry] = []
            for segment_index, (start, length) in enumerate(segments):
                self._check_cancelled()
                base_progress = int(segment_index / len(segments) * 90)
                self.progress.emit(
                    max(2, base_progress),
                    f"Đang chuẩn bị đoạn {segment_index + 1}/{len(segments)}…",
                )
                prepared = self._prepare_video(start, length)
                remote_name = ""
                try:
                    remote = self._upload_file(prepared, key)
                    remote_name = remote["name"]
                    remote = self._wait_until_active(remote, key)
                    self._check_cancelled()
                    self.progress.emit(
                        min(92, base_progress + 12),
                        f"AI đang đọc sub cứng đoạn "
                        f"{segment_index + 1}/{len(segments)}…",
                    )
                    content = _generate_content(
                        [
                            {
                                "file_data": {
                                    "mime_type": remote.get(
                                        "mimeType", "video/mp4"
                                    ),
                                    "file_uri": remote["uri"],
                                }
                            },
                            {
                                "text": self._hard_subtitle_prompt(
                                    metadata.fps, length
                                )
                            },
                        ],
                        key,
                        task=TASK_VIDEO_ANALYSIS,
                        estimated_prompt_tokens=int(length * 300) + 500,
                    )
                    self._check_cancelled()
                    entries = self._parse_segment_srt(
                        content, length, start, segment_index
                    )
                    combined = self._merge_entries(combined, entries)
                finally:
                    try:
                        os.remove(prepared)
                    except OSError:
                        pass
                    self._delete_remote(remote_name, key)

            if not combined:
                raise RuntimeError(
                    "Gemini không tìm thấy sub cứng trong vùng đã chọn."
                )
            folder = os.path.join(APP_ROOT, ".runtime", "subtitles")
            os.makedirs(folder, exist_ok=True)
            output = os.path.join(
                folder, f"gemini_hardsub_{int(time.time())}.srt"
            )
            write_srt(combined, output)
            self.progress.emit(100, "Hoàn tất sub cứng.")
            self.finished.emit(output)
        except Exception as exc:
            self.failed.emit(str(exc))

    def _hard_subtitle_prompt(self, fps: float, duration: float) -> str:
        prompt = (
            "Read ONLY hard-coded subtitle text visibly burned into this video "
            "segment. Ignore speech, logos, watermarks and decorative text. "
            "Return a complete SRT. Timestamps are RELATIVE to the beginning of "
            "this segment. Inspect subtitle appearance/disappearance frame by "
            f"frame at {fps:.6f} fps; segment duration is {duration:.3f}s. "
            "The start is the first visible frame and end is the first frame "
            "where that caption is no longer visible. Use canonical "
            "HH:MM:SS,mmm, e.g. 2.300s = 00:00:02,300; do not use "
            "MM:SS,mmm such as 00:02,300. Merge identical "
            "consecutive captions but never invent missing text. "
        )
        if self.source_language != "auto":
            prompt += (
                f"The visible source subtitle language is "
                f"{self.source_language}. "
            )
        else:
            prompt += "Detect the visible subtitle language automatically. "
        if self.target_language:
            prompt += (
                f"Translate captions to {self.target_language}. "
                f"{translation_mode_prompt(self.translation_style)} "
                "Return translated text only. "
            )
        else:
            prompt += "Keep the original visible language. "
        return prompt + "Return SRT only; no markdown or explanation."

    def _parse_segment_srt(
        self, content: str, duration: float, offset: float, index: int
    ) -> list[SubtitleEntry]:
        content = re.sub(
            r"^```(?:srt)?\s*|\s*```$", "", content, flags=re.I | re.S
        ).strip()
        if "-->" not in content:
            return []
        normalized = normalize_srt_content(content, duration)
        folder = os.path.join(APP_ROOT, ".runtime", "gemini")
        os.makedirs(folder, exist_ok=True)
        temp_path = os.path.join(
            folder, f"parsed_{os.getpid()}_{index}.srt"
        )
        try:
            Path(temp_path).write_text(normalized, encoding="utf-8")
            return [
                SubtitleEntry(
                    self._quantize_time(entry.start + offset),
                    self._quantize_time(entry.end + offset),
                    entry.text,
                )
                for entry in read_subtitle(temp_path)
            ]
        finally:
            try:
                os.remove(temp_path)
            except OSError:
                pass

    def _quantize_time(self, value: float) -> float:
        quantum = max(0.001, self.timestamp_quantum)
        return round(value / quantum) * quantum

    @staticmethod
    def _segment_ranges(
        duration: float, segment_length: float, overlap: float
    ) -> list[tuple[float, float]]:
        if duration <= segment_length:
            return [(0.0, duration)]
        ranges = []
        start = 0.0
        step = segment_length - overlap
        while start < duration:
            length = min(segment_length, duration - start)
            ranges.append((start, length))
            if start + length >= duration:
                break
            start += step
        return ranges

    @staticmethod
    def _merge_entries(
        existing: list[SubtitleEntry], incoming: list[SubtitleEntry]
    ) -> list[SubtitleEntry]:
        for entry in incoming:
            compact = re.sub(r"\W+", "", entry.text).casefold()
            duplicate = next(
                (
                    current
                    for current in reversed(existing[-4:])
                    if re.sub(r"\W+", "", current.text).casefold() == compact
                    and abs(current.start - entry.start) <= 2.0
                ),
                None,
            )
            if duplicate:
                duplicate.start = min(duplicate.start, entry.start)
                duplicate.end = max(duplicate.end, entry.end)
                continue
            existing.append(entry)
        existing.sort(key=lambda item: item.start)
        return existing

    @staticmethod
    def _delete_remote(remote_name: str, key: str) -> None:
        if not remote_name:
            return
        try:
            request = urllib.request.Request(
                "https://generativelanguage.googleapis.com/v1beta/"
                + remote_name,
                headers={"x-goog-api-key": key},
                method="DELETE",
            )
            urllib.request.urlopen(request, timeout=30).close()
        except Exception:
            pass

    @Slot()
    def _legacy_run(self) -> None:
        """Kept only for compatibility with old serialized signal targets."""
        remote_name = ""
        key = ""
        try:
            key = _api_key()
            self._check_cancelled()
            self.progress.emit(5, "Đang chuẩn bị vùng subtitle…")
            prepared = self._prepare_video()
            self._check_cancelled()
            self.progress.emit(20, "Đang tải video lên Gemini…")
            remote = self._upload_file(prepared, key)
            self._check_cancelled()
            remote_name = remote["name"]
            remote = self._wait_until_active(remote, key)
            self._check_cancelled()
            self.progress.emit(65, "Gemini đang đọc subtitle và timestamp…")
            prompt = (
                "Read only the hard-coded subtitles visible in the video. "
                "Create a complete valid SRT with sequential indexes and accurate timestamps. "
                "Every timestamp MUST use canonical HH:MM:SS,mmm format, for example "
                "00:00:00,033 --> 00:00:01,599. Never place elapsed seconds in "
                "the minutes field: 2.300 seconds is 00:00:02,300, never "
                "00:02:00,300. "
                "Do not transcribe speech unless it is visibly shown as subtitle text. "
                "Merge duplicate consecutive captions and preserve names and meaning. "
            )
            if self.target_language:
                prompt += (
                    f"Translate every caption to {self.target_language}. "
                    f"Translation instructions: "
                    f"{translation_mode_prompt(self.translation_style)} "
                    "Return only the translated caption text; do not include the "
                    "original language on an additional line. "
                )
            else:
                prompt += "Keep the original subtitle language. "
            prompt += "Return SRT only, without markdown or explanation."
            content = _generate_content(
                [
                    {
                        "file_data": {
                            "mime_type": remote.get("mimeType", "video/mp4"),
                            "file_uri": remote["uri"],
                        }
                    },
                    {"text": prompt},
                ],
                key,
                task=TASK_VIDEO_ANALYSIS,
                estimated_prompt_tokens=max(
                    1000,
                    int(probe_video(self.video_path).duration * 300),
                ),
            )
            self._check_cancelled()
            content = re.sub(
                r"^```(?:srt)?\s*|\s*```$", "", content, flags=re.I | re.S
            ).strip()
            if "-->" not in content:
                raise RuntimeError("Gemini không trả về SRT hợp lệ.")
            duration = probe_video(self.video_path).duration
            content = normalize_srt_content(content, duration)
            folder = os.path.join(APP_ROOT, ".runtime", "subtitles")
            os.makedirs(folder, exist_ok=True)
            output = os.path.join(
                folder, f"gemini_video_{int(time.time())}.srt"
            )
            Path(output).write_text(content, encoding="utf-8")
            self.progress.emit(100, "Hoàn tất.")
            self.finished.emit(output)
        except Exception as exc:
            self.failed.emit(str(exc))
        finally:
            self._delete_remote(remote_name, key)

    def _prepare_video(
        self, start: float = 0.0, duration: float | None = None
    ) -> str:
        x, y, width, height = self.crop
        folder = os.path.join(APP_ROOT, ".runtime", "gemini")
        os.makedirs(folder, exist_ok=True)
        output = os.path.join(
            folder,
            f"crop_{os.getpid()}_{int(start * 1000)}_{int(time.time())}.mp4",
        )
        ffmpeg = os.path.join(APP_ROOT, "ffmpeg", "bin", "ffmpeg.exe")
        command = [
            ffmpeg if os.path.isfile(ffmpeg) else "ffmpeg",
            "-y",
            "-ss",
            f"{start:.3f}",
            "-i",
            self.video_path,
            "-vf",
            f"crop={width}:{height}:{x}:{y}",
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "27",
            "-movflags",
            "+faststart",
        ]
        if duration is not None:
            command.extend(["-t", f"{duration:.3f}"])
        command.append(output)
        result = subprocess.run(
            command, capture_output=True, text=True, creationflags=0x08000000
        )
        if result.returncode != 0:
            raise RuntimeError("FFmpeg không thể tạo video vùng OCR: " + result.stderr[-500:])
        return output

    @staticmethod
    def _upload_file(path: str, key: str) -> dict:
        size = os.path.getsize(path)
        mime = mimetypes.guess_type(path)[0] or "video/mp4"
        metadata = json.dumps(
            {"file": {"display_name": Path(path).name}}
        ).encode("utf-8")
        request = urllib.request.Request(
            "https://generativelanguage.googleapis.com/upload/v1beta/files",
            data=metadata,
            headers={
                "x-goog-api-key": key,
                "Content-Type": "application/json",
                "X-Goog-Upload-Protocol": "resumable",
                "X-Goog-Upload-Command": "start",
                "X-Goog-Upload-Header-Content-Length": str(size),
                "X-Goog-Upload-Header-Content-Type": mime,
            },
            method="POST",
        )
        with _urlopen_retry(request, timeout=120) as response:
            upload_url = response.headers["X-Goog-Upload-URL"]
        data = Path(path).read_bytes()
        request = urllib.request.Request(
            upload_url,
            data=data,
            headers={
                "Content-Length": str(size),
                "X-Goog-Upload-Offset": "0",
                "X-Goog-Upload-Command": "upload, finalize",
            },
            method="POST",
        )
        with _urlopen_retry(request, timeout=1200) as response:
            return json.loads(response.read().decode("utf-8"))["file"]

    def _wait_until_active(self, remote: dict, key: str) -> dict:
        for attempt in range(120):
            self._check_cancelled()
            request = urllib.request.Request(
                "https://generativelanguage.googleapis.com/v1beta/"
                + remote["name"],
                headers={"x-goog-api-key": key},
            )
            with _urlopen_retry(request, timeout=60) as response:
                remote = json.loads(response.read().decode("utf-8"))
            state = remote.get("state")
            if state == "ACTIVE":
                return remote
            if state == "FAILED":
                raise RuntimeError("Gemini không thể xử lý video đã tải lên.")
            self.progress.emit(
                min(60, 25 + attempt), "Đang chờ Gemini xử lý video…"
            )
            time.sleep(3)
        raise TimeoutError("Gemini xử lý video quá lâu.")


class GeminiAudioSubtitleWorker(GeminiVideoSubtitleWorker):
    """AI-only speech transcription with segmented, offset-safe timestamps."""

    def __init__(
        self,
        video_path: str,
        source_language: str = "auto",
        target_language: str = "",
        translation_style: str = "",
        identify_speakers: bool = False,
        include_sound_cues: bool = False,
        audio_stream_index: int = 0,
    ):
        super().__init__(
            video_path,
            crop=(0, 0, 2, 2),
            target_language=target_language,
            translation_style=translation_style,
        )
        self.source_language = source_language
        self.identify_speakers = identify_speakers
        self.include_sound_cues = include_sound_cues
        self.audio_stream_index = max(0, int(audio_stream_index))
        self.timestamp_quantum = 0.01

    @Slot()
    def run(self) -> None:
        try:
            key = _api_key()
            metadata = probe_video(self.video_path)
            if not metadata.audio_codec:
                raise RuntimeError(
                    "Video không có audio track để nhận dạng."
                )
            segment_length = 30.0
            overlap = 1.0
            segments = self._segment_ranges(
                metadata.duration, segment_length, overlap
            )
            combined: list[SubtitleEntry] = []
            for segment_index, (start, length) in enumerate(segments):
                self._check_cancelled()
                base_progress = int(segment_index / len(segments) * 90)
                self.progress.emit(
                    max(2, base_progress),
                    f"Đang tách audio {segment_index + 1}/{len(segments)}…",
                )
                prepared = self._prepare_audio(start, length)
                remote_name = ""
                try:
                    remote = self._upload_file(prepared, key)
                    remote_name = remote["name"]
                    remote = self._wait_until_active(remote, key)
                    self._check_cancelled()
                    self.progress.emit(
                        min(92, base_progress + 12),
                        f"AI đang nghe đoạn "
                        f"{segment_index + 1}/{len(segments)}…",
                    )
                    content = _generate_content(
                        [
                            {
                                "file_data": {
                                    "mime_type": remote.get(
                                        "mimeType", "audio/mp4"
                                    ),
                                    "file_uri": remote["uri"],
                                }
                            },
                            {"text": self._audio_prompt(length)},
                        ],
                        key,
                        task=TASK_AUDIO_TRANSCRIPTION,
                        estimated_prompt_tokens=int(length * 32) + 500,
                    )
                    self._check_cancelled()
                    entries = self._parse_segment_srt(
                        content, length, start, segment_index
                    )
                    combined = self._merge_entries(combined, entries)
                finally:
                    try:
                        os.remove(prepared)
                    except OSError:
                        pass
                    self._delete_remote(remote_name, key)

            if not combined:
                raise RuntimeError(
                    "AI không nhận thấy lời thoại rõ ràng trong audio."
                )
            folder = os.path.join(APP_ROOT, ".runtime", "subtitles")
            os.makedirs(folder, exist_ok=True)
            output = os.path.join(
                folder, f"gemini_audio_{int(time.time())}.srt"
            )
            write_srt(combined, output)
            self.progress.emit(100, "Hoàn tất nhận dạng audio.")
            self.finished.emit(output)
        except Exception as exc:
            self.failed.emit(str(exc))

    def _audio_prompt(self, duration: float) -> str:
        source = (
            "Detect the spoken language automatically"
            if self.source_language == "auto"
            else f"The spoken source language is {self.source_language}"
        )
        prompt = (
            f"{source}. Transcribe every intelligible spoken utterance in this "
            "audio segment into a complete SRT. Timestamps are RELATIVE to the "
            "segment beginning. Determine boundaries from the actual speech "
            "onset and offset, not from sentence length; use millisecond "
            f"HH:MM:SS,mmm timestamps. Segment duration is {duration:.3f}s. "
            "Never place elapsed seconds in the minutes field: 2.300 seconds "
            "is 00:00:02,300, never 00:02:00,300 or 00:02,300. "
            "Create a separate cue for every sentence and every speaker turn, "
            "even when there is no complete silence between them. Never put a "
            "question and its answer in the same cue. A cue should normally be "
            "under 4 seconds unless one speaker talks continuously without a "
            "natural boundary. Use 10 ms precision rather than rounding to "
            "whole seconds. "
            "Do not hallucinate words in silence, music, clipping or noise. "
            "Keep uncertain proper names phonetically instead of inventing a "
            "different sentence. Split at natural speech pauses, avoid overlaps "
            "and merge fragments belonging to one continuous utterance. "
        )
        if self.identify_speakers:
            prompt += (
                "Prefix text with stable labels [Người 1], [Người 2], etc. "
                "Only change speaker when the voice actually changes. "
            )
        if self.include_sound_cues:
            prompt += (
                "Include important non-speech events in square brackets, "
                "such as [tiếng nổ] or [nhạc]. "
            )
        else:
            prompt += "Exclude music and non-speech sound descriptions. "
        if self.target_language:
            prompt += (
                f"Translate the transcript to {self.target_language}. "
                f"{translation_mode_prompt(self.translation_style)} "
                "Return translated text only while preserving speech timing. "
            )
        else:
            prompt += "Keep the spoken source language. "
        return prompt + "Return SRT only; no markdown or explanation."

    def _prepare_audio(self, start: float, duration: float) -> str:
        folder = os.path.join(APP_ROOT, ".runtime", "gemini")
        os.makedirs(folder, exist_ok=True)
        output = os.path.join(
            folder,
            f"audio_{os.getpid()}_{int(start * 1000)}_{int(time.time())}.m4a",
        )
        ffmpeg = os.path.join(APP_ROOT, "ffmpeg", "bin", "ffmpeg.exe")
        command = [
            ffmpeg if os.path.isfile(ffmpeg) else "ffmpeg",
            "-y",
            "-ss",
            f"{start:.3f}",
            "-i",
            self.video_path,
            "-t",
            f"{duration:.3f}",
            "-map",
            f"0:a:{self.audio_stream_index}",
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "aac",
            "-b:a",
            "64k",
            output,
        ]
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            creationflags=0x08000000,
        )
        if result.returncode != 0 or not os.path.isfile(output):
            raise RuntimeError(
                "Không thể tách audio track: " + result.stderr[-500:]
            )
        return output
