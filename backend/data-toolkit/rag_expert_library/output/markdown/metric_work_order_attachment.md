# 指标定义：work_order_attachment / Metric definition: work_order_attachment

- `doc_id`: `metric_work_order_attachment`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `work_order_attachment`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
work_order_attachment 是一个 table 类 metric，默认查询模式为 list。

## English Summary
work_order_attachment is a table metric with default query_mode list.

## 中文内容
work_order_attachment 的含义是：Work order attachments。默认查询表 ems_work_order_attachment，数据源为 mysql_main / emscloud。默认返回字段：id, ticket_id, order_no, attachment_path, attachment_original_name, attachment_size, create_time。别名包括：ticket_attachment, workorder_attachment。

## English Content
work_order_attachment means: Work order attachments. By default it queries table ems_work_order_attachment from mysql_main / emscloud.Default returned fields: id, ticket_id, order_no, attachment_path, attachment_original_name, attachment_size, create_time. Aliases: ticket_attachment, workorder_attachment.

## Keywords ZH
work_order_attachment, ticket_attachment, workorder_attachment, Work order attachments

## Keywords EN
work_order_attachment, ticket_attachment, workorder_attachment, Work order attachments

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "work_order_attachment",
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
work_order_attachment

## Related Docs
usage_work_order_attachment_list

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
