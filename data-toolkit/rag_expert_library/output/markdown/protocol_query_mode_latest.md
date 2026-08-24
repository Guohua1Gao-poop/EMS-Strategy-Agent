# latest 查询模式说明 / latest query mode rule

- `doc_id`: `protocol_query_mode_latest`
- `doc_type`: `tool_protocol`
- `tool`: `get_data`
- `metric`: `None`
- `query_mode`: `latest`
- `category`: `None`
- `priority`: `high`

## 中文摘要
说明 latest 模式用于查询最新一条记录。

## English Summary
Explains that latest mode is used to query the most recent record.

## 中文内容
latest 模式适合查询最新 SOC、最新功率、最新温度等。通常不需要提供 start_time/end_time。

## English Content
latest mode is suitable for querying the newest SOC, newest power, newest temperature, and similar values. It usually does not require start_time or end_time.

## Keywords ZH
latest, 最新值, 最近一条

## Keywords EN
latest, latest value, most recent

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "power",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
soc, power

## Related Docs
protocol_get_data_request, protocol_query_mode_range

## Source Files
TOOL_SPEC.md, DATA_METRIC_GUIDE.md
