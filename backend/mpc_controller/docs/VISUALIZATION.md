# 可视化模块说明

可视化层位于 `src/mpc/visualization/`，直接面向标准化 JSON 合同工作，不依赖求解器内部中间变量。

## 支持的入口函数

- `plot_input_json(input_data, output_path)`
- `plot_input_json_file(input_json_path, output_path)`
- `plot_output_json(output_data, output_path)`
- `plot_output_json_file(output_json_path, output_path)`

## 支持的图表内容

输入 JSON 可视化：

- 买电价与卖电价预测
- 粗粒度 PV / 负载预测
- 细粒度 PV / 负载分块序列
- 每个粗粒度时间块包含的细粒度采样数

输出 JSON 可视化：

- 求解器实际使用的电价
- 求解器实际使用的 PV / 负载预测
- 电池充电、放电和净功率轨迹
- SOC 轨迹
- 电网购电 / 售电轨迹
- 分步成本汇总

## 设计说明

- 绘图只依赖标准化输入 / 输出 JSON，不回推求解器内部状态。
- 输入图和输出图分离，便于分别检查数据准备阶段和策略求解阶段。
- 当前输出图更偏向可读性与展示效果，不会展示所有辅助字段。

## 示例命令

```powershell
.venv\Scripts\python examples\plot_input_json.py
.venv\Scripts\python examples\plot_output_json.py
```
