# 指标定义：device_info / Metric definition: device_info

- `doc_id`: `metric_device_info`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `device_info`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `high`

## 中文摘要
device_info 是一个 table 类 metric，默认查询模式为 list。

## English Summary
device_info is a table metric with default query_mode list.

## 中文内容
device_info 的含义是：Device information。默认查询表 device_info，数据源为 mysql_main / emscloud。默认返回字段：site_code, ems_id, device_id, device_name, type, role, active。别名包括：devices, device。

## English Content
device_info means: Device information. By default it queries table device_info from mysql_main / emscloud.Default returned fields: site_code, ems_id, device_id, device_name, type, role, active. Aliases: devices, device.

## Keywords ZH
device_info, devices, device, Device information

## Keywords EN
device_info, devices, device, Device information

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "device_info",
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
device_info

## Related Docs
usage_device_info_list

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
