# 如何调用 charge_energy（latest） / How to call charge_energy (latest)

- `doc_id`: `usage_charge_energy_latest`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `charge_energy`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
给出 charge_energy 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for charge_energy.

## 中文内容
当用户想查询最新的 charge_energy 数值时，优先调用 get_data，metric=charge_energy，query_mode=latest。

## English Content
When the user wants the latest charge_energy value, call get_data with metric=charge_energy and query_mode=latest.

## Keywords ZH
charge_energy, ac_charge_energy, charge_energy_total, 怎么查, 如何调用

## Keywords EN
charge_energy, ac_charge_energy, charge_energy_total, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "charge_energy",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
charge_energy

## Related Docs
metric_charge_energy

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
