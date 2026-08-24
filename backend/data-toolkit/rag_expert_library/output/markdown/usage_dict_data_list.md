# 如何调用 dict_data（list） / How to call dict_data (list)

- `doc_id`: `usage_dict_data_list`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `dict_data`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
给出 dict_data 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for dict_data.

## 中文内容
当用户想查询 dict_data 对应的记录列表时，调用 get_data，metric=dict_data，query_mode=list。

## English Content
When the user wants a record list for dict_data, call get_data with metric=dict_data and query_mode=list.

## Keywords ZH
dict_data, sys_dict_data, dictionary_data, 怎么查, 如何调用

## Keywords EN
dict_data, sys_dict_data, dictionary_data, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "dict_data",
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
dict_data

## Related Docs
metric_dict_data

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
