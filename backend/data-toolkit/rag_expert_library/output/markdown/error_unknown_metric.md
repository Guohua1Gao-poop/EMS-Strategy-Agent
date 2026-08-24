# 未知 metric 时怎么办 / What to do when the metric is unknown

- `doc_id`: `error_unknown_metric`
- `doc_type`: `error_recovery`
- `tool`: `get_data`
- `metric`: `None`
- `query_mode`: `None`
- `category`: `None`
- `priority`: `high`

## 中文摘要
说明 metric 不存在时的恢复策略。

## English Summary
Explains the recovery strategy when a metric is unknown.

## 中文内容
如果 metric 不存在，先尝试 metric 的英文别名、缩写或中文业务名对应的别名；仍不存在时，改用 metric_catalog 中最接近的 metric，或者退回到底层 query_table/query_timeseries。

## English Content
If the metric is unknown, first try English aliases, abbreviations, or mapped Chinese business terms. If it still cannot be resolved, choose the closest metric from metric_catalog or fall back to query_table/query_timeseries.

## Keywords ZH
未知 metric, 找不到指标, metric 不存在

## Keywords EN
unknown metric, metric not found, missing metric

## Example Request
```json
null
```

## Example Response
```json
null
```

## Related Metrics


## Related Docs
protocol_error_response

## Source Files
metric_catalog.json, METRIC_CATALOG_CN.md
