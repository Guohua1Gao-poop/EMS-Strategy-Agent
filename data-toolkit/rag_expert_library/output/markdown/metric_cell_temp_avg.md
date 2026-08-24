# 指标定义：cell_temp_avg / Metric definition: cell_temp_avg

- `doc_id`: `metric_cell_temp_avg`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `cell_temp_avg`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
cell_temp_avg 是一个 timeseries 类 metric，默认查询模式为 latest。

## English Summary
cell_temp_avg is a timeseries metric with default query_mode latest.

## 中文内容
cell_temp_avg 的含义是：Average cell temperature。默认从 tdengine_http / ems_cloud 中定位表与字段。候选字段按优先级依次尝试：cell_avg_temp。别名包括：avg_cell_temp, cell_average_temp。

## English Content
cell_temp_avg means: Average cell temperature. By default it resolves tables and fields from tdengine_http / ems_cloud.Candidate fields are tried in priority order: cell_avg_temp. Aliases: avg_cell_temp, cell_average_temp.

## Keywords ZH
cell_temp_avg, avg_cell_temp, cell_average_temp, Average cell temperature

## Keywords EN
cell_temp_avg, avg_cell_temp, cell_average_temp, Average cell temperature

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "cell_temp_avg",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
cell_temp_avg

## Related Docs
usage_cell_temp_avg_latest

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
