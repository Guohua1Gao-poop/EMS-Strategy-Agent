# 指标定义：system_config / Metric definition: system_config

- `doc_id`: `metric_system_config`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `system_config`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
system_config 是一个 table 类 metric，默认查询模式为 list。

## English Summary
system_config is a table metric with default query_mode list.

## 中文内容
system_config 的含义是：System configuration values。默认查询表 sys_config，数据源为 mysql_main / emscloud。默认返回字段：config_id, config_name, config_key, config_value, config_type, remark。别名包括：sys_config, platform_config。

## English Content
system_config means: System configuration values. By default it queries table sys_config from mysql_main / emscloud.Default returned fields: config_id, config_name, config_key, config_value, config_type, remark. Aliases: sys_config, platform_config.

## Keywords ZH
system_config, sys_config, platform_config, System configuration values

## Keywords EN
system_config, sys_config, platform_config, System configuration values

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "system_config",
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
system_config

## Related Docs
usage_system_config_list

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
