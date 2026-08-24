# 如何调用 system_department（list） / How to call system_department (list)

- `doc_id`: `usage_system_department_list`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `system_department`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
给出 system_department 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for system_department.

## 中文内容
当用户想查询 system_department 对应的记录列表时，调用 get_data，metric=system_department，query_mode=list。

## English Content
When the user wants a record list for system_department, call get_data with metric=system_department and query_mode=list.

## Keywords ZH
system_department, sys_dept, department_info, dept_info, 怎么查, 如何调用

## Keywords EN
system_department, sys_dept, department_info, dept_info, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "system_department",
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
system_department

## Related Docs
metric_system_department

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
