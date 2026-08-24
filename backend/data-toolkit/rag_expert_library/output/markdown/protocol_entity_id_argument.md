# entity_id 参数说明 / entity_id argument rule

- `doc_id`: `protocol_entity_id_argument`
- `doc_type`: `tool_protocol`
- `tool`: `get_data`
- `metric`: `None`
- `query_mode`: `None`
- `category`: `None`
- `priority`: `medium`

## 中文摘要
说明如何通过 entity_id 精确筛选某个业务实体。

## English Summary
Explains how entity_id can be used to narrow results to a specific business entity.

## 中文内容
entity_id 会根据 metric 对应的 entity_field 自动转成筛选条件。例如 device_info 会按 device_id 过滤。

## English Content
entity_id is automatically mapped to the metric's entity_field. For example, device_info will filter by device_id.

## Keywords ZH
entity_id, 设备ID, 实体筛选

## Keywords EN
entity_id, device id, entity filter

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "device_info",
    "query_mode": "list",
    "entity_id": "BMS_client002_1_4_1_2"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
device_info, station_info, work_order

## Related Docs
protocol_query_mode_list

## Source Files
TOOL_SPEC.md, metric_catalog.json
