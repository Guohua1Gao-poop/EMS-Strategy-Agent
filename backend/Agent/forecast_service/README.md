# ForecastService 设计说明

`ForecastService` 是 Strategy Agent 后端中的预测生成与预测治理组件。它不负责 MPC 求解，也不直接生成策略草案；它负责基于站点历史遥测、实时设备状态、天气、电价规则和站点配置，实时生成 `MpcInputBuilder` 可以消费的未来时间序列。

一句话定位：

```text
ForecastService = realtime historian + models + tariff rules -> forecast package
```

## 设计背景

当前系统已经可以从云端数据库读取实时和历史遥测，例如 SoC、PCS 功率、电网功率、PV 功率、设备告警、站点配置和当前策略配置。但目前没有外部预测供应商，也没有现成的负荷预测、光伏预测和电价预测服务。

因此 `ForecastService` 的目标不是等待供应商，而是先建立自研预测层：

- 用实时数据持续校正预测。
- 用历史数据生成负荷和 PV 基线。
- 用本地 tariff 规则生成买电和售电价格。
- 为每次 MPC 试算提供带版本、带质量标记、可审计的预测输入。
- 在预测质量不足时明确降级，而不是静默输出空值或激进策略。

### 当前建设方向

| 项目 | 说明 |
| --- | --- |
| 文档目标 | 说明 ForecastService 如何生成可审计、可回放、带质量标记的预测包 |
| 核心需求 | 能从真实历史/实时数据生成预测；缺数据时只能 fallback 并明确标记，不能伪装成真实预测 |
| 实施方向 | 先以历史基线和 tariff 规则跑通 MVP，再逐步接入云端遥测、天气、PV 物理模型和 ML 模型 |
| 最终效果 | 为 MpcInputBuilder 提供 `load_forecast_kw`、`pv_forecast_kw`、`price_buy`、`price_sell` 以及 `source_versions` 和 `quality_report` |

### 与 Agent 双确认流程的关系

`ForecastService` 不解析用户自然语言，也不决定策略目标。用户目标必须先由 Agent LLM 解析成 `ProposalIntent`，并经过用户确认。确认后，Agent 后端才调用 `ForecastService` 和 `MpcInputBuilder`。

```text
user message
  |
  v
LLM Intent Parser
  |
  v
confirmed ProposalIntent
  |
  v
ForecastService -> MpcInputBuilder -> MPC Runner
```

如果用户目标尚未确认，ForecastService 不应被用于生成正式 proposal 的输入包。可以用于只读预览，但必须标记为 preview，不得进入 MPC proposal 审计链。

### 数据真实性原则

预测服务允许 fallback，但不允许伪造真实数据。

| 数据 | 优先来源 | 缺失时处理 |
| --- | --- | --- |
| 负荷历史 | TDengine 电网/负荷/功率历史，经专业校准 | 使用保守历史基线或默认 profile，并标记 `load_source=proxy_or_default_uncalibrated` |
| PV 历史 | TDengine PV / inverter / pvcon 历史 | 使用保守合成曲线，并降低 PV confidence |
| 实时校正 | TDengine 最新 PV、电网功率、SoC、PCS 状态 | 跳过实时校正，写入 warning |
| 电价 | 专业 tariff 配置或资费系统 | 使用站点默认 tariff；缺失时 warning 或 fail |
| 站点能力 | 专业配置或资产台账 | 不在 ForecastService 中编造，交给 MpcInputBuilder fail 或要求补配置 |

所有 fallback 都必须进入 `quality_report.warnings` 和 `source_versions`。例如 `pv_fallback_synthetic_curve_v1`、`telemetry_snapshot_unavailable`、`site_config_default_v1`。

## 成熟方案参考

结合工业能源预测和成熟 MLOps 系统，推荐采用下面几类成熟做法：

| 成熟做法 | 在本项目中的落地方式 |
| --- | --- |
| Historian + Feature Builder + Forecast Store | 从 TDengine 拉取历史遥测，生成时间、日历、天气、实时偏差等特征，再保存预测版本 |
| Rolling forecast / nowcasting | 每 5-15 分钟重新生成未来 24h/48h 预测，并用最新实时功率修正短期预测 |
| Hybrid model | 负荷使用历史基线 + 机器学习残差校正；PV 使用物理模型 + 历史曲线 + 实时偏差校正 |
| Backtesting | 用历史窗口回测 MAE、RMSE、MAPE，低质量模型降级或标记 warning |
| Model registry | 每个模型保留 `model_name`、`model_version`、训练时间、训练数据窗口和指标 |
| Forecast quality gate | 预测缺失、新鲜度过期、异常越界时输出 `quality_report` 并阻止或降级 MPC |

可参考的成熟工具方向：

- `pvlib`：用于太阳位置、晴空辐照和 PV 物理出力建模。
- `statsmodels`：用于传统统计时间序列模型，如 SARIMAX。
- `scikit-learn`：用于特征工程、回归模型和时间序列交叉验证。
- `MLflow`：用于模型版本、模型注册和指标追踪。

## 功能边界

### 负责的事情

- 接收 `site_id`、预测窗口、时间粒度、预测生成时间。
- 读取历史遥测，例如电网功率、PV 功率、电池功率、SoC、PCS 状态。
- 读取实时遥测快照，用于短期偏差校正和质量检查。
- 读取站点配置，例如时区、PCS 功率上限、PV 是否启用、电表是否启用、并网容量。
- 读取天气预报或本地天气源，用于 PV 和负荷预测增强。
- 读取 tariff plan，生成未来买电价和售电价序列。
- 生成 `load_forecast_kw`、`pv_forecast_kw`、`price_buy`、`price_sell`。
- 对齐、重采样、补齐和裁剪预测时间序列。
- 输出预测版本、生成时间、置信度和质量报告。
- 将预测结果写入 forecast store，支持审计和回放。

### 不负责的事情

- 不执行 MPC 求解。
- 不生成策略 proposal 文案。
- 不写入页面表单。
- 不保存或下发控制策略。
- 不绕过 `MpcInputBuilder` 的输入治理和校验。
- 不在数据缺失时假装预测质量正常。

## 输入来源

### 请求输入

| 字段 | 说明 |
| --- | --- |
| `site_id` | 站点 ID，例如 `HFHYZHEMSV3` |
| `run_id` | 本次 Agent / MPC 试算 ID，可选 |
| `horizon_hours` | 预测窗口，建议 24h 或 48h |
| `resolution_seconds` | 输出粒度，建议先 900s，进入 MPC 前可上采样到 30s |
| `generated_at` | 预测生成时间，默认使用服务当前时间 |
| `timezone` | 站点时区，默认从 `station_info.timezone` 获取 |
| `forecast_profile` | 可选，例如 `mvp_baseline`、`weather_pv`、`ml_v1` |

### 云端历史和实时数据

当前云端数据访问包位于：

```text
E:\项目\ANZC\系统开发\储能系统云端数据访问 - 副本
```

可复用其中的 `agent_data_toolkit`：

| 数据 | 来源 | 用途 |
| --- | --- | --- |
| 站点信息 | MySQL `emscloud.station_info` | 时区、站点在线状态、位置标签 |
| 站点配置 | MySQL `site_configuration`，TDengine `ems_config_base` | PCS 限制、并网容量、PV/电表启用状态 |
| 当前策略 | MySQL `site_optimization_config` | 当前策略和页面草稿的参考 |
| 设备拓扑 | MySQL `device_info`、`device_tree` | 推导 BMS、PCS、PV、Meter 对应时序表 |
| SoC | TDengine `bmu_common_snapshot.soc` | 预测和 MPC 初始状态质量检查 |
| 电池功率 | TDengine `bmu_common_snapshot.total_power` / `battery_total_power` | 负荷反推、设备状态判断 |
| PCS 功率和状态 | TDengine `pcs_snapshot` | 可用性和功率边界 |
| 电网功率 | TDengine `grid_meter_snapshot` / `ems_snapshot` | 负荷代理变量、实时偏差校正 |
| PV 实时功率 | TDengine `pv_snapshot` / `third_pv_snapshot` / `pvcon_snapshot` | PV 预测短期校正 |
| 故障码和告警 | TDengine `fault_code`，MySQL `ems_fault_alarm_snapshot` | 预测质量和运行风险提示 |

注意：语义指标默认可能先命中旧样例表，例如 `client002`。生产实现必须根据 `site_id`、设备拓扑或 `entity_id` 精确选择表。

### 外部或本地增强数据

| 数据 | MVP 方案 | 后续增强 |
| --- | --- | --- |
| 天气 | 可先缺省，用历史 PV 曲线和实时修正 | 接入天气 API，获取云量、温度、辐照、风速 |
| 电价 | 本地 tariff JSON | 接入资费系统、市场电价、PPA 合同 |
| 节假日 | 本地 calendar JSON | 接入地区节假日服务 |
| 模型版本 | 本地文件记录 | 接入 MLflow 或内部模型注册表 |

## 输出结果

`ForecastService` 应输出一个完整的 `ForecastPackage`：

```json
{
  "site_id": "HFHYZHEMSV3",
  "forecast_id": "forecast_HFHYZHEMSV3_20260602_173500",
  "generated_at": "2026-06-02T17:35:00+08:00",
  "timezone": "Asia/Shanghai",
  "horizon_hours": 24,
  "resolution_seconds": 900,
  "records": [
    {
      "time": "2026-06-02T17:45:00+08:00",
      "load_forecast_kw": 120.4,
      "pv_forecast_kw": 32.7,
      "price_buy": 0.13,
      "price_sell": 0.08,
      "confidence": {
        "load": 0.72,
        "pv": 0.68,
        "tariff": 1.0
      }
    }
  ],
  "source_versions": {
    "load_model": "load_baseline_v20260602",
    "pv_model": "pv_historical_nowcast_v20260602",
    "tariff": "tariff_HFHYZHEMSV3_v1",
    "telemetry_snapshot": "tdengine_20260602T093533Z"
  },
  "quality_report": {
    "status": "warning",
    "missing_rate": {
      "load_forecast_kw": 0.0,
      "pv_forecast_kw": 0.0,
      "price_buy": 0.0,
      "price_sell": 0.0
    },
    "freshness": {
      "telemetry_age_seconds": 25,
      "weather_age_seconds": null,
      "forecast_age_seconds": 0
    },
    "warnings": [
      "Weather source is unavailable; PV forecast uses historical curve plus realtime correction."
    ]
  }
}
```

`MpcInputBuilder` 不直接消费所有字段，而是把其中核心字段映射成 MPC 的 `input.json`：

```json
{
  "records": [
    {
      "time": "2026-06-02T17:45:00+08:00",
      "price_buy": 0.13,
      "price_sell": 0.08,
      "pv_kw": 32.7,
      "load_kw": 120.4
    }
  ]
}
```

## 总体架构

```text
Agent / MpcInputBuilder
  |
  |-- site_id
  |-- horizon_hours
  |-- resolution_seconds
  |-- generated_at
  v
ForecastService
  |
  |-- Source Adapters
  |     |-- CloudTelemetryHistoryAdapter
  |     |-- TelemetrySnapshotAdapter
  |     |-- SiteConfigAdapter
  |     |-- WeatherAdapter
  |     |-- TariffPlanAdapter
  |
  |-- Data Preparation
  |     |-- SiteTableResolver
  |     |-- TimeIndexFactory
  |     |-- Resampler
  |     |-- UnitNormalizer
  |     |-- FeatureBuilder
  |
  |-- Forecast Models
  |     |-- LoadBaselineForecaster
  |     |-- LoadResidualMLForecaster
  |     |-- PVHistoricalForecaster
  |     |-- PVPhysicalForecaster
  |     |-- TariffRuleForecaster
  |
  |-- Realtime Correction
  |     |-- BiasCorrector
  |     |-- NowcastBlender
  |     |-- ConstraintClipper
  |
  |-- Validation
  |     |-- FreshnessValidator
  |     |-- CompletenessValidator
  |     |-- RangeValidator
  |     |-- BacktestMetricValidator
  |
  |-- Persistence
  |     |-- ForecastStore
  |     |-- ModelRegistry
  |     |-- SourceManifestWriter
  v
ForecastPackage
```

## 推荐目录结构

```text
Agent/
  forecast_service/
    README.md
    __init__.py
    service.py
    models.py
    adapters/
      __init__.py
      cloud_toolkit_client.py
      telemetry_history_adapter.py
      telemetry_snapshot_adapter.py
      site_config_adapter.py
      weather_adapter.py
      tariff_plan_adapter.py
    preparation/
      __init__.py
      site_table_resolver.py
      time_index_factory.py
      resampler.py
      unit_normalizer.py
      feature_builder.py
    forecasters/
      __init__.py
      load_baseline_forecaster.py
      load_residual_ml_forecaster.py
      pv_historical_forecaster.py
      pv_physical_forecaster.py
      tariff_rule_forecaster.py
    correction/
      __init__.py
      bias_corrector.py
      nowcast_blender.py
      constraint_clipper.py
    validators/
      __init__.py
      freshness_validator.py
      completeness_validator.py
      range_validator.py
      backtest_metric_validator.py
    storage/
      __init__.py
      forecast_store.py
      model_registry.py
```

MVP 不需要一次实现所有文件，但主流程应按这个边界设计，避免后面接天气 API、ML 模型或外部预测供应商时重写核心流程。

## 核心处理流程

```text
generate_forecast(request)
  |
  |-- 1. resolve site timezone and table mapping
  |-- 2. load site config and current telemetry snapshot
  |-- 3. load historical telemetry window
  |-- 4. load weather forecast if available
  |-- 5. load tariff plan
  |-- 6. build future time index
  |-- 7. build load features and generate load forecast
  |-- 8. build PV features and generate PV forecast
  |-- 9. generate tariff forecast
  |-- 10. apply realtime bias correction
  |-- 11. clip by physical and site constraints
  |-- 12. align all series to the same timeline
  |-- 13. validate freshness, completeness and range
  |-- 14. write forecast package and source manifest
  |-- 15. return ForecastPackage
```

## 模型设计

### 负荷预测

MVP 推荐使用历史基线 + 实时偏差校正：

```text
load_forecast(t)
  = historical_profile(site, weekday, time_of_day)
  + recent_bias(site, last_30_to_120_minutes)
```

历史基线可以按下面优先级生成：

1. 同星期几、同时间段的历史中位数。
2. 最近 7 天同时间段均值。
3. 最近 24 小时滚动曲线。
4. 如果历史不足，使用当前电网功率代理值平滑外推，并标记 warning。

后续增强为：

```text
load_forecast = baseline + ML_residual(features)
```

特征包括：

- 小时、星期、是否周末、是否节假日。
- 当前负荷、最近 5/15/60 分钟均值。
- 温度、湿度、天气类型。
- 当前策略模式和是否处于控制窗口。

负荷真实值建议优先从独立负荷电表读取。如果没有独立负荷表，需要先校准功率正负号，再用电网、PV 和电池功率反推负荷代理值：

```text
load_proxy_kw = grid_import_kw - grid_export_kw + pv_used_kw + battery_dis_kw - battery_ch_kw
```

该公式必须结合现场功率方向定义校准。校准完成前，`quality_report` 应标记 `load_source=proxy_uncalibrated`。

### PV 预测

MVP 推荐使用历史 PV 曲线 + 实时缩放：

```text
pv_forecast(t)
  = historical_clear_day_or_median_curve(t)
  * realtime_scale_factor
```

其中 `realtime_scale_factor` 来自当前 PV 实际功率和当前时刻历史基线的比值，并设置上下限，避免云层短时波动导致全天预测被过度拉低或拉高。

后续增强为混合模型：

```text
pv_forecast = pv_physical_model(weather, site_config) + residual_correction
```

物理模型建议使用太阳位置、晴空辐照、组件/逆变器容量、温度修正和天气云量因子。没有天气数据时，必须回退到历史曲线，并降低置信度。

PV 输出必须裁剪：

- 不得为负。
- 不得超过 PV 装机或逆变器能力。
- 夜间应为 0 或接近 0。
- 设备告警或通信异常时应降低置信度。

### 电价预测

MVP 不建议依赖云端未知表，先使用本地 tariff plan：

```json
{
  "site_id": "HFHYZHEMSV3",
  "timezone": "Asia/Shanghai",
  "version": "tariff_HFHYZHEMSV3_v1",
  "currency": "EUR",
  "periods": [
    {
      "days": ["mon", "tue", "wed", "thu", "fri"],
      "start": "18:00",
      "end": "22:00",
      "price_buy": 0.95,
      "price_sell": 0.35
    }
  ],
  "default": {
    "price_buy": 0.55,
    "price_sell": 0.25
  },
  "demand_charge_rate": 10.0
}
```

Tariff forecaster 只负责把 tariff plan 展开成未来时间序列：

```text
time -> price_buy, price_sell
```

如果 tariff 缺失：

- `price_buy` 可使用站点默认电价，但必须 warning。
- `price_sell` 缺失时建议设为 0 或禁止售电收益承诺。
- 不允许在没有电价依据时声称收益最大化效果。

## 实时性设计

`ForecastService` 必须同时支持按需生成和定时刷新。

| 模式 | 用途 | 建议 |
| --- | --- | --- |
| On-demand forecast | Agent proposal / Recalculate | 每次请求立即生成，确保使用最新 SoC 和实时功率 |
| Scheduled forecast | 后台预热和看板展示 | 每 5-15 分钟生成一次，减少用户等待 |
| Daily training | 模型训练和基线更新 | 每天低峰时段训练或更新历史 profile |
| Rolling backtest | 模型质量监控 | 每天回测最近 7-30 天，更新质量指标 |

新鲜度建议：

| 数据 | 最大允许年龄 | 超过后的动作 |
| --- | ---: | --- |
| 实时遥测 | 60-180 秒 | warning 或 fail，取决于是否要自动建议 |
| ForecastPackage | 15 分钟 | 重新生成 |
| 天气预报 | 1-3 小时 | 降级到历史 PV 曲线 |
| Tariff plan | 直到版本过期 | 缺失则 warning 或 fail |
| 模型训练 | 7 天 | 可运行但 warning，提示模型过旧 |

## 质量校验

`ForecastService` 至少应输出以下质量指标：

| 校验 | 规则 |
| --- | --- |
| Schema | 必须包含 `time`、`load_forecast_kw`、`pv_forecast_kw`、`price_buy`、`price_sell` |
| 时间 | 时间戳递增，覆盖完整 horizon，时区一致 |
| 缺失率 | 核心字段缺失率超过阈值时 fail |
| 范围 | 负荷、PV、电价不得出现非法值 |
| 物理约束 | PV 不得超过装机能力，夜间 PV 应接近 0 |
| 新鲜度 | 实时遥测、天气、模型版本不能过旧 |
| 回测指标 | MAE/RMSE/MAPE 超阈值时降低 confidence |
| 来源 | 每个序列必须有 `source_versions` |

建议结果分级：

| 状态 | 说明 | 后续动作 |
| --- | --- | --- |
| `pass` | 预测质量可用于 MPC | `MpcInputBuilder` 正常消费 |
| `warning` | 可运行但需要解释假设 | Agent 展示 warning |
| `fail` | 不可运行或风险过高 | 停止 MPC proposal |

## 降级策略

| 异常 | 降级方案 |
| --- | --- |
| 负荷历史不足 | 使用当前负荷代理值平滑外推，并降低 confidence |
| 负荷反推未校准 | 允许人工确认后运行，或只做演示环境输出 |
| PV 天气缺失 | 使用历史 PV 曲线 + 实时缩放 |
| PV 通信异常 | 使用保守 PV 预测，避免过度依赖光伏 |
| 电价缺失 | 使用默认 tariff，禁止收益承诺 |
| 实时遥测过旧 | 阻止自动 proposal 或要求刷新 |
| 模型过旧 | 可运行但 warning |
| 历史数据缺口过大 | fail，要求补数据或切换 Excel MVP |

## 与 MpcInputBuilder 的关系

`ForecastService` 是预测提供者，`MpcInputBuilder` 是输入治理和装配者。两者边界如下：

```text
ForecastService
  |
  |-- load_forecast_kw
  |-- pv_forecast_kw
  |-- price_buy
  |-- price_sell
  |-- generated_at
  |-- forecast_version
  |-- confidence
  v
MpcInputBuilder
  |
  |-- merge with site config
  |-- merge with telemetry snapshot
  |-- merge with page_form_state
  |-- validate constraints
  v
input.json + mpc_config.json + quality_report.json
```

`MpcInputBuilder` 中的 `ForecastAdapter` 应只调用 `ForecastService`，不直接拼预测逻辑：

```python
class ForecastAdapter:
    def fetch(self, request: BuildRequest) -> SourceResult:
        forecast = forecast_service.generate(
            site_id=request.site_id,
            horizon_hours=request.horizon_hours,
            resolution_seconds=request.resolution_seconds,
            generated_at=request.generated_at,
        )
        return SourceResult(
            source="forecast_service",
            version=forecast.forecast_id,
            generated_at=forecast.generated_at,
            status=forecast.quality_report.status,
            records=forecast.records,
            warnings=forecast.quality_report.warnings,
        )
```

## API 设计

### 生成预测

```text
POST /sites/{site_id}/forecasts
```

请求：

```json
{
  "horizon_hours": 24,
  "resolution_seconds": 900,
  "generated_at": "2026-06-02T17:35:00+08:00",
  "forecast_profile": "mvp_baseline"
}
```

响应：

```json
{
  "forecast_id": "forecast_HFHYZHEMSV3_20260602_173500",
  "site_id": "HFHYZHEMSV3",
  "generated_at": "2026-06-02T17:35:00+08:00",
  "status": "ready",
  "quality_status": "warning",
  "records_count": 96,
  "forecast_package_path": "Agent/var/forecasts/forecast_HFHYZHEMSV3_20260602_173500/forecast_package.json",
  "warnings": [
    "Weather source is unavailable; PV forecast uses historical curve plus realtime correction."
  ]
}
```

### 获取最近预测

```text
GET /sites/{site_id}/forecasts/latest?horizon_hours=24
```

### 获取预测详情

```text
GET /forecasts/{forecast_id}
```

### 回测模型

```text
POST /sites/{site_id}/forecasts/backtest
```

请求：

```json
{
  "start": "2026-05-01T00:00:00+08:00",
  "end": "2026-06-01T00:00:00+08:00",
  "horizon_hours": 24,
  "resolution_seconds": 900,
  "model_profile": "mvp_baseline"
}
```

## 存储设计

MVP 可以先落本地文件：

```text
Agent/var/forecasts/
  forecast_HFHYZHEMSV3_20260602_173500/
    forecast_package.json
    quality_report.json
    source_manifest.json
    model_manifest.json
```

生产阶段建议落数据库：

| 表或集合 | 作用 |
| --- | --- |
| `forecast_run` | forecast id、site id、generated_at、状态、模型版本 |
| `forecast_record` | time、load、pv、price、confidence |
| `forecast_quality_report` | 缺失率、新鲜度、回测指标、warnings |
| `model_registry` | model name、version、训练窗口、指标、artifact path |

## MVP 实施步骤

1. 创建 `ForecastRequest`、`ForecastPackage`、`ForecastRecord`、`ForecastQualityReport` 数据模型。
2. 封装 `CloudDataToolkitClient`，复用云端数据访问包的 `DataQueryToolkit`。
3. 实现 `SiteTableResolver`，根据 `site_id` 和 topology 找到对应 EMS/BMS/PCS/PV/Meter 表。
4. 实现 `TelemetryHistoryAdapter`，拉取最近 7-30 天电网功率、PV 功率、电池功率。
5. 实现 `TelemetrySnapshotAdapter`，拉取最新 SoC、PCS 状态、PV 功率、电网功率和告警。
6. 实现 `LoadBaselineForecaster`，先用历史同星期同时间中位数 + 实时偏差。
7. 实现 `PVHistoricalForecaster`，先用历史日内曲线 + 实时缩放。
8. 实现 `TariffRuleForecaster`，读取本地 tariff JSON 并展开成时间序列。
9. 实现 `BiasCorrector` 和 `ConstraintClipper`。
10. 实现质量校验和 forecast store。
11. 在 `MpcInputBuilder.ForecastAdapter` 中调用 `ForecastService`。
12. 用生成的预测替代 Excel 输入，输出标准 `input.json`。

## 当前仓库落地路线图

当前 `Agent/forecast_service/` 已经具备可运行的 MVP 代码骨架，能够生成未来 24 小时 `ForecastPackage`，并通过 `ForecastAdapter` 被 `MpcInputBuilder` 消费。后续目标不是重写 MVP，而是在现有结构上补齐真实数据、正式 proposal 门控、生产级质量校验和 API 能力。

### 1. 建立最小代码骨架

先在 `Agent/forecast_service/` 下创建主流程和模块边界：

```text
Agent/
  forecast_service/
    __init__.py
    models.py
    service.py
    adapters/
    preparation/
    forecasters/
    correction/
    validators/
    storage/
```

MVP 不要求一次填满所有模块，但应保留这些边界，避免后续接天气 API、机器学习模型或外部预测供应商时重写主流程。

### 2. 定义核心数据模型

在 `models.py` 中先定义 ForecastService 的稳定输入输出协议：

- `ForecastRequest`
- `ForecastRecord`
- `ForecastQualityReport`
- `ForecastPackage`
- `ForecastConfidence`
- `SourceVersions`
- `SiteConfig`
- `TelemetrySnapshot`
- `TariffPlan`

核心字段必须覆盖 `site_id`、`forecast_id`、`generated_at`、`timezone`、`horizon_hours`、`resolution_seconds`、`records`、`source_versions` 和 `quality_report`。

### 3. 实现主编排入口

在 `service.py` 中实现统一入口：

```python
ForecastService.generate(request: ForecastRequest) -> ForecastPackage
```

主流程固定为：

```text
resolve site
load config
load telemetry snapshot
load history
load tariff
build time index
forecast load
forecast pv
forecast price
apply correction
clip constraints
validate quality
store package
return package
```

`ForecastService` 只负责预测生成和质量治理，不执行 MPC，不生成策略 proposal，也不写入页面表单。

### 4. 先跑通本地 tariff 和时间轴

第一版先使用本地 tariff JSON，例如：

```text
Agent/forecast_service/config/tariffs/HFHYZHEMSV3.json
```

实现 `TariffRuleForecaster`，把分时电价规则展开成未来时间序列，输出 `price_buy` 和 `price_sell`。如果电价缺失，可以使用默认值，但必须写入 `quality_report.warnings`，不能静默声称收益优化有效。

同时实现 `TimeIndexFactory`，根据 `generated_at`、`horizon_hours`、`resolution_seconds` 和 `timezone` 生成严格递增的未来时间轴。MVP 建议先输出 `900s` 粒度，进入 MPC 前再由 `MpcInputBuilder` 上采样到 `30s`。

### 5. 建立云端数据访问适配器边界

先实现接口边界，再逐步接真实云端查询：

- `CloudDataToolkitClient`
- `SiteConfigAdapter`
- `TelemetryHistoryAdapter`
- `TelemetrySnapshotAdapter`
- `SiteTableResolver`

云端数据访问优先复用：

```text
E:\项目\ANZC\系统开发\储能系统云端数据访问 - 副本\agent_data_toolkit
```

第一版允许在没有云端数据时走 fallback，但必须降低 confidence，并在 `quality_report` 中标记 warning 或 fail。

### 6. 实现负荷预测 MVP

`LoadBaselineForecaster` 先按下面优先级生成 `load_forecast_kw`：

1. 同星期几、同时间段的历史中位数。
2. 最近 7 天同时间段均值。
3. 最近 24 小时滚动曲线。
4. 历史不足时，使用当前负荷代理值平滑外推，并标记 warning。

输出时同步写入 `confidence.load` 和 `source_versions.load_model`。如果负荷来源是反推代理值，且功率方向还未完成现场校准，应在 `quality_report` 中标记 `load_source=proxy_uncalibrated`。

### 7. 实现 PV 预测 MVP

`PVHistoricalForecaster` 先使用历史日内曲线和实时缩放：

```text
pv_forecast(t) = historical_median_curve(t) * realtime_scale_factor
```

PV 输出必须经过裁剪：

- 不得为负。
- 不得超过 PV 装机或逆变器能力。
- 夜间应为 0 或接近 0。
- PV 通信异常或设备告警时降低 confidence。

没有天气数据时，可以使用历史曲线 fallback，但必须记录假设和 warning。

### 8. 加入实时校正和物理约束

MVP 先实现两个组件：

- `BiasCorrector`：使用最新实时功率修正短期预测偏差。
- `ConstraintClipper`：根据站点配置裁剪 PV、负荷和异常价格。

校正和裁剪后的序列必须重新对齐到同一时间轴，保证每条记录都包含 `time`、`load_forecast_kw`、`pv_forecast_kw`、`price_buy`、`price_sell` 和 `confidence`。

### 9. 实现质量校验和 ForecastStore

质量校验至少覆盖：

- schema 必填字段。
- 时间戳严格递增。
- horizon 覆盖完整。
- 核心字段缺失率。
- 负荷、PV 和电价范围。
- 实时遥测、天气、模型和 tariff 新鲜度。
- `source_versions` 完整性。

校验结果只使用 `pass`、`warning`、`fail` 三档。MVP 存储先落本地：

```text
Agent/var/forecasts/{forecast_id}/
  forecast_package.json
  quality_report.json
  source_manifest.json
  model_manifest.json
```

这样同一次 Agent proposal 可以通过 `forecast_id` 回放，保证 MPC 输入可审计、可复现。

### 10. 接入 MpcInputBuilder 和 Agent 后端

`MpcInputBuilder.ForecastAdapter` 应只调用 `ForecastService.generate(...)`，不要在 Builder 内部拼预测逻辑。字段映射保持简单明确：

| ForecastService 字段 | MpcInputBuilder / MPC 字段 |
| --- | --- |
| `load_forecast_kw` | `load_kw` |
| `pv_forecast_kw` | `pv_kw` |
| `price_buy` | `price_buy` |
| `price_sell` | `price_sell` |
| `forecast_id` | `source_versions.load_forecast` / `source_versions.pv_forecast` |
| `quality_report.status` | `quality_report.forecast_status` |

Agent proposal 链路中的调用顺序应为：

```text
Agent Backend
  |
  |-- call ForecastService
  |-- call MpcInputBuilder
  |-- call MPC Runner
  v
Proposal Response
```

### 11. 第一轮验收标准

第一轮完成后，系统至少应做到：

1. 输入 `site_id`、`horizon_hours`、`resolution_seconds` 和 `generated_at` 后，可以生成 24h / 48h `ForecastPackage`。
2. 每条记录都有负荷预测、PV 预测、买电价和售电价。
3. 每次预测都有 `forecast_id`、`generated_at`、`source_versions` 和 `quality_report`。
4. 预测结果落盘到 `Agent/var/forecasts/`。
5. 数据缺失、遥测过旧、电价缺失、PV 通信异常等情况会明确 warning 或 fail。
6. `MpcInputBuilder` 可以把 `ForecastPackage` 转成标准 `input.json.records[]`。

推荐实际开发节奏：

```text
models + service skeleton
  -> tariff + time index + forecast store
  -> fallback load / PV forecast
  -> quality validators
  -> cloud telemetry adapters
  -> MpcInputBuilder ForecastAdapter
  -> Agent proposal API integration
```

### 12. 本地运行与验收

当前 MVP 提供本地运行入口：

```bash
python Agent/forecast_service/run_forecast.py --site-id HFHYZHEMSV3 --horizon-hours 24 --resolution-seconds 900 --generated-at 2026-06-02T17:35:00+08:00
```

成功后应输出：

- `forecast_id`
- `quality_status`
- `records_count`
- `first_time`
- `last_time`
- `forecast_package_path`
- warnings / errors

24 小时、900 秒粒度时，`records_count` 应为 `96`。输出文件应落在：

```text
Agent/var/forecasts/{forecast_id}/forecast_package.json
```

该命令用于验证本 README 中的以下要求：

| README 要求 | 验收方式 |
| --- | --- |
| 能生成未来 24h / 48h 预测 | 检查 `records_count` 和首末时间 |
| 每条预测包含负荷、PV、买电价、售电价 | 检查 `forecast_package.json.records[]` |
| 预测带版本、来源和质量报告 | 检查 `source_versions` 和 `quality_report` |
| 数据不足时 warning 或 fail | 检查 `quality_status` 和 warnings |
| 预测可回放、可审计 | 检查 `Agent/var/forecasts/{forecast_id}/` 落盘文件 |

## 完整满足 README 的后续补充计划

当前 MVP 已满足“能生成未来一天预测数据”和“fallback 显式 warning”的基础要求。为了完全满足本文档中关于真实数据、正式 proposal、质量治理、API 和生产扩展的要求，后续按下面顺序补齐。

### 阶段 A：锁定 MVP 合同和回归测试

| 补充项 | 具体工作 | 验收方式 |
| --- | --- | --- |
| ForecastPackage 合同测试 | 固定 `ForecastRequest(site_id, horizon_hours, resolution_seconds, generated_at)`，验证输出字段、记录数、时间递增、source_versions、quality_report | 24h/900s 输出 96 条；核心字段全量存在 |
| ForecastAdapter 合同测试 | 验证 `load_forecast_kw -> load_kw`、`pv_forecast_kw -> pv_kw`、`price_buy/price_sell` 映射 | `MpcInputBuilder.ForecastAdapter` 输出 records 可直接进入 `input.json` |
| ForecastStore 文件测试 | 验证 `forecast_package.json`、`quality_report.json`、`source_manifest.json`、`model_manifest.json` 都能落盘和重新读取 | 同一 `forecast_id` 可回放 |
| CLI 验收固化 | 保留 `run_forecast.py` 作为本地验收入口 | README 中本地命令稳定可运行 |

该阶段完成后，现有 MVP 变成后续改造的安全基线，避免接入真实数据时破坏已跑通的预测包格式。

### 阶段 B：补齐正式 proposal 与 preview 的边界

本文档要求：用户目标尚未确认时，ForecastService 只能用于只读预览，不能进入正式 MPC proposal 审计链。后续需要在 Agent 后端和 ForecastService 调用入口之间补一层门控。

| 补充项 | 具体工作 | 验收方式 |
| --- | --- | --- |
| 调用上下文 | 在 Agent 后端请求中区分 `usage_mode=preview` 和 `usage_mode=proposal` | preview 调用可以生成预测，但 source manifest 标记 preview |
| 确认意图门控 | 正式 proposal 必须带 `intent_id`、`confirmed_at` 和 confirmed `ProposalIntent` | intent 未确认时不创建 proposal run，不调用 `MpcInputBuilder` |
| 审计字段 | ForecastStore 或上层 source manifest 记录 `intent_id`、`usage_mode`、`run_id` | 同一次 proposal 能追踪到用户确认过的目标理解 |
| API 行为 | `POST /sites/{site_id}/forecasts` 可支持 preview；正式 proposal 由 Agent Orchestrator 统一触发 | 预览和正式 proposal 的 forecast_id / run_id 不混用 |

注意：ForecastService 不解析自然语言，也不决定策略目标；门控逻辑应放在 Agent Orchestrator 或 API 层。

### 阶段 C：消除“编造站点能力”的歧义

当前 MVP 使用 `site_config_default_v1`，并写入 warning。为了满足“站点能力不在 ForecastService 中编造”的原则，后续应把默认配置改成明确的 demo/fallback 策略。

| 补充项 | 具体工作 | 验收方式 |
| --- | --- | --- |
| SiteConfig 来源分级 | 区分 `professional_config`、`cloud_config`、`demo_default`、`missing` | `source_versions.site_config` 明确来源 |
| 正式模式限制 | `usage_mode=proposal` 时，如果缺少专业站点配置，ForecastService 只输出 warning package 或由 Builder fail | 正式 proposal 不把 demo 默认值当真实设备能力 |
| PV 裁剪来源 | PV 上限只来自真实配置或明确 demo 配置 | 缺 PV 容量时不声称真实物理裁剪已完成 |
| 配置缺失报告 | 把缺失站点能力写入 `quality_report.warnings/errors`，并交给 `MpcInputBuilder` 决定是否 fail | 前端能提示去 Site Settings / Commissioning 补配置 |

短期可保留 demo 默认值，但必须只作为 demo 或 preview 使用，并在 `quality_report` 中显式说明。

### 阶段 D：接入真实云端历史和实时遥测

| 补充项 | 具体工作 | 验收方式 |
| --- | --- | --- |
| `SiteTableResolver` | 根据 `site_id`、设备拓扑或 `entity_id` 解析 EMS/BMS/PCS/PV/Meter 表 | 不再默认命中旧样例表；source manifest 记录表名 |
| `CloudDataToolkitClient` | 封装 `agent_data_toolkit` 的查询入口 | 查询失败返回结构化错误，不散落在 forecaster 中 |
| `TelemetryHistoryAdapter` | 拉取最近 7-30 天电网功率、PV 功率、电池功率、必要时负荷代理 | 历史足够时 load/PV source 不再是 fallback |
| `TelemetrySnapshotAdapter` | 拉取最新 SoC、PCS 状态、PV 实时功率、电网功率和告警 | 新鲜度正常时 `telemetry_age_seconds <= 180` |
| 正负号校准标记 | 负荷反推未校准时保留 `load_source=proxy_uncalibrated` | 校准完成前不能宣称真实负荷预测 |

该阶段完成后，ForecastService 可以从“fallback 预测”升级为“真实历史基线 + 实时 nowcast”。

### 阶段 E：补齐数据准备、天气和高级模型接口

| 补充项 | 具体工作 | 验收方式 |
| --- | --- | --- |
| `weather_adapter.py` | 接入天气 API 或本地天气源；不可用时明确 warning | 天气缺失时 PV 降级到历史曲线 |
| `resampler.py` | 支持历史数据和未来预测的统一粒度处理 | 时间戳严格递增，无重复、无断点 |
| `unit_normalizer.py` | 统一 W/kW、百分比/pu、时区 | 输入单位异常会被 warning/fail |
| `feature_builder.py` | 生成日历、时间、天气、实时偏差特征 | load/PV forecaster 不直接拼特征 |
| `PVPhysicalForecaster` | 使用天气、PV 容量、太阳位置或 `pvlib` 生成物理模型 | 有天气时 PV confidence 提升 |
| `LoadResidualMLForecaster` | 在历史基线上叠加 ML 残差模型 | 模型过旧或回测差时降级 |

MVP 可以继续使用历史基线，但接口和目录应支持天气、ML 和外部供应商预测扩展。

### 阶段 F：完善质量治理和 API

| 补充项 | 具体工作 | 验收方式 |
| --- | --- | --- |
| 独立 validator | 拆出 `FreshnessValidator`、`CompletenessValidator`、`RangeValidator`、`BacktestMetricValidator` | 每类错误能定位到具体阶段 |
| ModelRegistry | 记录模型名、版本、训练窗口、回测指标 | `source_versions` 可追溯到模型 manifest |
| Latest forecast 查询 | 实现 `GET /sites/{site_id}/forecasts/latest?horizon_hours=24` | ForecastPackage 15 分钟内可复用，过期自动重算 |
| Forecast detail 查询 | 实现 `GET /forecasts/{forecast_id}` | 任意 forecast_id 可回放 |
| Backtest API | 实现 `POST /sites/{site_id}/forecasts/backtest` | 输出 MAE/RMSE/MAPE 并影响 confidence |

该阶段完成后，ForecastService 才算满足本文档中的 API、回放、模型治理和质量门控要求。

### 完整验收标准

完全满足本文档时，至少应通过以下验收：

1. 24h/48h forecast 均可生成，并能按 `forecast_id` 回放。
2. `ForecastPackage.records[]` 全量包含 `time`、`load_forecast_kw`、`pv_forecast_kw`、`price_buy`、`price_sell`、`confidence`。
3. `source_versions` 能区分真实数据、模型版本、tariff、telemetry、demo/fallback 来源。
4. 历史数据、实时遥测、天气、电价、站点配置缺失时，必须进入 `quality_report.warnings/errors`。
5. 正式 proposal 必须经过 confirmed `ProposalIntent` 门控；preview 不得进入 MPC proposal 审计链。
6. 缺少专业站点能力时，不把 demo 默认值当作真实设备边界。
7. `MpcInputBuilder.ForecastAdapter` 只消费 ForecastService，不包含预测逻辑。
8. ForecastService API、本地 CLI、ForecastStore 和回放路径均可用。

## 后续增强

- 接入天气 API，增强 PV 和负荷预测。
- 使用 `pvlib` 实现 PV 物理模型。
- 使用机器学习模型预测负荷残差。
- 增加自动回测和模型选择。
- 增加模型注册和模型版本回滚。
- 支持多模型 ensemble 和置信区间。
- 支持多场景预测：baseline、conservative、optimistic。
- 支持对异常天气、设备告警、通信异常的风险评分。

## 最终实现效果

完成后，Agent 生成 proposal 时的数据链路应变为：

```text
User objective
  |
  v
Agent Backend
  |
  |-- call ForecastService
  |-- call MpcInputBuilder
  |-- call MPC Runner
  v
Proposal Response
```

最终系统应能做到：

1. 用户点击 Recalculate 或输入策略目标时，后端实时生成未来 24h/48h 的负荷、PV 和电价预测。
2. 每条预测都有 `forecast_id`、`generated_at`、模型版本和来源清单。
3. `MpcInputBuilder` 自动把预测载入 `input.json`，并把预测质量写入 `quality_report`。
4. 当天气、电价或遥测缺失时，系统明确 warning 或 fail，不静默输出。
5. Agent 能展示 Forecast updated time、Data quality、主要假设、风险等级和预测版本。
6. 同一次 proposal 可以通过 `forecast_id` 回放，保证 MPC 结果可追踪、可复现。

## 设计原则

- 预测服务必须实时，但不能牺牲可审计性。
- 预测结果必须带版本、来源和质量报告。
- MVP 可以使用历史基线，但接口必须面向天气、ML 和供应商预测扩展。
- 所有预测都应可回放，不能只存在内存里。
- `ForecastService` 输出预测，`MpcInputBuilder` 治理输入，MPC 只负责求解。
- 数据质量不足时，宁可降级或阻止，也不要生成无法解释的激进策略。

## 参考资料

- pvlib Python documentation: https://pvlib-python.readthedocs.io/
- statsmodels time series documentation: https://www.statsmodels.org/stable/tsa.html
- scikit-learn time series cross-validation: https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html
- MLflow model registry documentation: https://mlflow.org/docs/latest/model-registry.html
