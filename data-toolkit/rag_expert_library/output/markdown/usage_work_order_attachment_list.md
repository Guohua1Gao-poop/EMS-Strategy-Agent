# 如何调用 work_order_attachment（list） / How to call work_order_attachment (list)

- `doc_id`: `usage_work_order_attachment_list`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `work_order_attachment`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
给出 work_order_attachment 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for work_order_attachment.

## 中文内容
当用户想查询 work_order_attachment 对应的记录列表时，调用 get_data，metric=work_order_attachment，query_mode=list。

## English Content
When the user wants a record list for work_order_attachment, call get_data with metric=work_order_attachment and query_mode=list.

## Keywords ZH
work_order_attachment, ticket_attachment, workorder_attachment, 怎么查, 如何调用

## Keywords EN
work_order_attachment, ticket_attachment, workorder_attachment, how to query, how to call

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
metric_work_order_attachment

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
