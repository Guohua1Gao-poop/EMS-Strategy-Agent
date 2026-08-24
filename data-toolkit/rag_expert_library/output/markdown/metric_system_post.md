# 指标定义：system_post / Metric definition: system_post

- `doc_id`: `metric_system_post`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `system_post`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
system_post 是一个 table 类 metric，默认查询模式为 list。

## English Summary
system_post is a table metric with default query_mode list.

## 中文内容
system_post 的含义是：System post records。默认查询表 sys_post，数据源为 mysql_main / emscloud。默认返回字段：post_id, post_code, post_name, post_sort, status, remark。别名包括：sys_post, post_info。

## English Content
system_post means: System post records. By default it queries table sys_post from mysql_main / emscloud.Default returned fields: post_id, post_code, post_name, post_sort, status, remark. Aliases: sys_post, post_info.

## Keywords ZH
system_post, sys_post, post_info, System post records

## Keywords EN
system_post, sys_post, post_info, System post records

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "system_post",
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
system_post

## Related Docs
usage_system_post_list

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
