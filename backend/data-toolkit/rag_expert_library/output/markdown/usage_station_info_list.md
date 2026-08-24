# 如何调用 station_info（list） / How to call station_info (list)

- `doc_id`: `usage_station_info_list`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `station_info`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `high`

## 中文摘要
给出 station_info 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for station_info.

## 中文内容
当用户想查询 station_info 对应的记录列表时，调用 get_data，metric=station_info，query_mode=list。

## English Content
When the user wants a record list for station_info, call get_data with metric=station_info and query_mode=list.

## Keywords ZH
station_info, station, site_info, 怎么查, 如何调用

## Keywords EN
station_info, station, site_info, how to query, how to call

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
metric_station_info

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
