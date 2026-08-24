# 指标定义：export_record / Metric definition: export_record

- `doc_id`: `metric_export_record`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `export_record`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
export_record 是一个 table 类 metric，默认查询模式为 list。

## English Summary
export_record is a table metric with default query_mode list.

## 中文内容
export_record 的含义是：Export records。默认查询表 export_record，数据源为 mysql_main / emscloud。默认返回字段：export_id, export_user, site_code, scope, export_from, export_to, resolution, file_format, export_time。别名包括：export_history。

## English Content
export_record means: Export records. By default it queries table export_record from mysql_main / emscloud.Default returned fields: export_id, export_user, site_code, scope, export_from, export_to, resolution, file_format, export_time. Aliases: export_history.

## Keywords ZH
export_record, export_history, Export records

## Keywords EN
export_record, export_history, Export records

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "export_record",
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
export_record

## Related Docs
usage_export_record_list

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
