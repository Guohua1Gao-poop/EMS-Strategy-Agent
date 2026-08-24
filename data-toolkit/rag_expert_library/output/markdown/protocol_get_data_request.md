# get_data 请求格式 / get_data request format

- `doc_id`: `protocol_get_data_request`
- `doc_type`: `tool_protocol`
- `tool`: `get_data`
- `metric`: `None`
- `query_mode`: `None`
- `category`: `None`
- `priority`: `high`

## 中文摘要
说明如何构造 get_data 的统一请求体。

## English Summary
Explains how to construct a unified get_data request body.

## 中文内容
调用 get_data 时，请使用统一结构：tool 固定为 get_data，args 至少包含 metric。如果是时序范围查询，通常还需要 start_time 和 end_time。

## English Content
When calling get_data, use a unified request structure: tool must be get_data, and args must contain at least metric. For time-range queries, start_time and end_time are usually required.

## Keywords ZH
get_data, 请求格式, 调用格式, 参数结构

## Keywords EN
get_data, request format, tool call, arguments

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "soc",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics


## Related Docs
protocol_query_mode_latest, protocol_query_mode_range

## Source Files
TOOL_SPEC.md, DATA_METRIC_GUIDE.md
