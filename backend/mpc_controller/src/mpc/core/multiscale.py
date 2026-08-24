from __future__ import annotations

from ..schemas.contracts import StandardizedInputData, StandardizedOutputData
from ..solver.engine import solve_validated_input_data


def run_multiscale_schedule(data: StandardizedInputData) -> StandardizedOutputData:
    """Backward-compatible wrapper around the dedicated solver module."""

    return solve_validated_input_data(data)
