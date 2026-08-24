# 如何调用 discharge_energy（latest） / How to call discharge_energy (latest)

- `doc_id`: `usage_discharge_energy_latest`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `discharge_energy`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
给出 discharge_energy 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for discharge_energy.

## 中文内容
当用户想查询最新的 discharge_energy 数值时，优先调用 get_data，metric=discharge_energy，query_mode=latest。

## English Content
When the user wants the latest discharge_energy value, call get_data with metric=discharge_energy and query_mode=latest.

## Keywords ZH
discharge_energy, ac_discharge_energy, discharge_energy_total, 怎么查, 如何调用

## Keywords EN
discharge_energy, ac_discharge_energy, discharge_energy_total, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "discharge_energy",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
discharge_energy

## Related Docs
metric_discharge_energy

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
