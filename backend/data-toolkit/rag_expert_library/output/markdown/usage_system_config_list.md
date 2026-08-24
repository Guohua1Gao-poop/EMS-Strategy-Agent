# 如何调用 system_config（list） / How to call system_config (list)

- `doc_id`: `usage_system_config_list`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `system_config`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
给出 system_config 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for system_config.

## 中文内容
当用户想查询 system_config 对应的记录列表时，调用 get_data，metric=system_config，query_mode=list。

## English Content
When the user wants a record list for system_config, call get_data with metric=system_config and query_mode=list.

## Keywords ZH
system_config, sys_config, platform_config, 怎么查, 如何调用

## Keywords EN
system_config, sys_config, platform_config, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "system_config",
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
system_config

## Related Docs
metric_system_config

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
