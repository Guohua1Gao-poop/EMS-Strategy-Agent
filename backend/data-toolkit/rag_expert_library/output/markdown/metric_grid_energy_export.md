# 指标定义：grid_energy_export / Metric definition: grid_energy_export

- `doc_id`: `metric_grid_energy_export`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `grid_energy_export`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
grid_energy_export 是一个 timeseries 类 metric，默认查询模式为 latest。

## English Summary
grid_energy_export is a timeseries metric with default query_mode latest.

## 中文内容
grid_energy_export 的含义是：Grid exported energy。默认从 tdengine_http / ems_cloud 中定位表与字段。候选字段按优先级依次尝试：grid_total_energy_export, grid_side_total_output_energe。别名包括：energy_export, export_energy。

## English Content
grid_energy_export means: Grid exported energy. By default it resolves tables and fields from tdengine_http / ems_cloud.Candidate fields are tried in priority order: grid_total_energy_export, grid_side_total_output_energe. Aliases: energy_export, export_energy.

## Keywords ZH
grid_energy_export, energy_export, export_energy, Grid exported energy

## Keywords EN
grid_energy_export, energy_export, export_energy, Grid exported energy

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "grid_energy_export",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
grid_energy_export

## Related Docs
usage_grid_energy_export_latest

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
