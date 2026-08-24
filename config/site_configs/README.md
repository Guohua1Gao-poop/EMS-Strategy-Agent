# Site Professional Configs

Each site can have one JSON file named `{site_id}.json`.

These values are engineering constraints used by MPC. Ordinary strategy users should not edit them from the strategy page.

Required fields:

- `battery_capacity_kwh`
- `p_ch_max_kw`
- `p_dis_max_kw`
- `grid_import_limit_kw`
- `grid_export_limit_kw`
- `soc_min_default`
- `soc_max_default`
- `timezone`

Recommended for `MPC_Control` current-based model:

- `nominal_voltage_v`
- or `nominal_capacity_ah`

If these are absent, the Agent adapter keeps compatibility by deriving Ah from
`battery_capacity_kwh` with a conservative default nominal voltage assumption.
That is acceptable for shadow comparison, but production use of `MPC_Control`
should use the site's real DC nominal voltage or Ah rating.

Forecast-related fields used by ForecastService:

- `pv_capacity_kw`
- `inverter_limit_kw`
- `default_load_kw`
- `default_price_buy`
- `default_price_sell`
