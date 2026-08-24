# 如何调用 config_sync_log（list） / How to call config_sync_log (list)

- `doc_id`: `usage_config_sync_log_list`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `config_sync_log`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
给出 config_sync_log 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for config_sync_log.

## 中文内容
当用户想查询 config_sync_log 对应的记录列表时，调用 get_data，metric=config_sync_log，query_mode=list。

## English Content
When the user wants a record list for config_sync_log, call get_data with metric=config_sync_log and query_mode=list.

## Keywords ZH
config_sync_log, sync_log, config_sync, 怎么查, 如何调用

## Keywords EN
config_sync_log, sync_log, config_sync, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "config_sync_log",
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
config_sync_log

## Related Docs
metric_config_sync_log

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
