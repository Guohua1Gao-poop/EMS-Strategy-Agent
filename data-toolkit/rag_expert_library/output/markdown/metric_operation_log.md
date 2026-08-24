# 指标定义：operation_log / Metric definition: operation_log

- `doc_id`: `metric_operation_log`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `operation_log`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
operation_log 是一个 table 类 metric，默认查询模式为 list。

## English Summary
operation_log is a table metric with default query_mode list.

## 中文内容
operation_log 的含义是：Operation audit logs。默认查询表 sys_oper_log，数据源为 mysql_main / emscloud。默认返回字段：oper_id, title, business_type, method, request_method, oper_name, dept_name, oper_url, oper_ip, status, error_msg, oper_time, cost_time。别名包括：sys_oper_log, oper_log, audit_log。

## English Content
operation_log means: Operation audit logs. By default it queries table sys_oper_log from mysql_main / emscloud.Default returned fields: oper_id, title, business_type, method, request_method, oper_name, dept_name, oper_url, oper_ip, status, error_msg, oper_time, cost_time. Aliases: sys_oper_log, oper_log, audit_log.

## Keywords ZH
operation_log, sys_oper_log, oper_log, audit_log, Operation audit logs

## Keywords EN
operation_log, sys_oper_log, oper_log, audit_log, Operation audit logs

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "operation_log",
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
operation_log

## Related Docs
usage_operation_log_list

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
