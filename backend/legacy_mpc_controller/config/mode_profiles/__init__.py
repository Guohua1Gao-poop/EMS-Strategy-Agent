"""Mode profile loader — maps business modes to MPC weight configurations."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional

DEFAULT_PROFILE_PATH = Path(__file__).resolve().parent


@dataclass
class ModeProfile:
    mode: str = "profit"
    w_energy: float = 1.0
    w_demand: float = 1.0
    w_degradation: float = 1.0
    w_terminal_soc: float = 0.0
    w_pv_curtail: float = 1.0
    target_terminal_soc: Optional[float] = None
    soc_min_override: Optional[float] = None
    soc_max_override: Optional[float] = None
    alpha_scale: float = 1.0
    demand_scale: float = 1.0
    constraints: Dict[str, Any] = field(default_factory=dict)


class ModeProfileLoader:
    """Load mode profiles from JSON config files."""

    _cache: Dict[str, Optional[ModeProfile]] = {}

    @classmethod
    def get(
        cls, mode: str, profile_path: Optional[str | Path] = None
    ) -> Optional[ModeProfile]:
        # Check explicit profile path first
        if profile_path:
            path = Path(profile_path)
            if path.is_file() and path.exists():
                return cls._load(path)

        # Check cache
        cache_key = mode.lower()
        if cache_key in cls._cache:
            return cls._cache[cache_key]

        # Search in default profile directory
        profile_dir = Path(profile_path) if profile_path else DEFAULT_PROFILE_PATH
        if profile_dir.is_file():
            profile_dir = profile_dir.parent

        candidates = [
            profile_dir / f"{cache_key}.json",
            DEFAULT_PROFILE_PATH / f"{cache_key}.json",
        ]
        for candidate in candidates:
            if candidate.exists():
                profile = cls._load(candidate)
                cls._cache[cache_key] = profile
                return profile

        cls._cache[cache_key] = None
        return None

    @classmethod
    def _load(cls, path: Path) -> ModeProfile:
        data = json.loads(path.read_text(encoding="utf-8"))
        weights = data.get("weights", {})
        constraints = data.get("constraints", {})

        # Map profile weights to ObjectiveConfig fields
        return ModeProfile(
            mode=data.get("profile_id", "profit"),
            w_energy=float(weights.get("w_energy", 1.0)),
            w_demand=float(
                weights.get("w_demand")
                or weights.get("w_transformer_overload")
                or weights.get("w_stability")
                or weights.get("w_emergency_reserve")
                or 1.0
            ),
            w_degradation=float(weights.get("w_degradation", 1.0)),
            w_terminal_soc=float(
                weights.get("w_terminal_soc")
                or weights.get("w_terminal_soc_target", 0.0)
            ),
            w_pv_curtail=float(weights.get("w_pv_curtail", 1.0)),
            target_terminal_soc=cls._optional_float(
                constraints.get("target_terminal_soc")
                or weights.get("target_terminal_soc")
            ),
            soc_min_override=cls._optional_float(
                constraints.get("soc_min_default_pct")
            ),
            soc_max_override=cls._optional_float(
                constraints.get("soc_max_default_pct")
            ),
            alpha_scale=float(weights.get("alpha_scale", 1.0)),
            demand_scale=float(weights.get("demand_scale", 1.0)),
            constraints=constraints,
        )

    @staticmethod
    def _optional_float(value: Any) -> Optional[float]:
        if value is None:
            return None
        try:
            v = float(value)
            # Convert percentage to ratio if > 1
            if v > 1:
                v = v / 100.0
            return v
        except (TypeError, ValueError):
            return None
