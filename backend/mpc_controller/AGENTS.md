# AGENTS.md

## Project mission
Build a production-style MPC controller for battery energy storage system (BESS) energy scheduling.
The controller should optimize charge/discharge decisions using:
- forecasted buy/sell electricity price
- forecasted PV generation
- forecasted load
- user intent constraints and preferences

## Modeling requirements
- Start with a convex MPC formulation first.
- Use linear or quadratic programming before considering mixed-integer extensions.
- State variable should be battery energy or SOC.
- Control variables should include charge power and discharge power.
- Include battery dynamics, power balance, SOC bounds, power bounds, and grid import/export constraints.
- Support soft constraints with slack variables where appropriate.
- Separate modeling layer from simulation layer.

## Engineering requirements
- Language: Python 3.11+
- Optimization library: cvxpy
- Default solver: OSQP
- Data handling: numpy, pandas
- Plotting: matplotlib
- Testing: pytest

## Repository expectations
- Keep code modular and typed where practical.
- Prefer small pure functions over large scripts.
- Add docstrings to public functions and classes.
- Do not introduce unnecessary dependencies.
- Keep configuration externalized in dataclasses or yaml/json.
- Preserve deterministic behavior for simulations by fixing random seeds where needed.

## MPC behavior requirements
- Use receding horizon control.
- Execute only the first control action at each step.
- Support terminal SOC target and reserve SOC constraints.
- Support user intent as:
  - reserve energy requirement
  - charge/discharge forbidden windows
  - peak shaving target
  - reference power tracking
  - self-consumption preference

## Deliverable standards
When implementing a feature:
1. update or create the relevant source files
2. add or update tests
3. run tests
4. report assumptions, changed files, and remaining risks

## Output style
- Be concise but complete.
- Do not stop at the first plausible implementation.
- Check edge cases:
  - simultaneous charge/discharge
  - infeasible optimization
  - missing forecasts
  - solver failure
  - SOC drift
- If assumptions are required, state them explicitly and proceed.

## Directory conventions
- src/ for source code
- tests/ for unit and integration tests
- examples/ for runnable demos
- docs/ for model notes and equations

## Safety rails
- Never delete unrelated files.
- Never change packaging or dependency files unless necessary for the task.
- Ask before adding a new heavy dependency or changing the public API significantly.