# list 查询模式说明 / list query mode rule

- `doc_id`: `protocol_query_mode_list`
- `doc_type`: `tool_protocol`
- `tool`: `get_data`
- `metric`: `None`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `high`

## 中文摘要
说明 list 模式用于查询 MySQL 表记录列表。

## English Summary
Explains that list mode is used to query MySQL table records.

## 中文内容
list 模式适合查询设备、站点、告警、工单、系统日志等表记录信息，通常会配合 limit、filters 和 entity_id 使用。

## English Content
list mode is suitable for querying table records such as devices, stations, alarms, work orders, and system logs. It is often used together with limit, filters, and entity_id.

## Keywords ZH
list, 列表查询, 表记录

## Keywords EN
list, record list, table query

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "device_info",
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
device_info, station_info, alarm_snapshot

## Related Docs
protocol_filters_argument, protocol_entity_id_argument

## Source Files
TOOL_SPEC.md, DATA_METRIC_GUIDE.md
