# 指标定义：system_job / Metric definition: system_job

- `doc_id`: `metric_system_job`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `system_job`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
system_job 是一个 table 类 metric，默认查询模式为 list。

## English Summary
system_job is a table metric with default query_mode list.

## 中文内容
system_job 的含义是：Scheduled job definitions。默认查询表 sys_job，数据源为 mysql_main / emscloud。默认返回字段：job_id, job_name, job_group, invoke_target, cron_expression, misfire_policy, concurrent, status, remark。别名包括：sys_job, job_info, scheduler_job。

## English Content
system_job means: Scheduled job definitions. By default it queries table sys_job from mysql_main / emscloud.Default returned fields: job_id, job_name, job_group, invoke_target, cron_expression, misfire_policy, concurrent, status, remark. Aliases: sys_job, job_info, scheduler_job.

## Keywords ZH
system_job, sys_job, job_info, scheduler_job, Scheduled job definitions

## Keywords EN
system_job, sys_job, job_info, scheduler_job, Scheduled job definitions

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "system_job",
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
system_job

## Related Docs
usage_system_job_list

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
