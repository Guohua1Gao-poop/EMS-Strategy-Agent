from __future__ import annotations


class BacktestMetricValidator:
    def validate(
        self,
        metrics: dict[str, float | None],
        warnings: list[str],
    ) -> None:
        mape = metrics.get("mape")
        if mape is None:
            warnings.append("Backtest metrics are unavailable; model confidence relies on source quality only.")
        elif mape > 0.25:
            warnings.append(f"Backtest MAPE is high ({mape:.3f}); model confidence should be downgraded.")
