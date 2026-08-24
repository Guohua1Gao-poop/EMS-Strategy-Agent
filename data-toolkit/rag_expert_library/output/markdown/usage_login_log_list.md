# 如何调用 login_log（list） / How to call login_log (list)

- `doc_id`: `usage_login_log_list`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `login_log`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
给出 login_log 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for login_log.

## 中文内容
当用户想查询 login_log 对应的记录列表时，调用 get_data，metric=login_log，query_mode=list。

## English Content
When the user wants a record list for login_log, call get_data with metric=login_log and query_mode=list.

## Keywords ZH
login_log, sys_logininfor, login_info, login_log, 怎么查, 如何调用

## Keywords EN
login_log, sys_logininfor, login_info, login_log, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "login_log",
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
login_log

## Related Docs
metric_login_log

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
