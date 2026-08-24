# 如何调用 fault_code（latest） / How to call fault_code (latest)

- `doc_id`: `usage_fault_code_latest`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `fault_code`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
给出 fault_code 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for fault_code.

## 中文内容
当用户想查询最新的 fault_code 数值时，优先调用 get_data，metric=fault_code，query_mode=latest。

## English Content
When the user wants the latest fault_code value, call get_data with metric=fault_code and query_mode=latest.

## Keywords ZH
fault_code, fault, device_fault_code, 怎么查, 如何调用

## Keywords EN
fault_code, fault, device_fault_code, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "fault_code",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
fault_code

## Related Docs
metric_fault_code

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
