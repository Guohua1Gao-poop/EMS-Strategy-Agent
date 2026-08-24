# 指标定义：frequency / Metric definition: frequency

- `doc_id`: `metric_frequency`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `frequency`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
frequency 是一个 timeseries 类 metric，默认查询模式为 latest。

## English Summary
frequency is a timeseries metric with default query_mode latest.

## 中文内容
frequency 的含义是：Frequency。默认从 tdengine_http / ems_cloud 中定位表与字段。候选字段按优先级依次尝试：frequency, grid_frequency, offgrid_output_frequency_value。别名包括：grid_frequency, system_frequency。

## English Content
frequency means: Frequency. By default it resolves tables and fields from tdengine_http / ems_cloud.Candidate fields are tried in priority order: frequency, grid_frequency, offgrid_output_frequency_value. Aliases: grid_frequency, system_frequency.

## Keywords ZH
frequency, grid_frequency, system_frequency, Frequency

## Keywords EN
frequency, grid_frequency, system_frequency, Frequency

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "frequency",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
frequency

## Related Docs
usage_frequency_latest

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
