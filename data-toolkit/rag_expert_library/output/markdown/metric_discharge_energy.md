# 指标定义：discharge_energy / Metric definition: discharge_energy

- `doc_id`: `metric_discharge_energy`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `discharge_energy`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
discharge_energy 是一个 timeseries 类 metric，默认查询模式为 latest。

## English Summary
discharge_energy is a timeseries metric with default query_mode latest.

## 中文内容
discharge_energy 的含义是：Accumulated discharge energy。默认从 tdengine_http / ems_cloud 中定位表与字段。候选字段按优先级依次尝试：ac_discharge_energy, pcs_ac_accumulated_discharge_energy, cabinet_total_discharge_energy。别名包括：ac_discharge_energy, discharge_energy_total。

## English Content
discharge_energy means: Accumulated discharge energy. By default it resolves tables and fields from tdengine_http / ems_cloud.Candidate fields are tried in priority order: ac_discharge_energy, pcs_ac_accumulated_discharge_energy, cabinet_total_discharge_energy. Aliases: ac_discharge_energy, discharge_energy_total.

## Keywords ZH
discharge_energy, ac_discharge_energy, discharge_energy_total, Accumulated discharge energy

## Keywords EN
discharge_energy, ac_discharge_energy, discharge_energy_total, Accumulated discharge energy

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "discharge_energy",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
discharge_energy

## Related Docs
usage_discharge_energy_latest

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
