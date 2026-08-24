# 指标定义：optimization_config / Metric definition: optimization_config

- `doc_id`: `metric_optimization_config`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `optimization_config`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
optimization_config 是一个 table 类 metric，默认查询模式为 list。

## English Summary
optimization_config is a table metric with default query_mode list.

## 中文内容
optimization_config 的含义是：Site optimization config。默认查询表 site_optimization_config，数据源为 mysql_main / emscloud。默认返回字段：config_id, site_id, sync_status, last_sync_time, last_sync_result, version, config_json。别名包括：site_optimization, optimization。

## English Content
optimization_config means: Site optimization config. By default it queries table site_optimization_config from mysql_main / emscloud.Default returned fields: config_id, site_id, sync_status, last_sync_time, last_sync_result, version, config_json. Aliases: site_optimization, optimization.

## Keywords ZH
optimization_config, site_optimization, optimization, Site optimization config

## Keywords EN
optimization_config, site_optimization, optimization, Site optimization config

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "optimization_config",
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
optimization_config

## Related Docs
usage_optimization_config_list

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
