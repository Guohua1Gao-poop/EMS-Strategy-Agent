# 指标定义：system_menu / Metric definition: system_menu

- `doc_id`: `metric_system_menu`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `system_menu`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
system_menu 是一个 table 类 metric，默认查询模式为 list。

## English Summary
system_menu is a table metric with default query_mode list.

## 中文内容
system_menu 的含义是：System menu records。默认查询表 sys_menu，数据源为 mysql_main / emscloud。默认返回字段：menu_id, menu_name, parent_id, order_num, path, component, route_name, menu_type, visible, status, perms, icon, remark。别名包括：sys_menu, menu_info。

## English Content
system_menu means: System menu records. By default it queries table sys_menu from mysql_main / emscloud.Default returned fields: menu_id, menu_name, parent_id, order_num, path, component, route_name, menu_type, visible, status, perms, icon, remark. Aliases: sys_menu, menu_info.

## Keywords ZH
system_menu, sys_menu, menu_info, System menu records

## Keywords EN
system_menu, sys_menu, menu_info, System menu records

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
usage_system_menu_list

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
