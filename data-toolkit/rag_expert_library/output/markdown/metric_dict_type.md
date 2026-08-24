# 指标定义：dict_type / Metric definition: dict_type

- `doc_id`: `metric_dict_type`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `dict_type`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
dict_type 是一个 table 类 metric，默认查询模式为 list。

## English Summary
dict_type is a table metric with default query_mode list.

## 中文内容
dict_type 的含义是：Dictionary type records。默认查询表 sys_dict_type，数据源为 mysql_main / emscloud。默认返回字段：dict_id, dict_name, dict_type, status, remark。别名包括：sys_dict_type, dictionary_type。

## English Content
dict_type means: Dictionary type records. By default it queries table sys_dict_type from mysql_main / emscloud.Default returned fields: dict_id, dict_name, dict_type, status, remark. Aliases: sys_dict_type, dictionary_type.

## Keywords ZH
dict_type, sys_dict_type, dictionary_type, Dictionary type records

## Keywords EN
dict_type, sys_dict_type, dictionary_type, Dictionary type records

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "dict_type",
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
dict_type

## Related Docs
usage_dict_type_list

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
