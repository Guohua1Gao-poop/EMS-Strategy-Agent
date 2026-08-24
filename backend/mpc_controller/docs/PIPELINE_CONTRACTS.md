# 标准化输入输出 JSON 合同

本文档描述基于 xlsx 数据整理工具生成的标准化输入合同，以及求解器生成的标准化输出合同。

示例文件：

- `examples/standardized_input_example.json`

## 标准化输入 JSON

### 顶层必填字段

- `schema_version`：字符串，当前为 `1.0`
- `source_day`：字符串，格式为 `YYYY-MM-DD`
- `battery`：序列化后的 `BatteryConfig`
- `weights`：序列化后的 `MPCWeights`
- `pipeline`：序列化后的 `PipelineConfig`
- `buy_price_15min`：粗粒度买电价数组
- `sell_price_15min`：粗粒度卖电价数组
- `pv_15min_avg_kw`：粗粒度 PV 平均功率数组，单位 `kW`
- `load_15min_avg_kw`：粗粒度负载平均功率数组，单位 `kW`
- `pv_by_block_kw`：按粗粒度时间块组织的细粒度 PV 数组，单位 `kW`
- `load_by_block_kw`：按粗粒度时间块组织的细粒度负载数组，单位 `kW`

### 顶层可选字段

- `metadata`：对象，包含源文件、工作表、单位、时间对齐等附加信息

### 字段语义

- `buy_price_15min[i]` 和 `sell_price_15min[i]` 对应同一个粗粒度时间步 `i`
- `pv_15min_avg_kw[i]` 和 `load_15min_avg_kw[i]` 是第 `i` 个粗粒度时间块内细粒度样本的算术平均值
- `pv_by_block_kw[i]` 和 `load_by_block_kw[i]` 保存第 `i` 个粗粒度时间块内的细粒度原始样本
- `source_day` 表示从 PV / 负载工作簿中提取并标准化的首个自然日

### 单位约定

- `buy_price_15min`：货币 / `kWh`
- `sell_price_15min`：货币 / `kWh`
- `pv_15min_avg_kw`：`kW`
- `load_15min_avg_kw`：`kW`
- `pv_by_block_kw`：`kW`
- `load_by_block_kw`：`kW`

当前解析器默认假设 PV / 负载 xlsx 中的原始功率单位为 `W`，标准化时会统一换算为 `kW`。

### 对齐规则

- 所有粗粒度数组长度都必须等于 `pipeline.coarse_horizon`
- `pv_by_block_kw` 和 `load_by_block_kw` 的外层长度都必须等于 `pipeline.coarse_horizon`
- 对任意块索引 `i`，都必须满足 `len(pv_by_block_kw[i]) == len(load_by_block_kw[i])`
- 细粒度样本按 `source_day` 上的时间戳落桶到对应粗粒度时间块
- 每个时间块内部的细粒度样本保持源时间顺序
- 当前导入路径要求 `source_day` 上每个粗粒度时间块至少包含一个 PV / 负载细粒度样本

### 工作簿解析假设

- 解析器默认读取 `xl/worksheets/sheet1.xml` 对应的首个工作表
- 工作表显示名称会写入 `metadata`，但当前还不支持显式指定工作表

支持的电价列别名：

- 买电价：`买入价`、`buy_price`、`buy`、`purchase_price`
- 卖电价：`卖出价`、`sell_price`、`sell`、`feed_in_price`

支持的 PV / 负载列别名：

- 时间列：`Time`、`timestamp`、`datetime`
- 光伏功率（瓦）：`pvpower(W)`、`pvpower`、`pv_power_w`、`pv_w`
- 负载功率（瓦）：`loadpower(W)`、`loadpower`、`load_power_w`、`load_w`

期望时间格式：

- `YYYY/MM/DD HH:MM:SS`

### 导入阶段校验

工作簿解析和原始导入校验会拒绝以下情况：

- 缺少必需列
- 标准化所需的数值单元格为空
- 数值格式非法
- 时间戳格式非法
- PV / 负载时间戳重复
- PV / 负载时间戳倒序
- 电价行数不足以覆盖请求的粗粒度时域
- `source_day` 上的 PV / 负载覆盖不足以支撑请求的粗粒度时域

JSON 合同层还会进一步校验：

- 粗粒度数组长度
- 分块长度一致性
- 初始 SOC 是否落在边界内
- 在凸分离的购电 / 售电模型下，卖电价不能高于买电价

## 标准化输出 JSON

求解器通过 `StandardizedOutputData` 生成标准化输出 JSON。

### 核心部分

- `summary`：运行状态、求解器状态、处理步数、最终 SOC、总成本，以及失败时的诊断信息
- `coarse_plan`：粗层预测输入、粗层目标 SOC 轨迹、粗层 SOC 轨迹和粗层求解状态
- `refined_plan`：包含 `time_index`、`forecast_inputs`、`strategy`、`battery_trajectory`、`grid_interaction`、`cost_breakdown` 和 `status`
- `block_summary`：每个粗粒度时间块的目标 SOC、应用目标 SOC、实际块末 SOC 以及块级求解状态

### 失败处理约定

- 即使粗层或细层求解失败，求解器仍会返回结构完整的结果 JSON
- 此时 `summary.run_status` 为 `failed`
- `summary.failure_stage` 用于标识失败阶段，例如 `coarse_plan` 或 `fine_plan`
- 细粒度轨迹可能为空或只包含部分结果，但结构会保持一致
## Pipeline additions

The `pipeline` object now supports:

- `grid_import_limit_kw`: hard upper bound for grid import power, default `250.0`
- `grid_export_limit_kw`: hard upper bound for grid export power, default `250.0`

Both fields use units of `kW` and are propagated to coarse and fine MPC problems.
