from __future__ import annotations


class UnitNormalizer:
    def power_to_kw(self, value: float | int | None) -> float | None:
        if value is None:
            return None
        number = float(value)
        if abs(number) > 10000:
            return number / 1000.0
        return number

    def percent_to_ratio(self, value: float | int | None) -> float | None:
        if value is None:
            return None
        number = float(value)
        if number > 1.0:
            return number / 100.0
        return number
