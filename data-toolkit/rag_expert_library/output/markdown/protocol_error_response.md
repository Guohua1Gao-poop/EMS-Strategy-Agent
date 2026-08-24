# get_data 失败响应格式 / get_data error response format

- `doc_id`: `protocol_error_response`
- `doc_type`: `error_recovery`
- `tool`: `get_data`
- `metric`: `None`
- `query_mode`: `None`
- `category`: `None`
- `priority`: `high`

## 中文摘要
说明失败时错误响应里应该重点看什么。

## English Summary
Explains what to inspect in an error response.

## 中文内容
失败响应中重点看 error.code 和 error.message。常见错误包括未知 metric、range 缺少时间参数、查询结果为空或不支持的 query_mode。

## English Content
In an error response, inspect error.code and error.message first. Common problems include unknown metric, missing time-range arguments for range mode, empty results, or unsupported query_mode.

## Keywords ZH
错误响应, error, 失败, 异常

## Keywords EN
error response, failure, exception

## Example Request
```json
null
```

## Example Response
```json
{
  "detail": {
    "ok": false,
    "error": {
      "code": "ValueError",
      "message": "range query requires start_time and end_time"
    }
  }
}
```

## Related Metrics


## Related Docs
error_missing_time_range, error_unknown_metric

## Source Files
TOOL_SPEC.md
