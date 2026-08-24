# Agent Data Toolkit

Unified read-only toolkit for agent-driven access to MySQL and TDengine HTTP data sources.

## Available tools

- `get_data`
- `list_sources`
- `list_databases`
- `list_tables`
- `describe_table`
- `preview_table`
- `query_table`
- `query_timeseries`
- `query_sql`

## Run examples

```powershell
python tool_cli.py --tool list_sources --args "{}"
python tool_cli.py --tool list_databases --args-file examples\list_mysql_databases.json
python tool_cli.py --tool list_tables --args-file examples\list_td_tables.json
python tool_cli.py --tool describe_table --args-file examples\describe_td_table.json
python tool_cli.py --tool preview_table --args-file examples\preview_td_table.json
python tool_cli.py --tool query_timeseries --args-file examples\query_td_timeseries.json
python tool_cli.py --tool get_data --args-file examples\get_data_soc_latest.json
python tool_cli.py --tool get_data --args-file examples\get_data_soc_range.json
python tool_cli.py --tool get_data --args-file examples\get_data_power_latest.json
python tool_cli.py --tool get_data --args-file examples\get_data_device_info.json
```

## Unified semantic access

Use `get_data` when you want a business metric directly instead of manually finding tables and fields.

Examples:

- latest SOC: `{"metric":"soc","query_mode":"latest"}`
- SOC over a time range: `{"metric":"soc","query_mode":"range","start_time":"2026-03-20T00:00:00Z","end_time":"2026-03-21T00:00:00Z"}`
- latest power: `{"metric":"power","query_mode":"latest"}`
- device info list: `{"metric":"device_info","query_mode":"list","limit":5}`

Detailed metric coverage and usage guide:

- `DATA_METRIC_GUIDE.md`
- `TOOL_SPEC.md`
- `INTERACTIVE_TEST_GUIDE.md`

## Interactive tool-call test

This entry is for testing how a natural-language question is converted into a standard tool call before any real data query is executed.

```powershell
chcp 65001
python interactive_rag_test.py
```

Example questions:

- `SOC是多少`
- `查询某时间段内SOC变化`
- `如何查看设备信息`
- `查看操作日志`

The script prints:

- recommended tool
- suggested args
- missing args
- simulated agent call steps
- copyable JSON tool request

## Test API

```powershell
uvicorn test_api:app --host 127.0.0.1 --port 8000
```

Then open:

- `http://127.0.0.1:8000/health`
- `http://127.0.0.1:8000/tools`
- `http://127.0.0.1:8000/docs`

Invoke example:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/invoke -ContentType "application/json" -Body '{"tool":"list_sources","args":{}}'
```

## RAG guidance test API

This API is for testing the natural-language to tool-call mapping.

```powershell
python -m uvicorn rag_test_api:app --host 127.0.0.1 --port 8002
```

Example:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8002/ask -ContentType "application/json" -Body '{"question":"SOC是多少","top_k":5}'
```

## DeepSeek LLM Tool Test

Fill your own key first:

```powershell
$env:DEEPSEEK_API_KEY="your_key_here"
```

Run a prompt:

```powershell
python deepseek_llm_tool_test.py --prompt "请读取 ems_cloud 中最近一条 SOC 数据，并说明你用了哪些工具"
```

The runner will print:

- the raw LLM output
- any tool calls requested by the model
- each tool result
- the final answer

## Notes

- The toolkit enforces read-only SQL.
- Tool configuration lives in `toolkit_config.json`.
- TDengine TCP is not included in this package yet; current TDengine access uses HTTP.
