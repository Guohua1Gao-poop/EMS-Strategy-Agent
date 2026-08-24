from __future__ import annotations

from ..models import TelemetrySnapshot


class BiasCorrector:
    def correct_load(self, values: list[float], snapshot: TelemetrySnapshot) -> list[float]:
        target = snapshot.current_load_proxy_kw
        if not values or target is None:
            return values
        weight = self._load_target_weight(float(target), values[0], snapshot)
        if weight <= 0:
            return values
        bias = float(target) - values[0]
        corrected: list[float] = []
        for index, value in enumerate(values):
            blend = max(0.0, 1.0 - index / 8) * weight
            corrected.append(round(max(0.0, value + bias * blend), 6))
        return corrected

    def load_correction_warning(self, values: list[float], snapshot: TelemetrySnapshot) -> str | None:
        target = snapshot.current_load_proxy_kw
        if not values or target is None:
            return None
        weight = self._load_target_weight(float(target), values[0], snapshot)
        if weight >= 0.999:
            return None
        return (
            "Realtime load proxy differs materially from the historical load baseline; "
            f"nowcast load correction weight is limited to {weight:.2f}."
        )

    def correct_pv(self, values: list[float], snapshot: TelemetrySnapshot) -> list[float]:
        if not values or snapshot.current_pv_kw is None:
            return values
        bias = float(snapshot.current_pv_kw) - values[0]
        corrected: list[float] = []
        for index, value in enumerate(values):
            blend = max(0.0, 1.0 - index / 8)
            corrected.append(round(max(0.0, value + bias * blend), 6))
        return corrected

    @staticmethod
    def _load_target_weight(target: float, baseline: float, snapshot: TelemetrySnapshot) -> float:
        if baseline <= 1e-9:
            return 1.0
        if not snapshot.has_realtime_data:
            return 0.0
        ratio = target / baseline
        if 0.55 <= ratio <= 1.65:
            return 1.0
        if 0.35 <= ratio < 0.55 or 1.65 < ratio <= 2.2:
            return 0.45
        if 0.2 <= ratio < 0.35 or 2.2 < ratio <= 3.0:
            return 0.2
        return 0.08
