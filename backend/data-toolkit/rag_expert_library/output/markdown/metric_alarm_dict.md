# 指标定义：alarm_dict / Metric definition: alarm_dict

- `doc_id`: `metric_alarm_dict`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `alarm_dict`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
alarm_dict 是一个 table 类 metric，默认查询模式为 list。

## English Summary
alarm_dict is a table metric with default query_mode list.

## 中文内容
alarm_dict 的含义是：Alarm type dictionary。默认查询表 ems_alarm_type_dict，数据源为 mysql_main / emscloud。默认返回字段：id, type_code, type_name, type_name_cn, device_type, category, description, enabled, sort_order。别名包括：alarm_type_dict, alarm_dictionary。

## English Content
alarm_dict means: Alarm type dictionary. By default it queries table ems_alarm_type_dict from mysql_main / emscloud.Default returned fields: id, type_code, type_name, type_name_cn, device_type, category, description, enabled, sort_order. Aliases: alarm_type_dict, alarm_dictionary.

## Keywords ZH
alarm_dict, alarm_type_dict, alarm_dictionary, Alarm type dictionary

## Keywords EN
alarm_dict, alarm_type_dict, alarm_dictionary, Alarm type dictionary

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "alarm_dict",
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
alarm_dict

## Related Docs
usage_alarm_dict_list

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
