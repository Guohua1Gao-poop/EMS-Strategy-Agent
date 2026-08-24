# 指标定义：insulation_resistance / Metric definition: insulation_resistance

- `doc_id`: `metric_insulation_resistance`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `insulation_resistance`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
insulation_resistance 是一个 timeseries 类 metric，默认查询模式为 latest。

## English Summary
insulation_resistance is a timeseries metric with default query_mode latest.

## 中文内容
insulation_resistance 的含义是：Insulation resistance。默认从 tdengine_http / ems_cloud 中定位表与字段。候选字段按优先级依次尝试：insulation_resistance。别名包括：insulation, bms_insulation_resistance。

## English Content
insulation_resistance means: Insulation resistance. By default it resolves tables and fields from tdengine_http / ems_cloud.Candidate fields are tried in priority order: insulation_resistance. Aliases: insulation, bms_insulation_resistance.

## Keywords ZH
insulation_resistance, insulation, bms_insulation_resistance, Insulation resistance

## Keywords EN
insulation_resistance, insulation, bms_insulation_resistance, Insulation resistance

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
usage_insulation_resistance_latest

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
