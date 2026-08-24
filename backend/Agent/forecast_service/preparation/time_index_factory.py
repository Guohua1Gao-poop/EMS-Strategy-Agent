from __future__ import annotations

import math
from datetime import datetime, timedelta

from ..models import ForecastRequest


class TimeIndexFactory:
    def build(self, request: ForecastRequest, generated_at: datetime) -> list[datetime]:
        horizon_minutes = request.effective_horizon_minutes()
        if horizon_minutes <= 0:
            raise ValueError("horizon_minutes must be positive.")
        if request.resolution_seconds <= 0:
            raise ValueError("resolution_seconds must be positive.")

        start = self._next_boundary(generated_at, request.resolution_seconds)
        steps = math.ceil((horizon_minutes * 60) / request.resolution_seconds)
        return [
            start + timedelta(seconds=request.resolution_seconds * step)
            for step in range(steps)
        ]

    def _next_boundary(self, value: datetime, resolution_seconds: int) -> datetime:
        midnight = value.replace(hour=0, minute=0, second=0, microsecond=0)
        elapsed = int((value - midnight).total_seconds())
        next_elapsed = ((elapsed // resolution_seconds) + 1) * resolution_seconds
        return midnight + timedelta(seconds=next_elapsed)
