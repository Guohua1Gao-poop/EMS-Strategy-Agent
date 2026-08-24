# 如何调用 system_user（list） / How to call system_user (list)

- `doc_id`: `usage_system_user_list`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `system_user`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
给出 system_user 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for system_user.

## 中文内容
当用户想查询 system_user 对应的记录列表时，调用 get_data，metric=system_user，query_mode=list。

## English Content
When the user wants a record list for system_user, call get_data with metric=system_user and query_mode=list.

## Keywords ZH
system_user, sys_user, user_account, 怎么查, 如何调用

## Keywords EN
system_user, sys_user, user_account, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "system_user",
    "query_mode": "list",
    "limit": 50
  }
}
```

## Example Response
```json
null
```

## Related Metrics
system_user

## Related Docs
metric_system_user

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
