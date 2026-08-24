from __future__ import annotations

import re


SUPPORTED_LANGUAGES = {"zh-CN", "en-US"}


def normalize_response_language(value: str | None) -> str | None:
    if not value:
        return None
    text = str(value).strip().replace("_", "-").lower()
    if text in {"en", "en-us", "english", "英文"}:
        return "en-US"
    if text in {"zh", "cn", "zh-cn", "chinese", "中文", "汉语", "漢語"}:
        return "zh-CN"
    return None


def detect_response_language(user_objective: str | None, explicit: str | None = None) -> str:
    normalized = normalize_response_language(explicit)
    if normalized:
        return normalized
    return "zh-CN" if _mostly_chinese(str(user_objective or "")) else "en-US"


def is_chinese(language: str | None) -> bool:
    return normalize_response_language(language) == "zh-CN"


def _mostly_chinese(text: str) -> bool:
    chinese_chars = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin_words = len(re.findall(r"[A-Za-z]+", text))
    if chinese_chars == 0:
        return False
    return chinese_chars >= latin_words
