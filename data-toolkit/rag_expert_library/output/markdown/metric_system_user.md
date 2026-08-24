# 指标定义：system_user / Metric definition: system_user

- `doc_id`: `metric_system_user`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `system_user`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
system_user 是一个 table 类 metric，默认查询模式为 list。

## English Summary
system_user is a table metric with default query_mode list.

## 中文内容
system_user 的含义是：System user records。默认查询表 sys_user，数据源为 mysql_main / emscloud。默认返回字段：user_id, dept_id, user_name, nick_name, user_type, email, access_level, scope, phonenumber, status, login_ip, login_date。别名包括：sys_user, user_account。

## English Content
system_user means: System user records. By default it queries table sys_user from mysql_main / emscloud.Default returned fields: user_id, dept_id, user_name, nick_name, user_type, email, access_level, scope, phonenumber, status, login_ip, login_date. Aliases: sys_user, user_account.

## Keywords ZH
system_user, sys_user, user_account, System user records

## Keywords EN
system_user, sys_user, user_account, System user records

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "system_user",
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
system_user

## Related Docs
usage_system_user_list

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
