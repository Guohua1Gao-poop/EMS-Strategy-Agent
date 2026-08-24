# 指标定义：site_configuration / Metric definition: site_configuration

- `doc_id`: `metric_site_configuration`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `site_configuration`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
site_configuration 是一个 table 类 metric，默认查询模式为 list。

## English Summary
site_configuration is a table metric with default query_mode list.

## 中文内容
site_configuration 的含义是：Site configuration。默认查询表 site_configuration，数据源为 mysql_main / emscloud。默认返回字段：site_code, mode, slave_number, dcdc_enable, dcdc_power_limit, pcs_power_limit, grid_side_meter_enable, pv_side_meter_enable, pv_inverter_communication_enable, transformer_available_capacity, forced_charge_discharge_enable, forced_protection_soc, forced_charge_release_soc, discharge_cut_off_soc, forced_charge_trigger_soc, phase_a_power, phase_b_power, phase_c_power。别名包括：site_config, ems_site_config。

## English Content
site_configuration means: Site configuration. By default it queries table site_configuration from mysql_main / emscloud.Default returned fields: site_code, mode, slave_number, dcdc_enable, dcdc_power_limit, pcs_power_limit, grid_side_meter_enable, pv_side_meter_enable, pv_inverter_communication_enable, transformer_available_capacity, forced_charge_discharge_enable, forced_protection_soc, forced_charge_release_soc, discharge_cut_off_soc, forced_charge_trigger_soc, phase_a_power, phase_b_power, phase_c_power. Aliases: site_config, ems_site_config.

## Keywords ZH
site_configuration, site_config, ems_site_config, Site configuration

## Keywords EN
site_configuration, site_config, ems_site_config, Site configuration

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "site_configuration",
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
site_configuration

## Related Docs
usage_site_configuration_list

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
