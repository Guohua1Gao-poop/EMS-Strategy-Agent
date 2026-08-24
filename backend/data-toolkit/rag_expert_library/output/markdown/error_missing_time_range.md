# range 模式缺少时间参数时怎么办 / What to do when range mode misses time arguments

- `doc_id`: `error_missing_time_range`
- `doc_type`: `error_recovery`
- `tool`: `get_data`
- `metric`: `None`
- `query_mode`: `range`
- `category`: `timeseries`
- `priority`: `high`

## 中文摘要
说明 range 查询缺少 start_time 或 end_time 时的处理方式。

## English Summary
Explains what to do when start_time or end_time is missing in range mode.

## 中文内容
如果要看时间段变化，必须补齐 start_time 和 end_time。若用户没有给出，就应该先追问时间范围，而不是直接猜测。

## English Content
When querying a time range, both start_time and end_time must be provided. If the user did not specify them, ask for the missing time range instead of guessing.

## Keywords ZH
range, start_time, end_time, 缺少时间

## Keywords EN
range, start_time, end_time, missing time

## Example Request
```json
null
```

## Example Response
```json
null
```

## Related Metrics
soc, power

## Related Docs
protocol_query_mode_range

## Source Files
TOOL_SPEC.md
