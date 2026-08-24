# 指标定义：system_role / Metric definition: system_role

- `doc_id`: `metric_system_role`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `system_role`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
system_role 是一个 table 类 metric，默认查询模式为 list。

## English Summary
system_role is a table metric with default query_mode list.

## 中文内容
system_role 的含义是：System role records。默认查询表 sys_role，数据源为 mysql_main / emscloud。默认返回字段：role_id, role_name, role_key, sys_type, role_sort, data_scope, status, remark。别名包括：sys_role, role_info。

## English Content
system_role means: System role records. By default it queries table sys_role from mysql_main / emscloud.Default returned fields: role_id, role_name, role_key, sys_type, role_sort, data_scope, status, remark. Aliases: sys_role, role_info.

## Keywords ZH
system_role, sys_role, role_info, System role records

## Keywords EN
system_role, sys_role, role_info, System role records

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
usage_system_role_list

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
