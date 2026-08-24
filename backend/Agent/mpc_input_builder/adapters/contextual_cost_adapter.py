"""
ContextualCostAdapter: Generate dynamic objective weights and per-step
temporal opportunity costs from CCD + forecast context.

Problem 2: Cost Function Imbalance fix.
- Replaces static ObjectiveConfig presets with forecast-adaptive weights.
- Sets minimum pv_curtail_cost > 0.
- Computes per-step internal settlement prices.
- Adapts w_degradation/w_terminal_soc to forecast uncertainty.
- Pareto-preserving risk blend: safety-dominant degeneration prevention.

Feature flag: AGENT_CONTEXTUAL_COST (default 0).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ContextualCostResult:
    """Output of the contextual cost computation."""
    w_energy: float = 1.0
    w_demand: float = 1.0
    w_degradation: float = 1.0
    w_terminal_soc: float = 0.0
    w_pv_curtail: float = 1.0
    pv_curtail_cost_per_kwh: float = 0.05
    per_step_settlement_price: list[float] = field(default_factory=list)
    adjustments_applied: list[str] = field(default_factory=list)
    forecast_context_summary: str = ""


class ContextualCostAdapter:
    """Adapt objective weights to forecast context.

    Core innovation: instead of using fixed ObjectiveConfig mode presets,
    reads the actual forecast data (PV, load, price spread) and adjusts
    weights dynamically. This means:
    - On sunny days: prioritize PV self-consumption, penalize curtailment.
    - On cloudy days: prioritize grid purchase optimization.
    - When prices are volatile: increase terminal SOC safety margin.
    - When risk is low: use pareto-preserving blend instead of safety-only.
    """

    # Minimum PV curtailment cost (Problem 2 fix)
    MIN_PV_CURTAIL_COST = 0.05

    # Prevent safety weight from completely killing arbitrage (Problem 2)
    MIN_ENERGY_WEIGHT_RATIO = 0.30  # w_energy >= 30% of base in low-risk mode

    def compute(
        self,
        ccd: Any,  # ControlConfigDictionary (avoid circular import)
        forecast_records: list[dict[str, Any]],
    ) -> ContextualCostResult:
        """Main entry point.

        Steps:
        1. Start with base weights from mode (or CCD overrides).
        2. Apply forecast context adjustments.
        3. Build per_step_settlement_price if not already in CCD.
        4. Apply pareto-preserving risk blend.
        5. Return ContextualCostResult.
        """
        result = ContextualCostResult()

        # --- Base weights from CCD ---
        result.w_energy = float(getattr(ccd, "w_energy", 1.0))
        result.w_demand = float(getattr(ccd, "w_demand", 1.0))
        result.w_degradation = float(getattr(ccd, "w_degradation", 1.0))
        result.w_terminal_soc = float(getattr(ccd, "w_terminal_soc", 0.0))
        result.w_pv_curtail = float(getattr(ccd, "w_pv_curtail", 1.0))
        result.pv_curtail_cost_per_kwh = max(
            self.MIN_PV_CURTAIL_COST,
            float(getattr(ccd, "pv_curtail_cost_per_kwh", 0.05)),
        )

        # --- Step 1: Forecast context ---
        if forecast_records:
            pv_fraction = self._compute_pv_fraction(forecast_records)
            price_spread = self._compute_price_spread(forecast_records)
            result.forecast_context_summary = (
                f"PV/Load ratio={pv_fraction:.2f}, price spread={price_spread:.3f}"
            )

            # --- Step 2: Adapt weights to forecast ---
            self._adapt_to_forecast(result, pv_fraction, price_spread)

            # --- Step 3: Per-step settlement price ---
            if hasattr(ccd, "per_step_settlement_price") and ccd.per_step_settlement_price:
                result.per_step_settlement_price = list(ccd.per_step_settlement_price)
            else:
                # Generate from forecast if CCD didn't already compute
                result.per_step_settlement_price = self._build_settlement_prices(
                    forecast_records,
                    getattr(ccd, "temporal_opportunity_mode", None),
                    getattr(ccd, "grid_charge_policy", None),
                )

        # --- Step 4: Pareto-preserving risk blend ---
        risk = getattr(ccd, "risk_preference", "medium")
        self._apply_risk_blend(result, risk)

        # --- Step 5: Ensure PV curtailment cost floor ---
        result.pv_curtail_cost_per_kwh = max(result.pv_curtail_cost_per_kwh, self.MIN_PV_CURTAIL_COST)

        return result

    # ------------------------------------------------------------------
    # Forecast adaptation
    # ------------------------------------------------------------------

    def _adapt_to_forecast(
        self,
        result: ContextualCostResult,
        pv_fraction: float,
        price_spread: float,
    ) -> None:
        """Adjust weights based on forecast context.

        PV fraction = mean(pv_kw) / max(mean(load_kw), 1.0)
        - High PV (> 1.5): sunny day → prioritize PV, reduce grid reliance
        - Low PV (< 0.3): cloudy → prioritize grid optimization
        - Medium PV: balanced

        Price spread = max(buy_price) - min(buy_price)
        - High spread: more arbitrage opportunity → increase terminal SOC safety
        """
        # Sunny day context
        if pv_fraction > 1.5:
            result.w_pv_curtail *= 1.5
            result.w_energy *= 0.9
            result.adjustments_applied.append(
                f"Sunny-day context (PV/Load={pv_fraction:.1f}): "
                "increased PV curtailment penalty, reduced energy weight."
            )
        # Cloudy day context
        elif pv_fraction < 0.3:
            result.w_energy *= 1.15
            result.w_pv_curtail *= 0.7
            result.adjustments_applied.append(
                f"Cloudy-day context (PV/Load={pv_fraction:.1f}): "
                "increased energy optimization weight, reduced PV curtailment penalty."
            )

        # Price spread context
        if price_spread > 0.05:
            result.w_terminal_soc *= 1.3
            result.adjustments_applied.append(
                f"High price spread ({price_spread:.3f}): increased terminal SOC safety margin."
            )

    # ------------------------------------------------------------------
    # Risk blend (Problem 2: prevent safety-dominant degeneration)
    # ------------------------------------------------------------------

    def _apply_risk_blend(self, result: ContextualCostResult, risk_preference: str) -> None:
        """Apply pareto-preserving risk blend.

        Problem: When risk_preference == "low", the old code did:
            w_safety += 0.18, w_cost = max(0.08, w_cost - 0.06)
        This degenerates to safety-only — the solver stops optimizing energy cost.

        Fix: Increase safety weight but keep energy weight at >= 30% of base.
        This creates a proper pareto front instead of collapsing to a single objective.
        """
        if risk_preference == "low":
            base_energy = result.w_energy
            # Apply safety emphasis
            safety_boost = 1.5  # 50% increase vs old 18pp flat add
            effective_safety_weight = max(result.w_degradation, result.w_pv_curtail)
            result.w_degradation = result.w_degradation * safety_boost
            result.w_pv_curtail = result.w_pv_curtail * safety_boost
            # Pareto floor: energy weight stays >= 30% of base
            result.w_energy = max(base_energy * self.MIN_ENERGY_WEIGHT_RATIO, base_energy * 0.6)
            result.adjustments_applied.append(
                f"Low-risk pareto blend: safety={safety_boost}x boost, "
                f"energy floor={result.w_energy:.3f} (was {base_energy:.3f})."
            )
        elif risk_preference == "high":
            result.w_energy *= 1.15
            result.w_degradation *= 0.6
            result.w_pv_curtail *= 0.7
            result.adjustments_applied.append(
                "High-risk context: boosted energy optimization, reduced safety constraints."
            )

    # ------------------------------------------------------------------
    # Per-step settlement prices (Problem 2 & 4)
    # ------------------------------------------------------------------

    @classmethod
    def _build_settlement_prices(
        cls,
        forecast_records: list[dict[str, Any]],
        temporal_mode: Any,
        grid_charge_policy: Any,
    ) -> list[float]:
        """Build per-step internal settlement prices from forecast.

        See ControlConfigCompiler._compute_per_step_prices for full logic.
        This is a simplified version used when CCD hasn't pre-computed prices.
        """
        prices = []
        pv_list = []
        load_list = []
        for rec in forecast_records:
            prices.append(float(cls._record_value(rec, "price_buy", "buy_price", default=0.0)))
            pv_list.append(float(cls._record_value(rec, "pv_kw", "pv(kW)", default=0.0)))
            load_list.append(float(cls._record_value(rec, "load_kw", "load(kW)", default=0.0)))

        if not prices:
            return prices

        sentinel = max(prices) * 10.0 if max(prices) > 0.01 else 100.0
        policy_block = str(getattr(grid_charge_policy, "value", "")) == "block"

        for i in range(len(prices)):
            pv = pv_list[i] if i < len(pv_list) else 0.0
            load = load_list[i] if i < len(load_list) else 0.0

            # PV surplus: daytime energy is "free"
            if pv > 0 and load <= pv * 0.5:
                prices[i] = 0.0
            elif pv > 0:
                coverage = min(1.0, pv / max(load, 1e-6))
                if coverage > 0.3:
                    prices[i] = prices[i] * (1.0 - coverage * 0.6)

            if policy_block:
                prices[i] = sentinel

        return prices

    # ------------------------------------------------------------------
    # Forecast statistics
    # ------------------------------------------------------------------

    @staticmethod
    def _compute_pv_fraction(records: list[dict[str, Any]]) -> float:
        """Mean PV power / max(mean load, 1.0)."""
        if not records:
            return 0.0
        pv_sum = 0.0
        load_sum = 0.0
        for rec in records:
            pv_sum += float(ContextualCostAdapter._record_value(rec, "pv_kw", "pv(kW)", default=0.0))
            load_sum += float(ContextualCostAdapter._record_value(rec, "load_kw", "load(kW)", default=0.0))
        mean_pv = pv_sum / len(records)
        mean_load = max(load_sum / len(records), 1.0)
        return mean_pv / mean_load

    @staticmethod
    def _compute_price_spread(records: list[dict[str, Any]]) -> float:
        """Max - min buy price across records."""
        prices = [float(ContextualCostAdapter._record_value(rec, "price_buy", "buy_price", default=0.0)) for rec in records]
        if not prices:
            return 0.0
        return max(prices) - min(prices)

    @staticmethod
    def _record_value(record: Any, *names: str, default: Any = None) -> Any:
        for name in names:
            if isinstance(record, dict) and name in record:
                return record.get(name)
            if hasattr(record, name):
                return getattr(record, name)
        return default
