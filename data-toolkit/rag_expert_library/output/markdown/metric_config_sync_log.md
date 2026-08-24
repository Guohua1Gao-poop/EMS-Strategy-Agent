# 指标定义：config_sync_log / Metric definition: config_sync_log

- `doc_id`: `metric_config_sync_log`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `config_sync_log`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
config_sync_log 是一个 table 类 metric，默认查询模式为 list。

## English Summary
config_sync_log is a table metric with default query_mode list.

## 中文内容
config_sync_log 的含义是：Configuration sync logs。默认查询表 config_sync_log，数据源为 mysql_main / emscloud。默认返回字段：log_id, site_id, config_id, config_version, sync_type, sync_status, sync_message, sync_start_time, sync_end_time, create_time。别名包括：sync_log, config_sync。

## English Content
config_sync_log means: Configuration sync logs. By default it queries table config_sync_log from mysql_main / emscloud.Default returned fields: log_id, site_id, config_id, config_version, sync_type, sync_status, sync_message, sync_start_time, sync_end_time, create_time. Aliases: sync_log, config_sync.

## Keywords ZH
config_sync_log, sync_log, config_sync, Configuration sync logs

## Keywords EN
config_sync_log, sync_log, config_sync, Configuration sync logs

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
usage_config_sync_log_list

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
