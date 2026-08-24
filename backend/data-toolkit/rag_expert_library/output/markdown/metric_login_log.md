# 指标定义：login_log / Metric definition: login_log

- `doc_id`: `metric_login_log`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `login_log`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
login_log 是一个 table 类 metric，默认查询模式为 list。

## English Summary
login_log is a table metric with default query_mode list.

## 中文内容
login_log 的含义是：Login information logs。默认查询表 sys_logininfor，数据源为 mysql_main / emscloud。默认返回字段：info_id, user_name, ipaddr, login_location, browser, os, status, msg, login_time。别名包括：sys_logininfor, login_info, login_log。

## English Content
login_log means: Login information logs. By default it queries table sys_logininfor from mysql_main / emscloud.Default returned fields: info_id, user_name, ipaddr, login_location, browser, os, status, msg, login_time. Aliases: sys_logininfor, login_info, login_log.

## Keywords ZH
login_log, sys_logininfor, login_info, login_log, Login information logs

## Keywords EN
login_log, sys_logininfor, login_info, login_log, Login information logs

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "login_log",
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
login_log

## Related Docs
usage_login_log_list

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
