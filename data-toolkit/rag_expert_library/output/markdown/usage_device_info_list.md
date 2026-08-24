# 如何调用 device_info（list） / How to call device_info (list)

- `doc_id`: `usage_device_info_list`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `device_info`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `high`

## 中文摘要
给出 device_info 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for device_info.

## 中文内容
当用户想查询 device_info 对应的记录列表时，调用 get_data，metric=device_info，query_mode=list。

## English Content
When the user wants a record list for device_info, call get_data with metric=device_info and query_mode=list.

## Keywords ZH
device_info, devices, device, 怎么查, 如何调用

## Keywords EN
device_info, devices, device, how to query, how to call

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
metric_device_info

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
