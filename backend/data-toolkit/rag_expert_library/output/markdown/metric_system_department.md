# 指标定义：system_department / Metric definition: system_department

- `doc_id`: `metric_system_department`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `system_department`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
system_department 是一个 table 类 metric，默认查询模式为 list。

## English Summary
system_department is a table metric with default query_mode list.

## 中文内容
system_department 的含义是：System department records。默认查询表 sys_dept，数据源为 mysql_main / emscloud。默认返回字段：dept_id, parent_id, ancestors, dept_name, order_num, leader, phone, email, status, del_flag。别名包括：sys_dept, department_info, dept_info。

## English Content
system_department means: System department records. By default it queries table sys_dept from mysql_main / emscloud.Default returned fields: dept_id, parent_id, ancestors, dept_name, order_num, leader, phone, email, status, del_flag. Aliases: sys_dept, department_info, dept_info.

## Keywords ZH
system_department, sys_dept, department_info, dept_info, System department records

## Keywords EN
system_department, sys_dept, department_info, dept_info, System department records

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
usage_system_department_list

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
