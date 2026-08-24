# 如何调用 insulation_resistance（latest） / How to call insulation_resistance (latest)

- `doc_id`: `usage_insulation_resistance_latest`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `insulation_resistance`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
给出 insulation_resistance 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for insulation_resistance.

## 中文内容
当用户想查询最新的 insulation_resistance 数值时，优先调用 get_data，metric=insulation_resistance，query_mode=latest。

## English Content
When the user wants the latest insulation_resistance value, call get_data with metric=insulation_resistance and query_mode=latest.

## Keywords ZH
insulation_resistance, insulation, bms_insulation_resistance, 怎么查, 如何调用

## Keywords EN
insulation_resistance, insulation, bms_insulation_resistance, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "insulation_resistance",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
insulation_resistance

## Related Docs
metric_insulation_resistance

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
