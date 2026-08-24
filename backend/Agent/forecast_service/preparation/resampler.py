from __future__ import annotations

from datetime import datetime


class Resampler:
    def align_future_series(
        self,
        time_index: list[datetime],
        values: list[float],
        fill_value: float = 0.0,
    ) -> list[float]:
        if len(values) == len(time_index):
            return values
        if not values:
            return [fill_value for _ in time_index]
        if len(values) > len(time_index):
            return values[: len(time_index)]
        return values + [values[-1] for _ in range(len(time_index) - len(values))]
