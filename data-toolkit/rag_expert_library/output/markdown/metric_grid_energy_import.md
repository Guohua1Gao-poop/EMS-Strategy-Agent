# 指标定义：grid_energy_import / Metric definition: grid_energy_import

- `doc_id`: `metric_grid_energy_import`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `grid_energy_import`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
grid_energy_import 是一个 timeseries 类 metric，默认查询模式为 latest。

## English Summary
grid_energy_import is a timeseries metric with default query_mode latest.

## 中文内容
grid_energy_import 的含义是：Grid imported energy。默认从 tdengine_http / ems_cloud 中定位表与字段。候选字段按优先级依次尝试：grid_total_energy_import, grid_side_total_input_energe。别名包括：energy_import, import_energy。

## English Content
grid_energy_import means: Grid imported energy. By default it resolves tables and fields from tdengine_http / ems_cloud.Candidate fields are tried in priority order: grid_total_energy_import, grid_side_total_input_energe. Aliases: energy_import, import_energy.

## Keywords ZH
grid_energy_import, energy_import, import_energy, Grid imported energy

## Keywords EN
grid_energy_import, energy_import, import_energy, Grid imported energy

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "grid_energy_import",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
grid_energy_import

## Related Docs
usage_grid_energy_import_latest

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
