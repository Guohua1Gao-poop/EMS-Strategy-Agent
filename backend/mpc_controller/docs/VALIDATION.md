# JSON 校验模块说明

可复用的校验层位于 `src/mpc/validation/`，用于标准化输入 / 输出 JSON 的结构与数据一致性检查。

## 入口函数

输入 JSON：

- `validate_input_payload(payload)`
- `validate_input_json(path)`
- `validate_input_data(data)`
- `input_validation_report_from_json(path)`

输出 JSON：

- `validate_output_payload(payload)`
- `validate_output_json(path)`
- `validate_output_data(data)`
- `output_validation_report_from_json(path)`

## 诊断模型

- `ValidationReport`
- `ValidationIssue`
- `ValidationError`

`ValidationReport` 提供结构化问题列表，而不是只有通过 / 不通过。
`ValidationError` 则对失败的 `ValidationReport` 做异常包装，以兼容现有流水线代码。

## 输入校验规则

- 顶层必填字段必须存在
- 字段类型必须符合合同定义
- `source_day` 必须使用 `YYYY-MM-DD` 格式
- 电池参数数值范围必须合法
- 流水线参数数值范围必须合法
- 粗粒度数组长度必须与 `pipeline.coarse_horizon` 一致
- 细粒度分块数组长度必须匹配且每块不能为空
- 卖电价不能高于买电价
- `metadata.units` 中声明的单位必须符合约定

## 输出校验规则

- `summary`、`coarse_plan`、`refined_plan`、`block_summary` 等核心字段必须存在
- 求解器状态值必须是已识别的合法值
- 粗粒度轨迹的长度必须一致
- 细粒度轨迹的长度必须一致
- `refined_plan.soc` 必须比逐步细粒度轨迹多一个元素
- 购电 / 售电、充电 / 放电等非负轨迹会做非负性检查
- 汇总字段在适用时必须与粗层 / 细层载荷内容一致

## 示例数据

合法示例：

- `examples/standardized_input_example.json`

非法示例：

- 当前仓库已移除测试专用的非法示例文件；如需验证失败场景，可手工构造不满足合同的 JSON。
