from __future__ import annotations

from ..models import SiteConfig


class ConstraintClipper:
    def clip_load(self, values: list[float]) -> tuple[list[float], list[str]]:
        clipped = [max(0.0, float(value)) for value in values]
        warnings = []
        if clipped != values:
            warnings.append("Negative load forecast values were clipped to 0.")
        return clipped, warnings

    def clip_pv(self, values: list[float], site_config: SiteConfig) -> tuple[list[float], list[str]]:
        limit = max(0.0, min(site_config.pv_capacity_kw, site_config.inverter_limit_kw))
        clipped = [min(limit, max(0.0, float(value))) for value in values]
        warnings = []
        if clipped != values:
            warnings.append("PV forecast values were clipped to site physical limits.")
        return clipped, warnings

    def clip_price(
        self,
        values: list[float],
        field_name: str,
        *,
        allow_negative_price: bool = False,
    ) -> tuple[list[float], list[str]]:
        if allow_negative_price:
            return [float(value) for value in values], []
        clipped = [max(0.0, float(value)) for value in values]
        warnings = []
        if clipped != values:
            warnings.append(f"Negative {field_name} values were clipped to 0.")
        return clipped, warnings
