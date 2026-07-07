"""Rewrite subtitle dialogue to fit natural TTS timing constraints."""

from __future__ import annotations

import json
import re
from pathlib import Path

from backend.services.gemini_media_service import _api_key, _generate_content
from backend.services.gemini_model_router import TASK_REASONING
from backend.services.subtitle_service import SubtitleEntry, read_subtitle, write_srt


GOLDEN_CHARACTERS_PER_SECOND = 18.2
NATURAL_CHARACTERS_PER_SECOND = 12.0


def _contains_cjk(text: str) -> bool:
    return bool(
        re.search(
            r"[\u3400-\u4dbf\u4e00-\u9fff"
            r"\u3040-\u30ff\uac00-\ud7af]",
            text,
        )
    )


def _find_reference_subtitles(
    source_path: str, entries: list[SubtitleEntry]
) -> tuple[str, list[SubtitleEntry]] | tuple[None, None]:
    """Find a sibling original-language SRT with matching timestamps."""
    source = Path(source_path).resolve()
    if not source.parent.is_dir() or not entries:
        return None, None
    ignored_markers = (
        "tts_timeline_optimized",
        "tts_final_script",
        "optimized",
        "translated",
    )
    best: tuple[float, str, list[SubtitleEntry]] | None = None
    for candidate in source.parent.glob("*.srt"):
        try:
            if candidate.resolve() == source:
                continue
        except OSError:
            continue
        if any(marker in candidate.stem.casefold() for marker in ignored_markers):
            continue
        try:
            candidate_entries = read_subtitle(str(candidate))
        except (OSError, ValueError):
            continue
        if len(candidate_entries) != len(entries):
            continue
        cjk_lines = sum(
            _contains_cjk(entry.text) for entry in candidate_entries
        )
        if cjk_lines < max(2, round(len(candidate_entries) * 0.35)):
            continue
        timestamp_matches = sum(
            abs(left.start - right.start) <= 0.12
            and abs(left.end - right.end) <= 0.18
            for left, right in zip(entries, candidate_entries)
        )
        score = timestamp_matches / max(1, len(entries))
        if score < 0.85:
            continue
        if best is None or score > best[0]:
            best = (score, str(candidate), candidate_entries)
    if best is None:
        return None, None
    return best[1], best[2]


def optimize_srt_for_tts(
    source_path: str,
    output_path: str,
    characters_per_second: float = GOLDEN_CHARACTERS_PER_SECOND,
    cancel_check=None,
) -> str:
    if cancel_check:
        cancel_check()
    entries = read_subtitle(source_path)
    if not entries:
        raise ValueError("SRT không có câu hợp lệ để tối ưu TTS.")

    reference_path, reference_entries = _find_reference_subtitles(
        source_path, entries
    )
    requests = []
    for offset, entry in enumerate(entries):
        index = offset + 1
        next_start = (
            entries[offset + 1].start
            if offset + 1 < len(entries)
            else entry.end + 0.6
        )
        cue_duration = entry.end - entry.start
        duration = max(
            0.05,
            cue_duration,
            min(next_start - entry.start, cue_duration + 0.6),
        )
        requests.append(
            {
                "index": index,
                "max_chars": max(
                    4, int(duration * characters_per_second) + 4
                ),
                "preferred_chars": max(
                    4, int(duration * NATURAL_CHARACTERS_PER_SECOND) + 4
                ),
                "text": entry.text.replace("\n", " ").strip(),
                "source_text": (
                    reference_entries[offset].text.replace("\n", " ").strip()
                    if reference_entries
                    else ""
                ),
            }
        )

    results = []
    api_key = _api_key()
    for chunk in _chunk_requests(requests):
        if cancel_check:
            cancel_check()
        prompt = (
            "You are optimizing Vietnamese dubbing lines for exact subtitle time "
            "slots. Rewrite each line as natural spoken Vietnamese while preserving "
            "meaning, names, relationships, tone and continuity. When source_text is "
            "present it is the authoritative original subtitle: actively repair any "
            "literal or incorrect Vietnamese draft using source_text. Never translate "
            "a Chinese idiom word-for-word and never turn a name into a common noun. "
            "Aim for preferred_chars; only approach max_chars when needed to preserve "
            "meaning. Do not merge, split, omit or add entries. Return JSON only as "
            "an array of objects with keys index and text.\n"
            + json.dumps(chunk, ensure_ascii=False)
        )
        raw = _generate_content(
            [{"text": prompt}],
            api_key,
            task=TASK_REASONING,
            temperature=0.15,
            estimated_prompt_tokens=max(100, len(prompt) // 4 + 64),
        )
        if cancel_check:
            cancel_check()
        raw = re.sub(
            r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.I | re.S
        )
        match = re.search(r"\[.*\]", raw, re.S)
        results.extend(json.loads(match.group(0) if match else raw))
    by_index = {
        int(item["index"]): str(item["text"]).replace("\n", " ").strip()
        for item in results
        if isinstance(item, dict) and "index" in item and "text" in item
    }

    optimized: list[SubtitleEntry] = []
    for request, entry in zip(requests, entries):
        text = by_index.get(request["index"], request["text"])
        text = _limit_at_word_boundary(text, request["max_chars"])
        optimized.append(SubtitleEntry(entry.start, entry.end, text))

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    result = write_srt(optimized, output_path)
    if reference_path:
        print(
            f"TTS optimizer reference subtitles: {reference_path}",
            flush=True,
        )
    return result


def rewrite_line_for_measured_duration(
    text: str,
    target_duration_ms: int,
    measured_duration_ms: int,
    max_speed_ratio: float,
    cancel_check=None,
) -> str:
    """Shorten one line after measuring the actual selected TTS voice."""
    if cancel_check:
        cancel_check()
    if measured_duration_ms <= 0 or target_duration_ms <= 0:
        return text
    safe_ratio = (
        target_duration_ms * max_speed_ratio / measured_duration_ms
    )
    measured_limit = int(len(text) * safe_ratio * 0.9)
    golden_limit = int(
        target_duration_ms / 1000 * GOLDEN_CHARACTERS_PER_SECOND
    )
    max_chars = max(6, min(measured_limit, golden_limit, len(text)))
    prompt = (
        "Rút gọn câu thoại tiếng Việt để lồng tiếng nhưng giữ đúng ý, tên riêng, "
        "cảm xúc và quan hệ nhân vật. Câu phải đủ chủ-vị hoặc là một câu thoại "
        "hoàn chỉnh; không được trả một từ cụt nghĩa. Không viết tắt "
        f"khó nghe, tối đa {max_chars} ký tự tính cả khoảng trắng. "
        "Chỉ trả câu đã rút gọn, không giải thích.\n"
        + text
    )
    raw = _generate_content(
        [{"text": prompt}],
        _api_key(),
        task=TASK_REASONING,
        temperature=0.15,
        estimated_prompt_tokens=max(100, len(prompt) // 4 + 64),
    ).strip()
    if cancel_check:
        cancel_check()
    raw = re.sub(r"^```(?:text)?\s*|\s*```$", "", raw, flags=re.I | re.S)
    rewritten = _limit_at_word_boundary(raw.strip("\"' \n"), max_chars)
    original_words = text.split()
    rewritten_words = rewritten.split()
    if (
        len(rewritten) < 4
        or (
            len(original_words) >= 2
            and len(rewritten_words) < 2
        )
    ):
        return text
    return rewritten


def _limit_at_word_boundary(text: str, limit: int) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    shortened = text[:limit].rstrip()
    if " " in shortened:
        shortened = shortened.rsplit(" ", 1)[0].rstrip()
    return shortened or text[:limit].rstrip()


def _chunk_requests(
    requests: list[dict], max_json_chars: int = 12000
) -> list[list[dict]]:
    chunks: list[list[dict]] = []
    current: list[dict] = []
    current_size = 0
    for request in requests:
        size = len(json.dumps(request, ensure_ascii=False)) + 2
        if current and current_size + size > max_json_chars:
            chunks.append(current)
            current = []
            current_size = 0
        current.append(request)
        current_size += size
    if current:
        chunks.append(current)
    return chunks
