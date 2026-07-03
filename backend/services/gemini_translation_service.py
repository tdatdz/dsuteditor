"""Background SRT translation through Gemini using GEMINI_API_KEY from .env."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request

from PySide6.QtCore import QObject, Signal, Slot

from backend.services.env_service import get_env_value


class GeminiTranslationWorker(QObject):
    finished = Signal(str)
    failed = Signal(str)
    progress = Signal(int)

    def __init__(
        self,
        source: str,
        target_language: str,
        translation_style: str = "Ngắn gọn, đúng nội dung, giữ ngữ cảnh",
        model: str = "gemini-2.5-flash",
    ):
        super().__init__()
        self.source = source
        self.target_language = target_language
        self.translation_style = translation_style
        self.model = model

    @Slot()
    def run(self) -> None:
        api_key = get_env_value("GEMINI_API_KEY")
        if not api_key:
            self.failed.emit("Chưa có GEMINI_API_KEY trong file .env.")
            return
        try:
            chunks = self._split_chunks(self.source)
            translated = []
            self.progress.emit(0)
            for index, chunk in enumerate(chunks, 1):
                result = self._translate_chunk(chunk, api_key)
                if result.count("-->") != chunk.count("-->"):
                    raise ValueError(
                        f"Gemini trả sai số câu ở phần {index}/{len(chunks)}."
                    )
                translated.append(result.strip())
                self.progress.emit(round(index / len(chunks) * 100))
            self.finished.emit("\n\n".join(translated))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            self.failed.emit(f"Gemini API lỗi {exc.code}: {detail[:400]}")
        except Exception as exc:
            self.failed.emit(str(exc))

    def _translate_chunk(self, source: str, api_key: str) -> str:
        prompt = (
            f"Dịch phụ đề SRT sau sang {self.target_language}. "
            f"Phong cách: {self.translation_style}. "
            "Giữ nguyên tuyệt đối số thứ tự, timestamp, số block và xuống dòng SRT. "
            "Chỉ trả về nội dung SRT, không markdown, không giải thích. "
            "Câu dịch phải tự nhiên, ngắn gọn, đúng ngữ cảnh video.\n\n"
            + source
        )
        payload = json.dumps(
            {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.25},
            }
        ).encode("utf-8")
        model = urllib.parse.quote(self.model, safe="-_.")
        request = urllib.request.Request(
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=180) as response:
            result = json.loads(response.read().decode("utf-8"))
        parts = result["candidates"][0]["content"]["parts"]
        text = "".join(part.get("text", "") for part in parts).strip()
        return re.sub(r"^```(?:srt)?\s*|\s*```$", "", text, flags=re.I | re.S)

    @staticmethod
    def _split_chunks(source: str, max_chars: int = 14000) -> list[str]:
        blocks = re.split(r"\n\s*\n", source.strip())
        chunks: list[str] = []
        current: list[str] = []
        current_size = 0
        for block in blocks:
            if current and current_size + len(block) + 2 > max_chars:
                chunks.append("\n\n".join(current))
                current = []
                current_size = 0
            current.append(block)
            current_size += len(block) + 2
        if current:
            chunks.append("\n\n".join(current))
        return chunks or [source]
