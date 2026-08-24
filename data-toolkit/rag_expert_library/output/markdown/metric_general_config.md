# 指标定义：general_config / Metric definition: general_config

- `doc_id`: `metric_general_config`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `general_config`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
general_config 是一个 table 类 metric，默认查询模式为 list。

## English Summary
general_config is a table metric with default query_mode list.

## 中文内容
general_config 的含义是：User general configuration。默认查询表 general_config，数据源为 mysql_main / emscloud。默认返回字段：user_id, default_landing_page, data_refresh_cadence, dashboard_language, number_date_format。别名包括：user_config, general_settings。

## English Content
general_config means: User general configuration. By default it queries table general_config from mysql_main / emscloud.Default returned fields: user_id, default_landing_page, data_refresh_cadence, dashboard_language, number_date_format. Aliases: user_config, general_settings.

## Keywords ZH
general_config, user_config, general_settings, User general configuration

## Keywords EN
general_config, user_config, general_settings, User general configuration

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "general_config",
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
general_config

## Related Docs
usage_general_config_list

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
