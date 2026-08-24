# 指标定义：alarm_snapshot / Metric definition: alarm_snapshot

- `doc_id`: `metric_alarm_snapshot`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `alarm_snapshot`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
alarm_snapshot 是一个 table 类 metric，默认查询模式为 list。

## English Summary
alarm_snapshot is a table metric with default query_mode list.

## 中文内容
alarm_snapshot 的含义是：Current alarm snapshot。默认查询表 ems_fault_alarm_snapshot，数据源为 mysql_main / emscloud。默认返回字段：id, station_id, ems_index, device_id, device_type, alarm_type, alarm_code, alarm_name, alarm_level, raw_field_value, first_report_ms, latest_report_ms, report_count, process_status。别名包括：alarms, fault_alarm_snapshot。

## English Content
alarm_snapshot means: Current alarm snapshot. By default it queries table ems_fault_alarm_snapshot from mysql_main / emscloud.Default returned fields: id, station_id, ems_index, device_id, device_type, alarm_type, alarm_code, alarm_name, alarm_level, raw_field_value, first_report_ms, latest_report_ms, report_count, process_status. Aliases: alarms, fault_alarm_snapshot.

## Keywords ZH
alarm_snapshot, alarms, fault_alarm_snapshot, Current alarm snapshot

## Keywords EN
alarm_snapshot, alarms, fault_alarm_snapshot, Current alarm snapshot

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
usage_alarm_snapshot_list

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
