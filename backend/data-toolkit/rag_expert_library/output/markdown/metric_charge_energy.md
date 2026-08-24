# 指标定义：charge_energy / Metric definition: charge_energy

- `doc_id`: `metric_charge_energy`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `charge_energy`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
charge_energy 是一个 timeseries 类 metric，默认查询模式为 latest。

## English Summary
charge_energy is a timeseries metric with default query_mode latest.

## 中文内容
charge_energy 的含义是：Accumulated charge energy。默认从 tdengine_http / ems_cloud 中定位表与字段。候选字段按优先级依次尝试：ac_charge_energy, pcs_ac_accumulated_charge_energy, cabinet_total_charge_energy。别名包括：ac_charge_energy, charge_energy_total。

## English Content
charge_energy means: Accumulated charge energy. By default it resolves tables and fields from tdengine_http / ems_cloud.Candidate fields are tried in priority order: ac_charge_energy, pcs_ac_accumulated_charge_energy, cabinet_total_charge_energy. Aliases: ac_charge_energy, charge_energy_total.

## Keywords ZH
charge_energy, ac_charge_energy, charge_energy_total, Accumulated charge energy

## Keywords EN
charge_energy, ac_charge_energy, charge_energy_total, Accumulated charge energy

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "charge_energy",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
charge_energy

## Related Docs
usage_charge_energy_latest

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
