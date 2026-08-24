# 指标定义：grid_current / Metric definition: grid_current

- `doc_id`: `metric_grid_current`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `grid_current`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
grid_current 是一个 timeseries 类 metric，默认查询模式为 latest。

## English Summary
grid_current is a timeseries metric with default query_mode latest.

## 中文内容
grid_current 的含义是：Grid phase currents。默认从 tdengine_http / ems_cloud 中定位表与字段。候选字段按优先级依次尝试：grid_phase_a_current, grid_side_a_current, pcs_grid_side_a_current。别名包括：current, grid_phase_current。

## English Content
grid_current means: Grid phase currents. By default it resolves tables and fields from tdengine_http / ems_cloud.Candidate fields are tried in priority order: grid_phase_a_current, grid_side_a_current, pcs_grid_side_a_current. Aliases: current, grid_phase_current.

## Keywords ZH
grid_current, current, grid_phase_current, Grid phase currents

## Keywords EN
grid_current, current, grid_phase_current, Grid phase currents

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "grid_current",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
grid_current

## Related Docs
usage_grid_current_latest

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
