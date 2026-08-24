# 如何调用 system_menu（list） / How to call system_menu (list)

- `doc_id`: `usage_system_menu_list`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `system_menu`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
给出 system_menu 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for system_menu.

## 中文内容
当用户想查询 system_menu 对应的记录列表时，调用 get_data，metric=system_menu，query_mode=list。

## English Content
When the user wants a record list for system_menu, call get_data with metric=system_menu and query_mode=list.

## Keywords ZH
system_menu, sys_menu, menu_info, 怎么查, 如何调用

## Keywords EN
system_menu, sys_menu, menu_info, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "system_menu",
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
system_menu

## Related Docs
metric_system_menu

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
