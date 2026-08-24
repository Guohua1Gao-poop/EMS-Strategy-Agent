# MpcInputBuilder 设计说明

`MpcInputBuilder` 是 Strategy Agent 后端中的输入编排组件。它不负责 MPC 求解，也不直接保存策略；它负责把站点设备状态、预测数据、电价、站点配置和页面草稿统一收集、清洗、对齐、校验，并打包成 MPC 可以稳定消费的输入。

一句话定位：

```text
MpcInputBuilder = industrial data context -> input.json + MpcConfig + quality report
```

## 设计目标

在工业应用阶段，MPC 不能直接读取零散设备、Excel 或未校验 API。成熟做法是在 MPC 前面增加输入构建层，确保每次求解使用的数据都是：

- 来源清楚的。
- 时间对齐的。
- 单位统一的。
- 带版本号的。
- 带质量标记的。
- 可审计和可回放的。
- 能降级处理异常的。

`MpcInputBuilder` 的目标是让 Agent 和 MPC 都不用关心底层数据来自 BMS、PCS、SCADA、预测服务还是本地 Excel，而是统一得到一个标准输入包。

### 当前建设方向

| 项目 | 说明 |
| --- | --- |
| 文档目标 | 说明 MpcInputBuilder 如何把预测、遥测、站点配置和用户草稿治理成 MPC 标准输入包 |
| 核心需求 | 所有输入必须来源明确、可校验、可回放；缺失或 fallback 必须进入 `quality_report`，不能编造参数 |
| 实施方向 | 先接 ForecastService 输出生成 `input.json`，再接站点配置、实时遥测、策略草稿、验证器和 MPC Runner |
| 最终效果 | 每次 proposal 生成独立 `input.json`、`mpc_config.json`、`quality_report.json`、`source_manifest.json`，并可被 MPC 稳定消费 |

## 功能边界

### 负责的事情

- 接收 Agent proposal 请求中的 `site_id`、预测窗口、页面草稿和用户目标。
- 读取站点静态配置，例如电池容量、PCS 功率、并网容量。
- 读取实时设备快照，例如 SoC、设备状态、告警、实时功率。
- 读取负荷预测、光伏预测、电价预测。
- 合并、重采样、补齐时间序列。
- 统一时区、单位和字段命名。
- 检查数据新鲜度、缺失率、越界值和来源版本。
- 生成 legacy MPC 可用的 `input.json`。
- 生成 Agent / MPC adapter 可用的 `MpcConfig`。
- 生成 `quality_report`、`warnings`、`source_versions`。
- 将所有输入包写入 run workspace，便于审计和回放。

### 不负责的事情

- 不执行 MPC 求解。
- 不生成最终策略解释。
- 不写入页面表单。
- 不保存或下发策略。
- 不直接控制设备。
- 不绕过用户确认。

## 总体架构

```text
Strategy Agent API
  |
  |-- site_id
  |-- user objective
  |-- current form state
  |-- forecast horizon
  v
MpcInputBuilder
  |
  |-- Source Adapters
  |     |-- SiteConfigAdapter
  |     |-- TelemetryAdapter
  |     |-- ForecastAdapter
  |     |-- TariffAdapter
  |     |-- StrategyDraftAdapter
  |     |-- ExcelSourceAdapter for MVP
  |
  |-- Normalization
  |     |-- TimezoneNormalizer
  |     |-- UnitNormalizer
  |     |-- TimeSeriesAligner
  |     |-- Resampler
  |
  |-- Validation
  |     |-- SchemaValidator
  |     |-- FreshnessValidator
  |     |-- RangeValidator
  |     |-- CompletenessValidator
  |     |-- ConstraintValidator
  |
  |-- Assembly
  |     |-- InputJsonBuilder
  |     |-- MpcConfigBuilder
  |     |-- QualityReportBuilder
  |     |-- ProvenanceBuilder
  v
MpcInputPackage
  |
  |-- input.json
  |-- mpc_config.json
  |-- quality_report.json
  |-- source_manifest.json
```

## 推荐目录结构

后续实现时建议在 Agent 后端中按下面结构扩展：

```text
Agent/
  mpc_input_builder/
    README.md
    __init__.py
    builder.py
    models.py
    adapters/
      __init__.py
      excel_source_adapter.py
      site_config_adapter.py
      telemetry_adapter.py
      forecast_adapter.py
      tariff_adapter.py
      strategy_draft_adapter.py
    normalizers/
      __init__.py
      timezone_normalizer.py
      unit_normalizer.py
      time_series_aligner.py
    validators/
      __init__.py
      schema_validator.py
      freshness_validator.py
      range_validator.py
      completeness_validator.py
      constraint_validator.py
    assemblers/
      __init__.py
      input_json_builder.py
      mpc_config_builder.py
      quality_report_builder.py
      provenance_builder.py
```

MVP 阶段可以先不创建所有文件，但 README 的设计边界应保持不变。

## 输入来源

### 输入真实性和责任边界

`MpcInputBuilder` 不能编造参数。所有输入只能来自三类可信来源：

1. 数据库或服务直接读取，例如 ForecastService、TDengine、MySQL。
2. 专业人员提前配置，例如电池容量、PCS 额定功率、并网容量、tariff。
3. 用户当前策略草稿，例如控制窗口、用户希望的 grid cap、风险偏好。

如果某个字段既不能从数据库获取，也没有专业配置或用户输入，Builder 必须把它写入 `quality_report.warnings` 或 `quality_report.errors`，不得静默填入看似真实的默认值。

| 数据类型 | 示例 | 来源策略 | 是否允许普通用户输入 |
| --- | --- | --- | --- |
| 数据库直取 | SoC、PCS 状态、电网功率、PV 实时功率、告警 | `TelemetryAdapter` 从 TDengine / MySQL 获取 | 否 |
| 预测服务输出 | `load_kw`、`pv_kw`、`price_buy`、`price_sell` | `ForecastAdapter` 调用 ForecastService | 否 |
| 专业固定配置 | 电池容量、PV 容量、PCS 额定功率、并网容量 | Site Settings / Commissioning / 专业配置文件 | 否 |
| 外部规则配置 | tariff、电价、合同规则、需求电费规则 | Tariff settings / 财务或运维配置 | 仅授权角色 |
| 用户策略输入 | `mode`、控制窗口、用户 cap、备用电量偏好 | 当前页面表单或 Agent 确认后的 intent | 是，但必须校验 |

用户只能输入策略目标和比设备能力更保守的约束，不能扩大设备真实能力。例如用户可以把 `grid_import_cap_kw` 设得比合同上限更低，但不能超过合同上限。

### 与 LLM 意图确认的关系

`MpcInputBuilder` 只能消费已经被用户确认的 `ProposalIntent`。用户自然语言必须先经过 Agent LLM 解析，并让用户确认目标理解。

```text
user message
  |
  v
LLM Intent Parser
  |
  |-- needs_clarification
  |-- needs_user_confirmation
  v
confirmed ProposalIntent
  |
  v
MpcInputBuilder
```

如果 intent 未确认，Builder 不应创建 run workspace，不应调用 ForecastService，也不应生成 `input.json`。

确认后的 `ProposalIntent` 应包含：

| 字段 | 说明 |
| --- | --- |
| `intent_id` | 用户目标理解版本 |
| `mode` | `profit`、`peak_shaving`、`balanced`、`lifetime` |
| `control_window` | 用户确认后的控制时间窗口 |
| `battery_preference` | 例如 `conservative`、`normal`、`aggressive` |
| `risk_preference` | 用户接受的风险倾向 |
| `assumptions` | LLM 对用户目标的解释假设 |
| `confirmed_at` | 用户确认目标的时间 |

Builder 应把 `intent_id` 和 `assumptions` 写入 `source_manifest.json`，便于后续审计和回放。

### 请求输入

由 Agent API 或前端传入：

| 字段 | 说明 |
| --- | --- |
| `site_id` | 站点 ID |
| `run_id` | 本次 proposal / MPC 试算 ID，可由后端生成 |
| `horizon_hours` | 预测窗口，例如 24h 或 48h |
| `resolution_seconds` | 输出时间粒度，例如 30s |
| `user_objective` | 用户自然语言目标 |
| `page_form_state` | 当前页面策略表单值 |
| `draft_id` | 可选，已有草稿 ID |
| `forecast_version` | 可选，指定预测版本 |
| `intent_id` | 已确认的用户目标理解 ID |
| `confirmed_intent` | 已确认的结构化目标和假设 |

### 站点配置输入

来自 `SiteConfigService` 或本地配置：

| 字段 | 用途 |
| --- | --- |
| `battery_capacity_kwh` | MPC 电池容量参数 |
| `p_ch_max_kw` | 最大充电功率 |
| `p_dis_max_kw` | 最大放电功率 |
| `grid_import_limit_kw` | 并网或合同购电上限 |
| `grid_export_limit_kw` | 并网反送上限 |
| `soc_min_default` | 默认 SoC 下限 |
| `soc_max_default` | 默认 SoC 上限 |
| `timezone` | 站点时区 |

这些字段属于专业配置。若数据库没有对应字段，应由工程师或管理员在站点配置中补齐。Builder 不能自行生成真实容量、额定功率或合同容量。

### 实时遥测输入

来自 BMS、PCS、电表、SCADA 或 Telemetry Service：

| 字段 | 用途 |
| --- | --- |
| `soc` | 运行初始 SoC |
| `soc_timestamp` | 判断 SoC 是否新鲜 |
| `battery_available` | 判断是否允许运行电池优化 |
| `pcs_available` | 判断 PCS 是否可用 |
| `current_grid_kw` | 可选，用于预测校正或展示 |
| `alarms` | 判断是否需要降级或阻止建议 |
| `p_ch_available_kw` | 实时可用充电功率 |
| `p_dis_available_kw` | 实时可用放电功率 |

这些字段只能来自设备遥测或受信任的遥测服务。前端不能让用户手填 SoC、PCS 状态或告警来替代真实数据。

### 预测输入

来自 Forecast Service：

| 字段 | 用途 |
| --- | --- |
| `load_forecast_kw` | 生成 `input.json.records[].load_kw` |
| `pv_forecast_kw` | 生成 `input.json.records[].pv_kw` |
| `forecast_generated_at` | 预测更新时间 |
| `forecast_version` | 审计和回放 |
| `confidence` | 可选，用于风险评分 |

### 电价输入

来自 Tariff Service：

| 字段 | 用途 |
| --- | --- |
| `price_buy` | 生成 `input.json.records[].price_buy` |
| `price_sell` | 生成 `input.json.records[].price_sell` |
| `demand_charge_rate` | 需求费用计算 |
| `tariff_version` | 审计和回放 |
| `dr_event` | 可选，需求响应事件 |

### 策略输入

来自当前页面、Strategy Service 或 Agent proposal：

| 字段 | 用途 |
| --- | --- |
| `mode` | MPC 优化目标，如 `profit`、`peak_shaving` |
| `grid_import_cap_kw` | 用户希望限制的购电上限 |
| `grid_export_cap_kw` | 用户希望限制的售电上限 |
| `reserve_minimum_pct` | 备用电量下限 |
| `maximum_discharge_pct` | 最大放电深度 |
| `control_window` | 削峰或重点控制窗口 |
| `target_terminal_soc` | 末端 SoC 目标 |

这些字段可以由用户或 Agent 草稿提供，但必须经过 `ConstraintValidator`。用户输入只能收紧专业配置给出的安全边界，不能扩大设备能力。

### 缺失输入返回给前端

当 Builder 在 precheck 或 build 阶段发现缺失项时，应返回结构化 `missing_inputs`，供前端决定展示输入框、跳转配置页还是提示设备数据异常。

```json
{
  "status": "missing_required_inputs",
  "missing_inputs": [
    {
      "field": "battery_capacity_kwh",
      "category": "professional_config",
      "required_for": "mpc_config",
      "source_policy": "site_settings_only",
      "editable_by": ["engineer", "admin"],
      "ui_action": "open_site_commissioning",
      "reason": "Battery capacity must come from asset configuration."
    },
    {
      "field": "soc_init",
      "category": "realtime_telemetry",
      "required_for": "mpc_config",
      "source_policy": "database_only",
      "editable_by": [],
      "ui_action": "check_telemetry_connection",
      "reason": "Latest BMS SoC is missing or stale."
    }
  ]
}
```

| `category` | 前端动作 |
| --- | --- |
| `professional_config` | 跳转 Site Settings / Commissioning，不给普通用户手填 |
| `realtime_telemetry` | 显示 Device status，允许刷新或联系运维 |
| `external_rule` | 跳转 Tariff settings 或配置导入 |
| `user_strategy_input` | 在当前策略表单或 Agent 对话中补充 |
| `fallback_available` | 允许继续试算，但必须展示低置信度和 warning |

## 输出结果

`MpcInputBuilder` 应输出一个完整的 `MpcInputPackage`，包含三层结果：

1. 给 legacy MPC 的 `input.json`。
2. 给 MPC adapter 的 `mpc_config.json`。
3. 给 Agent 展示和审计使用的质量报告和来源清单。

### `MpcInputPackage`

```json
{
  "run_id": "mpc_run_20260602_001",
  "site_id": "wulumuqi_001",
  "generated_at": "2026-06-02T16:30:00+08:00",
  "timezone": "Asia/Shanghai",
  "horizon_hours": 24,
  "resolution_seconds": 30,
  "input_json_path": "Agent/var/runs/mpc_run_20260602_001/input.json",
  "mpc_config_path": "Agent/var/runs/mpc_run_20260602_001/mpc_config.json",
  "quality_report_path": "Agent/var/runs/mpc_run_20260602_001/quality_report.json",
  "status": "ready",
  "warnings": [
    "PV forecast confidence is medium for 18:00-22:00."
  ]
}
```

### `input.json`

```json
{
  "records": [
    {
      "time": "2026-06-02T16:30:00+08:00",
      "price_buy": 0.13,
      "price_sell": 0.08,
      "pv_kw": 120.5,
      "load_kw": 180.2
    }
  ]
}
```

### `mpc_config.json`

```json
{
  "mode": "peak_shaving",
  "soc_init": 0.52,
  "target_terminal_soc": 0.6,
  "terminal_soc_hard_min_ratio": 0.98,
  "p_ch_max_kw": 50,
  "p_dis_max_kw": 50,
  "p_grid_buy_max_kw": 120,
  "p_grid_sell_max_kw": 40,
  "control_window": {
    "start": "18:00",
    "end": "22:00",
    "days": ["mon", "tue", "wed", "thu", "fri"]
  }
}
```

### `quality_report.json`

```json
{
  "status": "pass",
  "records_count": 2880,
  "missing_rate": {
    "load_kw": 0.0,
    "pv_kw": 0.0,
    "price_buy": 0.0,
    "price_sell": 0.0
  },
  "freshness": {
    "soc_age_seconds": 15,
    "forecast_age_seconds": 420
  },
  "source_versions": {
    "load_forecast": "load_v20260602_1600",
    "pv_forecast": "pv_v20260602_1600",
    "tariff": "tariff_2026_summer_v3",
    "site_config": "site_config_v18"
  },
  "warnings": []
}
```

## 核心处理流程

```text
build(site_id, page_form_state, user_objective)
  |
  |-- 1. create run workspace
  |-- 2. load site config
  |-- 3. load telemetry snapshot
  |-- 4. load load forecast
  |-- 5. load PV forecast
  |-- 6. load tariff forecast
  |-- 7. load current strategy / draft
  |-- 8. normalize timezone and units
  |-- 9. align and resample time series
  |-- 10. resolve constraints
  |-- 11. validate schema and data quality
  |-- 12. write input.json
  |-- 13. write mpc_config.json
  |-- 14. write quality_report.json
  |-- 15. return MpcInputPackage
```

## 适配器设计

每个数据来源都应该实现相同风格的 adapter 接口。这样 MVP 可以读 Excel，生产环境可以换成 API，而 `MpcInputBuilder` 主流程不需要改。

```python
class SourceAdapter:
    def fetch(self, request: BuildRequest) -> SourceResult:
        ...
```

推荐返回结构：

```json
{
  "source": "forecast_service",
  "version": "pv_v20260602_1600",
  "generated_at": "2026-06-02T16:00:00+08:00",
  "status": "ok",
  "records": [],
  "warnings": []
}
```

## 数据校验规则

`MpcInputBuilder` 至少应包含以下校验：

| 校验类型 | 规则 |
| --- | --- |
| Schema 校验 | 必填字段存在，类型正确 |
| 时间校验 | 时间戳递增，时区一致，预测窗口完整 |
| 新鲜度校验 | SoC、设备状态、预测版本不能过旧 |
| 缺失率校验 | 任一核心字段缺失率超过阈值时阻止运行 |
| 单位校验 | W / kW、百分比 / pu、时间粒度统一 |
| 范围校验 | SoC 在 0-1，功率非负，电价合理 |
| 约束校验 | 用户草案不得超过设备能力和并网限制 |
| 一致性校验 | `grid cap` 不得大于站点合同容量，SoC 策略不得互相冲突 |

建议将校验分为三种结果：

| 结果 | 说明 | 后续动作 |
| --- | --- | --- |
| `pass` | 可运行 | 继续调用 MPC |
| `warning` | 可运行但要提示 | Agent 展示风险和假设 |
| `fail` | 不可运行 | 停止 proposal 或要求用户/系统补数据 |

## 降级策略

工业场景必须设计 fallback，不能在数据异常时静默生成激进策略。

| 异常 | 建议处理 |
| --- | --- |
| SoC 过旧 | 阻止自动建议，要求刷新遥测 |
| 负荷预测缺失 | 使用最近有效预测或历史基线，但标记 warning |
| PV 预测缺失 | 使用保守 PV 预测，避免过度依赖光伏 |
| 电价缺失 | 使用默认 tariff 或只运行安全策略，不做收益承诺 |
| 设备告警 | 禁止自动应用，Agent 只解释风险 |
| PCS 不可用 | 返回不可运行，不调用 MPC |
| 用户 cap 超过设备限制 | 自动裁剪到安全上限或返回 validation warning |

## 与现有仓库的关系

当前 `MPC控制器主体/tools/data_tool.py` 已经能从 Excel 生成标准 `input.json`。在 MVP 阶段，`MpcInputBuilder` 可以先复用它：

```text
ExcelSourceAdapter
  |
  |-- price.xlsx
  |-- pv.xlsx
  |-- load.xlsx
  v
data_tool.export_input_json()
  |
  v
input.json
```

生产阶段则替换为服务 adapter：

```text
TelemetryAdapter + ForecastAdapter + TariffAdapter + SiteConfigAdapter
  |
  v
MpcInputBuilder
  |
  v
input.json + mpc_config.json + quality_report.json
```

这样可以保持 MPC pipeline 不变，同时逐步从样例数据过渡到真实工业数据。

## 最终实现效果

完成后，Agent 生成策略 proposal 时应获得如下效果：

1. 用户输入目标，例如“今晚 18:00-22:00 帮我削峰”。
2. Agent 调用 `MpcInputBuilder`。
3. Builder 自动读取站点配置、最新 SoC、预测负荷、PV、电价和页面草稿。
4. Builder 输出标准 `input.json`、`mpc_config.json`、`quality_report.json`。
5. MPC Runner 按 pipeline 执行求解。
6. Agent 根据 MPC 输出展示 proposed changes、reason、impact、risk、next suggestion。
7. 用户确认后只写入 draft。
8. 最终保存前可以复用同一 input package 做审计和回放。

前端最终能展示：

- Forecast updated time。
- Data quality status。
- SoC snapshot time。
- Proposed changes。
- Before / After peak import。
- Before / After total cost。
- Risk level。
- Validation warnings。

后端最终能保证：

- 同一次 proposal 的输入可追踪。
- 同一次 MPC 结果可复现。
- 每个字段来源明确。
- 数据缺失和设备异常不会被静默吞掉。
- Agent 不会凭空生成无法被 MPC 验证的策略。

## 分阶段实施步骤、测试和验收效果

当前 `ForecastService` 已经可以稳定输出 `ForecastPackage`，并且 `ForecastAdapter` 已经能够把预测字段映射为 `load_kw`、`pv_kw`、`price_buy`、`price_sell`。因此 `MpcInputBuilder` 的实施重点应从“预测接入”转向“输入治理、配置装配、校验、写盘和 MPC 闭环”。

### 当前已具备的前置条件

| 能力 | 当前状态 | 对 Builder 的意义 |
| --- | --- | --- |
| ForecastService | 已能输出 `forecast_package.json` | Builder 可以直接消费预测结果，不需要自己实现预测逻辑 |
| ForecastAdapter | 已能把预测转成 `load_kw`、`pv_kw`、`price_buy`、`price_sell` | 可以优先实现 `input.json` 生成 |
| MPC 标准输入 | `MPC控制器主体/tools/data_tool.py` 和 validator 已定义标准 records | Builder 输出格式有明确验收标准 |
| Run workspace 目标 | README 已定义 `Agent/var/runs/{run_id}/` | 后续所有输入包应可审计、可回放 |

### 完整满足 README 的后续补充计划

当前代码只完成了 ForecastService 接入的前置能力：`ForecastAdapter` 可以读取预测并完成字段映射。要完全满足本文档中“输入真实性、用户意图确认、输入治理、MPC 配置装配、质量校验、写盘回放和 MPC 闭环”的要求，后续按下面顺序补齐。

#### 阶段 0：锁定当前 ForecastAdapter 合同

| 补充项 | 具体工作 | 验收方式 |
| --- | --- | --- |
| ForecastAdapter contract test | 固定 ForecastService 输出，验证 Builder 接收到 `time/load_kw/pv_kw/price_buy/price_sell/confidence` | 24h/900s records 数为 96，字段全量存在 |
| 预测 warning 透传 | ForecastService 的 `quality_report.warnings/errors` 必须进入 Builder `SourceResult` | fallback 预测时 Builder 能看到 warning |
| source_versions 透传 | `forecast_id`、load/PV/tariff/telemetry/site_config 来源进入 metadata 或 source manifest | 后续 `quality_report.json` 可追溯预测来源 |

该阶段不生成 `input.json`，只保证预测数据接入合同稳定。

#### 阶段 1：加入 confirmed intent 门控和 precheck

本文档要求：Builder 只能消费已经被用户确认的 `ProposalIntent`。因此正式 build 前必须先做 precheck。

| 补充项 | 具体工作 | 验收方式 |
| --- | --- | --- |
| 扩展 `BuildRequest` | 增加 `intent_id`、`confirmed_intent`、`confirmed_at`、`usage_mode`、`allow_fallback` | 未传 intent 时可以 preview，但不能 proposal build |
| 实现 `BuildPrecheck` | 检查 site_id、run_id、confirmed intent、horizon、resolution、page_form_state | 缺少必填项时返回结构化错误 |
| 实现 `missing_inputs` | 对专业配置、实时遥测、外部规则、用户策略输入分别返回缺失项 | 前端能知道跳转配置页、刷新设备或让用户补充 |
| 区分 preview/proposal | `usage_mode=preview` 可只读预测；`usage_mode=proposal` 必须带 confirmed intent | 未确认 intent 时不创建 run workspace，不调用 ForecastService |

阶段 1 验收标准：

```json
{
  "status": "missing_required_inputs",
  "missing_inputs": [
    {
      "field": "confirmed_intent",
      "category": "user_strategy_input",
      "ui_action": "confirm_intent"
    }
  ]
}
```

#### 阶段 2：生成标准 `input.json`

| 补充项 | 具体工作 | 验收方式 |
| --- | --- | --- |
| 补齐数据模型 | 增加 `MpcInputPackage`、`QualityReport`、`SourceManifest`、`InputRecord` | 可 JSON 序列化，路径字段完整 |
| 实现 `InputJsonBuilder` | 把 ForecastAdapter records 写成 `input.json.records[]` | 字段名与 MPC validator 一致 |
| 实现 `TimeSeriesAligner` | 校验时间递增、时区一致、窗口完整 | 重复时间、乱序、窗口不足会 fail |
| 实现 `Resampler` | 支持 900s -> 30s 上采样，先用阶梯保持或线性插值策略 | 24h/30s 输出 2880 条，无空值 |
| 实现 `WorkspaceWriter` | 创建 `Agent/var/runs/{run_id}/`，写入 `input.json` | 文件存在且可被 JSON 解析 |

阶段 2 验收标准：

```text
Agent/var/runs/{run_id}/
  input.json
  source_manifest.json
```

`input.json.records[]` 必须全部包含：

```text
time, price_buy, price_sell, pv_kw, load_kw
```

#### 阶段 3：装配真实 `mpc_config.json`

Builder 不能编造设备能力。所有设备容量、PCS 功率、并网容量和默认 SoC 边界必须来自专业配置、数据库或明确 demo 配置。

| 补充项 | 具体工作 | 验收方式 |
| --- | --- | --- |
| 实现 `SiteConfigAdapter` | 读取电池容量、PCS 功率、并网容量、默认 SoC 上下限、timezone | 缺专业配置时进入 `missing_inputs` 或 `quality_report.errors` |
| 实现 `TelemetryAdapter` | 读取最新 SoC、PCS 可用状态、实时功率、告警 | SoC 过旧 warning/fail；PCS 不可用 fail |
| 实现 `StrategyDraftAdapter` | 合并 page_form_state、confirmed intent、当前策略草稿 | mode、control_window、grid cap 来源清楚 |
| 实现 `MpcConfigBuilder` | 生成 `mode/soc_init/target_terminal_soc/p_ch_max_kw/p_dis_max_kw/p_grid_*` | 用户 cap 只能收紧设备边界，不能扩大能力 |
| 写入 `mpc_config.json` | 与 `input.json` 写入同一 run workspace | source manifest 记录每个配置字段来源 |

阶段 3 验收标准：

```text
Agent/var/runs/{run_id}/
  input.json
  mpc_config.json
  source_manifest.json
```

`mpc_config.json` 至少包含：

```text
mode
soc_init
target_terminal_soc
terminal_soc_hard_min_ratio
p_ch_max_kw
p_dis_max_kw
p_grid_buy_max_kw
p_grid_sell_max_kw
control_window
```

#### 阶段 4：完善质量报告和安全校验

| 补充项 | 具体工作 | 验收方式 |
| --- | --- | --- |
| `SchemaValidator` | 校验 `input.json`、`mpc_config.json` 必填字段和类型 | 缺字段 fail |
| `FreshnessValidator` | 校验 SoC、PCS、forecast generated_at、tariff 版本新鲜度 | 旧 SoC 或旧 forecast warning/fail |
| `RangeValidator` | 校验 SoC 0-1、功率非负、电价合理 | 非法值 fail |
| `CompletenessValidator` | 统计核心字段缺失率 | 缺失率超过阈值 fail |
| `ConstraintValidator` | 校验用户 cap、SoC 策略、设备能力、并网限制一致性 | cap 超设备能力裁剪并 warning，或 fail |
| `QualityReportBuilder` | 汇总 ForecastService warnings、Builder warnings、missing_inputs、source_versions | 前端可展示 Data quality、风险和假设 |

阶段 4 验收标准：

| 场景 | 期望 |
| --- | --- |
| ForecastService fallback 但字段完整 | `warning`，允许 preview 或人工确认试算 |
| 缺专业站点配置 | `missing_required_inputs` 或 `fail` |
| SoC 缺失或过旧 | `warning/fail`，取决于是否只做 preview |
| PCS 不可用 | `fail`，不调用 MPC |
| 核心预测字段缺失 | `fail` |
| 用户 cap 超过设备能力 | 裁剪并 warning，或 fail |

#### 阶段 5：写盘、回放和审计

| 补充项 | 具体工作 | 验收方式 |
| --- | --- | --- |
| `ProvenanceBuilder` | 为 forecast、telemetry、site_config、strategy_draft、confirmed_intent 记录来源 | `source_manifest.json` 可解释每个字段来源 |
| `QualityReportBuilder` 写盘 | 生成 `quality_report.json` | warnings/errors/missing_inputs/source_versions 齐全 |
| `MpcInputPackage` | 返回 run_id、路径、status、warnings、records_count | Agent API 可直接返回前端 |
| 回放入口 | 支持通过 run_id 重新读取 input package | 同一 run_id 可复现同一输入 |

阶段 5 验收标准：

```text
Agent/var/runs/{run_id}/
  input.json
  mpc_config.json
  quality_report.json
  source_manifest.json
```

#### 阶段 6：接入 MPC validator 和 MPC Runner

| 补充项 | 具体工作 | 验收方式 |
| --- | --- | --- |
| 输入 validator adapter | 调用 `MPC控制器主体/tools/validator_tool.py` 校验 Builder 输出的 `input.json` | Builder 生成的 input 通过 legacy validator |
| MPC Runner adapter | 使用 run workspace 中的 `input.json` 和 `mpc_config.json` 调用 MPC | 成功生成 `output.json` |
| 输出 validator adapter | 调用 MPC 输出校验 | 输出 schema 合格 |
| 结构化结果 | 提取峰值、成本、SoC、warnings、artifact paths | Agent 可展示 impact/risk/reason 依据 |

阶段 6 验收标准：

```text
MpcInputBuilder.build(request)
  -> input.json
  -> mpc_config.json
  -> quality_report.json
  -> MPC input validator pass
  -> MPC Runner output.json
```

#### 阶段 7：Agent API 集成

| 补充项 | 具体工作 | 验收方式 |
| --- | --- | --- |
| Proposal API 调用 Builder | `POST /sites/{siteId}/strategy/proposals` 中只在 intent confirmed 后调用 Builder | 未确认 intent 不创建 run |
| Validate API 复核 | `POST /sites/{siteId}/strategy/validate` 复用同一 Builder validators | Save 前可复核 |
| Draft/Save 审计 | draft/save 记录 proposal_id、run_id、forecast_id、intent_id | 用户确认链路可追踪 |
| 前端展示字段 | 返回 forecast update time、SoC snapshot time、quality status、warnings、source_versions | 前端能展示风险和假设 |

阶段 7 完成后，Builder 才算完整满足本文档中的 Agent 接入要求。

### 第一阶段：跑通标准输入包

目标是先不依赖完整云端遥测，也能把 ForecastService 输出转换成 MPC 可消费的输入包。

| 步骤 | 要做什么 | 测试 | 达到的效果 |
| --- | --- | --- | --- |
| 1. 固化数据模型 | 补齐 `BuildRequest`、`MpcInputPackage`、`MpcConfig`、`QualityReport`、`SourceManifest` | 单元测试：默认值、必填字段、JSON 序列化、路径字段 | Builder 有稳定输入输出 schema |
| 2. 做 `ForecastAdapter` 合同测试 | 用固定 `forecast_package.json` 验证字段映射 | Contract test：记录数正确、时间递增、字段包含 `load_kw/pv_kw/price_buy/price_sell` | 预测数据可安全进入 Builder |
| 3. 实现 `InputJsonBuilder` | 把 forecast records 写成 `input.json.records[]` | Golden test：固定 forecast 输入生成稳定 JSON；字段名与 MPC validator 一致 | 生成 legacy MPC 可用 `input.json` |
| 4. 实现时间对齐和重采样 | 支持 15min 预测输出到 15min 或 30s 输入 | 测试 900s -> 30s 上采样、时间严格递增、无空值、窗口完整 | 兼容当前分层 MPC 的 30s 输入需求 |
| 5. 实现基础 `QualityReportBuilder` | 统计 records 数量、缺失率、预测来源、warnings | 单元测试：缺字段、空 records、预测 warning 透传 | 前端可以展示 Data quality 和 forecast warnings |
| 6. 实现 run workspace writer | 写入 `input.json`、`quality_report.json`、`source_manifest.json` | 文件测试：目录存在、文件可解析、路径写入 package | 每次 proposal 输入可审计、可回放 |

第一阶段验收标准：

```text
Agent/var/runs/{run_id}/
  input.json
  quality_report.json
  source_manifest.json
```

其中 `input.json.records[]` 必须全部包含：

```text
time, price_buy, price_sell, pv_kw, load_kw
```

### 第二阶段：装配 MPC 配置

目标是生成 `mpc_config.json`，让页面策略、站点能力和实时状态能进入 MPC 参数层。

| 步骤 | 要做什么 | 测试 | 达到的效果 |
| --- | --- | --- | --- |
| 7. 实现 `SiteConfigAdapter` | 读取站点时区、PCS 功率、并网容量、默认 SoC 边界；MVP 只能使用显式 demo/professional config，不能静默编造真实能力 | 单元测试：缺配置返回 missing_inputs；集成测试：真实站点返回 timezone、PCS/grid 限制 | Builder 能生成设备和并网约束 |
| 8. 实现 `TelemetryAdapter` | 读取最新 SoC、PCS 状态、实时功率、告警 | 新鲜度测试：新数据 pass、旧数据 warning/fail；PCS 不可用测试 | `soc_init` 不再依赖默认值，能识别设备风险 |
| 9. 实现 `StrategyDraftAdapter` | 合并页面 `page_form_state`、用户目标和当前策略 | 字段映射测试：`mode`、`grid_import_cap_kw`、`grid_export_cap_kw`、`target_terminal_soc` | 用户草稿能进入 `mpc_config.json` |
| 10. 实现 `MpcConfigBuilder` | 汇总站点配置、遥测、页面草稿，生成 MPC 配置 | 约束测试：用户 cap 超过设备上限时裁剪或 warning；SoC 百分比转 pu | MPC 参数来源清楚，策略不越设备边界 |
| 11. 写入 `mpc_config.json` | 和 `input.json` 写入同一个 run workspace | 文件测试：JSON 可解析，关键字段存在，source manifest 记录配置来源 | Builder 输出完整输入包 |

第二阶段验收标准：

```text
Agent/var/runs/{run_id}/
  input.json
  mpc_config.json
  quality_report.json
  source_manifest.json
```

`mpc_config.json` 至少应包含：

```text
mode
soc_init
target_terminal_soc
terminal_soc_hard_min_ratio
p_ch_max_kw
p_dis_max_kw
p_grid_buy_max_kw
p_grid_sell_max_kw
```

### 第三阶段：输入质量和安全校验

目标是让 Builder 能区分 `pass`、`warning` 和 `fail`，避免异常数据静默进入 MPC。

| 步骤 | 要做什么 | 测试 | 达到的效果 |
| --- | --- | --- | --- |
| 12. 实现 Schema 校验 | 校验 `input.json` 和 `mpc_config.json` 必填字段 | 缺字段测试、类型错误测试 | 不完整输入无法进入 MPC |
| 13. 实现时间校验 | 校验时间递增、时区一致、窗口长度完整 | 时间乱序、重复时间、窗口不足测试 | MPC 输入时间轴稳定 |
| 14. 实现数值范围校验 | 校验功率非负、电价合理、SoC 在 0-1 | 负 PV、负电价、SoC 越界测试 | 明显错误数据被阻止 |
| 15. 实现新鲜度校验 | 校验 SoC、PCS 状态、forecast generated_at | 旧 SoC、旧 forecast、telemetry 缺失测试 | 实时性不足时显式 warning/fail |
| 16. 实现约束一致性校验 | 校验用户 cap 不超过站点和设备限制 | cap 超限、soc_min/soc_max 冲突测试 | 用户草稿不会突破设备边界 |
| 17. 实现降级策略 | 对 fallback forecast、缺天气、缺 telemetry 做分级 | ForecastService warning 透传测试；PCS 不可用 fail 测试 | Agent 能解释风险，不生成激进策略 |

第三阶段验收标准：

| 场景 | 期望结果 |
| --- | --- |
| ForecastService 使用 fallback，但字段完整 | `warning`，允许生成输入包，前端展示假设 |
| SoC 过旧或缺失 | `warning` 或 `fail`，取决于是否允许手动试算 |
| PCS 不可用 | `fail`，不调用 MPC |
| 核心预测字段缺失 | `fail` |
| 用户 cap 超设备能力 | 自动裁剪并 `warning`，或直接 `fail` |

### 第四阶段：主流程和 MPC 闭环

目标是让 `MpcInputBuilder.build()` 成为 Agent proposal 前的标准入口。

| 步骤 | 要做什么 | 测试 | 达到的效果 |
| --- | --- | --- | --- |
| 18. 实现 `MpcInputBuilder.build()` | 串联 adapters、normalizers、builders、validators、writers | 集成测试：给定 site_id 和 page_form_state，完整生成输入包 | Builder MVP 可正式调用 |
| 19. 接入现有 MPC validator | 用 `MPC控制器主体/tools/validator_tool.py` 校验生成的 `input.json` | 端到端输入校验测试 | Builder 输出被 legacy MPC validator 认可 |
| 20. 接入 MPC Runner | 用 Builder 输出的 `input.json` 和 `mpc_config.json` 调用 MPC | 端到端测试：Builder -> input validate -> MPC -> output validate | Agent 可以获得真实 MPC 试算结果 |
| 21. 生成 proposal 可解释事实 | 输出 forecast update time、SoC snapshot time、warnings、source_versions | 响应体测试：前端需要的字段齐全 | Agent 可以展示原因、风险和影响依据 |
| 22. 保留审计和回放入口 | 每次 run_id 可重新读取同一输入包 | 回放测试：同一 input package 重跑结果一致或可解释 | Proposal 和 MPC 结果可追踪 |

第四阶段验收标准：

```text
MpcInputBuilder.build(request)
  -> MpcInputPackage(status="ready" or "warning")
  -> input.json passes validator
  -> MPC Runner can produce output.json
```

### 推荐测试目录

```text
Agent/
  mpc_input_builder/
    tests/
      test_models.py
      test_forecast_adapter_contract.py
      test_input_json_builder.py
      test_time_series_aligner.py
      test_mpc_config_builder.py
      test_quality_report_builder.py
      test_validators.py
      test_workspace_writer.py
      test_builder_integration.py
```

### 最小可用版本建议

最小可用版本不必一次接完所有云端真实数据，但必须做到：

1. 使用 `ForecastAdapter` 读取 ForecastService 输出。
2. 生成标准 `input.json`。
3. 生成基础 `mpc_config.json`。
4. 生成 `quality_report.json` 和 `source_manifest.json`。
5. 写入 `Agent/var/runs/{run_id}/`。
6. `input.json` 通过 MPC 输入 validator。

当前 ForecastService 仍可能输出如下 warning：

```text
Site config uses MVP defaults
Realtime telemetry is unavailable
Load/PV uses fallback assumptions
```

在 Builder 初期，这类情况建议作为 `warning` 继续生成输入包，但必须在 `quality_report.warnings` 和 Agent 前端中明确展示；等真实 `SiteConfigAdapter`、`TelemetryAdapter` 接入后，再把关键实时性问题升级为 `fail`。

## 后续增强

- 增加真实 `TelemetryAdapter`。
- 增加真实 `ForecastAdapter`。
- 增加真实 `TariffAdapter`。
- 支持预测置信度和不确定性。
- 支持多场景输入包：baseline、current strategy、proposed strategy。
- 支持输入包版本回放。
- 支持 rolling MPC，每 5-15 分钟重建输入并重新求解。
- 支持闭环控制前的设备安全联锁检查。

## 设计原则

- Builder 是输入治理层，不是求解器。
- Builder 输出必须可审计、可复现。
- 所有来源必须记录版本和生成时间。
- 所有异常必须显式进入 `quality_report`。
- MVP 可以读 Excel，但架构必须面向服务化接入。
- MPC 仍然只消费标准 JSON 和明确配置参数。
