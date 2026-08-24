# 如何调用 work_order（list） / How to call work_order (list)

- `doc_id`: `usage_work_order_list`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `work_order`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
给出 work_order 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for work_order.

## 中文内容
当用户想查询 work_order 对应的记录列表时，调用 get_data，metric=work_order，query_mode=list。

## English Content
When the user wants a record list for work_order, call get_data with metric=work_order and query_mode=list.

## Keywords ZH
work_order, ticket, workorder, 怎么查, 如何调用

## Keywords EN
work_order, ticket, workorder, how to query, how to call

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
metric_work_order

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
