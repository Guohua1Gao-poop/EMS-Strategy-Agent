from __future__ import annotations

import re
from dataclasses import replace
from typing import Any, TypeVar


DISPLAY_CURRENCY = "EUR"
DISPLAY_PRICE_UNIT = "EUR/kWh"
SUPPORTED_PRICE_CURRENCY = DISPLAY_CURRENCY
SUPPORTED_PRICE_UNIT = DISPLAY_PRICE_UNIT

T = TypeVar("T")


def normalize_currency(value: Any, default: str = DISPLAY_CURRENCY) -> str:
    text = re.sub(r"[^A-Z]", "", str(value or default).strip().upper())
    return text or default


class CurrencyMismatchError(ValueError):
    """Raised when live pricing data is not expressed in the configured EUR unit."""


def require_eur_currency(value: Any, *, context: str = "price data") -> str:
    currency = normalize_currency(value, "")
    if not currency:
        raise CurrencyMismatchError(
            f"{context} must declare currency={SUPPORTED_PRICE_CURRENCY}; missing currency is not accepted."
        )
    if currency != SUPPORTED_PRICE_CURRENCY:
        raise CurrencyMismatchError(
            f"{context} uses currency={currency}; regenerate or provide {SUPPORTED_PRICE_CURRENCY} price data."
        )
    return SUPPORTED_PRICE_CURRENCY


def require_eur_price_unit(value: Any, *, context: str = "price data") -> str:
    text = str(value or "").strip().upper().replace(" ", "")
    if not text:
        return SUPPORTED_PRICE_UNIT
    normalized = text.replace("EUR/KWH", SUPPORTED_PRICE_UNIT.upper()).replace("EUR/KW·H", SUPPORTED_PRICE_UNIT.upper())
    if normalized != SUPPORTED_PRICE_UNIT.upper():
        raise CurrencyMismatchError(
            f"{context} uses price_unit={value}; regenerate or provide {SUPPORTED_PRICE_UNIT} price data."
        )
    return SUPPORTED_PRICE_UNIT


def to_display_currency(value: float | int | None, source_currency: Any) -> float | None:
    if value is None:
        return None
    number = float(value)
    require_eur_currency(source_currency, context="display value")
    return number


def tariff_plan_to_display_currency(tariff_plan: T) -> T:
    require_eur_currency(getattr(tariff_plan, "currency", None), context="tariff plan")
    return replace(
        tariff_plan,
        currency=DISPLAY_CURRENCY,
    )
