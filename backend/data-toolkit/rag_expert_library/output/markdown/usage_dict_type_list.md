# 如何调用 dict_type（list） / How to call dict_type (list)

- `doc_id`: `usage_dict_type_list`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `dict_type`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
给出 dict_type 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for dict_type.

## 中文内容
当用户想查询 dict_type 对应的记录列表时，调用 get_data，metric=dict_type，query_mode=list。

## English Content
When the user wants a record list for dict_type, call get_data with metric=dict_type and query_mode=list.

## Keywords ZH
dict_type, sys_dict_type, dictionary_type, 怎么查, 如何调用

## Keywords EN
dict_type, sys_dict_type, dictionary_type, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "dict_type",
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
dict_type

## Related Docs
metric_dict_type

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
