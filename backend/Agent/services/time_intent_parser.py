from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal

from Agent.forecast_service.models import ensure_datetime, isoformat_seconds, timezone_from_name


HorizonSource = Literal["duration", "deadline", "range", "default"]
TemporalKind = Literal["duration", "deadline", "range", "date_only", "default"]


@dataclass
class TemporalIntent:
    kind: TemporalKind
    start_time: datetime | None = None
    end_time: datetime | None = None
    horizon_minutes: int | None = None
    relation: str | None = None
    source_span: str | None = None
    confidence: float = 0.0
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


@dataclass
class HorizonIntent:
    horizon_minutes: int
    horizon_end_time: str | None = None
    horizon_source: HorizonSource = "default"
    timezone: str = "Asia/Shanghai"
    control_window: dict[str, object] | None = None
    temporal_kind: TemporalKind | None = None
    temporal_relation: str | None = None
    source_span: str | None = None
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


DEFAULT_HORIZON_MINUTES = 24 * 60
MAX_HORIZON_MINUTES = 24 * 60
MIN_HORIZON_MINUTES = 1

_WEEKDAY_KEYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_CN_DIGITS = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "兩": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}
_CN_NUMBER = r"[零〇一二两兩三四五六七八九十百]+"
_CN_TIME_TOKEN = rf"(?:\d{{1,2}}\s*[:：]\s*\d{{1,2}}|\d{{1,2}}\s*(?:点|點|时|時)(?:\s*(?:半|\d{{1,2}}\s*(?:分|分钟|分鐘)?))?|{_CN_NUMBER}\s*(?:点|點|时|時)(?:\s*(?:半|{_CN_NUMBER}\s*(?:分|分钟|分鐘)?))?|中午|午间|正午|午夜|今晚|早上|上午|下午|晚上|凌晨)"
_EN_TIME_TOKEN = r"(?:\d{1,2}\s*:\s*\d{2}(?:\s*(?:am|pm))?|\d{1,2}\s*(?:am|pm)|noon|midday|midnight|tonight)"
_TIME_TOKEN = rf"(?:{_CN_TIME_TOKEN}|{_EN_TIME_TOKEN})"
_CN_DAY_TOKEN = r"(?:今天|今日|明天|明日|后天|後天|大后天|大後天|昨天|昨日|周[一二三四五六日天]|星期[一二三四五六日天]|礼拜[一二三四五六日天])"
_EN_DAY_TOKEN = r"(?:today|tomorrow|day after tomorrow|yesterday|monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tue|wed|thu|fri|sat|sun)"
_DATE_TOKEN = r"(?:\d{4}[-/年]\d{1,2}[-/月]\d{1,2}(?:日|号)?|\d{1,2}[-/月]\d{1,2}(?:日|号)?|\d{1,2}/\d{1,2})"
_DAY_TOKEN = rf"(?:{_CN_DAY_TOKEN}|{_EN_DAY_TOKEN}|{_DATE_TOKEN})"
_TIME_EXPR = rf"(?:{_DAY_TOKEN}\s*(?:的)?\s*)?(?:(?:早上|上午|中午|午间|下午|晚上|今晚|凌晨)\s*)?{_TIME_TOKEN}(?:\s*(?:左右|前后|之前|以前|前|以后|之后|後|later|sharp))?"

_RANGE_SEPARATORS = (
    r"(?:从|自)\s*(?P<start_a>{expr})\s*(?:到|至|直到|—|-|~|～)\s*(?P<end_a>{expr})",
    r"(?P<start_b>{expr})\s*(?:到|至|直到|—|-|~|～)\s*(?P<end_b>{expr})",
    r"(?:between|from)\s+(?P<start_c>{expr})\s+(?:and|to|until|through)\s+(?P<end_c>{expr})",
)


def parse_horizon_intent(
    text: str,
    now: datetime | str | None = None,
    timezone: str = "Asia/Shanghai",
    max_minutes: int = MAX_HORIZON_MINUTES,
) -> HorizonIntent:
    current = ensure_datetime(now, timezone)
    normalized = _normalize_text(text)

    temporal = parse_temporal_intent(normalized, now=current, timezone=timezone)
    if temporal.kind == "range":
        return _horizon_from_range(temporal, current, timezone, max_minutes)
    if temporal.kind == "deadline":
        return _horizon_from_deadline(temporal, current, timezone, max_minutes)
    if temporal.kind == "duration":
        return _horizon_from_duration(temporal, current, timezone, max_minutes)

    end_time = current + timedelta(minutes=DEFAULT_HORIZON_MINUTES)
    return HorizonIntent(
        horizon_minutes=DEFAULT_HORIZON_MINUTES,
        horizon_end_time=isoformat_seconds(end_time),
        horizon_source="default",
        timezone=timezone,
        temporal_kind="default",
    )


def parse_temporal_intent(
    text: str,
    now: datetime | str | None = None,
    timezone: str = "Asia/Shanghai",
) -> TemporalIntent:
    current = ensure_datetime(now, timezone)
    normalized = _normalize_text(text)

    temporal_range = _parse_range(normalized, current, timezone)
    if temporal_range is not None:
        return temporal_range

    deadline = _parse_deadline_intent(normalized, current, timezone)
    if deadline is not None:
        return deadline

    duration_minutes = parse_duration_minutes(normalized)
    if duration_minutes is not None:
        end_time = current + timedelta(minutes=duration_minutes)
        return TemporalIntent(
            kind="duration",
            end_time=end_time,
            horizon_minutes=duration_minutes,
            relation="next",
            source_span=normalized,
            confidence=0.9,
        )

    return TemporalIntent(kind="default", source_span=normalized)


def parse_duration_minutes(text: str) -> int | None:
    normalized = _normalize_text(text)
    normalized = _strip_past_duration_prefix(normalized)

    half_hours = _parse_half_hour_duration(normalized)
    if half_hours is not None:
        return half_hours

    total = 0
    matched = False

    for match in re.finditer(r"(\d+(?:\.\d+)?)\s*(?:h|hr|hrs|hour|hours|小时|小時)", normalized):
        total += int(round(float(match.group(1)) * 60))
        matched = True
    for match in re.finditer(rf"({_CN_NUMBER})\s*(?:个)?\s*(?:小时|小時)", normalized):
        number = _parse_chinese_number(match.group(1))
        if number is not None:
            total += int(round(number * 60))
            matched = True

    for match in re.finditer(r"(\d+(?:\.\d+)?)\s*(?:m|min|mins|minute|minutes|分钟|分鐘|分)", normalized):
        total += int(round(float(match.group(1))))
        matched = True
    for match in re.finditer(rf"({_CN_NUMBER})\s*(?:分钟|分鐘|分)", normalized):
        number = _parse_chinese_number(match.group(1))
        if number is not None:
            total += int(round(number))
            matched = True

    for match in re.finditer(r"(\d+(?:\.\d+)?)\s*(?:d|day|days|天|日)", normalized):
        total += int(round(float(match.group(1)) * 24 * 60))
        matched = True
    for match in re.finditer(rf"({_CN_NUMBER})\s*(?:天|日)", normalized):
        number = _parse_chinese_number(match.group(1))
        if number is not None:
            total += int(round(number * 24 * 60))
            matched = True

    if matched:
        return total if total > 0 else None
    return None


def normalize_range_minutes(value: str | int | float) -> int:
    if isinstance(value, (int, float)):
        minutes = int(round(float(value)))
        if minutes <= 0:
            raise ValueError("horizon_minutes must be positive.")
        return minutes

    text = _normalize_text(str(value))
    duration = parse_duration_minutes(text)
    if duration is not None and duration > 0:
        return duration

    plain_number = re.fullmatch(r"\d+(?:\.\d+)?", text)
    if plain_number:
        # Backward compatibility for the legacy range=24 query parameter.
        return int(round(float(text) * 60))

    raise ValueError("range must be a positive duration, e.g. 30m, 1.5h, 2h15m, 24h.")


def display_horizon(minutes: int, source: str = "duration", end_time: str | None = None) -> str:
    if source == "deadline" and end_time:
        return f"Until {end_time}"
    if source == "range" and end_time:
        return f"Range ending {end_time}"
    if minutes < 60:
        return f"Next {minutes} minutes"
    hours = minutes / 60
    if hours.is_integer():
        return f"Next {int(hours)} hours"
    return f"Next {hours:.2f}".rstrip("0").rstrip(".") + " hours"


def _horizon_from_range(
    temporal: TemporalIntent,
    current: datetime,
    timezone: str,
    max_minutes: int,
) -> HorizonIntent:
    if temporal.start_time is None or temporal.end_time is None:
        return HorizonIntent(
            horizon_minutes=DEFAULT_HORIZON_MINUTES,
            horizon_source="range",
            timezone=timezone,
            temporal_kind="range",
            source_span=temporal.source_span,
            errors=["Could not parse the requested time range."],
        )
    minutes = int(math.ceil((temporal.end_time - current).total_seconds() / 60))
    intent = HorizonIntent(
        horizon_minutes=minutes,
        horizon_end_time=isoformat_seconds(temporal.end_time),
        horizon_source="range",
        timezone=timezone,
        control_window=_control_window_from_range(temporal.start_time, temporal.end_time),
        temporal_kind="range",
        temporal_relation=temporal.relation,
        source_span=temporal.source_span,
        warnings=list(temporal.warnings),
    )
    return _validate_intent(intent, max_minutes)


def _horizon_from_deadline(
    temporal: TemporalIntent,
    current: datetime,
    timezone: str,
    max_minutes: int,
) -> HorizonIntent:
    if temporal.end_time is None:
        return HorizonIntent(
            horizon_minutes=DEFAULT_HORIZON_MINUTES,
            horizon_source="deadline",
            timezone=timezone,
            temporal_kind="deadline",
            temporal_relation=temporal.relation,
            source_span=temporal.source_span,
            errors=["Could not parse the requested deadline time."],
        )
    minutes = int(math.ceil((temporal.end_time - current).total_seconds() / 60))
    intent = HorizonIntent(
        horizon_minutes=minutes,
        horizon_end_time=isoformat_seconds(temporal.end_time),
        horizon_source="deadline",
        timezone=timezone,
        control_window=_control_window_until(temporal.end_time),
        temporal_kind="deadline",
        temporal_relation=temporal.relation,
        source_span=temporal.source_span,
        warnings=list(temporal.warnings),
    )
    return _validate_intent(intent, max_minutes)


def _horizon_from_duration(
    temporal: TemporalIntent,
    current: datetime,
    timezone: str,
    max_minutes: int,
) -> HorizonIntent:
    duration = temporal.horizon_minutes
    if duration is None and temporal.end_time is not None:
        duration = int(math.ceil((temporal.end_time - current).total_seconds() / 60))
    if duration is None:
        duration = DEFAULT_HORIZON_MINUTES
    intent = HorizonIntent(
        horizon_minutes=duration,
        horizon_end_time=isoformat_seconds(temporal.end_time) if temporal.end_time else None,
        horizon_source="duration",
        timezone=timezone,
        temporal_kind="duration",
        temporal_relation=temporal.relation,
        source_span=temporal.source_span,
        warnings=list(temporal.warnings),
    )
    return _validate_intent(intent, max_minutes)


def _parse_range(text: str, now: datetime, timezone: str) -> TemporalIntent | None:
    for template in _RANGE_SEPARATORS:
        pattern = template.format(expr=_TIME_EXPR)
        for match in re.finditer(pattern, text, flags=re.IGNORECASE):
            start_text = next((match.group(name) for name in ("start_a", "start_b", "start_c") if match.groupdict().get(name)), "")
            end_text = next((match.group(name) for name in ("end_a", "end_b", "end_c") if match.groupdict().get(name)), "")
            if not start_text or not end_text:
                continue
            start_dt = _parse_datetime_expression(start_text, now, timezone, prefer_future=True)
            end_dt = _parse_datetime_expression(end_text, now, timezone, prefer_future=True, reference_start=start_dt)
            if start_dt is None or end_dt is None:
                continue
            if end_dt <= start_dt:
                end_dt += timedelta(days=1)
            return TemporalIntent(
                kind="range",
                start_time=start_dt,
                end_time=end_dt,
                horizon_minutes=int(math.ceil((end_dt - now).total_seconds() / 60)),
                relation="between",
                source_span=match.group(0),
                confidence=0.94,
            )
    return None


def _parse_deadline_intent(text: str, now: datetime, timezone: str) -> TemporalIntent | None:
    prefixed = _prefixed_deadline_match(text)
    if prefixed is not None:
        deadline = _parse_datetime_expression(prefixed.group("expr"), now, timezone, prefer_future=True)
        return TemporalIntent(
            kind="deadline",
            end_time=deadline,
            relation="before",
            source_span=prefixed.group(0),
            confidence=0.95 if deadline else 0.4,
            errors=[] if deadline else ["Could not parse the requested deadline time."],
        )

    suffixed = _suffixed_deadline_match(text)
    if suffixed is not None:
        deadline = _parse_datetime_expression(suffixed.group("expr"), now, timezone, prefer_future=True)
        return TemporalIntent(
            kind="deadline",
            end_time=deadline,
            relation="before",
            source_span=suffixed.group(0),
            confidence=0.95 if deadline else 0.4,
            errors=[] if deadline else ["Could not parse the requested deadline time."],
        )

    english = _english_deadline_match(text)
    if english is not None:
        deadline = _parse_datetime_expression(english.group("expr"), now, timezone, prefer_future=True)
        return TemporalIntent(
            kind="deadline",
            end_time=deadline,
            relation="before",
            source_span=english.group(0),
            confidence=0.95 if deadline else 0.4,
            errors=[] if deadline else ["Could not parse the requested deadline time."],
        )

    # Keep the old behavior for texts that clearly contain a deadline operator but
    # fail to expose a clean time span. This makes bad inputs ask for clarification.
    if _contains_deadline_keyword(text):
        return TemporalIntent(
            kind="deadline",
            relation="before",
            source_span=text,
            confidence=0.3,
            errors=["Could not parse the requested deadline time."],
        )
    return None


def _prefixed_deadline_match(text: str) -> re.Match[str] | None:
    pattern = rf"(?:截至到|截止到|直到|截至|截止|最晚到|到|不晚于|不迟于|最晚|最迟|限于)\s*(?P<expr>{_TIME_EXPR})"
    return re.search(pattern, text, flags=re.IGNORECASE)


def _suffixed_deadline_match(text: str) -> re.Match[str] | None:
    pattern = rf"(?P<expr>{_TIME_EXPR})\s*(?:之前|以前|前为止|以前为止|之前为止|为止|前)"
    return re.search(pattern, text, flags=re.IGNORECASE)


def _english_deadline_match(text: str) -> re.Match[str] | None:
    pattern = rf"(?:until|before|by|prior\s+to|no\s+later\s+than|not\s+later\s+than|through)\s+(?P<expr>{_TIME_EXPR})"
    match = re.search(pattern, text, flags=re.IGNORECASE)
    if match:
        return match
    pattern_after = rf"(?P<expr>{_TIME_EXPR})\s+(?:or\s+)?(?:before|earlier|at\s+the\s+latest)"
    return re.search(pattern_after, text, flags=re.IGNORECASE)


def _parse_datetime_expression(
    expression: str,
    now: datetime,
    timezone: str,
    prefer_future: bool,
    reference_start: datetime | None = None,
) -> datetime | None:
    expr = _normalize_text(expression)
    tz = timezone_from_name(timezone)
    base = now.astimezone(tz)
    if reference_start is not None:
        base = reference_start.astimezone(tz)

    absolute_date = _parse_absolute_date(expr, base)
    day_offset = _parse_relative_day_offset(expr, base)
    if absolute_date is not None:
        date_base = absolute_date
    elif day_offset is not None:
        date_base = (base + timedelta(days=day_offset)).replace(hour=0, minute=0, second=0, microsecond=0)
    else:
        date_base = base

    hour_minute = _parse_time_of_day(expr)
    if hour_minute is None:
        if _looks_like_date_only(expr):
            return date_base.replace(hour=23, minute=59, second=0, microsecond=0)
        return None
    hour, minute = hour_minute
    if hour > 23 or minute > 59:
        return None

    candidate = date_base.replace(hour=hour, minute=minute, second=0, microsecond=0)
    has_explicit_day = absolute_date is not None or day_offset is not None
    if not has_explicit_day and prefer_future and candidate <= now.astimezone(tz):
        candidate += timedelta(days=1)
    return candidate


def _parse_absolute_date(text: str, base: datetime) -> datetime | None:
    match = re.search(r"(?P<year>\d{4})[-/年](?P<month>\d{1,2})[-/月](?P<day>\d{1,2})(?:日|号)?", text)
    if match:
        return _safe_replace_date(base, int(match.group("year")), int(match.group("month")), int(match.group("day")))
    match = re.search(r"(?P<month>\d{1,2})[-/月](?P<day>\d{1,2})(?:日|号)?", text)
    if match:
        return _safe_replace_date(base, base.year, int(match.group("month")), int(match.group("day")))
    return None


def _safe_replace_date(base: datetime, year: int, month: int, day: int) -> datetime | None:
    try:
        candidate = base.replace(year=year, month=month, day=day, hour=0, minute=0, second=0, microsecond=0)
    except ValueError:
        return None
    if candidate < base.replace(hour=0, minute=0, second=0, microsecond=0) and year == base.year:
        try:
            candidate = candidate.replace(year=year + 1)
        except ValueError:
            return None
    return candidate


def _parse_relative_day_offset(text: str, base: datetime) -> int | None:
    if "大后天" in text or "大後天" in text:
        return 3
    if "后天" in text or "後天" in text or "day after tomorrow" in text:
        return 2
    if "明天" in text or "明日" in text or "tomorrow" in text:
        return 1
    if "今天" in text or "今日" in text or "today" in text:
        return 0
    if "昨天" in text or "昨日" in text or "yesterday" in text:
        return -1

    weekday = _parse_weekday(text)
    if weekday is not None:
        delta = (weekday - base.weekday()) % 7
        return delta if delta != 0 else 7
    return None


def _parse_weekday(text: str) -> int | None:
    cn_weekdays = {
        "一": 0,
        "二": 1,
        "三": 2,
        "四": 3,
        "五": 4,
        "六": 5,
        "日": 6,
        "天": 6,
    }
    match = re.search(r"(?:周|星期|礼拜)([一二三四五六日天])", text)
    if match:
        return cn_weekdays[match.group(1)]
    en_weekdays = {
        "monday": 0,
        "mon": 0,
        "tuesday": 1,
        "tue": 1,
        "wednesday": 2,
        "wed": 2,
        "thursday": 3,
        "thu": 3,
        "friday": 4,
        "fri": 4,
        "saturday": 5,
        "sat": 5,
        "sunday": 6,
        "sun": 6,
    }
    for key, value in en_weekdays.items():
        if re.search(rf"\b{key}\b", text):
            return value
    return None


def _parse_half_hour_duration(text: str) -> int | None:
    english_half = r"(?:half\s+an\s+hour|half\s+hour)"
    if re.search(rf"(?<!\w){english_half}(?!\w)", text):
        return 30
    if re.search(r"one\s+and\s+a\s+half\s+hours?", text):
        return 90

    match = re.search(r"(\d+(?:\.\d+)?)\s*(?:个)?\s*半\s*(?:小时|小時)", text)
    if match:
        return int(round((float(match.group(1)) + 0.5) * 60))
    match = re.search(r"(\d+(?:\.\d+)?)\s*(?:小时|小時)\s*半", text)
    if match:
        return int(round((float(match.group(1)) + 0.5) * 60))

    match = re.search(rf"({_CN_NUMBER})\s*(?:个)?\s*半\s*(?:小时|小時)", text)
    if match:
        number = _parse_chinese_number(match.group(1))
        if number is not None:
            return int(round((number + 0.5) * 60))
    match = re.search(rf"({_CN_NUMBER})\s*(?:小时|小時)\s*半", text)
    if match:
        number = _parse_chinese_number(match.group(1))
        if number is not None:
            return int(round((number + 0.5) * 60))

    if re.search(r"(?:^|[^一二两兩三四五六七八九十百\d])半\s*(?:个)?\s*(?:小时|小時)", text):
        return 30
    return None


def _contains_deadline_keyword(text: str) -> bool:
    return bool(
        re.search(
            r"(到|截至|截止|之前|以前|前为止|为止|最晚|最迟|不晚于|不迟于|until|before|by|prior\s+to|no\s+later\s+than|not\s+later\s+than)",
            text,
        )
    )


def _parse_deadline(text: str, now: datetime, timezone: str) -> datetime | None:
    temporal = _parse_deadline_intent(_normalize_text(text), ensure_datetime(now, timezone), timezone)
    return temporal.end_time if temporal else None


def _parse_time_of_day(text: str) -> tuple[int, int] | None:
    normalized = _normalize_text(text)
    colon_match = re.search(r"(?<!\d)(\d{1,2})\s*[:：]\s*(\d{1,2})(?:\s*(am|pm))?(?!\d)", normalized)
    if colon_match:
        hour = int(colon_match.group(1))
        minute = int(colon_match.group(2))
        suffix = colon_match.group(3) or ""
        return _apply_day_part(f"{normalized} {suffix}", hour, minute)

    en_ampm = re.search(r"(?<!\d)(\d{1,2})\s*(am|pm)(?!\w)", normalized)
    if en_ampm:
        return _apply_day_part(normalized, int(en_ampm.group(1)), 0)

    point_match = re.search(
        rf"(?<!\d)(\d{{1,2}}|{_CN_NUMBER})\s*(?:点|點|时|時)(?:\s*(半|(\d{{1,2}}|{_CN_NUMBER})\s*(?:分|分钟|分鐘)?))?",
        normalized,
    )
    if point_match:
        hour_value = _parse_numeric_or_chinese(point_match.group(1))
        if hour_value is None:
            return None
        minute = 30 if point_match.group(2) == "半" else 0
        if point_match.group(3):
            minute_value = _parse_numeric_or_chinese(point_match.group(3))
            if minute_value is None:
                return None
            minute = int(minute_value)
        return _apply_day_part(normalized, int(hour_value), minute)

    if "中午" in normalized or "午间" in normalized or "正午" in normalized or "noon" in normalized or "midday" in normalized:
        return 12, 0
    if "午夜" in normalized or "midnight" in normalized:
        return 0, 0
    if "今晚" in normalized or "tonight" in normalized:
        return 22, 0
    return None


def _apply_day_part(text: str, hour: int, minute: int) -> tuple[int, int] | None:
    if hour > 24 or minute > 59:
        return None
    if ("下午" in text or "晚上" in text or "今晚" in text or "pm" in text) and 1 <= hour <= 11:
        hour += 12
    if ("凌晨" in text or "早上" in text or "上午" in text or "am" in text) and hour == 12:
        hour = 0
    if hour == 24 and minute == 0:
        hour = 0
    return hour, minute


def _parse_numeric_or_chinese(text: str) -> float | None:
    value = text.strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", value):
        return float(value)
    return _parse_chinese_number(value)


def _parse_chinese_number(text: str) -> float | None:
    value = text.strip().replace("个", "")
    if not value:
        return None
    if value in _CN_DIGITS:
        return float(_CN_DIGITS[value])
    if value == "十":
        return 10.0
    if "百" in value:
        left, _, right = value.partition("百")
        hundreds = 1 if not left else _parse_chinese_number(left)
        rest = 0 if not right else _parse_chinese_number(right)
        if hundreds is None or rest is None:
            return None
        return hundreds * 100 + rest
    if "十" in value:
        left, _, right = value.partition("十")
        tens = 1 if not left else _parse_chinese_number(left)
        ones = 0 if not right else _parse_chinese_number(right)
        if tens is None or ones is None:
            return None
        return tens * 10 + ones
    total = 0
    for char in value:
        if char not in _CN_DIGITS:
            return None
        total = total * 10 + _CN_DIGITS[char]
    return float(total)


def _control_window_until(end_time: datetime) -> dict[str, object]:
    return {"start": "00:00", "end": end_time.strftime("%H:%M"), "days": [_weekday_key(end_time)]}


def _control_window_from_range(start_time: datetime, end_time: datetime) -> dict[str, object]:
    days = [_weekday_key(start_time)]
    end_day = _weekday_key(end_time)
    if end_day not in days:
        days.append(end_day)
    return {"start": start_time.strftime("%H:%M"), "end": end_time.strftime("%H:%M"), "days": days}


def _weekday_key(value: datetime) -> str:
    return _WEEKDAY_KEYS[value.weekday()]


def _looks_like_date_only(text: str) -> bool:
    return bool(re.search(_DAY_TOKEN, text, flags=re.IGNORECASE))


def _strip_past_duration_prefix(text: str) -> str:
    # Avoid treating "前两小时/last two hours" as a future optimization horizon.
    if re.search(rf"(?:前|过去|上)(?:\s*)({_CN_NUMBER}|\d+(?:\.\d+)?)\s*(?:个)?\s*(?:小时|小時|分钟|分鐘|分|天|日)", text):
        return ""
    if re.search(r"(?:last|past|previous)\s+\d+(?:\.\d+)?\s*(?:h|hr|hrs|hour|hours|m|min|mins|minutes|d|day|days)", text):
        return ""
    return text


def _validate_intent(intent: HorizonIntent, max_minutes: int) -> HorizonIntent:
    if intent.horizon_minutes <= 0:
        intent.errors.append("Requested horizon deadline is not in the future.")
    if intent.horizon_minutes > max_minutes:
        intent.errors.append(f"Requested horizon exceeds the {max_minutes} minute limit.")
    if intent.horizon_minutes < MIN_HORIZON_MINUTES:
        intent.errors.append("Requested horizon is too short.")
    return intent


def _normalize_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", str(text)).strip().lower()
    normalized = re.sub(r"[，,。；;、]+", " ", normalized)
    return re.sub(r"\s+", " ", normalized)
