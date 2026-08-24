# 如何调用 alarm_dict（list） / How to call alarm_dict (list)

- `doc_id`: `usage_alarm_dict_list`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `alarm_dict`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
给出 alarm_dict 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for alarm_dict.

## 中文内容
当用户想查询 alarm_dict 对应的记录列表时，调用 get_data，metric=alarm_dict，query_mode=list。

## English Content
When the user wants a record list for alarm_dict, call get_data with metric=alarm_dict and query_mode=list.

## Keywords ZH
alarm_dict, alarm_type_dict, alarm_dictionary, 怎么查, 如何调用

## Keywords EN
alarm_dict, alarm_type_dict, alarm_dictionary, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "alarm_dict",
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
alarm_dict

## Related Docs
metric_alarm_dict

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
