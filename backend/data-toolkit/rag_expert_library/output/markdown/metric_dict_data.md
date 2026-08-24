# 指标定义：dict_data / Metric definition: dict_data

- `doc_id`: `metric_dict_data`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `dict_data`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
dict_data 是一个 table 类 metric，默认查询模式为 list。

## English Summary
dict_data is a table metric with default query_mode list.

## 中文内容
dict_data 的含义是：Dictionary data records。默认查询表 sys_dict_data，数据源为 mysql_main / emscloud。默认返回字段：dict_code, dict_sort, dict_label, dict_value, dict_type, css_class, list_class, is_default, status, remark。别名包括：sys_dict_data, dictionary_data。

## English Content
dict_data means: Dictionary data records. By default it queries table sys_dict_data from mysql_main / emscloud.Default returned fields: dict_code, dict_sort, dict_label, dict_value, dict_type, css_class, list_class, is_default, status, remark. Aliases: sys_dict_data, dictionary_data.

## Keywords ZH
dict_data, sys_dict_data, dictionary_data, Dictionary data records

## Keywords EN
dict_data, sys_dict_data, dictionary_data, Dictionary data records

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "dict_data",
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
dict_data

## Related Docs
usage_dict_data_list

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
