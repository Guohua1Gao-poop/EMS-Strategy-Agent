# 如何调用 alarm_snapshot（list） / How to call alarm_snapshot (list)

- `doc_id`: `usage_alarm_snapshot_list`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `alarm_snapshot`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `high`

## 中文摘要
给出 alarm_snapshot 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for alarm_snapshot.

## 中文内容
当用户想查询 alarm_snapshot 对应的记录列表时，调用 get_data，metric=alarm_snapshot，query_mode=list。

## English Content
When the user wants a record list for alarm_snapshot, call get_data with metric=alarm_snapshot and query_mode=list.

## Keywords ZH
alarm_snapshot, alarms, fault_alarm_snapshot, 怎么查, 如何调用

## Keywords EN
alarm_snapshot, alarms, fault_alarm_snapshot, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "alarm_snapshot",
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
alarm_snapshot

## Related Docs
metric_alarm_snapshot

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
