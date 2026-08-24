from __future__ import annotations

import json
from pathlib import Path

from agent_data_toolkit.config import load_config
from agent_data_toolkit.models import ToolRequest
from agent_data_toolkit.service import DataQueryToolkit


CONFIG_PATH = Path(__file__).with_name("toolkit_config.json")
SOC_KEYWORDS = ("soc",)
SOC_PRIORITY = ("soc", "real_soc", "soc_display")


def summarize_data(data):
    if isinstance(data, list):
        return {"type": "list", "count": len(data), "preview": data[:3]}
    if isinstance(data, dict):
        summary = {"type": "dict", "keys": list(data.keys())}
        if "items" in data and isinstance(data["items"], list):
            summary["items_count"] = len(data["items"])
            summary["items_preview"] = data["items"][:3]
        if "columns" in data:
            summary["columns_preview"] = data["columns"][:8]
        if "rows" in data:
            summary["row_count"] = data.get("row_count", len(data["rows"]))
            summary["rows_preview"] = data["rows"][:3]
        return summary
    return data


def call_tool(toolkit: DataQueryToolkit, tool: str, args: dict, step_label: str | None = None) -> dict:
    if step_label:
        print(f"\n[{step_label}] Agent 调用工具: {tool}")
    else:
        print(f"\nAgent 调用工具: {tool}")
    print("请求参数:")
    print(json.dumps(args, ensure_ascii=False, indent=2))

    response = toolkit.handle(ToolRequest(tool=tool, args=args))
    if not response.ok:
        error = response.error or {}
        print("调用失败:")
        print(json.dumps(response.to_dict(), ensure_ascii=False, indent=2))
        raise RuntimeError(f"{error.get('code', 'Error')}: {error.get('message', 'Unknown error')}")

    print("响应摘要:")
    print(json.dumps(summarize_data(response.data), ensure_ascii=False, indent=2, default=str))
    return response.data


def choose_from_list(title: str, items: list[dict], label_builder) -> dict:
    if not items:
        raise RuntimeError(f"{title} 列表为空。")

    print(f"\n{title}")
    for index, item in enumerate(items, start=1):
        print(f"{index}. {label_builder(item)}")

    while True:
        raw = input("请输入编号: ").strip()
        if raw.isdigit():
            chosen = int(raw)
            if 1 <= chosen <= len(items):
                return items[chosen - 1]
        print("输入无效，请输入列表中的编号。")


def prompt_text(prompt: str, default: str | None = None, required: bool = True) -> str:
    suffix = f" [{default}]" if default else ""
    while True:
        value = input(f"{prompt}{suffix}: ").strip()
        if value:
            return value
        if default is not None:
            return default
        if not required:
            return ""
        print("此项不能为空，请重新输入。")


def search_soc_tables(toolkit: DataQueryToolkit, source: str, database: str) -> list[dict]:
    table_result = call_tool(
        toolkit,
        "list_tables",
        {
            "source": source,
            "database": database,
            "table_kind": "all",
            "page": 1,
            "page_size": 500,
        },
        step_label="Step 3",
    )
    items = table_result["items"]
    matches: list[dict] = []

    print("\nAgent 进入表结构发现阶段：逐个调用 describe_table，查找包含 SOC 的字段。")
    for item in items:
        table_name = item["table_name"]
        try:
            desc = call_tool(
                toolkit,
                "describe_table",
                {"source": source, "database": database, "table": table_name},
                step_label="Step 4",
            )
        except Exception:
            continue

        columns = desc["columns"]
        soc_columns = []
        for column in columns:
            name = str(column.get("name", ""))
            lower_name = name.lower()
            if any(keyword in lower_name for keyword in SOC_KEYWORDS):
                soc_columns.append(name)

        if soc_columns:
            matches.append(
                {
                    "table_name": table_name,
                    "table_kind": item["table_kind"],
                    "soc_columns": soc_columns,
                }
            )
    matches.sort(key=_soc_match_sort_key)
    return matches


def _soc_match_sort_key(item: dict) -> tuple[int, int, str]:
    columns = [name.lower() for name in item["soc_columns"]]
    table_name = item["table_name"].lower()

    priority = 3
    if any(column == "soc" for column in columns):
        priority = 0
    elif any(column in {"real_soc", "soc_display"} for column in columns):
        priority = 1
    elif any("soc_limit" == column for column in columns):
        priority = 2

    exact_soc_column_count = sum(1 for column in columns if column in SOC_PRIORITY)
    table_bias = 0 if "snapshot" in table_name or "common" in table_name else 1
    return (priority, table_bias, -exact_soc_column_count, table_name)


def choose_soc_target(toolkit: DataQueryToolkit, source: str, database: str) -> tuple[str, str]:
    matches = search_soc_tables(toolkit, source, database)
    if matches:
        chosen = choose_from_list(
            "发现以下可能包含 SOC 的表",
            matches,
            lambda item: f"{item['table_name']} ({item['table_kind']}) -> 字段: {', '.join(item['soc_columns'])}",
        )
        if len(chosen["soc_columns"]) == 1:
            return chosen["table_name"], chosen["soc_columns"][0]

        print("\n该表包含多个疑似 SOC 字段。")
        column_items = [{"name": name} for name in chosen["soc_columns"]]
        column = choose_from_list("请选择一个 SOC 字段", column_items, lambda item: item["name"])
        return chosen["table_name"], column["name"]

    print("\n没有自动找到包含 SOC 的字段。")
    table_name = prompt_text("请手动输入目标表名")
    desc = call_tool(
        toolkit,
        "describe_table",
        {"source": source, "database": database, "table": table_name},
    )
    print("\n该表字段如下：")
    for column in desc["columns"]:
        print(f"- {column.get('name')}")
    soc_field = prompt_text("请手动输入 SOC 字段名")
    return table_name, soc_field


def preview_target(toolkit: DataQueryToolkit, source: str, database: str, table: str) -> None:
    print("\nAgent 进入样例预览阶段。")
    preview = call_tool(
        toolkit,
        "preview_table",
        {
            "source": source,
            "database": database,
            "table": table,
            "limit": 3,
            "order_by": "ts DESC",
        },
        step_label="Step 5",
    )
    print("\n字段列表：")
    print(", ".join(preview["columns"]))
    print("\n样例数据：")
    if not preview["rows"]:
        print("当前没有返回样例数据。")
        return
    for row in preview["rows"]:
        print(row)


def query_soc(toolkit: DataQueryToolkit, source: str, database: str, table: str, soc_field: str) -> None:
    print("\nAgent 进入正式时序查询阶段。")
    start_time = prompt_text("请输入开始时间（ISO 格式）", default="2026-03-20T00:00:00Z")
    end_time = prompt_text("请输入结束时间（ISO 格式）", default="2026-03-21T00:00:00Z")
    limit = prompt_text("请输入返回条数上限", default="10")
    order = prompt_text("请输入排序方向 ASC 或 DESC", default="DESC")

    try:
        int(limit)
    except ValueError as exc:
        raise RuntimeError("返回条数上限必须是整数。") from exc

    result = call_tool(
        toolkit,
        "query_timeseries",
        {
            "source": source,
            "database": database,
            "table": table,
            "time_field": "ts",
            "start_time": start_time,
            "end_time": end_time,
            "columns": ["ts", soc_field],
            "limit": int(limit),
            "order": order.upper(),
        },
        step_label="Step 6",
    )

    print("\n查询成功。")
    print("返回字段：")
    print(", ".join(result["columns"]))
    print("\nSOC 查询结果：")
    if not result["rows"]:
        print("指定时间范围内没有查到数据。")
        return
    for row in result["rows"]:
        print(row)
    print(f"\n共返回 {result['row_count']} 条记录。")


def main() -> None:
    print("SOC 交互测试脚本")
    print("这个脚本会严格按 Agent 的工具调用顺序执行，并一步一步引导你最终读取出 SOC 数值。")
    print("调用顺序固定为：list_sources -> list_databases -> list_tables -> describe_table -> preview_table -> query_timeseries")

    toolkit = DataQueryToolkit(load_config(CONFIG_PATH))

    sources = call_tool(toolkit, "list_sources", {}, step_label="Step 1")
    preferred = [item for item in sources if item["source"] == "tdengine_http"] or sources
    if len(preferred) != len(sources):
        print("\n优先推荐使用 TDengine 时序数据源读取 SOC。")
        source_item = choose_from_list("请选择数据源", preferred + [item for item in sources if item not in preferred], lambda item: f"{item['source']} ({item['type']})")
    else:
        source_item = choose_from_list("请选择数据源", sources, lambda item: f"{item['source']} ({item['type']})")
    source = source_item["source"]

    databases = call_tool(toolkit, "list_databases", {"source": source}, step_label="Step 2")
    database_item = choose_from_list("请选择数据库", databases, lambda item: item["database"])
    database = database_item["database"]

    table, soc_field = choose_soc_target(toolkit, source, database)
    print(f"\n已选目标表: {table}")
    print(f"已选 SOC 字段: {soc_field}")

    preview_target(toolkit, source, database, table)
    query_soc(toolkit, source, database, table, soc_field)

    print("\n交互测试结束。")


if __name__ == "__main__":
    main()
