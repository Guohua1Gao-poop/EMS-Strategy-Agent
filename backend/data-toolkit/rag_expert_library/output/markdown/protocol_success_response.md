# get_data 成功响应格式 / get_data success response format

- `doc_id`: `protocol_success_response`
- `doc_type`: `tool_protocol`
- `tool`: `get_data`
- `metric`: `None`
- `query_mode`: `None`
- `category`: `None`
- `priority`: `high`

## 中文摘要
说明成功响应中最重要的字段。

## English Summary
Explains the most important fields in a successful response.

## 中文内容
成功响应通常包含 metric、query_mode、source、database、table、field、columns、rows、row_count。时序类结果重点查看 rows 中的时间和值；表类结果重点查看 rows 中的记录列表。

## English Content
A successful response usually contains metric, query_mode, source, database, table, field, columns, rows, and row_count. For time-series results, focus on timestamp-value pairs in rows; for table results, focus on the returned record list.

## Keywords ZH
响应格式, 返回结果, rows, columns

## Keywords EN
response format, result, rows, columns

## Example Request
```json
null
```

## Example Response
```json
{
  "ok": true,
  "data": {
    "metric": "soc",
    "query_mode": "latest",
    "source": "tdengine_http",
    "database": "ems_cloud",
    "table": "bmu_common_client002_0_0_0_0",
    "field": "soc",
    "columns": [
      "ts",
      "soc"
    ],
    "rows": [
      [
        "2026-03-27T07:08:31.220Z",
        0
      ]
    ],
    "row_count": 1
  }
}
```

## Related Metrics


## Related Docs
protocol_error_response

## Source Files
TOOL_SPEC.md
