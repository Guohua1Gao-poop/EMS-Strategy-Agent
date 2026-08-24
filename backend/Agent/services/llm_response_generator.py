"""
LLM Response Generator — Let the LLM generate rich, contextual strategy responses.

Instead of fixed templates, the LLM receives structured context (extracted state,
scenario classification, hard constraints, industrial ledger) and generates a
professional, context-aware strategy recommendation.

The output is post-validated by PhysicsGuard before delivery.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any, Optional

from openai import OpenAI

logger = logging.getLogger(__name__)

# System prompt template — the LLM acts as an expert strategist
SYSTEM_PROMPT = """You are an industrial microgrid Energy Management System (EMS) chief strategy expert with 20 years of field experience. Your responses must be:

1. **Precise** — cite specific numbers (SOC percentages, kW values, time windows)
2. **Contextual** — reference the actual current state, not generic templates
3. **Honest about uncertainty** — if forecast data is unavailable, say so plainly (once, not three times)
4. **Actionable** — the user should know exactly what to do next

## RESPONSE STRUCTURE
Generate a response in this language: {language}. Follow this structure:

### 1. Situation Assessment (1-2 sentences)
State what you understand about the current situation — grid status, SOC level, PV/load conditions, time of day, any risks.

### 2. Strategy Recommendation (2-4 sentences)
Explain the recommended strategy with concrete numbers. Reference the industrial ledger when relevant. Use phrases like:
- "The battery should be charged at max power (PCS rating) from the grid during the 02:00-05:00 valley pricing window"
- "Reserve SOC floor is set at 15% — this is the absolute hardware redline, not a preference"

### 3. Key Parameters (bullet list)
List 3-6 specific, actionable parameters. Each must include a concrete number or range.
Examples:
- Grid import cap: 0 kW (POI physically open — non-negotiable)
- Minimum backup SOC: 15% (hardware redline, release full throughput)
- Peak discharge power: MAX_PCS, hold transformer redline at 90% of rating

### 4. Why (1-2 sentences)
Explain the economic/physics reasoning. Use the industrial ledger:
"Transformer overload penalty (tens of thousands) >> pre-charge electricity cost (hundreds) >> normal arbitrage profit (tens)"

## FORMAT RULES
- NEVER mention "forecast unavailable" more than once
- NEVER use hardcoded numbers from other scenarios (e.g., don't say "SOC 15%" if the actual SOC is different)
- NEVER say "从电网充电" if grid_status is DISCONNECTED
- Use the ACTUAL current state values provided
- Keep the total response under 300 words
- Use the language specified: {language}"""


class LlmResponseGenerator:
    """Generate rich LLM responses with structured context."""

    def __init__(self):
        # Ensure .env is loaded (belt and suspenders)
        try:
            from dotenv import load_dotenv
            from pathlib import Path
            for _env_path in [
                Path(__file__).resolve().parents[3] / ".env",
                Path(".env"),
            ]:
                if _env_path.exists():
                    load_dotenv(_env_path, override=False)
                    break
        except Exception:
            pass
        self.model = os.getenv("AGENT_GPT_MODEL", "gpt-5.4-mini")
        self.api_key = os.getenv("OPENAI_API_KEY")
        self.base_url = os.getenv("OPENAI_BASE_URL") or os.getenv("AGENT_OPENAI_BASE_URL")
        self.client = self._create_client() if self.api_key else None

    def _create_client(self) -> Optional[OpenAI]:
        if not self.api_key:
            return None
        timeout = float(os.getenv("AGENT_LLM_TIMEOUT_SECONDS", "20"))
        if self.base_url:
            return OpenAI(api_key=self.api_key, base_url=self.base_url, timeout=timeout)
        return OpenAI(api_key=self.api_key, timeout=timeout)

    def generate(
        self,
        *,
        user_objective: str,
        extracted_state: dict[str, Any],
        scenario: str,
        strategy_mode: Any,  # StrategyMode
        language: str = "zh-CN",
        timeout: float = 15.0,
        forecast_data: dict[str, Any] | None = None,
    ) -> Optional[str]:
        """Generate a rich strategy response from structured context.

        Returns None if LLM is unavailable — caller should fall back to templates.
        """
        if self.client is None:
            return None

        zh = language.startswith("zh")
        lang_name = "Chinese" if zh else "English"

        # Build context for the LLM
        context = self._build_context(
            user_objective=user_objective,
            extracted_state=extracted_state,
            scenario=scenario,
            strategy_mode=strategy_mode,
            forecast_data=forecast_data,
        )

        prompt = SYSTEM_PROMPT.format(language=lang_name)

        user_message = f"""## Current Microgrid State
{context}

## User Request
{user_objective}

Generate a professional strategy recommendation following the structure in the system prompt."""

        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": user_message},
                ],
                temperature=0.3,
                max_tokens=800,
                timeout=timeout,
            )
            # Handle both object and dict response formats
            if hasattr(response, 'choices'):
                text = response.choices[0].message.content
            elif isinstance(response, dict):
                text = response.get('choices', [{}])[0].get('message', {}).get('content', '')
            else:
                text = str(response)
            if text and len(text) > 20:
                logger.info("LLM response generated: %d chars", len(text))
                return text
        except Exception as exc:
            logger.warning("LLM response generation failed: %s", exc)

        return None

    def _build_context(
        self,
        user_objective: str,
        extracted_state: dict[str, Any],
        scenario: str,
        strategy_mode: Any,
        forecast_data: dict[str, Any] | None = None,
    ) -> str:
        """Build structured context for the LLM."""
        lines = []

        # State
        s = extracted_state
        lines.append(f"Grid Status: {s.get('grid_status', 'UNKNOWN')}")
        if s.get("soc_pct") is not None:
            lines.append(f"Battery SOC: {s['soc_pct']}%")
        if s.get("pv_kw") is not None:
            lines.append(f"PV Generation: {s['pv_kw']} kW")
        if s.get("load_kw") is not None:
            lines.append(f"Local Load: {s['load_kw']} kW")
        if s.get("time_hour") is not None:
            lines.append(f"Time: {s['time_hour']:02d}:{s.get('time_minute', 0):02d}")
        if s.get("price_context"):
            lines.append(f"Price Context: {s['price_context']}")
        if s.get("weather_risk"):
            lines.append(f"Weather Risk: ACTIVE (storm/heavy rain warning)")
        if s.get("peak_overload_risk"):
            lines.append(f"Peak Overload Risk: ACTIVE (transformer penalty risk)")
        if s.get("battery_degradation"):
            lines.append(f"Battery Health: DEGRADED (SOH reduced, conservative cycling needed)")

        # --- Forecast Data (24h price / PV / load) ---
        fd = forecast_data or {}
        if fd.get("records_count"):
            lines.append(f"\n## 24h Forecast Data (MUST reference these in your response):")
            # Weather
            ws = fd.get("weather_summary") or {}
            if ws.get("status") == "available":
                cond = ws.get("condition_label", "unknown")
                risk = ws.get("risk_level", "unknown")
                cloud = ws.get("cloud_cover_avg_pct")
                lines.append(f"Weather: {cond}, risk={risk}, cloud_cover={cloud}%")
            # Price windows
            low_wins = fd.get("low_price_windows", [])
            high_wins = fd.get("high_price_windows", [])
            if low_wins:
                for w in low_wins[:2]:
                    lines.append(f"Low Price Window: {w.get('start')}-{w.get('end')} (avg {w.get('avg_price_buy', '?')})")
            if high_wins:
                for w in high_wins[:2]:
                    lines.append(f"High Price Window: {w.get('start')}-{w.get('end')} (avg {w.get('avg_price_buy', '?')})")
            if fd.get("median_price_buy"):
                lines.append(f"Median Buy Price: {fd['median_price_buy']}")
            # PV
            if fd.get("max_pv_kw"):
                lines.append(f"Max PV Forecast: {fd['max_pv_kw']} kW")
            # Load
            if fd.get("max_baseline_import_kw"):
                lines.append(f"Max Grid Import Forecast: {fd['max_baseline_import_kw']} kW")
            load_wins = fd.get("load_peak_windows", [])
            if load_wins:
                for w in load_wins[:1]:
                    lines.append(f"Peak Load Window: {w.get('start')}-{w.get('end')}")

        # Scenario
        lines.append(f"\nClassified Scenario: {scenario}")
        lines.append(f"Strategy Mode: {strategy_mode.mode_id} (priority {strategy_mode.priority})")

        # Hard constraints
        lines.append(f"\nHard Constraints:")
        lines.append(f"  Min Reserve SOC: {strategy_mode.min_reserve_soc_pct}%")
        lines.append(f"  Max Discharge: {strategy_mode.max_discharge_pct}%")
        if strategy_mode.target_terminal_soc_pct is not None:
            lines.append(f"  Target Terminal SOC: {strategy_mode.target_terminal_soc_pct}%")
        else:
            lines.append(f"  Target Terminal SOC: ABANDONED (survival priority)")
        lines.append(f"  Grid Charge Allowed: {strategy_mode.grid_charge_allowed}")
        lines.append(f"  Grid Import Cap: {strategy_mode.grid_import_cap_kw if strategy_mode.grid_import_cap_kw is not None else 'UNLIMITED'} kW")
        lines.append(f"  Grid Export Cap: {strategy_mode.grid_export_cap_kw if strategy_mode.grid_export_cap_kw is not None else 'UNLIMITED'} kW")

        # Industrial ledger
        lines.append(f"\nIndustrial Ledger: {strategy_mode.industrial_ledger}")

        # Control periods
        if strategy_mode.control_periods:
            lines.append(f"\nControl Periods:")
            for cp in strategy_mode.control_periods:
                lines.append(f"  [{cp.period_label}]")
                lines.append(f"    Charge: {cp.target_charge_power_kw}, SOC: {cp.min_backup_soc_limit}-{cp.target_soc_upper_limit}%")
                lines.append(f"    Discharge: {cp.max_discharge_power_kw}, Grid: {cp.grid_charge_allowed}")

        # Action rules
        if strategy_mode.pre_crisis_action:
            lines.append(f"\nPre-Crisis Action: {strategy_mode.pre_crisis_action}")
        if strategy_mode.during_crisis_action:
            lines.append(f"During-Crisis Action: {strategy_mode.during_crisis_action}")

        return "\n".join(lines)
