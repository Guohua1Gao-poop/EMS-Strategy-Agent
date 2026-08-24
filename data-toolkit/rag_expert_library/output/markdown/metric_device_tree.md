# 指标定义：device_tree / Metric definition: device_tree

- `doc_id`: `metric_device_tree`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `device_tree`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
device_tree 是一个 table 类 metric，默认查询模式为 list。

## English Summary
device_tree is a table metric with default query_mode list.

## 中文内容
device_tree 的含义是：Device tree hierarchy。默认查询表 device_tree，数据源为 mysql_main / emscloud。默认返回字段：id, site_code, device_id, parent_device_id, sort_no, create_time。别名包括：device_hierarchy, device_parent。

## English Content
device_tree means: Device tree hierarchy. By default it queries table device_tree from mysql_main / emscloud.Default returned fields: id, site_code, device_id, parent_device_id, sort_no, create_time. Aliases: device_hierarchy, device_parent.

## Keywords ZH
device_tree, device_hierarchy, device_parent, Device tree hierarchy

## Keywords EN
device_tree, device_hierarchy, device_parent, Device tree hierarchy

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "device_tree",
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
device_tree

## Related Docs
usage_device_tree_list

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
