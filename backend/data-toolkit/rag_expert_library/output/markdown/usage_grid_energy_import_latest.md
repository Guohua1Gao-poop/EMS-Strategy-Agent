# 如何调用 grid_energy_import（latest） / How to call grid_energy_import (latest)

- `doc_id`: `usage_grid_energy_import_latest`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `grid_energy_import`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
给出 grid_energy_import 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for grid_energy_import.

## 中文内容
当用户想查询最新的 grid_energy_import 数值时，优先调用 get_data，metric=grid_energy_import，query_mode=latest。

## English Content
When the user wants the latest grid_energy_import value, call get_data with metric=grid_energy_import and query_mode=latest.

## Keywords ZH
grid_energy_import, energy_import, import_energy, 怎么查, 如何调用

## Keywords EN
grid_energy_import, energy_import, import_energy, how to query, how to call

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
metric_grid_energy_import

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
