# BESS MPC 架构说明

本文档说明当前仓库中最终保留的代码文件、说明文件及其职责。当前仓库已移除测试目录和历史运行结果，仅保留可交付的源代码、示例脚本、模板文件和文档。

## 1. 仓库结构

```text
src/mpc/
  __init__.py
  types.py
  intent_io.py
  constraints.py
  objective.py
  model.py
  controller.py
  simulator.py
  plotting.py
  core/
    __init__.py
    multiscale.py
  ingest/
    __init__.py
    models.py
    validator.py
    xlsx.py
  pipeline/
    __init__.py
    workflow.py
  schemas/
    __init__.py
    contracts.py
  solver/
    __init__.py
    engine.py
  validation/
    __init__.py
    common.py
    input_validator.py
    output_validator.py
    json_validation.py
  visualization/
    __init__.py
    json_plotting.py

examples/
  run_basic_simulation.py
  generate_xlsx_templates.py
  plot_input_json.py
  plot_output_json.py
  standardized_input_example.json
  templates/
    price_template.xlsx
    pv_load_template.xlsx
    README.md

docs/
  ARCHITECTURE.md
  MATHEMATICAL_MODEL.md
  PIPELINE_CONTRACTS.md
  VALIDATION.md
  VISUALIZATION.md
```

## 2. 端到端流程

当前主流程入口在 [src/mpc/pipeline/workflow.py](/c:/Users/周新岸/Desktop/test/src/mpc/pipeline/workflow.py:1)，典型执行链路如下：

1. 从电价与 PV/Load Excel 读取原始数据。
2. 将原始数据整理为 `StandardizedInputData`。
3. 对标准化输入做结构和数值校验。
4. 先做粗层 15 分钟规划。
5. 再做细层块内 refinement。
6. 生成 `StandardizedOutputData`。
7. 对标准化输出做一致性校验。
8. 在需要时生成可视化图像。

## 3. 源码目录说明

### 3.1 包级导出

#### `src/mpc/__init__.py`

统一导出对外公开的数据结构、求解入口、流水线入口、导入接口、校验接口和可视化接口。

### 3.2 基础类型与用户意图

#### `src/mpc/types.py`

定义整个系统的核心数据结构，包括：

- 电池参数 `BatteryConfig`
- 目标函数权重 `MPCWeights`
- 用户意图结构 `UserIntent` 及各子意图
- 控制器配置 `MPCConfig`
- 单次预测输入 `ForecastHorizon`
- 单次求解结果 `MPCStepResult`
- 滚动仿真结果 `SimulationResult`

当前默认电网限额也定义在这里：

- `grid_import_limit_kw = 250.0`
- `grid_export_limit_kw = 250.0`

#### `src/mpc/intent_io.py`

负责将外部 JSON 载荷解析为 `UserIntent`。当前支持保底 SOC、终端 SOC、禁充禁放、削峰、参考跟踪、自发自用和上网限额等意图结构。

### 3.3 优化建模层

#### `src/mpc/constraints.py`

构建凸优化约束，主要包括：

- 电池状态更新
- SOC 上下界
- 充放电电流上下界
- 电流到功率的线性换算
- 功率平衡
- 电网购电/上网硬约束
- 可选终端 SOC 约束
- 可选区间 SOC 下限约束

#### `src/mpc/objective.py`

构建目标函数，主要包括：

- 电网能量成本
- 电网 import/export tie-breaker
- 电池 charge/discharge tie-breaker
- 吞吐惩罚
- 平滑惩罚
- 终端 SOC 惩罚
- 松弛变量惩罚

#### `src/mpc/model.py`

将变量、目标函数和约束整合为一个 `cvxpy.Problem`，是建模层的装配入口。

### 3.4 求解与仿真层

#### `src/mpc/controller.py`

负责单次 horizon MPC 求解：

- 检查初始状态
- 构建优化模型
- 调用求解器
- 解析结果
- 在失败时返回 fallback 结果

#### `src/mpc/simulator.py`

实现 receding horizon 形式的滚动仿真。每次只执行首步控制，再推进状态进入下一步。

#### `src/mpc/plotting.py`

面向内存中的 `SimulationResult` 对象进行绘图。

### 3.5 兼容包装层

#### `src/mpc/core/__init__.py`

导出多时间尺度包装入口。

#### `src/mpc/core/multiscale.py`

提供与旧接口兼容的多时间尺度调度包装函数，本质上转调 solver 模块。

### 3.6 数据导入层

#### `src/mpc/ingest/__init__.py`

导出导入子包的公共接口。

#### `src/mpc/ingest/models.py`

定义 Excel 解析后的中间数据结构，如价格行、PV/Load 行及工作簿对象。

#### `src/mpc/ingest/validator.py`

对原始 Excel 解析结果做基础校验，例如：

- 价格行数是否足够
- 时间戳是否重复
- 时间序列是否升序
- 原始值是否缺失

#### `src/mpc/ingest/xlsx.py`

负责读取 `.xlsx` 并构造标准化输入：

- 识别价格列、时间列、PV 列、负载列
- 解析时间格式
- 将 `W` 转换为 `kW`
- 按自然日和 coarse block 组织细粒度样本
- 计算 15 分钟平均 PV/Load
- 生成 `StandardizedInputData`

### 3.7 流水线层

#### `src/mpc/pipeline/__init__.py`

导出流水线入口。

#### `src/mpc/pipeline/workflow.py`

当前端到端主入口文件，负责：

- 从 Excel 跑完整 pipeline
- 从标准化输入 JSON 直接求解
- 保存标准化输入输出
- 调用校验与可视化

### 3.8 合同与序列化层

#### `src/mpc/schemas/__init__.py`

导出标准化合同对象及 JSON 读写接口。

#### `src/mpc/schemas/contracts.py`

定义标准化输入输出协议：

- `PipelineConfig`
- `StandardizedInputData`
- `StandardizedOutputData`

同时提供 `to_dict`、`from_dict` 和 JSON 文件读写函数。

### 3.9 求解引擎层

#### `src/mpc/solver/__init__.py`

导出求解引擎入口。

#### `src/mpc/solver/engine.py`

实现 coarse-to-fine 求解流程，是当前仓库最关键的执行逻辑之一。主要职责包括：

- 校验标准化输入
- 先解 coarse 规划
- 再按 block 解 fine refinement
- 汇总 refined 轨迹、成本和状态
- 构建标准化输出
- 在 coarse 或 fine 失败时给出结构化失败结果

当前这里还包含两项可行性增强逻辑：

- 细层块在硬终端 SOC 不可行时自动退成软目标重试
- 为下一块细粒度净负荷超过电网上限的部分预留起始 SOC

### 3.10 校验层

#### `src/mpc/validation/__init__.py`

导出校验异常、报告和统一入口。

#### `src/mpc/validation/common.py`

定义通用校验结构：

- `ValidationIssue`
- `ValidationReport`
- `ValidationError`

#### `src/mpc/validation/input_validator.py`

对 `StandardizedInputData` 做结构、长度、日期、单位和数值范围校验。

#### `src/mpc/validation/output_validator.py`

对 `StandardizedOutputData` 做结构、一致性和汇总关系校验。

#### `src/mpc/validation/json_validation.py`

提供面向 payload、对象和文件的统一输入输出校验接口。

### 3.11 标准化可视化层

#### `src/mpc/visualization/__init__.py`

导出基于标准化 JSON 的绘图接口。

#### `src/mpc/visualization/json_plotting.py`

面向 `StandardizedInputData` 和 `StandardizedOutputData` 生成图像，是流水线默认使用的可视化实现。

## 4. 示例与工具文件说明

### `examples/run_basic_simulation.py`

端到端示例脚本。负责构造电池、权重和 pipeline 配置，并以模板 Excel 为输入运行完整调度流程。

### `examples/generate_xlsx_templates.py`

输入模板生成脚本。负责从仓库中的原始 Excel 提取单日电价和单日 PV/Load 数据，生成标准化模板。

### `examples/plot_input_json.py`

从标准化输入 JSON 生成输入可视化图像。

### `examples/plot_output_json.py`

从 `outputs/pipeline_demo/strategy_output.json` 生成输出可视化图像。

### `examples/standardized_input_example.json`

标准化输入示例，可用于理解字段结构、单位约定和 JSON 合同格式。

### `examples/templates/price_template.xlsx`

标准化电价模板，按 15 分钟一个点组织。

### `examples/templates/pv_load_template.xlsx`

标准化光伏与负载模板，按原始采样周期组织。

### `examples/templates/README.md`

说明模板列名、单位、时间格式和填写方式。

## 5. 文档说明

### `docs/MATHEMATICAL_MODEL.md`

说明数学模型、约束、目标函数以及输入输出定义。

### `docs/PIPELINE_CONTRACTS.md`

说明标准化输入输出 JSON 的字段结构和对齐规则。

### `docs/VALIDATION.md`

说明输入输出合同校验模块的规则和入口。

### `docs/VISUALIZATION.md`

说明标准化 JSON 可视化模块的使用方式。

## 6. 当前保留内容原则

当前仓库仅保留以下内容：

- 可运行的源代码
- 输入模板与必要示例
- 说明文档
- 原始数据源文件

已移除的内容包括：

- `tests/` 目录下的全部测试文件
- 历史运行结果目录
- 仅用于测试和校验的无效/对照样例 JSON
