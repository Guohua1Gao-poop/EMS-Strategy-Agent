# 指标定义：tms_outlet_temp / Metric definition: tms_outlet_temp

- `doc_id`: `metric_tms_outlet_temp`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `tms_outlet_temp`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
tms_outlet_temp 是一个 timeseries 类 metric，默认查询模式为 latest。

## English Summary
tms_outlet_temp is a timeseries metric with default query_mode latest.

## 中文内容
tms_outlet_temp 的含义是：TMS outlet temperature。默认从 tdengine_http / ems_cloud 中定位表与字段。候选字段按优先级依次尝试：tms_outlet_temp。别名包括：outlet_temp, tms_temp_out。

## English Content
tms_outlet_temp means: TMS outlet temperature. By default it resolves tables and fields from tdengine_http / ems_cloud.Candidate fields are tried in priority order: tms_outlet_temp. Aliases: outlet_temp, tms_temp_out.

## Keywords ZH
tms_outlet_temp, outlet_temp, tms_temp_out, TMS outlet temperature

## Keywords EN
tms_outlet_temp, outlet_temp, tms_temp_out, TMS outlet temperature

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "tms_outlet_temp",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
tms_outlet_temp

## Related Docs
usage_tms_outlet_temp_latest

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
