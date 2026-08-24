# 如何调用 system_role（list） / How to call system_role (list)

- `doc_id`: `usage_system_role_list`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `system_role`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
给出 system_role 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for system_role.

## 中文内容
当用户想查询 system_role 对应的记录列表时，调用 get_data，metric=system_role，query_mode=list。

## English Content
When the user wants a record list for system_role, call get_data with metric=system_role and query_mode=list.

## Keywords ZH
system_role, sys_role, role_info, 怎么查, 如何调用

## Keywords EN
system_role, sys_role, role_info, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "system_role",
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
system_role

## Related Docs
metric_system_role

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
