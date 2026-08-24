# 指标定义：work_order / Metric definition: work_order

- `doc_id`: `metric_work_order`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `work_order`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
work_order 是一个 table 类 metric，默认查询模式为 list。

## English Summary
work_order is a table metric with default query_mode list.

## 中文内容
work_order 的含义是：Work order information。默认查询表 ems_work_order，数据源为 mysql_main / emscloud。默认返回字段：id, order_no, site_id, site_name, device_id, device_name, priority, title, status, assign_user_name, create_time, complete_time, due_date。别名包括：ticket, workorder。

## English Content
work_order means: Work order information. By default it queries table ems_work_order from mysql_main / emscloud.Default returned fields: id, order_no, site_id, site_name, device_id, device_name, priority, title, status, assign_user_name, create_time, complete_time, due_date. Aliases: ticket, workorder.

## Keywords ZH
work_order, ticket, workorder, Work order information

## Keywords EN
work_order, ticket, workorder, Work order information

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "work_order",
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
work_order

## Related Docs
usage_work_order_list

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
