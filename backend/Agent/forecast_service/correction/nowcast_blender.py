from __future__ import annotations


class NowcastBlender:
    def blend(self, baseline: list[float], corrected: list[float], horizon_steps: int = 8) -> list[float]:
        if len(baseline) != len(corrected):
            return corrected
        blended: list[float] = []
        for index, base_value in enumerate(baseline):
            weight = max(0.0, 1.0 - index / max(1, horizon_steps))
            blended.append(round(corrected[index] * weight + base_value * (1.0 - weight), 6))
        return blended
