# 指标定义：system_job_log / Metric definition: system_job_log

- `doc_id`: `metric_system_job_log`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `system_job_log`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
system_job_log 是一个 table 类 metric，默认查询模式为 list。

## English Summary
system_job_log is a table metric with default query_mode list.

## 中文内容
system_job_log 的含义是：Scheduled job execution logs。默认查询表 sys_job_log，数据源为 mysql_main / emscloud。默认返回字段：job_log_id, job_name, job_group, invoke_target, job_message, status, exception_info, create_time。别名包括：sys_job_log, job_log, scheduler_job_log。

## English Content
system_job_log means: Scheduled job execution logs. By default it queries table sys_job_log from mysql_main / emscloud.Default returned fields: job_log_id, job_name, job_group, invoke_target, job_message, status, exception_info, create_time. Aliases: sys_job_log, job_log, scheduler_job_log.

## Keywords ZH
system_job_log, sys_job_log, job_log, scheduler_job_log, Scheduled job execution logs

## Keywords EN
system_job_log, sys_job_log, job_log, scheduler_job_log, Scheduled job execution logs

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "system_job_log",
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
system_job_log

## Related Docs
usage_system_job_log_list

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
