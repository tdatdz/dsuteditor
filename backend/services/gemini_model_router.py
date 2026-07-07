"""Adaptive Gemini model selection with local quota headroom.

Gemini rate limits are project- and tier-specific.  The API does not expose a
"quota remaining" response header, so the router combines:

* configurable soft RPM/TPM/RPD budgets;
* actual ``usageMetadata`` returned by successful requests;
* rolling local request counters persisted across app restarts;
* automatic cooldown/failover on 429, unavailable models and transient errors.
"""

from __future__ import annotations

import json
import math
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover - Python 3.9+ always has zoneinfo
    ZoneInfo = None

from backend.config import APP_ROOT
from backend.services.env_service import get_env_value


TASK_VIDEO_ANALYSIS = "video_analysis"
TASK_AUDIO_TRANSCRIPTION = "audio_transcription"
TASK_TRANSLATION = "translation"
TASK_REASONING = "reasoning"
TASK_CLASSIFICATION = "classification"


# Concrete text-output models with a Gemini Developer API free tier that are
# useful for subtitle translation. Aliases such as ``gemini-flash-latest`` are
# intentionally excluded: they point at one of these underlying models and do
# not create an independent quota pool.
FREE_TRANSLATION_MODELS = [
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-3-flash-preview",
    "gemini-2.5-flash",
    "gemini-2.5-pro",
]


# Stable production models are deliberately preferred. Preview models can be
# inserted through GEMINI_MODELS_<TASK> when a customer accepts their shorter
# lifecycle and usually stricter quota.
DEFAULT_MODEL_CHAINS = {
    TASK_VIDEO_ANALYSIS: [
        "gemini-3.5-flash",
        "gemini-2.5-pro",
        "gemini-2.5-flash",
        "gemini-3.1-flash-lite",
        "gemini-2.5-flash-lite",
    ],
    TASK_AUDIO_TRANSCRIPTION: [
        "gemini-3.5-flash",
        "gemini-2.5-flash",
        "gemini-2.5-pro",
        "gemini-3.1-flash-lite",
        "gemini-2.5-flash-lite",
    ],
    TASK_TRANSLATION: list(FREE_TRANSLATION_MODELS),
    TASK_REASONING: [
        "gemini-3.5-flash",
        "gemini-2.5-pro",
        "gemini-2.5-flash",
        "gemini-3.1-flash-lite",
    ],
    TASK_CLASSIFICATION: [
        "gemini-3.1-flash-lite",
        "gemini-2.5-flash-lite",
        "gemini-3.5-flash",
        "gemini-2.5-flash",
    ],
}


# These are conservative local guardrails, not claims about Google's account
# quota. Customers can copy the exact limits shown by AI Studio into .env.
DEFAULT_SOFT_LIMITS = {
    "gemini-3.5-flash": {"rpm": 8, "tpm": 250_000, "rpd": 150},
    "gemini-3.1-flash-lite": {"rpm": 12, "tpm": 250_000, "rpd": 500},
    "gemini-3-flash-preview": {"rpm": 8, "tpm": 250_000, "rpd": 150},
    "gemini-2.5-pro": {"rpm": 5, "tpm": 250_000, "rpd": 100},
    "gemini-2.5-flash": {"rpm": 10, "tpm": 250_000, "rpd": 250},
    "gemini-2.5-flash-lite": {"rpm": 15, "tpm": 250_000, "rpd": 1_000},
}


@dataclass(frozen=True)
class GeminiResult:
    text: str
    model: str
    usage: dict[str, Any]


class GeminiRoutingError(RuntimeError):
    pass


def _truthy(value: str, default: bool = True) -> bool:
    if not value:
        return default
    return value.strip().lower() not in {"0", "false", "no", "off"}


def _float_env(name: str, default: float) -> float:
    try:
        return float(get_env_value(name, str(default)))
    except (TypeError, ValueError):
        return default


def _pacific_now() -> datetime:
    if ZoneInfo is not None:
        try:
            return datetime.now(ZoneInfo("America/Los_Angeles"))
        except Exception:
            pass
    # The fallback is only used if timezone data is missing. It is slightly
    # conservative around daylight-saving transitions.
    return datetime.now(timezone(timedelta(hours=-8)))


class GeminiModelRouter:
    _instance: "GeminiModelRouter | None" = None
    _instance_lock = threading.Lock()

    @classmethod
    def instance(cls) -> "GeminiModelRouter":
        with cls._instance_lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._state_path = Path(
            APP_ROOT, ".runtime", "gemini", "model_usage.json"
        )
        self._state: dict[str, Any] = self._load_state()
        self._available_models: set[str] | None = None
        self._available_checked_at = 0.0

    def generate_content(
        self,
        *,
        parts: list[dict],
        api_key: str,
        task: str,
        generation_config: dict[str, Any] | None = None,
        timeout: int = 600,
        preferred_model: str = "",
        estimated_prompt_tokens: int | None = None,
    ) -> GeminiResult:
        if not api_key:
            raise GeminiRoutingError("Thiếu GEMINI_API_KEY.")
        auto_routing = _truthy(
            get_env_value("GEMINI_AUTO_ROUTING", "true")
        )
        if not auto_routing:
            preferred_model = (
                preferred_model
                or get_env_value("GEMINI_MODEL")
                or "gemini-2.5-flash"
            )

        estimate = max(
            1,
            int(
                estimated_prompt_tokens
                if estimated_prompt_tokens is not None
                else self._estimate_text_tokens(parts)
            ),
        )
        candidates = self._candidate_models(
            task, api_key, preferred_model=preferred_model
        )
        if not auto_routing:
            candidates = candidates[:1]
        if not candidates:
            raise GeminiRoutingError(
                "Không tìm thấy model Gemini hỗ trợ generateContent."
            )

        errors: list[str] = []
        skipped: list[str] = []
        for model in candidates:
            allowed, reason = self._can_reserve(model, estimate)
            if not allowed:
                skipped.append(f"{model} ({reason})")
                continue

            reservation = self._reserve(model, task, estimate)
            try:
                result = self._request(
                    model=model,
                    parts=parts,
                    api_key=api_key,
                    generation_config=generation_config,
                    timeout=timeout,
                )
                self._record_success(
                    model, reservation, result.get("usageMetadata") or {}
                )
                text = self._response_text(result)
                print(f"Gemini router: {task} -> {model}", flush=True)
                return GeminiResult(
                    text=text,
                    model=model,
                    usage=result.get("usageMetadata") or {},
                )
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", errors="replace")
                self._record_http_error(model, exc.code, exc.headers, body)
                errors.append(f"{model}: HTTP {exc.code}")
                if exc.code in {400, 401}:
                    raise GeminiRoutingError(
                        self._friendly_http_error(exc.code, body)
                    ) from exc
            except (urllib.error.URLError, TimeoutError) as exc:
                self._set_cooldown(model, 20, "network")
                errors.append(f"{model}: {type(exc).__name__}")
            except (KeyError, ValueError, json.JSONDecodeError) as exc:
                self._set_cooldown(model, 15, "invalid_response")
                errors.append(f"{model}: phản hồi không hợp lệ ({exc})")

        details = "; ".join(errors + skipped)
        raise GeminiRoutingError(
            "Tất cả model Gemini phù hợp đang hết hạn mức, cooldown hoặc "
            f"không khả dụng. {details[:900]}"
        )

    def _request(
        self,
        *,
        model: str,
        parts: list[dict],
        api_key: str,
        generation_config: dict[str, Any] | None,
        timeout: int,
    ) -> dict[str, Any]:
        payload = json.dumps(
            {
                "contents": [{"parts": parts}],
                "generationConfig": generation_config
                or {"temperature": 0.1},
            }
        ).encode("utf-8")
        encoded_model = urllib.parse.quote(model, safe="-_.")
        request = urllib.request.Request(
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{encoded_model}:generateContent",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    @staticmethod
    def _response_text(result: dict[str, Any]) -> str:
        candidates = result.get("candidates") or []
        if not candidates:
            feedback = result.get("promptFeedback") or {}
            raise ValueError(
                "Gemini không trả nội dung"
                + (f": {feedback}" if feedback else "")
            )
        parts = candidates[0].get("content", {}).get("parts") or []
        text = "".join(part.get("text", "") for part in parts).strip()
        if not text:
            raise ValueError("Gemini trả về nội dung rỗng.")
        return text

    def _candidate_models(
        self, task: str, api_key: str, preferred_model: str = ""
    ) -> list[str]:
        env_name = {
            TASK_VIDEO_ANALYSIS: "GEMINI_MODELS_VIDEO",
            TASK_AUDIO_TRANSCRIPTION: "GEMINI_MODELS_AUDIO",
            TASK_TRANSLATION: "GEMINI_MODELS_TRANSLATION",
            TASK_REASONING: "GEMINI_MODELS_REASONING",
            TASK_CLASSIFICATION: "GEMINI_MODELS_CLASSIFICATION",
        }.get(task, "GEMINI_MODELS_REASONING")
        configured = [
            item.strip()
            for item in get_env_value(env_name).split(",")
            if item.strip()
        ]
        chain = configured or list(
            DEFAULT_MODEL_CHAINS.get(task, DEFAULT_MODEL_CHAINS[TASK_REASONING])
        )

        legacy = ""
        if task in {TASK_VIDEO_ANALYSIS, TASK_AUDIO_TRANSCRIPTION}:
            legacy = get_env_value("GEMINI_MEDIA_MODEL")
        legacy = legacy or get_env_value("GEMINI_MODEL")
        ordered = [preferred_model, legacy, *chain]
        ordered = list(dict.fromkeys(item for item in ordered if item))

        available = self._get_available_models(api_key)
        if not available:
            return ordered
        return [model for model in ordered if model in available]

    def _get_available_models(self, api_key: str) -> set[str] | None:
        now = time.time()
        with self._lock:
            if (
                self._available_models is not None
                and now - self._available_checked_at < 6 * 3600
            ):
                return set(self._available_models)
        try:
            models: set[str] = set()
            page_token = ""
            for _ in range(10):
                query = "?pageSize=1000"
                if page_token:
                    query += "&pageToken=" + urllib.parse.quote(page_token)
                request = urllib.request.Request(
                    "https://generativelanguage.googleapis.com/v1beta/models"
                    + query,
                    headers={"x-goog-api-key": api_key},
                )
                with urllib.request.urlopen(request, timeout=30) as response:
                    data = json.loads(response.read().decode("utf-8"))
                for item in data.get("models") or []:
                    if "generateContent" not in (
                        item.get("supportedGenerationMethods") or []
                    ):
                        continue
                    name = str(item.get("name", "")).removeprefix("models/")
                    if name:
                        models.add(name)
                page_token = str(data.get("nextPageToken") or "")
                if not page_token:
                    break
            with self._lock:
                self._available_models = models
                self._available_checked_at = now
            return models
        except Exception:
            # Model requests still provide authoritative 404/429 failover.
            return None

    def _can_reserve(
        self, model: str, estimated_prompt_tokens: int
    ) -> tuple[bool, str]:
        now = time.time()
        with self._lock:
            self._normalize_state(now)
            model_state = self._model_state(model)
            cooldown_until = float(model_state.get("cooldown_until", 0))
            if cooldown_until > now:
                return False, f"cooldown {int(cooldown_until - now)}s"

            limits = self._limits(model)
            headroom = min(
                0.98,
                max(0.10, _float_env("GEMINI_QUOTA_HEADROOM", 0.85)),
            )
            minute = model_state.get("minute") or []
            rpm = len(minute)
            tpm = sum(int(item.get("prompt_tokens", 0)) for item in minute)
            day_requests = int(model_state.get("day_requests", 0))
            checks = (
                ("RPM", rpm + 1, limits.get("rpm", 0)),
                (
                    "TPM",
                    tpm + estimated_prompt_tokens,
                    limits.get("tpm", 0),
                ),
                ("RPD", day_requests + 1, limits.get("rpd", 0)),
            )
            for label, projected, limit in checks:
                safe_limit = max(1, math.floor(limit * headroom))
                if limit and projected > safe_limit:
                    return (
                        False,
                        f"{label} {projected}/{limit} "
                        f"(ngưỡng {round(headroom * 100)}%)",
                    )
            return True, ""

    def _reserve(
        self, model: str, task: str, estimated_prompt_tokens: int
    ) -> str:
        now = time.time()
        request_id = uuid.uuid4().hex
        with self._lock:
            self._normalize_state(now)
            model_state = self._model_state(model)
            model_state.setdefault("minute", []).append(
                {
                    "id": request_id,
                    "ts": now,
                    "prompt_tokens": int(estimated_prompt_tokens),
                    "task": task,
                }
            )
            model_state["day_requests"] = (
                int(model_state.get("day_requests", 0)) + 1
            )
            self._save_state()
        return request_id

    def _record_success(
        self, model: str, request_id: str, usage: dict[str, Any]
    ) -> None:
        with self._lock:
            model_state = self._model_state(model)
            prompt_tokens = int(usage.get("promptTokenCount") or 0)
            total_tokens = int(usage.get("totalTokenCount") or prompt_tokens)
            for event in model_state.get("minute") or []:
                if event.get("id") == request_id:
                    if prompt_tokens:
                        event["prompt_tokens"] = prompt_tokens
                    event["total_tokens"] = total_tokens
                    break
            model_state["day_prompt_tokens"] = (
                int(model_state.get("day_prompt_tokens", 0)) + prompt_tokens
            )
            model_state["day_total_tokens"] = (
                int(model_state.get("day_total_tokens", 0)) + total_tokens
            )
            model_state["successes"] = (
                int(model_state.get("successes", 0)) + 1
            )
            model_state["last_model_error"] = ""
            self._save_state()

    def _record_http_error(
        self,
        model: str,
        status: int,
        headers: Any,
        body: str,
    ) -> None:
        if status == 429:
            retry_seconds = self._retry_seconds(headers, body)
            if re.search(r"per.?day|requests.?per.?day|RPD", body, re.I):
                retry_seconds = max(
                    retry_seconds,
                    (_pacific_now().replace(
                        hour=0, minute=0, second=0, microsecond=0
                    ) + timedelta(days=1) - _pacific_now()).total_seconds(),
                )
            self._set_cooldown(model, retry_seconds, "quota_429")
        elif status in {403, 404}:
            self._set_cooldown(model, 24 * 3600, f"http_{status}")
        elif status >= 500:
            self._set_cooldown(model, 30, f"http_{status}")

    def _set_cooldown(self, model: str, seconds: float, reason: str) -> None:
        with self._lock:
            state = self._model_state(model)
            state["cooldown_until"] = max(
                float(state.get("cooldown_until", 0)),
                time.time() + max(1.0, float(seconds)),
            )
            state["last_model_error"] = reason
            self._save_state()

    @staticmethod
    def _retry_seconds(headers: Any, body: str) -> float:
        value = headers.get("Retry-After") if headers else ""
        try:
            if value:
                return max(1.0, float(value))
        except (TypeError, ValueError):
            pass
        match = re.search(
            r'"retryDelay"\s*:\s*"(?P<seconds>\d+(?:\.\d+)?)s"', body
        )
        if match:
            return max(1.0, float(match.group("seconds")))
        return 60.0

    def _limits(self, model: str) -> dict[str, int]:
        defaults = dict(
            DEFAULT_SOFT_LIMITS.get(
                model,
                {
                    "rpm": int(_float_env("GEMINI_DEFAULT_SOFT_RPM", 8)),
                    "tpm": int(
                        _float_env("GEMINI_DEFAULT_SOFT_TPM", 250_000)
                    ),
                    "rpd": int(_float_env("GEMINI_DEFAULT_SOFT_RPD", 150)),
                },
            )
        )
        raw = get_env_value("GEMINI_QUOTA_LIMITS_JSON")
        if not raw:
            return defaults
        try:
            configured = json.loads(raw)
            item = configured.get(model) or {}
            for key in ("rpm", "tpm", "rpd"):
                if key in item:
                    defaults[key] = max(0, int(item[key]))
        except (TypeError, ValueError, json.JSONDecodeError):
            pass
        return defaults

    def _normalize_state(self, now: float) -> None:
        current_day = _pacific_now().date().isoformat()
        if self._state.get("pacific_day") != current_day:
            self._state = {"pacific_day": current_day, "models": {}}
        for state in (self._state.get("models") or {}).values():
            state["minute"] = [
                item
                for item in (state.get("minute") or [])
                if float(item.get("ts", 0)) > now - 60
            ]

    def _model_state(self, model: str) -> dict[str, Any]:
        models = self._state.setdefault("models", {})
        return models.setdefault(
            model,
            {
                "minute": [],
                "day_requests": 0,
                "day_prompt_tokens": 0,
                "day_total_tokens": 0,
                "cooldown_until": 0,
                "last_model_error": "",
            },
        )

    def _load_state(self) -> dict[str, Any]:
        try:
            data = json.loads(self._state_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (OSError, ValueError, json.JSONDecodeError):
            pass
        return {"pacific_day": _pacific_now().date().isoformat(), "models": {}}

    def _save_state(self) -> None:
        try:
            self._state_path.parent.mkdir(parents=True, exist_ok=True)
            temp = self._state_path.with_suffix(".tmp")
            temp.write_text(
                json.dumps(self._state, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            os.replace(temp, self._state_path)
        except OSError:
            # Routing must still work if the installation directory is
            # temporarily read-only; only cross-restart accounting is lost.
            pass

    @staticmethod
    def _estimate_text_tokens(parts: list[dict]) -> int:
        characters = sum(
            len(str(part.get("text", "")))
            for part in parts
            if isinstance(part, dict)
        )
        return max(100, characters // 4 + 64)

    @staticmethod
    def _friendly_http_error(status: int, body: str) -> str:
        try:
            parsed = json.loads(body)
            message = parsed.get("error", {}).get("message")
        except (TypeError, ValueError, json.JSONDecodeError):
            message = ""
        return f"Gemini API lỗi {status}: {(message or body)[:500]}"


def generate_content(
    *,
    parts: list[dict],
    api_key: str,
    task: str,
    generation_config: dict[str, Any] | None = None,
    timeout: int = 600,
    preferred_model: str = "",
    estimated_prompt_tokens: int | None = None,
) -> GeminiResult:
    return GeminiModelRouter.instance().generate_content(
        parts=parts,
        api_key=api_key,
        task=task,
        generation_config=generation_config,
        timeout=timeout,
        preferred_model=preferred_model,
        estimated_prompt_tokens=estimated_prompt_tokens,
    )
