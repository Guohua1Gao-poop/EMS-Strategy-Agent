from __future__ import annotations

import json
from pathlib import Path

from ..models import ForecastPackage


class ForecastStore:
    def __init__(self, root: Path | None = None) -> None:
        agent_dir = Path(__file__).resolve().parents[2]
        self.root = root or agent_dir / "var" / "forecasts"

    def write(self, package: ForecastPackage) -> ForecastPackage:
        forecast_dir = self.root / package.forecast_id
        forecast_dir.mkdir(parents=True, exist_ok=True)

        package.forecast_package_path = str(forecast_dir / "forecast_package.json")
        self._write_json(forecast_dir / "forecast_package.json", package.to_dict())
        self._write_json(forecast_dir / "quality_report.json", package.quality_report.to_dict())
        self._write_json(
            forecast_dir / "source_manifest.json",
            {
                "forecast_id": package.forecast_id,
                "site_id": package.site_id,
                "generated_at": package.generated_at,
                "usage_mode": package.usage_mode,
                "run_id": package.run_id,
                "horizon_hours": package.horizon_hours,
                "horizon_minutes": package.horizon_minutes,
                "horizon_end_time": package.horizon_end_time,
                "horizon_source": package.horizon_source,
                "currency": package.currency,
                "price_unit": f"{package.currency}/kWh",
                "audit_context": package.audit_context,
                "source_versions": package.source_versions,
            },
        )
        self._write_json(
            forecast_dir / "model_manifest.json",
            {
                "load_model": package.source_versions.get("load_model"),
                "pv_model": package.source_versions.get("pv_model"),
                "tariff": package.source_versions.get("tariff"),
            },
        )
        return package

    def read(self, forecast_id: str) -> dict[str, object]:
        path = self.root / forecast_id / "forecast_package.json"
        if not path.exists():
            raise FileNotFoundError(f"Forecast package not found: {forecast_id}")
        return self._read_json(path)

    def latest(
        self,
        site_id: str,
        horizon_hours: int | None = None,
        horizon_minutes: int | None = None,
        horizon_end_time: str | None = None,
        horizon_source: str | None = None,
    ) -> dict[str, object] | None:
        if not self.root.exists():
            return None

        matches: list[dict[str, object]] = []
        safe_prefix = f"forecast_{site_id}_"
        for forecast_dir in self.root.iterdir():
            if not forecast_dir.is_dir() or not forecast_dir.name.startswith(safe_prefix):
                continue
            path = forecast_dir / "forecast_package.json"
            if not path.exists():
                continue
            payload = self._read_json(path)
            if horizon_minutes is not None and payload.get("horizon_minutes") != horizon_minutes:
                continue
            if horizon_hours is not None and payload.get("horizon_hours") != horizon_hours:
                continue
            if horizon_source is not None and payload.get("horizon_source") != horizon_source:
                continue
            if horizon_end_time is not None and payload.get("horizon_end_time") != horizon_end_time:
                continue
            matches.append(payload)

        if not matches:
            return None
        return sorted(matches, key=lambda item: str(item.get("generated_at", "")))[-1]

    def _write_json(self, path: Path, payload: object) -> None:
        with path.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)

    def _read_json(self, path: Path) -> dict[str, object]:
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
        if not isinstance(payload, dict):
            raise ValueError(f"Expected JSON object in {path}")
        return payload
