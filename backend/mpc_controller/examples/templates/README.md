# XLSX Templates

## price_template.xlsx

- Sheet: first sheet only
- Required columns: `buy_price`, `sell_price`
- Unit: currency per kWh
- One row = one coarse control step
- Row order must match the scheduling horizon order
- Current template keeps one day of coarse price data
- Sampling interval: 15 minutes
- Current file is populated from `电价.xlsx` with 96 data rows

## pv_load_template.xlsx

- Sheet: first sheet only
- Required columns: `time`, `pvpower(W)`, `loadpower(W)`
- Time format: `YYYY/MM/DD HH:MM:SS`
- PV and load units: `W`
- Rows must be in non-decreasing time order
- Timestamps cannot repeat
- Current template keeps one day of fine PV/load data
- Sampling interval: source 31-second series
- Current file is populated from `pvandload.xlsx` with 2779 data rows

The current ingest logic reads only the first sheet and matches columns by header name.