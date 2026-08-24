# BESS MPC

这是一个面向电池储能系统（BESS）调度的凸模型预测控制（MPC）项目，当前版本聚焦于可复现、可验证、可扩展的生产风格实现。

## 当前建模约定

当前实现使用“电流作为控制量”的建模方式，而不是直接以功率作为电池决策变量。

- 状态量：`SOC`
- 电池容量基准：`Ah`
- 控制量：`charge_current_a`、`discharge_current_a`
- 电网侧功率结算仍使用 `kW` / `kWh`
- 电池功率在恒压近似下由电流换算得到：
  - `P_bat_kw = I_bat_a * V_nom / 1000`

## 意图层

用户意图被视为外部数据契约。仓库中保留了结构化意图字段和 JSON 读取辅助函数，但求解器当前不会直接解释或强制执行这些字段。

- JSON 读取入口：
  - `load_user_intent_from_json(path)`
  - `user_intent_from_dict(payload)`
- 结果中包含的成本口径：
  - `net_grid_energy_cost = gross_import_cost - export_revenue`

## 运行方式

```powershell
.venv\Scripts\python examples\run_basic_simulation.py
```

当前示例会执行完整流水线：

```text
xlsx -> standardized_input.json -> 输入校验 -> MPC 仿真
     -> strategy_output.json -> 输出校验 -> 可视化
```

核心 MPC 求解能力通过统一接口暴露：

```python
from mpc import solve_validated_input_data, validate_input_json
```

示例输出默认保存到：

```text
outputs/pipeline_demo/
```

## 文档索引

- 架构与模块说明：`docs/ARCHITECTURE.md`
- 数学模型说明：`docs/MATHEMATICAL_MODEL.md`
- 标准化 JSON 合同：`docs/PIPELINE_CONTRACTS.md`
- 校验模块说明：`docs/VALIDATION.md`
- 可视化模块说明：`docs/VISUALIZATION.md`

可视化示例命令：

```powershell
.venv\Scripts\python examples\plot_input_json.py
.venv\Scripts\python examples\plot_output_json.py
```

## 说明

- 默认控制步长为 `15 min`，即 `dt_hours = 0.25`。
- `BatteryConfig` 使用 `nominal_capacity_ah`、`nominal_voltage_v` 和以安培为单位的电流上限。
- 求解器基于 `cvxpy`，默认使用 `OSQP`。
- 用户意图字段目前主要用于上游 LLM / JSON 系统的数据对接。
- 当前求解器仍主要围绕基础 MPC 模型优化，尚未完整消费所有用户意图字段。
## Grid Power Limits

- `grid_import_limit_kw` and `grid_export_limit_kw` are hard per-step constraints.
- The default limit is `250.0 kW` in both directions.
- You can set them through `MPCConfig` or `PipelineConfig`.
- The standardized input JSON stores them under `pipeline`.
