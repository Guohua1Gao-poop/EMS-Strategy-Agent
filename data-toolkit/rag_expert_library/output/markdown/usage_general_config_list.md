# 如何调用 general_config（list） / How to call general_config (list)

- `doc_id`: `usage_general_config_list`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `general_config`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
给出 general_config 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for general_config.

## 中文内容
当用户想查询 general_config 对应的记录列表时，调用 get_data，metric=general_config，query_mode=list。

## English Content
When the user wants a record list for general_config, call get_data with metric=general_config and query_mode=list.

## Keywords ZH
general_config, user_config, general_settings, 怎么查, 如何调用

## Keywords EN
general_config, user_config, general_settings, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "general_config",
    "query_mode": "list",
    "limit": 20
  }
}
```

## Example Response
```json
null
```

## Related Metrics
general_config

## Related Docs
metric_general_config

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
