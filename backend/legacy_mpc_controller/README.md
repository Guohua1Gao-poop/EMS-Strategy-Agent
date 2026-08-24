# MPC 控制器主体设计说明

本文说明 `MPC控制器主体` 的功能定位、架构设计、数据接口、执行流程和最终实现效果。用户曾提到 “MCP 控制器”，本文统一按能源优化中的 MPC（Model Predictive Control，模型预测控制）理解。

## 项目定位

MPC 控制器是 Strategy Agent 的确定性计算核心。Agent 负责理解用户目标、生成策略草案、解释结果和等待确认；MPC 控制器负责基于负荷、光伏、电价和电池状态，计算可验证的充放电计划、并输出成本、峰值、SoC 和图表指标。

控制器不直接保存业务策略，也不绕过前端确认。它只提供计算结果和校验结果，供 Agent 生成 proposal、draft 和最终 save 前复核。

### 当前建设方向

| 项目 | 说明 |
| --- | --- |
| 文档目标 | 说明 MPC 控制器作为确定性求解核心时，需要什么输入、输出什么结果、如何被 Agent 调用 |
| 核心需求 | MPC 只消费经过 MpcInputBuilder 校验的 `input.json` 和 `mpc_config.json`，不直接读取零散数据库或 LLM 输出 |
| 实施方向 | 保持 legacy 控制器稳定，通过 adapter 接入 run workspace、输入校验、配置参数和输出校验 |
| 最终效果 | 对已确认用户目标进行可复现试算，输出充放电计划、SoC 轨迹、成本、峰值和可解释 KPI |

### 调用前置条件

MPC 不参与用户自然语言理解。调用 MPC 前必须满足：

1. Agent LLM 已将用户对话解析成结构化 `ProposalIntent`。
2. 用户已确认 Agent 对目标的理解。
3. `MpcInputBuilder` 已生成独立 run workspace。
4. `input.json` 已通过输入 validator。
5. `mpc_config.json` 中的约束来自真实数据库、专业配置或用户确认后的草稿。

如果用户目标未确认、关键输入缺失、SoC 过旧、PCS 不可用或配置来源不可信，Agent 后端不得调用 MPC。

核心目标：

- 读取站点预测数据：负荷、光伏、电价。
- 根据策略参数和控制目标运行 MPC 优化。
- 输出电池充放电、电网购售电、SoC 轨迹和成本指标。
- 为 Agent 提供可解释的 Before / After 对比依据。
- 保持 JSON 作为唯一数据接口，便于后端 Agent、前端和审计系统统一接入。

## 当前目录结构

```text
MPC控制器主体/
  AGENTS.md
  README.md
  main_pipeline.py
  Mpc_contorller.py
  generate_promo_analysis.py
  price.xlsx
  pv.xlsx
  load.xlsx
  core/
    __init__.py
    mpc_controller.py
  tools/
    data_tool.py
    validator_tool.py
    mpc_tool.py
    viz_tool.py
  data/
    processed/
      input.json
      output.json
      output.xlsx
      output_aligned_input_30s.xlsx
      output_upper_plan_15m.xlsx
      plots/
        01_inputs.png
        02_actions_soc.png
        03_grid_buy_compare.png
        04_cost_compare.png
        05_promo_onepage.png
        summary_comparison.csv
```

## 模块职责

### `main_pipeline.py`

统一入口，按固定顺序执行完整流程：

1. `data_tool` 读取 Excel 并生成标准 `input.json`。
2. `validator_tool` 校验 `input.json`。
3. `mpc_tool` 调用 MPC 控制器并生成 `output.json`。
4. `validator_tool` 校验 `output.json`。
5. `viz_tool` 生成图表和 KPI 汇总。

该顺序不能跳过。后续 Agent 后端也应该通过 adapter 保持同样的执行顺序。

### `tools/data_tool.py`

负责数据读取、时间对齐、重采样和单位归一化：

- 读取 `price.xlsx`、`pv.xlsx`、`load.xlsx`。
- 将价格、光伏和负荷数据对齐到统一时间粒度。
- 自动识别 W / kW 量级并转换。
- 导出标准 JSON payload。

### `tools/validator_tool.py`

负责输入输出 schema 校验和基本数据质量检查：

- `input.json` 必须包含 `time`、`price_buy`、`price_sell`、`pv_kw`、`load_kw`。
- `output.json` 必须包含 `time`、`state`、`P_ch_kw`、`P_dis_kw`、`P_buy_kw`、`P_sell_kw`、`P_grid_kw`、`SOC`、`SOC_next`。
- 时间必须递增。
- 数值字段必须可转换为数字。
- 电池状态必须是 `charge`、`idle`、`discharge` 之一。

### `tools/mpc_tool.py`

负责把标准 `input.json` 交给控制器求解，并将结果导出为 `output.json`。它是 Agent 后端最适合调用的 MPC adapter 层。

当前支持的核心参数包括：

- `soc_init`
- `horizon`
- `mode`
- `target_terminal_soc`
- `terminal_soc_hard_min_ratio`

后续建议继续扩展，使页面上的策略参数可以完整传入 MPC。

### `tools/viz_tool.py`

负责结果分析和可视化：

- 合并 input / output。
- 计算无电池基线和 MPC 结果对比。
- 输出峰值、成本、节省比例等指标。
- 生成输入曲线、动作曲线、SoC 曲线、电网购电对比、成本对比和一页式汇总图。

### `core/mpc_controller.py`

这是对 legacy 控制器的薄封装，负责调用 `Mpc_contorller.py` 中的 `run_hierarchical_from_json`。这样可以让新代码逐步模块化，而不直接改动 legacy 主体。

### `Mpc_contorller.py`

当前 legacy MPC 控制器主体。它包含：

- 参数定义 `MPCParams`。
- 目标函数配置 `ObjectiveConfig`。
- 分层控制配置 `HierarchicalConfig`。
- 单层 MPC 求解逻辑。
- 上层 15 分钟规划和下层 30 秒跟踪的分层控制逻辑。
- Excel / JSON 输入适配。
- CLI 参数解析。

除非有明确重构任务，不建议直接大改该文件。新增能力应优先通过 `tools/`、`core/` 或 Agent adapter 扩展。

## 控制器架构

推荐架构如下：

```text
Strategy Agent Backend
  |
  |-- user objective
  |-- page strategy draft
  |-- site forecast context
  v
MPC Adapter
  |
  |-- build run workspace
  |-- prepare input.json
  |-- build mpc config
  v
Pipeline
  |
  |-- data_tool
  |-- input validator
  |-- mpc_tool
  |-- output validator
  |-- viz_tool
  v
MPC Result Package
  |
  |-- output.json
  |-- summary metrics
  |-- chart artifacts
  |-- validation report
  |-- explanation facts
```

## 分层 MPC 设计

当前控制器采用分层控制思路：

```text
Upper Layer Planning
  - 时间粒度：15 min
  - 默认 horizon：96 steps，约 24 h
  - 目标：生成经济性和峰值控制兼顾的电池功率参考和 SoC 参考

Lower Layer Tracking
  - 时间粒度：30 s
  - 默认 horizon：20 steps，约 10 min
  - 目标：跟踪上层功率 / SoC 参考，同时保持动作平滑和约束可行
```

这样设计适合能源站点场景：

- 上层看得远，适合做日内成本、峰值、电价和光伏利用优化。
- 下层执行更细，适合处理 30 秒级负荷波动和动作平滑。
- Agent 可以用上层结果解释策略逻辑，用下层结果展示更接近执行层的控制效果。

## 优化目标模式

当前 MPC 支持四类 `mode`：

| mode | 适用目标 | 控制倾向 |
| --- | --- | --- |
| `profit` | 成本优化、收益优先 | 优先降低电费和需求费用 |
| `peak_shaving` | 削峰填谷、限制晚高峰 | 提高需求费用权重，优先压低购电峰值 |
| `balanced` | 综合平衡 | 兼顾成本、退化和末端 SoC |
| `lifetime` | 电池寿命优先 | 提高退化成本和 SoC 保持权重 |

Agent 生成 proposal 时应先把用户自然语言目标映射到这四类受控模式，再调用 MPC。

## 数据接口

### 标准输入 `input.json`

```json
{
  "records": [
    {
      "time": "2026-04-01T00:00:00",
      "price_buy": 0.131964,
      "price_sell": 0.119396,
      "pv_kw": 0.0,
      "load_kw": 15.7
    }
  ]
}
```

字段说明：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `time` | string | ISO 时间戳，必须严格递增 |
| `price_buy` | number | 买电价格 |
| `price_sell` | number | 售电价格 |
| `pv_kw` | number | 光伏预测功率，单位 kW |
| `load_kw` | number | 负荷预测功率，单位 kW |

### 标准输出 `output.json`

```json
{
  "records": [
    {
      "time": "2026-04-01T00:00:00",
      "state": "idle",
      "power_kw": 0.0,
      "P_ch_kw": 0.0,
      "P_dis_kw": 0.0,
      "P_buy_kw": 15.7,
      "P_sell_kw": 0.0,
      "P_grid_kw": 15.7,
      "SOC": 0.5,
      "SOC_next": 0.5,
      "mode": "profit"
    }
  ]
}
```

核心字段说明：

| 字段 | 说明 |
| --- | --- |
| `state` | 当前动作，`charge`、`idle` 或 `discharge` |
| `power_kw` | 当前动作功率 |
| `P_ch_kw` | 充电功率 |
| `P_dis_kw` | 放电功率 |
| `P_buy_kw` | 电网购电功率 |
| `P_sell_kw` | 电网售电功率 |
| `P_grid_kw` | 电网净交换功率，正数为购电，负数为售电 |
| `SOC` | 当前 SoC |
| `SOC_next` | 下一步 SoC |
| `D_peak_kw` | 本轮优化购电峰值 |
| `energy_cost` | 能量费用 |
| `demand_cost` | 需求费用 |
| `degradation_cost` | 电池退化成本 |
| `total_actual_cost` | 总成本 |
| `terminal_soc` | 优化末端 SoC |
| `mode` | 本轮优化目标模式 |

## 输入来源与获取方式

MPC 控制器的输入不只是一份 `input.json`。`input.json` 是计算时的标准化接口，真实系统还需要从站点设备、预测服务、资费系统和策略页面收集多类信息，再统一整理成 MPC 可使用的数据。

### 必需输入

| 输入类型 | MPC 字段或参数 | 当前样例来源 | 真实系统建议来源 | 获取方式 |
| --- | --- | --- | --- | --- |
| 时间序列 | `time` | `price.xlsx`、`pv.xlsx`、`load.xlsx` 对齐后生成 | 预测服务或数据平台 | API 查询未来 24h / 48h 时间轴，统一到 30s 或 15min 粒度 |
| 负荷预测 | `load_kw` | `load.xlsx` | EMS、SCADA、站点历史负荷预测模型 | 历史负荷 + 日历 + 天气生成预测，或直接读取预测服务结果 |
| 光伏预测 | `pv_kw` | `pv.xlsx` | 光伏预测服务、逆变器数据、天气服务 | 天气预报 + PV 装机容量 + 历史出力模型 |
| 买电价格 | `price_buy` | `price.xlsx` | 资费系统、电价表、市场电价接口 | 按站点 tariff plan 查询分时电价或实时电价 |
| 售电价格 | `price_sell` | `price.xlsx` | 资费系统、PPA 合同、电网结算规则 | 按站点售电规则查询，缺失时使用默认或禁止售电 |
| 初始 SoC | `soc_init` | `main_pipeline.py` 默认 `0.5` | BMS / PCS 实时遥测 | 运行前读取最新电池 SoC，带时间戳和质量标记 |
| 电池容量 | `capacity_kwh` | `MPCParams` 默认 `100.0` | 站点资产台账、设备配置库 | 站点初始化配置或设备模型接口 |
| 充电功率上限 | `p_ch_max_kw` | `MPCParams` 默认 `50.0` | PCS 额定功率、BMS 限制、策略配置 | 设备能力配置 + 实时可用功率限制 |
| 放电功率上限 | `p_dis_max_kw` | `MPCParams` 默认 `50.0` | PCS 额定功率、BMS 限制、策略配置 | 设备能力配置 + 实时可用功率限制 |
| 电网购电上限 | `p_grid_buy_max_kw` | 自动按负荷峰值估算，或由参数传入 | 页面策略字段、并网容量、合同容量 | 用户草案、站点配置和电网约束取最严格值 |
| 电网售电上限 | `p_grid_sell_max_kw` | 自动按 PV 峰值估算，或由参数传入 | 页面策略字段、并网协议 | 用户草案、站点配置和并网限制取最严格值 |

### 策略输入

这些输入通常来自前端 Strategy Agent 或当前策略配置，不一定都已经完整接入 legacy MPC，但应该进入 Agent 后端的 `MpcConfig`。

| 输入类型 | 字段 | 来源 | 用途 |
| --- | --- | --- | --- |
| 优化目标 | `mode` | 用户自然语言目标、页面 primary strategy | 映射到 `profit`、`peak_shaving`、`balanced`、`lifetime` |
| 备用电量下限 | `soc_min_pct` | 页面 Reserve minimum、站点安全策略 | 控制最低 SoC，短期做校验，后续映射到 MPC 参数 |
| 最大放电深度 | `max_discharge_pct` | 页面 Maximum discharge、电池寿命策略 | 限制电池深度放电，后续映射到 SoC 或放电约束 |
| 控制窗口 | `control_window` | 页面 start/end/days、用户目标 | 用于削峰窗口、分时权重或解释策略 |
| 末端 SoC 目标 | `target_terminal_soc` | 站点运营策略、模式默认值 | 避免优化结束后电量过低 |
| 强制末端 SoC 下限 | `terminal_soc_hard_min_ratio` | 安全策略默认值 | 让末端 SoC 不低于目标比例 |

### 可选增强输入

这些输入不是当前 pipeline 的最低要求，但会显著提升真实系统效果。

| 输入类型 | 来源 | 用途 |
| --- | --- | --- |
| 天气预报 | 天气 API、园区气象站 | 提升 PV 和负荷预测准确度 |
| 历史负荷 | 数据湖、EMS 历史库 | 训练或修正负荷预测模型 |
| 实时电表功率 | 电表、网关、SCADA | 校正预测偏差，支持滚动 MPC |
| 设备可用状态 | BMS、PCS、逆变器、告警系统 | 设备故障或限功率时调整约束 |
| 电池温度 / SOH | BMS | 调整充放电上限和退化权重 |
| 需求电费规则 | 资费系统 | 更准确计算 demand charge |
| 并网限制 | 站点配置、电网合同 | 防止超过合同容量或反送限制 |
| 人工锁定策略 | 当前页面草稿、调度指令 | 某些时间段禁止充电、禁止放电或固定功率 |

## 输入获取流程

建议后端 Agent 在调用 MPC 前增加一个 `ForecastContextBuilder` 或 `MpcInputBuilder`，统一负责输入收集和标准化。

```text
Agent Proposal Request
  |
  |-- confirmed ProposalIntent
  |-- site_id
  |-- current form state
  v
Input Builder
  |
  |-- read current strategy / draft
  |-- read site equipment config
  |-- read latest BMS / PCS state
  |-- query load forecast
  |-- query PV forecast
  |-- query tariff / price forecast
  |-- merge and resample time series
  |-- validate freshness and quality
  v
input.json + MpcConfig
  |
  v
MPC Pipeline
```

关键要求：

- 所有时间序列必须对齐到同一个时区、同一个时间粒度和同一个预测窗口。
- 每条预测数据都应保留 `source`、`version`、`generated_at`，便于审计和回放。
- 实时 SoC 必须有时间戳，如果数据过旧，应阻止自动建议或降低置信度。
- 当某类预测缺失时，不能静默使用空值，应返回 validation warning 或 fallback 来源。
- Agent 展示 proposal 时，应说明预测数据更新时间和关键假设。
- 用户目标必须先经过 LLM 解析和用户确认；MPC 不能直接消费自然语言。
- 专业固定参数，例如电池容量、PCS 额定功率、并网容量和 tariff，必须来自数据库或专业配置，不能由 MPC 或 Agent 临时编造。

### MVP 阶段获取方式

当前仓库可以先使用本地 Excel 作为数据源：

```text
price.xlsx -> price_buy / price_sell
pv.xlsx    -> pv_kw
load.xlsx  -> load_kw
main_pipeline.py defaults -> soc_init / mode / terminal SoC config
```

MVP 后端可以先封装现有 `data_tool.export_input_json()`，让 Agent proposal 接口复用本地样例数据跑通完整链路。

### 真实系统获取方式

生产环境建议拆成以下服务：

| 服务 | 负责输入 |
| --- | --- |
| Site Config Service | 电池容量、PCS 功率、并网容量、默认 SoC 上下限 |
| Telemetry Service | 当前 SoC、实时功率、设备状态、告警 |
| Forecast Service | 负荷预测、PV 预测、天气影响后的时间序列 |
| Tariff Service | 买电价格、售电价格、需求电费规则 |
| Strategy Service | 当前策略、页面草稿、历史策略版本 |
| Audit Service | 输入版本、proposal、MPC 输出摘要、用户确认记录 |

Agent 后端不应直接从设备裸接口拼业务逻辑，最好通过这些服务拿到已经清洗过、有版本号的数据。

## Agent 参数映射

为了和策略配置页面保持一致，建议 Agent 后端先建立一个独立的 `MpcConfig`，再映射到控制器参数。

```json
{
  "mode": "peak_shaving",
  "soc_init": 0.5,
  "target_terminal_soc": 0.6,
  "terminal_soc_hard_min_ratio": 0.98,
  "grid_import_cap_kw": 120,
  "grid_export_cap_kw": 40,
  "soc_min_pct": 20,
  "max_discharge_pct": 85,
  "control_window": {
    "start": "18:00",
    "end": "22:00",
    "days": ["mon", "tue", "wed", "thu", "fri"]
  }
}
```

当前可直接映射：

| Agent 字段 | MPC 参数 |
| --- | --- |
| `mode` | `mode` |
| `soc_init` | `soc_init` |
| `target_terminal_soc` | `target_terminal_soc` |
| `terminal_soc_hard_min_ratio` | `terminal_soc_hard_min_ratio` |
| `grid_import_cap_kw` | `p_grid_buy_max_kw` |
| `grid_export_cap_kw` | `p_grid_sell_max_kw` |

映射前必须区分字段来源：

| 字段来源 | 示例 | 是否可进入 MPC |
| --- | --- | --- |
| 数据库/遥测 | SoC、PCS 状态、实时功率 | 可以，但必须校验新鲜度 |
| 专业配置 | 电池容量、PCS 上限、并网容量、tariff | 可以，必须记录版本 |
| 用户草稿 | grid cap、控制窗口、目标 SoC | 可以，但只能收紧专业配置边界 |
| LLM 推测 | “可能是 100kWh” 这类猜测 | 不可以 |

用户输入的 grid cap 不能超过专业配置或合同限制；用户输入的 SoC 目标不能突破安全 SoC 范围。

需要后续改造后完整接入：

| Agent 字段 | 建议控制器改造 |
| --- | --- |
| `soc_min_pct` | 将 `MPCParams.soc_min` 暴露为 JSON 参数，并支持 proposal 级覆盖 |
| `max_discharge_pct` | 明确业务含义后映射到 `soc_min`、`soc_max` 或放电功率约束 |
| `control_window` | 支持分时权重、分时需求约束或只在窗口内启用削峰目标 |
| `battery_health_priority` | 映射到 `w_degradation`、`target_terminal_soc` 和动作平滑权重 |

## 后续推荐改造方向

为了更好支持 Strategy Agent，MPC 控制器建议按以下方向演进：

1. 增加统一配置 schema：将当前散落在函数参数中的 MPC 参数封装成 `MpcRunConfig`。
2. 增加 run workspace：每次运行使用独立目录，避免覆盖 `data/processed`。
3. 暴露 SoC 约束：支持从 Agent 传入 `soc_min`、`soc_max`、`target_terminal_soc`。
4. 支持分时策略：根据 `control_window` 调整需求费用权重、购电上限或削峰目标。
5. 增加 scenario compare：同一次 proposal 自动运行 baseline、current strategy、proposed strategy 三组结果。
6. 增加结构化 KPI：除图片外，返回 JSON 格式的成本、峰值、光伏自用率、SoC 风险、约束命中次数。
7. 增加错误分级：区分数据缺失、校验失败、求解失败、策略不可行和图表生成失败。
8. 增加测试集：为数据读取、输入校验、MPC 求解、输出校验和 KPI 计算建立最小回归测试。

## 建议执行流程

后端 Agent 调用 MPC 时建议使用以下流程：

```text
POST /sites/{siteId}/strategy/proposals
  |
  |-- create run_id
  |-- collect forecast and page context
  |-- build candidate strategy
  v
MPC run
  |
  |-- write input.json
  |-- validate input.json
  |-- run mpc_tool
  |-- validate output.json
  |-- generate charts and metrics
  v
Proposal package
  |
  |-- proposed changes
  |-- validation result
  |-- impact metrics
  |-- artifacts
  |-- explanation facts
```

任何一步失败都应停止后续步骤，并返回结构化错误：

```json
{
  "status": "failed",
  "stage": "input_validation",
  "errors": [
    "records[25].time must be strictly increasing."
  ]
}
```

## 本地运行

在 `MPC控制器主体` 目录下运行：

```bash
python main_pipeline.py
```

成功后会生成或更新：

```text
data/processed/input.json
data/processed/output.json
data/processed/output.xlsx
data/processed/output_aligned_input_30s.xlsx
data/processed/output_upper_plan_15m.xlsx
data/processed/plots/*.png
data/processed/plots/summary_comparison.csv
```

## 当前实现效果

基于当前仓库中的示例数据，pipeline 可以完成从 Excel 输入到 MPC 输出、图表和 KPI 汇总的闭环。

当前示例结果摘要：

| 指标 | 无电池基线 | MPC 结果 |
| --- | ---: | ---: |
| 总成本 | 2470.89 | 2068.26 |
| 能量费用 | 155.89 | 143.03 |
| 需求费用 | 2315.00 | 1921.79 |
| 电池退化成本 | 0.00 | 3.44 |
| 购电峰值 | 231.50 kW | 192.18 kW |
| 节省金额 | 0.00 | 402.64 |
| 节省比例 | 0.00% | 16.30% |

生成图表包括：

- `01_inputs.png`：负荷、光伏和电价输入信号。
- `02_actions_soc.png`：充放电动作、电网功率和 SoC 轨迹。
- `03_grid_buy_compare.png`：无电池和 MPC 购电峰值对比。
- `04_cost_compare.png`：能量费用、需求费用、退化成本和总成本对比。
- `05_promo_onepage.png`：一页式综合效果图。

最终对 Agent 和前端的效果是：

- Agent 可以展示“为什么推荐这个策略”。
- 前端可以展示 Before / After 预测曲线和指标。
- 用户可以在确认前看到功率、SoC、成本和风险变化。
- 保存前可以再次调用校验，确保草稿没有越限或不可行。

## 设计原则

- 控制器只负责计算和校验，不负责业务确认和保存。
- Agent 只能基于控制器结果生成草案，不直接绕过用户确认。
- JSON 是唯一跨模块接口。
- pipeline 必须顺序执行，不能跳过 validator。
- legacy 控制器保持稳定，新能力优先加在 adapter、tools 和 schema 层。
