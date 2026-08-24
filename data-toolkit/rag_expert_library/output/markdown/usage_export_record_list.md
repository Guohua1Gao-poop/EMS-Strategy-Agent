# 如何调用 export_record（list） / How to call export_record (list)

- `doc_id`: `usage_export_record_list`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `export_record`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
给出 export_record 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for export_record.

## 中文内容
当用户想查询 export_record 对应的记录列表时，调用 get_data，metric=export_record，query_mode=list。

## English Content
When the user wants a record list for export_record, call get_data with metric=export_record and query_mode=list.

## Keywords ZH
export_record, export_history, 怎么查, 如何调用

## Keywords EN
export_record, export_history, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "export_record",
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
export_record

## Related Docs
metric_export_record

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
