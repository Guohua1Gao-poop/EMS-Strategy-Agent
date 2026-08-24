# AGENTS

## Scope

This repository currently keeps the existing MPC controller implementation in
`Mpc_contorller.py`. New modular work should be added around it without
modifying the legacy controller unless a dedicated refactor task explicitly
requires that change.

## Planned Tool Modules

- `tools/data_tool.py`
  - Future home for data loading, alignment, normalization, and export helpers.
- `tools/validator_tool.py`
  - Future home for schema checks, data quality checks, and configuration
    validation.
- `tools/mpc_tool.py`
  - Future home for MPC orchestration, solver-facing wrappers, and schedule
    post-processing.
- `tools/viz_tool.py`
  - Future home for KPI calculation, plotting, and report export helpers.

## Guardrails

- Do not rewrite or move the current legacy MPC controller as part of structure
  setup tasks.
- Keep new modular files additive until migration work is explicitly requested.
- Treat Excel source files in the repository root as reference inputs and avoid
  in-place modification.

- 必须按 pipeline 顺序执行
禁止跳步骤
JSON 是唯一数据接口
