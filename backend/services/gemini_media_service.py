"""Gemini helpers for hard-subtitle language detection and video-to-SRT."""

from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import subprocess
import time
import urllib.parse
import urllib.request
from pathlib import Path

import cv2
from PySide6.QtCore import QObject, Signal, Slot

from backend.config import APP_ROOT
from backend.services.env_service import get_env_value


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
}


def _api_key() -> str:
    key = get_env_value("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("Chưa có GEMINI_API_KEY trong file .env.")
    return key


def _model() -> str:
    return get_env_value("GEMINI_MODEL") or "gemini-2.5-flash"


def _generate_content(parts: list[dict], key: str) -> str:
    model = urllib.parse.quote(_model(), safe="-_.")
    payload = json.dumps(
        {
            "contents": [{"parts": parts}],
            "generationConfig": {"temperature": 0.1},
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent",
        data=payload,
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=600) as response:
        result = json.loads(response.read().decode("utf-8"))
    candidates = result.get("candidates") or []
    if not candidates:
        raise RuntimeError("Gemini không trả về nội dung.")
    parts = candidates[0]["content"]["parts"]
    return "".join(part.get("text", "") for part in parts).strip()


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
                "Identify the language of the hard-coded subtitle text in this image. "
                "Return JSON only: {\"language\":\"English name\","
                "\"ocr_code\":\"one code\"}. Allowed OCR codes: "
                + ", ".join(f"{name}={code}" for name, code in OCR_LANGUAGE_CODES.items())
                + ". If uncertain, infer the script and choose the closest supported language."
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
            )
            match = re.search(r"\{.*\}", text, re.S)
            result = json.loads(match.group(0) if match else text)
            language = str(result.get("language", "Unknown"))
            code = str(result.get("ocr_code", "")).lower()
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
    ):
        super().__init__()
        self.video_path = video_path
        self.crop = crop
        self.target_language = target_language
        self.translation_style = translation_style
        self._cancelled = False

    @Slot()
    def cancel(self) -> None:
        self._cancelled = True

    def _check_cancelled(self) -> None:
        if self._cancelled:
            raise RuntimeError("Đã dừng xử lý Gemini.")

    @Slot()
    def run(self) -> None:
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
                "Do not transcribe speech unless it is visibly shown as subtitle text. "
                "Merge duplicate consecutive captions and preserve names and meaning. "
            )
            if self.target_language:
                prompt += (
                    f"Translate every caption to {self.target_language}. "
                    f"Translation style: {self.translation_style}. "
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
            )
            content = re.sub(
                r"^```(?:srt)?\s*|\s*```$", "", content, flags=re.I | re.S
            ).strip()
            if "-->" not in content:
                raise RuntimeError("Gemini không trả về SRT hợp lệ.")
            folder = os.path.join(APP_ROOT, ".runtime", "subtitles")
            os.makedirs(folder, exist_ok=True)
            output = os.path.join(
                folder, f"gemini_video_{int(time.time())}.srt"
            )
            Path(output).write_text(content + "\n", encoding="utf-8")
            self.progress.emit(100, "Hoàn tất.")
            self.finished.emit(output)
        except Exception as exc:
            self.failed.emit(str(exc))
        finally:
            if remote_name and key:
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

    def _prepare_video(self) -> str:
        x, y, width, height = self.crop
        folder = os.path.join(APP_ROOT, ".runtime", "gemini")
        os.makedirs(folder, exist_ok=True)
        output = os.path.join(folder, f"crop_{int(time.time())}.mp4")
        ffmpeg = os.path.join(APP_ROOT, "ffmpeg", "bin", "ffmpeg.exe")
        command = [
            ffmpeg if os.path.isfile(ffmpeg) else "ffmpeg",
            "-y",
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
            output,
        ]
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
        with urllib.request.urlopen(request, timeout=120) as response:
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
        with urllib.request.urlopen(request, timeout=1200) as response:
            return json.loads(response.read().decode("utf-8"))["file"]

    def _wait_until_active(self, remote: dict, key: str) -> dict:
        for attempt in range(120):
            self._check_cancelled()
            request = urllib.request.Request(
                "https://generativelanguage.googleapis.com/v1beta/"
                + remote["name"],
                headers={"x-goog-api-key": key},
            )
            with urllib.request.urlopen(request, timeout=60) as response:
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
