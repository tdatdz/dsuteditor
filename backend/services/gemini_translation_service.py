"""Background SRT translation through Gemini using GEMINI_API_KEY from .env."""

from __future__ import annotations

import json
import re
from PySide6.QtCore import QObject, Signal, Slot

from backend.services.env_service import get_env_value
from backend.services.gemini_model_router import (
    TASK_REASONING,
    TASK_TRANSLATION,
    generate_content as adaptive_generate_content,
)
from backend.services.translation_modes import (
    TRANSLATION_MODES,
    translation_mode_prompt,
)


class GeminiTranslationWorker(QObject):
    finished = Signal(str)
    failed = Signal(str)
    progress = Signal(int)

    def __init__(
        self,
        source: str,
        target_language: str,
        translation_style: str = "13. Dịch bình thường nhưng logic và hay",
        model: str = "",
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
            context_plan = self._analyze_context(api_key)
            self.progress.emit(5)
            for index, chunk in enumerate(chunks, 1):
                result = self._translate_chunk(
                    chunk, api_key, context_plan
                )
                if result.count("-->") != chunk.count("-->"):
                    raise ValueError(
                        f"Gemini trả sai số câu ở phần {index}/{len(chunks)}."
                    )
                translated.append(result.strip())
                self.progress.emit(
                    5 + round(index / len(chunks) * 95)
                )
            self.finished.emit("\n\n".join(translated))
        except Exception as exc:
            self.failed.emit(str(exc))

    def _translate_chunk(
        self, source: str, api_key: str, context_plan: dict
    ) -> str:
        selected_style = context_plan.get(
            "selected_mode", self.translation_style
        )
        prompt = (
            f"Dịch phụ đề SRT sau sang {self.target_language}. "
            f"{translation_mode_prompt(selected_style)} "
            "Kế hoạch nhất quán cho toàn phim: "
            f"{json.dumps(context_plan, ensure_ascii=False)}. "
            "Giữ nguyên tuyệt đối số thứ tự, timestamp, số block và xuống dòng SRT. "
            "Chỉ trả về nội dung SRT, không markdown, không giải thích. "
            "Câu dịch phải tự nhiên, ngắn gọn, đúng ngữ cảnh video.\n\n"
            + source
        )
        text = adaptive_generate_content(
            parts=[{"text": prompt}],
            api_key=api_key,
            task=TASK_TRANSLATION,
            generation_config={"temperature": 0.25},
            timeout=180,
            preferred_model=self.model,
            estimated_prompt_tokens=max(100, len(prompt) // 4 + 64),
        ).text
        return re.sub(r"^```(?:srt)?\s*|\s*```$", "", text, flags=re.I | re.S)

    def _analyze_context(self, api_key: str) -> dict:
        auto_label = TRANSLATION_MODES[13]["label"]
        allowed = [
            {"id": item["id"], "label": item["label"]}
            for item in TRANSLATION_MODES[:12]
        ]
        instruction = (
            "Nếu mode yêu cầu là tự động, chọn đúng một mode trong danh sách "
            "1–12; không chọn mode 13. "
            if self.translation_style == auto_label
            else "Giữ nguyên mode người dùng đã chọn. "
        )
        prompt = (
            "Phân tích mẫu SRT để lập kế hoạch dịch nhất quán. "
            f"Ngôn ngữ đích: {self.target_language}. "
            f"Mode yêu cầu: {self.translation_style}. {instruction}"
            "Trả JSON duy nhất gồm selected_mode, relationships, "
            "name_glossary, address_rules. selected_mode phải là id mode. "
            f"Danh sách mode: {json.dumps(allowed, ensure_ascii=False)}\n\n"
            + self.source[:12000]
        )
        try:
            raw = self._request_text(prompt, api_key, temperature=0.1)
            match = re.search(r"\{.*\}", raw, re.S)
            plan = json.loads(match.group(0) if match else raw)
            valid_ids = {item["id"] for item in TRANSLATION_MODES[:13]}
            if plan.get("selected_mode") not in valid_ids:
                plan["selected_mode"] = (
                    TRANSLATION_MODES[11]["id"]
                    if self.translation_style == auto_label
                    else self.translation_style
                )
            return plan
        except Exception:
            return {
                "selected_mode": self.translation_style,
                "relationships": {},
                "name_glossary": {},
                "address_rules": "Suy luận theo ngữ cảnh và giữ nhất quán.",
            }

    def _request_text(
        self, prompt: str, api_key: str, temperature: float
    ) -> str:
        return adaptive_generate_content(
            parts=[{"text": prompt}],
            api_key=api_key,
            task=TASK_REASONING,
            generation_config={"temperature": temperature},
            timeout=180,
            preferred_model=self.model,
            estimated_prompt_tokens=max(100, len(prompt) // 4 + 64),
        ).text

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
