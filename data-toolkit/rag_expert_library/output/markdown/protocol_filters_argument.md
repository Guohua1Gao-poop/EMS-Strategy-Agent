# filters 参数说明 / filters argument rule

- `doc_id`: `protocol_filters_argument`
- `doc_type`: `tool_protocol`
- `tool`: `get_data`
- `metric`: `None`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
说明如何在表类查询中使用 filters。

## English Summary
Explains how to use filters in table-oriented queries.

## 中文内容
filters 适用于 table 类型 metric，例如设备、工单、日志等。每个条件包括 field、op、value。

## English Content
filters are used for table metrics such as devices, work orders, and logs. Each condition includes field, op, and value.

## Keywords ZH
filters, 筛选条件, where 条件

## Keywords EN
filters, conditions, where clause

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "device_info",
    "query_mode": "list",
    "filters": [
      {
        "field": "type",
        "op": "=",
        "value": "BMS"
      }
    ],
    "limit": 20
  }
}
```

## Example Response
```json
null
```

## Related Metrics
device_info, work_order

## Related Docs
protocol_query_mode_list

## Source Files
TOOL_SPEC.md, DATA_METRIC_GUIDE.md
