# BESS MPC 数学模型说明

本文档说明当前仓库中电池储能系统（BESS）多时间尺度模型预测控制（MPC）算法的数学建模方式，并整理算法输入、约束、目标函数与输出结果的正式定义。

文档内容以当前代码实现为准，主要对应以下文件：

- [src/mpc/types.py](/c:/Users/周新岸/Desktop/test/src/mpc/types.py:1)
- [src/mpc/schemas/contracts.py](/c:/Users/周新岸/Desktop/test/src/mpc/schemas/contracts.py:1)
- [src/mpc/intent_io.py](/c:/Users/周新岸/Desktop/test/src/mpc/intent_io.py:1)
- [src/mpc/constraints.py](/c:/Users/周新岸/Desktop/test/src/mpc/constraints.py:1)
- [src/mpc/objective.py](/c:/Users/周新岸/Desktop/test/src/mpc/objective.py:1)
- [src/mpc/solver/engine.py](/c:/Users/周新岸/Desktop/test/src/mpc/solver/engine.py:1)

## 1. 模型定位

当前项目采用凸优化形式的 MPC 调度模型，目标是在满足电池、电网和运行约束的前提下，基于电价、光伏和负载预测生成储能充放电策略。

当前实现包含两个层次：

- 粗层规划：以 15 分钟为时间步长，对整天进行全局规划。
- 细层细化：以原始采样周期为时间步长，对每个 15 分钟块内部进行 refinement。

这种 coarse-to-fine 结构兼顾了全局可规划性和细粒度可执行性。

## 2. 时间尺度定义

### 2.1 粗层时间尺度

粗层通常用于日级调度。

- 时间步长：`Δt_coarse = 0.25 h`
- 典型步数：`N = 96`
- 输入数据：15 分钟电价、15 分钟平均光伏功率、15 分钟平均负载功率

### 2.2 细层时间尺度

细层使用原始时序数据对每个 coarse block 进行精细求解。

- 时间步长：`Δt_fine = 31 / 3600 h`
- 每个 coarse block 内的细粒度样本数可变，记为 `M_k`
- 输入数据：block 内部原始 PV/Load 时序

## 3. 决策变量与状态变量

对于单次 horizon 优化问题，当前实现使用如下变量。

### 3.1 电池相关变量

- `I_k^ch >= 0`：充电电流，单位 `A`
- `I_k^dis >= 0`：放电电流，单位 `A`
- `SOC_k`：时刻 `k` 的荷电状态，标幺值，范围 `[0, 1]`

### 3.2 电网相关变量

- `P_k^imp >= 0`：从电网购电功率，单位 `kW`
- `P_k^exp >= 0`：向电网送电功率，单位 `kW`

### 3.3 派生量

在恒压近似下，电流与功率之间采用线性换算：

- `P_k^ch = V_nom * I_k^ch / 1000`
- `P_k^dis = V_nom * I_k^dis / 1000`
- `I_k^bat = I_k^dis - I_k^ch`
- `P_k^bat = P_k^dis - P_k^ch`

其中：

- `V_nom` 为额定电压，单位 `V`

说明：

- 当前代码实现中，底层优化变量是充放电电流。
- 电池功率、电网交换功率和成本都是基于电流变量推导得到。
- 这种处理方式仍保持了问题的凸性。

## 4. 状态方程

### 4.1 初始条件

- `SOC_0 = SOC_init`

其中 `SOC_init` 为本次优化起点的电池初始 SOC。

### 4.2 电池状态更新

离散化状态方程为：

- `SOC_{k+1} = SOC_k + η_ch * I_k^ch * Δt / Q_nom - I_k^dis * Δt / (η_dis * Q_nom)`

其中：

- `Q_nom`：电池额定容量，单位 `Ah`
- `η_ch`：充电效率
- `η_dis`：放电效率
- `Δt`：当前层级的步长，单位 `h`

## 5. 物理约束

### 5.1 SOC 约束

对所有时间步 `k`，要求：

- `SOC_min <= SOC_k <= SOC_max`

其中：

- `SOC_min`：电池 SOC 下限
- `SOC_max`：电池 SOC 上限

### 5.2 电流约束

对所有时间步 `k`，要求：

- `0 <= I_k^ch <= I_max^ch`
- `0 <= I_k^dis <= I_max^dis`

其中：

- `I_max^ch`：最大充电电流，单位 `A`
- `I_max^dis`：最大放电电流，单位 `A`

### 5.3 功率平衡约束

每个时间步满足节点功率守恒：

- `P_k^imp - P_k^exp = P_k^load - P_k^pv + P_k^ch - P_k^dis`

其中：

- `P_k^load`：负载功率，单位 `kW`
- `P_k^pv`：光伏出力，单位 `kW`

### 5.4 电网侧硬约束

对所有时间步 `k`，当前实现施加如下硬约束：

- `0 <= P_k^imp <= P_imp,max`
- `0 <= P_k^exp <= P_exp,max`

当前默认值为：

- `P_imp,max = 250 kW`
- `P_exp,max = 250 kW`

说明：

- 这是每一步都必须满足的硬约束。
- 粗层和细层都继承这一电网限额。

### 5.5 终端和区间 SOC 约束

当前实现支持两类额外 SOC 约束。

终端目标约束：

- `SOC_{k_t} = SOC_target`

区间下限约束：

- 对所有 `k >= k_s`，有 `SOC_k >= SOC_floor`

其应用场景包括：

- 日终保底 SOC
- 某一时段后的储能保留要求
- 后续调峰或备用需求

## 6. 目标函数

当前 MPC 目标函数由多个凸项加权求和构成：

- `J = J_energy + J_grid_tie + J_battery_tie + J_throughput + J_smooth + J_soc + J_slack`

各项含义如下。

### 6.1 电网能量成本项 `J_energy`

反映购电成本与售电收益：

- 购电成本：`buy_price_k * P_k^imp * Δt`
- 售电收益：`sell_price_k * P_k^exp * Δt`

净成本越低越优。

### 6.2 电网 tie-breaker 项 `J_grid_tie`

用于抑制无意义的同时购电和售电分裂解。

### 6.3 电池 tie-breaker 项 `J_battery_tie`

用于抑制无意义的同时充电和放电分裂解。

### 6.4 吞吐惩罚项 `J_throughput`

惩罚过大的充放电总量，用于减弱频繁大幅度充放电。

### 6.5 平滑项 `J_smooth`

惩罚相邻步控制量变化过快，提高控制轨迹的平滑性。

### 6.6 SOC 目标项 `J_soc`

用于软终端 SOC 跟踪或参考 SOC 维持。

### 6.7 松弛惩罚项 `J_slack`

当部分用户约束被建模为软约束时，使用高权重惩罚松弛变量。

## 7. 多时间尺度求解逻辑

### 7.1 粗层规划

粗层先使用 15 分钟序列对全天做一次全局规划，输出内容主要包括：

- 粗层 SOC 轨迹
- 每个 coarse block 的目标终点 SOC
- 粗层求解状态和目标值

### 7.2 细层细化

对每个 coarse block，细层使用该 block 内部的原始 PV/Load 细粒度序列重新求解。

细层问题满足：

- 初始 SOC 取上一块细层求解的终点 SOC
- 块内电价取所属 coarse block 的价格
- 终端 SOC 目标默认对齐到 coarse block 对应目标

### 7.3 当前可行性增强机制

为保证整天数据更稳定地跑通，当前实现增加了两类细层可行性保护：

1. 终端 SOC 硬约束重试机制  
如果某个细层 block 在“硬终端 SOC 目标”下不可行，则自动退成“软终端 SOC 目标”再求解一次。

2. 下一块电网超限预留机制  
在求解当前 block 时，会根据下一块细粒度净负荷超过电网购电限额的部分，预留足够的起始 SOC，避免后续 block 因 `250 kW` 电网硬约束而不可行。

## 8. 算法输入定义

当前系统的输入可分为四类：

- 数据输入
- 物理约束输入
- 求解配置输入
- 用户意图输入

### 8.1 标准化日级输入 `StandardizedInputData`

这是当前多时间尺度 pipeline 的主输入结构。

| 字段 | 数据类型 | 单位 | 说明 |
|---|---|---|---|
| `schema_version` | `str` | 无 | 输入协议版本 |
| `source_day` | `str` | 日期字符串 | 数据所属日期 |
| `battery` | `BatteryConfig` | 见 8.2 | 电池物理参数 |
| `weights` | `MPCWeights` | 见 8.3 | 目标函数权重 |
| `pipeline` | `PipelineConfig` | 见 8.4 | 多时间尺度求解配置 |
| `buy_price_15min` | `List[float]` | `货币/kWh` | 15 分钟购电价序列 |
| `sell_price_15min` | `List[float]` | `货币/kWh` | 15 分钟售电价序列 |
| `pv_15min_avg_kw` | `List[float]` | `kW` | 15 分钟平均光伏功率 |
| `load_15min_avg_kw` | `List[float]` | `kW` | 15 分钟平均负载功率 |
| `pv_by_block_kw` | `List[List[float]]` | `kW` | 每个 coarse block 内的细粒度光伏序列 |
| `load_by_block_kw` | `List[List[float]]` | `kW` | 每个 coarse block 内的细粒度负载序列 |
| `metadata` | `Dict[str, Any]` | 无 | 源文件、单位、对齐信息等附加说明 |

约束要求：

- `buy_price_15min`、`sell_price_15min`、`pv_15min_avg_kw`、`load_15min_avg_kw` 长度必须与 `coarse_horizon` 一致。
- `pv_by_block_kw` 和 `load_by_block_kw` 的外层长度必须与 `coarse_horizon` 一致。
- 每个 block 内的 PV 与 Load 采样点数必须一一对应。

### 8.2 电池物理约束输入 `BatteryConfig`

| 字段 | 数据类型 | 单位 | 说明 |
|---|---|---|---|
| `nominal_capacity_ah` | `float` | `Ah` | 额定容量，必须大于 0 |
| `nominal_voltage_v` | `float` | `V` | 额定电压，必须大于 0 |
| `soc_min` | `float` | 标幺值 | SOC 下限，范围 `[0,1]` |
| `soc_max` | `float` | 标幺值 | SOC 上限，范围 `[0,1]` |
| `charge_current_max_a` | `float` | `A` | 最大充电电流 |
| `discharge_current_max_a` | `float` | `A` | 最大放电电流 |
| `eta_charge` | `float` | 无量纲 | 充电效率，范围 `(0,1]` |
| `eta_discharge` | `float` | 无量纲 | 放电效率，范围 `(0,1]` |

派生量：

- `nominal_energy_kwh = nominal_capacity_ah * nominal_voltage_v / 1000`

### 8.3 目标函数权重输入 `MPCWeights`

| 字段 | 数据类型 | 单位 | 说明 |
|---|---|---|---|
| `grid_energy_cost` | `float` | 权重 | 电网净能量成本项权重 |
| `throughput` | `float` | 权重 | 电池吞吐惩罚权重 |
| `smoothness` | `float` | 权重 | 平滑惩罚权重 |
| `terminal_soc` | `float` | 权重 | 终端 SOC 惩罚权重 |
| `slack` | `float` | 权重 | 松弛变量惩罚权重 |

要求：

- 所有权重均为非负数。

### 8.4 流程配置输入 `PipelineConfig`

| 字段 | 数据类型 | 单位 | 说明 |
|---|---|---|---|
| `initial_soc` | `float` | 标幺值 | 起始 SOC |
| `coarse_horizon` | `int` | 步 | 粗层步数 |
| `coarse_dt_hours` | `float` | `h` | 粗层步长 |
| `fine_dt_hours` | `float` | `h` | 细层步长 |
| `grid_import_limit_kw` | `float` | `kW` | 电网购电功率上限 |
| `grid_export_limit_kw` | `float` | `kW` | 电网上网功率上限 |
| `coarse_solver` | `str` | 无 | 粗层求解器名称 |
| `fine_solver` | `str` | 无 | 细层求解器名称 |
| `coarse_terminal_soc_target` | `float` | 标幺值 | 粗层终端目标 SOC |
| `coarse_terminal_soc_target_step` | `Optional[int]` | 步 | 终端目标作用步号 |
| `coarse_minimum_soc_from_step` | `Optional[int]` | 步 | 从该步开始施加最低 SOC |
| `coarse_minimum_soc_value` | `Optional[float]` | 标幺值 | 最低 SOC 数值 |

### 8.5 单次求解预测输入 `ForecastHorizon`

| 字段 | 数据类型 | 单位 | 说明 |
|---|---|---|---|
| `buy_price` | `Sequence[float]` | `货币/kWh` | 购电价序列 |
| `sell_price` | `Sequence[float]` | `货币/kWh` | 售电价序列 |
| `pv_kw` | `Sequence[float]` | `kW` | 光伏功率序列 |
| `load_kw` | `Sequence[float]` | `kW` | 负载功率序列 |

要求：

- 序列长度必须等于 horizon。
- 所有元素必须为有限数。
- 每一步满足 `sell_price <= buy_price`。

### 8.6 用户意图输入 `UserIntent`

用户意图是上层业务目标的结构化表达，当前已定义独立 schema 和 JSON 解析器。

说明：

- 当前日级 `StandardizedInputData` 主流程尚未直接接入 `UserIntent`。
- 但所有意图结构已在代码中定义，可作为后续扩展输入边界。

#### 8.6.1 备用 SOC 意图 `ReserveSOCIntent`

| 字段 | 数据类型 | 单位 | 说明 |
|---|---|---|---|
| `minimum_soc` | `float` | 标幺值 | horizon 内必须保持的最低 SOC |

#### 8.6.2 终端 SOC 意图 `TerminalSOCTargetIntent`

| 字段 | 数据类型 | 单位 | 说明 |
|---|---|---|---|
| `target_soc` | `float` | 标幺值 | 目标 SOC |
| `deadline_step` | `int` | 步 | 截止步号 |
| `as_hard_constraint` | `bool` | 无 | 是否作为硬约束 |
| `penalty_weight` | `Optional[float]` | 权重 | 软约束惩罚权重 |

#### 8.6.3 禁充窗口意图 `ChargeWindowIntent`

| 字段 | 数据类型 | 单位 | 说明 |
|---|---|---|---|
| `disabled_windows` | `Sequence[StepWindow]` | 步区间 | 指定窗口内禁止充电 |

#### 8.6.4 禁放窗口意图 `DischargeWindowIntent`

| 字段 | 数据类型 | 单位 | 说明 |
|---|---|---|---|
| `disabled_windows` | `Sequence[StepWindow]` | 步区间 | 指定窗口内禁止放电 |

#### 8.6.5 削峰意图 `PeakShavingIntent`

| 字段 | 数据类型 | 单位 | 说明 |
|---|---|---|---|
| `import_limit_kw` | `float` | `kW` | 额外的购电限制值 |
| `penalty_weight` | `Optional[float]` | 权重 | 软削峰惩罚权重 |
| `as_hard_constraint` | `bool` | 无 | 是否作为硬约束 |

#### 8.6.6 参考功率跟踪意图 `ReferenceTrackingIntent`

| 字段 | 数据类型 | 单位 | 说明 |
|---|---|---|---|
| `target_net_battery_power_kw` | `Sequence[float]` | `kW` | 目标电池净功率轨迹 |
| `penalty_weight` | `float` | 权重 | 跟踪惩罚权重 |

#### 8.6.7 自发自用意图 `SelfConsumptionIntent`

| 字段 | 数据类型 | 单位 | 说明 |
|---|---|---|---|
| `export_penalty_weight` | `float` | 权重 | 对上网功率的惩罚权重 |

#### 8.6.8 上网限额意图 `ExportCapIntent`

| 字段 | 数据类型 | 单位 | 说明 |
|---|---|---|---|
| `export_limit_kw` | `float` | `kW` | 额外的上网功率上限 |

#### 8.6.9 时间窗口结构 `StepWindow`

| 字段 | 数据类型 | 单位 | 说明 |
|---|---|---|---|
| `start_index` | `int` | 步 | 起始步，包含 |
| `end_index` | `int` | 步 | 终止步，不包含 |

其语义为半开区间 `[start_index, end_index)`。

## 9. 算法输出定义

当前系统的输出分为三层：单次 MPC 输出、仿真输出和标准化流水线输出。

### 9.1 单次求解输出 `MPCStepResult`

| 字段 | 数据类型 | 单位 | 说明 |
|---|---|---|---|
| `charge_current_a` | `List[float]` | `A` | 各步充电电流 |
| `discharge_current_a` | `List[float]` | `A` | 各步放电电流 |
| `net_battery_current_a` | `List[float]` | `A` | 各步净电池电流 |
| `charge_power_kw` | `List[float]` | `kW` | 各步充电功率 |
| `discharge_power_kw` | `List[float]` | `kW` | 各步放电功率 |
| `net_battery_power_kw` | `List[float]` | `kW` | 各步净电池功率 |
| `soc` | `List[float]` | 标幺值 | SOC 轨迹 |
| `grid_import_kw` | `List[float]` | `kW` | 各步购电功率 |
| `grid_export_kw` | `List[float]` | `kW` | 各步上网功率 |
| `peak_shaving_slack_kw` | `List[float]` | `kW` | 削峰松弛量 |
| `net_grid_energy_cost` | `float` | 货币 | 本次 horizon 的净购电成本 |
| `objective_value` | `float` | 目标值 | 优化目标函数值 |
| `solver_status` | `str` | 无 | 求解状态 |
| `applied_charge_current_a` | `float` | `A` | 实际执行的首步充电电流 |
| `applied_discharge_current_a` | `float` | `A` | 实际执行的首步放电电流 |
| `applied_net_battery_current_a` | `float` | `A` | 实际执行的首步净电流 |
| `applied_charge_power_kw` | `float` | `kW` | 实际执行的首步充电功率 |
| `applied_discharge_power_kw` | `float` | `kW` | 实际执行的首步放电功率 |
| `applied_net_battery_power_kw` | `float` | `kW` | 实际执行的首步净功率 |

### 9.2 滚动仿真输出 `SimulationResult`

| 字段 | 数据类型 | 单位 | 说明 |
|---|---|---|---|
| `soc` | `List[float]` | 标幺值 | 全程 SOC 轨迹 |
| `charge_current_a` | `List[float]` | `A` | 各步充电电流 |
| `discharge_current_a` | `List[float]` | `A` | 各步放电电流 |
| `net_battery_current_a` | `List[float]` | `A` | 各步净电流 |
| `charge_power_kw` | `List[float]` | `kW` | 各步充电功率 |
| `discharge_power_kw` | `List[float]` | `kW` | 各步放电功率 |
| `net_battery_power_kw` | `List[float]` | `kW` | 各步净功率 |
| `grid_import_kw` | `List[float]` | `kW` | 各步购电功率 |
| `grid_export_kw` | `List[float]` | `kW` | 各步上网功率 |
| `step_net_grid_energy_costs` | `List[float]` | 货币 | 各步净电网能量成本 |
| `total_net_grid_energy_cost` | `float` | 货币 | 总净电网能量成本 |
| `objective_values` | `List[float]` | 目标值 | 各次求解目标值 |
| `solver_statuses` | `List[str]` | 无 | 各次求解状态 |
| `step_results` | `List[MPCStepResult]` | 无 | 每次 horizon 求解结果 |

### 9.3 标准化流水线输出 `StandardizedOutputData`

这是当前 `strategy_output.json` 对应的正式输出结构。

| 字段 | 数据类型 | 单位 | 说明 |
|---|---|---|---|
| `schema_version` | `str` | 无 | 输出协议版本 |
| `input_schema_version` | `str` | 无 | 输入协议版本 |
| `source_day` | `str` | 日期字符串 | 数据日期 |
| `summary` | `Dict[str, Any]` | 无 | 运行摘要 |
| `coarse_plan` | `Dict[str, Any]` | 无 | 粗层规划结果 |
| `refined_plan` | `Dict[str, Any]` | 无 | 细层细化结果 |
| `block_summary` | `Dict[str, Any]` | 无 | block 级对齐信息 |
| `metadata` | `Dict[str, Any]` | 无 | 流程参数与假设说明 |

其中重点输出包括：

- `summary.run_status`
- `summary.failure_stage`
- `summary.message`
- `summary.processed_coarse_blocks`
- `summary.refined_total_steps`
- `summary.refined_final_soc`
- `summary.refined_total_net_grid_energy_cost`
- `summary.max_coarse_to_applied_target_adjustment`
- `summary.block_soc_target_max_abs_error`

## 10. 当前输入输出边界说明

从系统架构角度看，当前主要存在两条输入边界：

1. 标准化调度输入边界  
由 `StandardizedInputData` 定义，已经接入当前端到端日级 pipeline。

2. 用户意图输入边界  
由 `UserIntent` 定义，当前已具备 schema 和 JSON 解析器，但尚未正式并入当前 `StandardizedInputData -> solver` 的主流程。

因此，当前正式生产链路中的核心输入仍然是：

- 电价预测
- 光伏预测
- 负载预测
- 电池物理参数
- 电网限额
- 初始 SOC
- 求解配置与目标权重

而用户意图部分已经具备结构化定义，适合作为下一阶段并入日级标准化输入协议的扩展方向。

## 11. 典型输入示例

仓库中的标准化输入示例见：

- [examples/standardized_input_example.json](/c:/Users/周新岸/Desktop/test/examples/standardized_input_example.json:1)

其中典型字段包括：

- `battery.soc_min = 0.3`
- `pipeline.grid_import_limit_kw = 250.0`
- `pipeline.grid_export_limit_kw = 250.0`

这反映了当前演示配置下的默认电网侧功率限制和 SOC 下限设置。

## 12. 总结

当前模型的核心特点如下：

- 采用凸优化形式，便于稳定求解与工程实现。
- 使用 SOC 作为状态变量，充放电电流作为控制变量。
- 同时覆盖电池物理约束、电网侧硬约束和终端 SOC 要求。
- 使用 coarse-to-fine 多时间尺度结构兼顾全局规划和局部可执行性。
- 已具备较完整的用户意图 schema，但尚未完全接入当前日级标准化输入主链路。

如果后续继续扩展，最自然的方向是将 `UserIntent` 正式并入 `StandardizedInputData` 合同，并在 solver 中把不同意图映射为硬约束、软约束或附加目标项。
