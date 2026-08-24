# fields 参数说明 / fields argument rule

- `doc_id`: `protocol_fields_argument`
- `doc_type`: `tool_protocol`
- `tool`: `get_data`
- `metric`: `None`
- `query_mode`: `None`
- `category`: `None`
- `priority`: `medium`

## 中文摘要
说明如何通过 fields 控制返回字段。

## English Summary
Explains how to use fields to control returned columns.

## 中文内容
当你只想取部分字段时，可以在 args.fields 中显式列出字段名。fields 常用于多相电压、多相电流等多列指标。

## English Content
When only part of the columns are needed, explicitly list them in args.fields. fields is especially useful for multi-column metrics such as phase voltages or phase currents.

## Keywords ZH
fields, 返回字段, 指定列

## Keywords EN
fields, columns, selected fields

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "grid_voltage",
    "query_mode": "range",
    "start_time": "2026-03-20T00:00:00Z",
    "end_time": "2026-03-20T01:00:00Z",
    "fields": [
      "grid_phase_a_voltage",
      "grid_phase_b_voltage"
    ],
    "limit": 50
  }
}
```

## Example Response
```json
null
```

## Related Metrics
grid_voltage, grid_current

## Related Docs
protocol_query_mode_range

## Source Files
TOOL_SPEC.md, DATA_METRIC_GUIDE.md
