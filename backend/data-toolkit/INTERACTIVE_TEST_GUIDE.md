# Interactive Test Guide

## Purpose

Use this guide to test how natural-language questions are translated into the unified tool call:

- tool name: `get_data`
- tool args: `metric`, `query_mode`, and optional `start_time` / `end_time`

This test layer does not query the database directly. It simulates how an agent decides which tool to call and with what arguments.

## Interactive CLI

Run:

```powershell
chcp 65001
python interactive_rag_test.py
```

Then type a question in Chinese or English.

Example inputs:

- `SOC是多少`
- `查询某时间段内SOC变化`
- `2026-05-01 00:00:00 到 2026-05-02 00:00:00 的SOC变化`
- `如何查看设备信息`
- `查看操作日志`

Example output structure:

```json
{
  "recommended_tool": "get_data",
  "suggested_args": {
    "metric": "soc",
    "query_mode": "latest"
  },
  "missing_args": [],
  "tool_request": {
    "tool": "get_data",
    "args": {
      "metric": "soc",
      "query_mode": "latest"
    }
  }
}
```

What each field means:

- `recommended_tool`: the tool the agent should call
- `suggested_args`: the inferred argument object
- `missing_args`: required arguments that are still missing
- `tool_request`: the final copyable tool call payload
- `agent_steps`: the simulated reasoning steps for the tool-calling workflow
- `matched_docs`: matched expert-library entries that explain the call

## HTTP Test API

Run:

```powershell
python -m uvicorn rag_test_api:app --host 127.0.0.1 --port 8002
```

Health check:

```powershell
Invoke-RestMethod -Method Get -Uri http://127.0.0.1:8002/health
```

Ask a question:

```powershell
Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8002/ask `
  -ContentType "application/json" `
  -Body '{"question":"SOC是多少","top_k":5}'
```

Range-query example:

```powershell
Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8002/ask `
  -ContentType "application/json" `
  -Body '{"question":"查询某时间段内SOC变化","top_k":5}'
```

Expected range output behavior:

- `recommended_tool` is `get_data`
- `suggested_args.metric` is `soc`
- `suggested_args.query_mode` is `range`
- `missing_args` contains `start_time` and `end_time`

## Typical Test Cases

1. Latest metric value

Input:

```text
SOC是多少
```

Expected result:

- tool: `get_data`
- args: `{"metric":"soc","query_mode":"latest"}`

2. Range metric query without explicit time

Input:

```text
查询某时间段内SOC变化
```

Expected result:

- tool: `get_data`
- args: `{"metric":"soc","query_mode":"range"}`
- missing args: `["start_time","end_time"]`

3. Range metric query with explicit time

Input:

```text
2026-05-01 00:00:00 到 2026-05-02 00:00:00 的SOC变化
```

Expected result:

- tool: `get_data`
- args include:
  - `metric = soc`
  - `query_mode = range`
  - `start_time = 2026-05-01T00:00:00Z`
  - `end_time = 2026-05-02T00:00:00Z`

4. Business table query

Input:

```text
如何查看设备信息
```

Expected result:

- tool: `get_data`
- args: `{"metric":"device_info","query_mode":"list"}`

5. System log query

Input:

```text
查看操作日志
```

Expected result:

- tool: `get_data`
- args: `{"metric":"operation_log","query_mode":"list"}`

## How To Continue After This Test

If the returned `tool_request` matches your expectation, the next step is to pass that payload into the real toolkit:

```json
{
  "tool": "get_data",
  "args": {
    "metric": "soc",
    "query_mode": "latest"
  }
}
```

You can execute the real call with:

```powershell
python tool_cli.py --tool get_data --args "{\"metric\":\"soc\",\"query_mode\":\"latest\"}"
```
