# 如何调用 operation_log（list） / How to call operation_log (list)

- `doc_id`: `usage_operation_log_list`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `operation_log`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
给出 operation_log 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for operation_log.

## 中文内容
当用户想查询 operation_log 对应的记录列表时，调用 get_data，metric=operation_log，query_mode=list。

## English Content
When the user wants a record list for operation_log, call get_data with metric=operation_log and query_mode=list.

## Keywords ZH
operation_log, sys_oper_log, oper_log, audit_log, 怎么查, 如何调用

## Keywords EN
operation_log, sys_oper_log, oper_log, audit_log, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "operation_log",
    "query_mode": "list",
    "limit": 100
  }
}
```

## Example Response
```json
null
```

## Related Metrics
operation_log

## Related Docs
metric_operation_log

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
