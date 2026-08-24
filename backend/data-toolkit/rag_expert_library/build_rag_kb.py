from __future__ import annotations

import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = Path(__file__).resolve().parent / "output"
MARKDOWN_DIR = OUTPUT_DIR / "markdown"


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def ensure_dirs() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    MARKDOWN_DIR.mkdir(parents=True, exist_ok=True)


def build_protocol_entries() -> list[dict[str, Any]]:
    return [
        {
            "doc_id": "protocol_get_data_request",
            "doc_type": "tool_protocol",
            "title_zh": "get_data 请求格式",
            "title_en": "get_data request format",
            "summary_zh": "说明如何构造 get_data 的统一请求体。",
            "summary_en": "Explains how to construct a unified get_data request body.",
            "keywords_zh": ["get_data", "请求格式", "调用格式", "参数结构"],
            "keywords_en": ["get_data", "request format", "tool call", "arguments"],
            "tool": "get_data",
            "metric": None,
            "query_mode": None,
            "category": None,
            "source_files": ["TOOL_SPEC.md", "DATA_METRIC_GUIDE.md"],
            "content_zh": (
                "调用 get_data 时，请使用统一结构：tool 固定为 get_data，args 至少包含 metric。"
                "如果是时序范围查询，通常还需要 start_time 和 end_time。"
            ),
            "content_en": (
                "When calling get_data, use a unified request structure: tool must be get_data, "
                "and args must contain at least metric. For time-range queries, start_time and end_time are usually required."
            ),
            "example_request": {
                "tool": "get_data",
                "args": {
                    "metric": "soc",
                    "query_mode": "latest"
                }
            },
            "example_response": None,
            "related_metrics": [],
            "related_docs": ["protocol_query_mode_latest", "protocol_query_mode_range"],
            "priority": "high",
        },
        {
            "doc_id": "protocol_query_mode_latest",
            "doc_type": "tool_protocol",
            "title_zh": "latest 查询模式说明",
            "title_en": "latest query mode rule",
            "summary_zh": "说明 latest 模式用于查询最新一条记录。",
            "summary_en": "Explains that latest mode is used to query the most recent record.",
            "keywords_zh": ["latest", "最新值", "最近一条"],
            "keywords_en": ["latest", "latest value", "most recent"],
            "tool": "get_data",
            "metric": None,
            "query_mode": "latest",
            "category": None,
            "source_files": ["TOOL_SPEC.md", "DATA_METRIC_GUIDE.md"],
            "content_zh": "latest 模式适合查询最新 SOC、最新功率、最新温度等。通常不需要提供 start_time/end_time。",
            "content_en": "latest mode is suitable for querying the newest SOC, newest power, newest temperature, and similar values. It usually does not require start_time or end_time.",
            "example_request": {
                "tool": "get_data",
                "args": {"metric": "power", "query_mode": "latest"}
            },
            "example_response": None,
            "related_metrics": ["soc", "power"],
            "related_docs": ["protocol_get_data_request", "protocol_query_mode_range"],
            "priority": "high",
        },
        {
            "doc_id": "protocol_query_mode_range",
            "doc_type": "tool_protocol",
            "title_zh": "range 查询模式说明",
            "title_en": "range query mode rule",
            "summary_zh": "说明 range 模式用于查询某时间段内的时序数据。",
            "summary_en": "Explains that range mode is used to query time-series data within a time range.",
            "keywords_zh": ["range", "时间段", "区间查询", "时序变化"],
            "keywords_en": ["range", "time range", "interval query", "time-series"],
            "tool": "get_data",
            "metric": None,
            "query_mode": "range",
            "category": "timeseries",
            "source_files": ["TOOL_SPEC.md", "DATA_METRIC_GUIDE.md"],
            "content_zh": "range 模式必须提供 start_time 和 end_time。常用于查看 SOC、功率、电压等随时间的变化。",
            "content_en": "range mode requires start_time and end_time. It is commonly used to inspect changes in SOC, power, voltage, and other time-series values.",
            "example_request": {
                "tool": "get_data",
                "args": {
                    "metric": "soc",
                    "query_mode": "range",
                    "start_time": "2026-03-20T00:00:00Z",
                    "end_time": "2026-03-21T00:00:00Z",
                    "limit": 100,
                    "order": "ASC"
                }
            },
            "example_response": None,
            "related_metrics": ["soc", "power", "grid_voltage"],
            "related_docs": ["protocol_get_data_request", "error_missing_time_range"],
            "priority": "high",
        },
        {
            "doc_id": "protocol_query_mode_list",
            "doc_type": "tool_protocol",
            "title_zh": "list 查询模式说明",
            "title_en": "list query mode rule",
            "summary_zh": "说明 list 模式用于查询 MySQL 表记录列表。",
            "summary_en": "Explains that list mode is used to query MySQL table records.",
            "keywords_zh": ["list", "列表查询", "表记录"],
            "keywords_en": ["list", "record list", "table query"],
            "tool": "get_data",
            "metric": None,
            "query_mode": "list",
            "category": "table",
            "source_files": ["TOOL_SPEC.md", "DATA_METRIC_GUIDE.md"],
            "content_zh": "list 模式适合查询设备、站点、告警、工单、系统日志等表记录信息，通常会配合 limit、filters 和 entity_id 使用。",
            "content_en": "list mode is suitable for querying table records such as devices, stations, alarms, work orders, and system logs. It is often used together with limit, filters, and entity_id.",
            "example_request": {
                "tool": "get_data",
                "args": {"metric": "device_info", "query_mode": "list", "limit": 20}
            },
            "example_response": None,
            "related_metrics": ["device_info", "station_info", "alarm_snapshot"],
            "related_docs": ["protocol_filters_argument", "protocol_entity_id_argument"],
            "priority": "high",
        },
        {
            "doc_id": "protocol_fields_argument",
            "doc_type": "tool_protocol",
            "title_zh": "fields 参数说明",
            "title_en": "fields argument rule",
            "summary_zh": "说明如何通过 fields 控制返回字段。",
            "summary_en": "Explains how to use fields to control returned columns.",
            "keywords_zh": ["fields", "返回字段", "指定列"],
            "keywords_en": ["fields", "columns", "selected fields"],
            "tool": "get_data",
            "metric": None,
            "query_mode": None,
            "category": None,
            "source_files": ["TOOL_SPEC.md", "DATA_METRIC_GUIDE.md"],
            "content_zh": "当你只想取部分字段时，可以在 args.fields 中显式列出字段名。fields 常用于多相电压、多相电流等多列指标。",
            "content_en": "When only part of the columns are needed, explicitly list them in args.fields. fields is especially useful for multi-column metrics such as phase voltages or phase currents.",
            "example_request": {
                "tool": "get_data",
                "args": {
                    "metric": "grid_voltage",
                    "query_mode": "range",
                    "start_time": "2026-03-20T00:00:00Z",
                    "end_time": "2026-03-20T01:00:00Z",
                    "fields": ["grid_phase_a_voltage", "grid_phase_b_voltage"],
                    "limit": 50
                }
            },
            "example_response": None,
            "related_metrics": ["grid_voltage", "grid_current"],
            "related_docs": ["protocol_query_mode_range"],
            "priority": "medium",
        },
        {
            "doc_id": "protocol_filters_argument",
            "doc_type": "tool_protocol",
            "title_zh": "filters 参数说明",
            "title_en": "filters argument rule",
            "summary_zh": "说明如何在表类查询中使用 filters。",
            "summary_en": "Explains how to use filters in table-oriented queries.",
            "keywords_zh": ["filters", "筛选条件", "where 条件"],
            "keywords_en": ["filters", "conditions", "where clause"],
            "tool": "get_data",
            "metric": None,
            "query_mode": "list",
            "category": "table",
            "source_files": ["TOOL_SPEC.md", "DATA_METRIC_GUIDE.md"],
            "content_zh": "filters 适用于 table 类型 metric，例如设备、工单、日志等。每个条件包括 field、op、value。",
            "content_en": "filters are used for table metrics such as devices, work orders, and logs. Each condition includes field, op, and value.",
            "example_request": {
                "tool": "get_data",
                "args": {
                    "metric": "device_info",
                    "query_mode": "list",
                    "filters": [{"field": "type", "op": "=", "value": "BMS"}],
                    "limit": 20
                }
            },
            "example_response": None,
            "related_metrics": ["device_info", "work_order"],
            "related_docs": ["protocol_query_mode_list"],
            "priority": "medium",
        },
        {
            "doc_id": "protocol_entity_id_argument",
            "doc_type": "tool_protocol",
            "title_zh": "entity_id 参数说明",
            "title_en": "entity_id argument rule",
            "summary_zh": "说明如何通过 entity_id 精确筛选某个业务实体。",
            "summary_en": "Explains how entity_id can be used to narrow results to a specific business entity.",
            "keywords_zh": ["entity_id", "设备ID", "实体筛选"],
            "keywords_en": ["entity_id", "device id", "entity filter"],
            "tool": "get_data",
            "metric": None,
            "query_mode": None,
            "category": None,
            "source_files": ["TOOL_SPEC.md", "metric_catalog.json"],
            "content_zh": "entity_id 会根据 metric 对应的 entity_field 自动转成筛选条件。例如 device_info 会按 device_id 过滤。",
            "content_en": "entity_id is automatically mapped to the metric's entity_field. For example, device_info will filter by device_id.",
            "example_request": {
                "tool": "get_data",
                "args": {
                    "metric": "device_info",
                    "query_mode": "list",
                    "entity_id": "BMS_client002_1_4_1_2"
                }
            },
            "example_response": None,
            "related_metrics": ["device_info", "station_info", "work_order"],
            "related_docs": ["protocol_query_mode_list"],
            "priority": "medium",
        },
        {
            "doc_id": "protocol_success_response",
            "doc_type": "tool_protocol",
            "title_zh": "get_data 成功响应格式",
            "title_en": "get_data success response format",
            "summary_zh": "说明成功响应中最重要的字段。",
            "summary_en": "Explains the most important fields in a successful response.",
            "keywords_zh": ["响应格式", "返回结果", "rows", "columns"],
            "keywords_en": ["response format", "result", "rows", "columns"],
            "tool": "get_data",
            "metric": None,
            "query_mode": None,
            "category": None,
            "source_files": ["TOOL_SPEC.md"],
            "content_zh": "成功响应通常包含 metric、query_mode、source、database、table、field、columns、rows、row_count。时序类结果重点查看 rows 中的时间和值；表类结果重点查看 rows 中的记录列表。",
            "content_en": "A successful response usually contains metric, query_mode, source, database, table, field, columns, rows, and row_count. For time-series results, focus on timestamp-value pairs in rows; for table results, focus on the returned record list.",
            "example_request": None,
            "example_response": {
                "ok": True,
                "data": {
                    "metric": "soc",
                    "query_mode": "latest",
                    "source": "tdengine_http",
                    "database": "ems_cloud",
                    "table": "bmu_common_client002_0_0_0_0",
                    "field": "soc",
                    "columns": ["ts", "soc"],
                    "rows": [["2026-03-27T07:08:31.220Z", 0]],
                    "row_count": 1
                }
            },
            "related_metrics": [],
            "related_docs": ["protocol_error_response"],
            "priority": "high",
        },
        {
            "doc_id": "protocol_error_response",
            "doc_type": "error_recovery",
            "title_zh": "get_data 失败响应格式",
            "title_en": "get_data error response format",
            "summary_zh": "说明失败时错误响应里应该重点看什么。",
            "summary_en": "Explains what to inspect in an error response.",
            "keywords_zh": ["错误响应", "error", "失败", "异常"],
            "keywords_en": ["error response", "failure", "exception"],
            "tool": "get_data",
            "metric": None,
            "query_mode": None,
            "category": None,
            "source_files": ["TOOL_SPEC.md"],
            "content_zh": "失败响应中重点看 error.code 和 error.message。常见错误包括未知 metric、range 缺少时间参数、查询结果为空或不支持的 query_mode。",
            "content_en": "In an error response, inspect error.code and error.message first. Common problems include unknown metric, missing time-range arguments for range mode, empty results, or unsupported query_mode.",
            "example_request": None,
            "example_response": {
                "detail": {
                    "ok": False,
                    "error": {"code": "ValueError", "message": "range query requires start_time and end_time"}
                }
            },
            "related_metrics": [],
            "related_docs": ["error_missing_time_range", "error_unknown_metric"],
            "priority": "high",
        },
    ]


def normalize_metric(metric_name: str, metric_spec: dict[str, Any]) -> dict[str, Any]:
    category = metric_spec["category"]
    query_mode = metric_spec.get("default_query_mode", "latest" if category == "timeseries" else "list")
    example_args: dict[str, Any] = {"metric": metric_name, "query_mode": query_mode}
    if query_mode == "range":
        example_args["start_time"] = "2026-03-20T00:00:00Z"
        example_args["end_time"] = "2026-03-21T00:00:00Z"
        example_args["limit"] = metric_spec.get("default_limit", 100)
        example_args["order"] = metric_spec.get("default_order", "ASC")
    elif query_mode == "list":
        example_args["limit"] = metric_spec.get("default_limit", 20)
    return {
        "metric_name": metric_name,
        "query_mode": query_mode,
        "category": category,
        "example_args": example_args,
    }


def build_metric_definition_entries(metric_catalog: dict[str, Any]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for metric_name, metric_spec in metric_catalog.items():
        info = normalize_metric(metric_name, metric_spec)
        category = info["category"]
        query_mode = info["query_mode"]
        aliases = metric_spec.get("aliases", [])
        if category == "timeseries":
            source_desc_zh = f"默认从 {metric_spec['source']} / {metric_spec['database']} 中定位表与字段。"
            source_desc_en = f"By default it resolves tables and fields from {metric_spec['source']} / {metric_spec['database']}."
            field_desc_zh = f"候选字段按优先级依次尝试：{', '.join(metric_spec.get('field_candidates', []))}。"
            field_desc_en = f"Candidate fields are tried in priority order: {', '.join(metric_spec.get('field_candidates', []))}."
        else:
            source_desc_zh = f"默认查询表 {metric_spec['table']}，数据源为 {metric_spec['source']} / {metric_spec['database']}。"
            source_desc_en = f"By default it queries table {metric_spec['table']} from {metric_spec['source']} / {metric_spec['database']}."
            field_desc_zh = f"默认返回字段：{', '.join(metric_spec.get('default_fields', []))}。"
            field_desc_en = f"Default returned fields: {', '.join(metric_spec.get('default_fields', []))}."

        entries.append(
            {
                "doc_id": f"metric_{metric_name}",
                "doc_type": "metric_definition",
                "title_zh": f"指标定义：{metric_name}",
                "title_en": f"Metric definition: {metric_name}",
                "summary_zh": f"{metric_name} 是一个 {category} 类 metric，默认查询模式为 {query_mode}。",
                "summary_en": f"{metric_name} is a {category} metric with default query_mode {query_mode}.",
                "keywords_zh": [metric_name, *aliases, metric_spec.get("label", "")],
                "keywords_en": [metric_name, *aliases, metric_spec.get("label", "")],
                "tool": "get_data",
                "metric": metric_name,
                "query_mode": query_mode,
                "category": category,
                "source_files": ["metric_catalog.json", "DATA_METRIC_GUIDE.md", "METRIC_CATALOG_CN.md"],
                "content_zh": (
                    f"{metric_name} 的含义是：{metric_spec.get('label', metric_name)}。"
                    f"{source_desc_zh}{field_desc_zh}"
                    f"别名包括：{', '.join(aliases) if aliases else '无'}。"
                ),
                "content_en": (
                    f"{metric_name} means: {metric_spec.get('label', metric_name)}. "
                    f"{source_desc_en}{field_desc_en} "
                    f"Aliases: {', '.join(aliases) if aliases else 'none'}."
                ),
                "example_request": {
                    "tool": "get_data",
                    "args": info["example_args"],
                },
                "example_response": None,
                "related_metrics": [metric_name],
                "related_docs": [f"usage_{metric_name}_{query_mode}"],
                "priority": "high" if metric_name in {"soc", "power", "device_info", "station_info"} else "medium",
            }
        )
    return entries


def zh_scenario_text(metric_name: str, query_mode: str, category: str) -> str:
    if category == "timeseries" and query_mode == "latest":
        return f"当用户想查询最新的 {metric_name} 数值时，优先调用 get_data，metric={metric_name}，query_mode=latest。"
    if category == "timeseries" and query_mode == "range":
        return f"当用户想查询某时间段内的 {metric_name} 变化时，调用 get_data，metric={metric_name}，query_mode=range，并提供 start_time 和 end_time。"
    return f"当用户想查询 {metric_name} 对应的记录列表时，调用 get_data，metric={metric_name}，query_mode={query_mode}。"


def en_scenario_text(metric_name: str, query_mode: str, category: str) -> str:
    if category == "timeseries" and query_mode == "latest":
        return f"When the user wants the latest {metric_name} value, call get_data with metric={metric_name} and query_mode=latest."
    if category == "timeseries" and query_mode == "range":
        return f"When the user wants {metric_name} values over a time range, call get_data with metric={metric_name}, query_mode=range, and provide start_time and end_time."
    return f"When the user wants a record list for {metric_name}, call get_data with metric={metric_name} and query_mode={query_mode}."


def build_usage_entries(metric_catalog: dict[str, Any]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for metric_name, metric_spec in metric_catalog.items():
        info = normalize_metric(metric_name, metric_spec)
        base_args = dict(info["example_args"])
        category = info["category"]
        query_mode = info["query_mode"]
        entries.append(
            {
                "doc_id": f"usage_{metric_name}_{query_mode}",
                "doc_type": "usage_scenario",
                "title_zh": f"如何调用 {metric_name}（{query_mode}）",
                "title_en": f"How to call {metric_name} ({query_mode})",
                "summary_zh": f"给出 {metric_name} 的推荐调用方式。",
                "summary_en": f"Provides the recommended invocation pattern for {metric_name}.",
                "keywords_zh": [metric_name, *metric_spec.get("aliases", []), "怎么查", "如何调用"],
                "keywords_en": [metric_name, *metric_spec.get("aliases", []), "how to query", "how to call"],
                "tool": "get_data",
                "metric": metric_name,
                "query_mode": query_mode,
                "category": category,
                "source_files": ["DATA_METRIC_GUIDE.md", "TOOL_SPEC.md", "examples"],
                "content_zh": zh_scenario_text(metric_name, query_mode, category),
                "content_en": en_scenario_text(metric_name, query_mode, category),
                "example_request": {"tool": "get_data", "args": base_args},
                "example_response": None,
                "related_metrics": [metric_name],
                "related_docs": [f"metric_{metric_name}"],
                "priority": "high" if metric_name in {"soc", "power", "device_info", "alarm_snapshot", "station_info"} else "medium",
            }
        )

        if category == "timeseries":
            range_args = {
                "metric": metric_name,
                "query_mode": "range",
                "start_time": "2026-03-20T00:00:00Z",
                "end_time": "2026-03-20T12:00:00Z",
                "limit": metric_spec.get("default_limit", 100),
                "order": "ASC",
            }
            if metric_name not in {"soc", "power"}:
                entries.append(
                    {
                        "doc_id": f"usage_{metric_name}_range",
                        "doc_type": "usage_scenario",
                        "title_zh": f"如何查询时间段 {metric_name}",
                        "title_en": f"How to query {metric_name} over a time range",
                        "summary_zh": f"说明如何按时间段查询 {metric_name}。",
                        "summary_en": f"Explains how to query {metric_name} over a time range.",
                        "keywords_zh": [metric_name, "时间段", "range", "趋势"],
                        "keywords_en": [metric_name, "time range", "range", "trend"],
                        "tool": "get_data",
                        "metric": metric_name,
                        "query_mode": "range",
                        "category": category,
                        "source_files": ["DATA_METRIC_GUIDE.md", "TOOL_SPEC.md"],
                        "content_zh": zh_scenario_text(metric_name, "range", category),
                        "content_en": en_scenario_text(metric_name, "range", category),
                        "example_request": {"tool": "get_data", "args": range_args},
                        "example_response": None,
                        "related_metrics": [metric_name],
                        "related_docs": [f"metric_{metric_name}"],
                        "priority": "medium",
                    }
                )
    return entries


def build_error_entries() -> list[dict[str, Any]]:
    return [
        {
            "doc_id": "error_unknown_metric",
            "doc_type": "error_recovery",
            "title_zh": "未知 metric 时怎么办",
            "title_en": "What to do when the metric is unknown",
            "summary_zh": "说明 metric 不存在时的恢复策略。",
            "summary_en": "Explains the recovery strategy when a metric is unknown.",
            "keywords_zh": ["未知 metric", "找不到指标", "metric 不存在"],
            "keywords_en": ["unknown metric", "metric not found", "missing metric"],
            "tool": "get_data",
            "metric": None,
            "query_mode": None,
            "category": None,
            "source_files": ["metric_catalog.json", "METRIC_CATALOG_CN.md"],
            "content_zh": "如果 metric 不存在，先尝试 metric 的英文别名、缩写或中文业务名对应的别名；仍不存在时，改用 metric_catalog 中最接近的 metric，或者退回到底层 query_table/query_timeseries。",
            "content_en": "If the metric is unknown, first try English aliases, abbreviations, or mapped Chinese business terms. If it still cannot be resolved, choose the closest metric from metric_catalog or fall back to query_table/query_timeseries.",
            "example_request": None,
            "example_response": None,
            "related_metrics": [],
            "related_docs": ["protocol_error_response"],
            "priority": "high",
        },
        {
            "doc_id": "error_missing_time_range",
            "doc_type": "error_recovery",
            "title_zh": "range 模式缺少时间参数时怎么办",
            "title_en": "What to do when range mode misses time arguments",
            "summary_zh": "说明 range 查询缺少 start_time 或 end_time 时的处理方式。",
            "summary_en": "Explains what to do when start_time or end_time is missing in range mode.",
            "keywords_zh": ["range", "start_time", "end_time", "缺少时间"],
            "keywords_en": ["range", "start_time", "end_time", "missing time"],
            "tool": "get_data",
            "metric": None,
            "query_mode": "range",
            "category": "timeseries",
            "source_files": ["TOOL_SPEC.md"],
            "content_zh": "如果要看时间段变化，必须补齐 start_time 和 end_time。若用户没有给出，就应该先追问时间范围，而不是直接猜测。",
            "content_en": "When querying a time range, both start_time and end_time must be provided. If the user did not specify them, ask for the missing time range instead of guessing.",
            "example_request": None,
            "example_response": None,
            "related_metrics": ["soc", "power"],
            "related_docs": ["protocol_query_mode_range"],
            "priority": "high",
        },
        {
            "doc_id": "coverage_get_data_boundaries",
            "doc_type": "coverage_status",
            "title_zh": "get_data 覆盖边界说明",
            "title_en": "Coverage boundaries of get_data",
            "summary_zh": "说明 get_data 适合查询哪些信息，以及哪些场景应退回底层工具。",
            "summary_en": "Explains what get_data is good at and when to fall back to lower-level tools.",
            "keywords_zh": ["覆盖范围", "边界", "回退", "fallback"],
            "keywords_en": ["coverage", "boundary", "fallback", "limitations"],
            "tool": "get_data",
            "metric": None,
            "query_mode": None,
            "category": None,
            "source_files": ["DATA_METRIC_GUIDE.md", "TOOL_SPEC.md"],
            "content_zh": "get_data 适合查询高频业务指标和业务实体信息，例如 SOC、功率、设备、站点、告警、工单、日志。若需求非常底层、非常临时、或某个字段尚未注册成 metric，应退回 query_table、query_timeseries 或 query_sql。",
            "content_en": "get_data is suitable for high-frequency business metrics and business entities such as SOC, power, devices, stations, alarms, work orders, and logs. If the request is low-level, ad-hoc, or references a field not registered as a metric yet, fall back to query_table, query_timeseries, or query_sql.",
            "example_request": None,
            "example_response": None,
            "related_metrics": [],
            "related_docs": ["protocol_get_data_request"],
            "priority": "high",
        },
    ]


def build_entries(metric_catalog: dict[str, Any]) -> list[dict[str, Any]]:
    entries = []
    entries.extend(build_protocol_entries())
    entries.extend(build_metric_definition_entries(metric_catalog))
    entries.extend(build_usage_entries(metric_catalog))
    entries.extend(build_error_entries())
    return entries


def write_jsonl(entries: list[dict[str, Any]]) -> None:
    path = OUTPUT_DIR / "knowledge_base.jsonl"
    with path.open("w", encoding="utf-8") as file:
        for entry in entries:
            file.write(json.dumps(entry, ensure_ascii=False) + "\n")


def write_markdown(entries: list[dict[str, Any]]) -> None:
    for entry in entries:
        path = MARKDOWN_DIR / f"{entry['doc_id']}.md"
        lines = [
            f"# {entry['title_zh']} / {entry['title_en']}",
            "",
            f"- `doc_id`: `{entry['doc_id']}`",
            f"- `doc_type`: `{entry['doc_type']}`",
            f"- `tool`: `{entry['tool']}`",
            f"- `metric`: `{entry['metric']}`",
            f"- `query_mode`: `{entry['query_mode']}`",
            f"- `category`: `{entry['category']}`",
            f"- `priority`: `{entry['priority']}`",
            "",
            "## 中文摘要",
            entry["summary_zh"],
            "",
            "## English Summary",
            entry["summary_en"],
            "",
            "## 中文内容",
            entry["content_zh"],
            "",
            "## English Content",
            entry["content_en"],
            "",
            "## Keywords ZH",
            ", ".join(str(item) for item in entry["keywords_zh"]),
            "",
            "## Keywords EN",
            ", ".join(str(item) for item in entry["keywords_en"]),
            "",
            "## Example Request",
            "```json",
            json.dumps(entry["example_request"], ensure_ascii=False, indent=2) if entry["example_request"] is not None else "null",
            "```",
            "",
            "## Example Response",
            "```json",
            json.dumps(entry["example_response"], ensure_ascii=False, indent=2) if entry["example_response"] is not None else "null",
            "```",
            "",
            "## Related Metrics",
            ", ".join(entry["related_metrics"]),
            "",
            "## Related Docs",
            ", ".join(entry["related_docs"]),
            "",
            "## Source Files",
            ", ".join(entry["source_files"]),
            "",
        ]
        path.write_text("\n".join(lines), encoding="utf-8")


def write_summary(entries: list[dict[str, Any]]) -> None:
    summary = {
        "entry_count": len(entries),
        "by_type": {},
    }
    for entry in entries:
        summary["by_type"].setdefault(entry["doc_type"], 0)
        summary["by_type"][entry["doc_type"]] += 1
    (OUTPUT_DIR / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    ensure_dirs()
    metric_catalog = load_json(ROOT / "metric_catalog.json")
    entries = build_entries(metric_catalog)
    write_jsonl(entries)
    write_markdown(entries)
    write_summary(entries)
    print(json.dumps({"entry_count": len(entries), "output_dir": str(OUTPUT_DIR)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
