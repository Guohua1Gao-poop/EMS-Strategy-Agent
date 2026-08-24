# 指标定义：station_info / Metric definition: station_info

- `doc_id`: `metric_station_info`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `station_info`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `high`

## 中文摘要
station_info 是一个 table 类 metric，默认查询模式为 list。

## English Summary
station_info is a table metric with default query_mode list.

## 中文内容
station_info 的含义是：Station information。默认查询表 station_info，数据源为 mysql_main / emscloud。默认返回字段：station_id, station_name, timezone, owner, site_alias, station_location, online_status, organization_name, primary_region, labels, tags。别名包括：station, site_info。

## English Content
station_info means: Station information. By default it queries table station_info from mysql_main / emscloud.Default returned fields: station_id, station_name, timezone, owner, site_alias, station_location, online_status, organization_name, primary_region, labels, tags. Aliases: station, site_info.

## Keywords ZH
station_info, station, site_info, Station information

## Keywords EN
station_info, station, site_info, Station information

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "station_info",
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
station_info

## Related Docs
usage_station_info_list

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
