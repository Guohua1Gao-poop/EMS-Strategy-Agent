from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
KB_PATH = ROOT / "rag_expert_library" / "output" / "knowledge_base.jsonl"
METRIC_CATALOG_PATH = ROOT / "metric_catalog.json"


LATEST_HINTS = ("多少", "最新", "当前", "现在", "latest", "current", "now")
RANGE_HINTS = ("时间段", "区间", "变化", "趋势", "从", "到", "range", "trend", "between", "history")
LIST_HINTS = ("信息", "列表", "有哪些", "记录", "明细", "list", "info", "records")
METRIC_HINTS = {
    "soc": ["soc", "荷电状态", "电池soc", "电池荷电状态"],
    "soh": ["soh", "健康状态", "电池soh", "电池健康状态"],
    "power": ["功率", "总功率", "active power"],
    "ems_power": ["ems功率", "ems power"],
    "pcs_power": ["pcs功率", "pcs power"],
    "pv_power": ["光伏功率", "pv功率", "pv power"],
    "grid_power": ["并网功率", "电网功率", "电表功率", "grid power"],
    "grid_voltage": ["电压", "并网电压", "电网电压", "三相电压", "voltage"],
    "grid_current": ["电流", "并网电流", "电网电流", "三相电流", "current"],
    "frequency": ["频率", "frequency"],
    "battery_voltage": ["电池电压", "总电压", "battery voltage"],
    "battery_current": ["电池电流", "总电流", "battery current"],
    "battery_power": ["电池功率", "battery power"],
    "charge_energy": ["充电能量", "充电电量", "charge energy"],
    "discharge_energy": ["放电能量", "放电电量", "discharge energy"],
    "cell_temp_max": ["最高温度", "最高电芯温度", "max cell temp"],
    "cell_temp_min": ["最低温度", "最低电芯温度", "min cell temp"],
    "cell_temp_avg": ["平均温度", "平均电芯温度", "avg cell temp"],
    "fault_code": ["故障码", "fault code"],
    "device_info": ["设备信息", "设备列表", "device info", "device information"],
    "device_tree": ["设备树", "设备层级", "device tree"],
    "station_info": ["站点信息", "站点列表", "station info", "site info"],
    "site_configuration": ["站点配置", "site configuration"],
    "optimization_config": ["优化配置", "optimization config"],
    "alarm_snapshot": ["告警快照", "告警信息", "当前告警", "alarm snapshot"],
    "alarm_dict": ["告警字典", "告警类型", "alarm dict"],
    "work_order": ["工单", "工单信息", "work order"],
    "work_order_attachment": ["工单附件", "work order attachment"],
    "export_record": ["导出记录", "export record"],
    "config_sync_log": ["同步日志", "配置同步日志", "sync log"],
    "system_user": ["用户信息", "系统用户", "user info", "system user"],
    "system_role": ["角色信息", "系统角色", "role info"],
    "system_department": ["部门信息", "系统部门", "department info"],
    "system_config": ["系统配置", "平台配置", "system config"],
    "dict_type": ["字典类型", "dictionary type"],
    "dict_data": ["字典数据", "dictionary data"],
    "system_job": ["定时任务", "任务定义", "system job"],
    "system_job_log": ["任务日志", "定时任务日志", "job log"],
    "login_log": ["登录日志", "登录记录", "login log"],
    "operation_log": ["操作日志", "操作记录", "审计日志", "operation log"],
    "system_menu": ["菜单信息", "系统菜单", "menu info"],
    "system_post": ["岗位信息", "系统岗位", "post info"]
}


@dataclass
class RetrievalResult:
    question: str
    recommended_tool: str | None
    suggested_args: dict[str, Any]
    missing_args: list[str]
    explanation_zh: str
    explanation_en: str
    tool_request: dict[str, Any] | None
    agent_steps: list[str]
    matched_docs: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "question": self.question,
            "recommended_tool": self.recommended_tool,
            "suggested_args": self.suggested_args,
            "missing_args": self.missing_args,
            "explanation_zh": self.explanation_zh,
            "explanation_en": self.explanation_en,
            "tool_request": self.tool_request,
            "agent_steps": self.agent_steps,
            "matched_docs": self.matched_docs,
        }


class ExpertRetriever:
    def __init__(self, kb_path: Path | None = None, metric_catalog_path: Path | None = None) -> None:
        self.kb_path = kb_path or KB_PATH
        self.metric_catalog_path = metric_catalog_path or METRIC_CATALOG_PATH
        self.entries = self._load_entries()
        self.metric_catalog = json.loads(self.metric_catalog_path.read_text(encoding="utf-8"))
        self.metric_alias_index = self._build_metric_alias_index()

    def _load_entries(self) -> list[dict[str, Any]]:
        entries = []
        with self.kb_path.open("r", encoding="utf-8") as file:
            for line in file:
                line = line.strip()
                if line:
                    entries.append(json.loads(line))
        return entries

    def _build_metric_alias_index(self) -> dict[str, str]:
        index: dict[str, str] = {}
        for metric_name, spec in self.metric_catalog.items():
            index[metric_name.lower()] = metric_name
            for alias in spec.get("aliases", []):
                index[str(alias).lower()] = metric_name
        return index

    def ask(self, question: str, top_k: int = 5) -> RetrievalResult:
        metric = self._infer_metric(question)
        metric_spec = self.metric_catalog.get(metric, {}) if metric else {}
        query_mode, missing_args = self._infer_query_mode_and_missing_args(question, metric_spec)
        matched_docs = self._retrieve(question, metric=metric, query_mode=query_mode, top_k=top_k)

        if metric:
            suggested_args = {"metric": metric}
            if query_mode:
                suggested_args["query_mode"] = query_mode
            if query_mode == "range":
                time_args = self._extract_time_args(question)
                suggested_args.update(time_args)
                missing_args = [name for name in ("start_time", "end_time") if name not in suggested_args]

            explanation_zh = self._build_explanation_zh(metric, query_mode, missing_args)
            explanation_en = self._build_explanation_en(metric, query_mode, missing_args)
            recommended_tool = "get_data"
            tool_request = {"tool": recommended_tool, "args": suggested_args}
            agent_steps = self._build_agent_steps(metric, query_mode, missing_args)
        else:
            suggested_args = {}
            recommended_tool = None
            explanation_zh = "没有从问题中可靠识别出 metric，建议先查看匹配到的知识条目，或补充更明确的问题。"
            explanation_en = "No reliable metric could be inferred from the question. Review the matched knowledge entries or ask a more specific question."
            tool_request = None
            agent_steps = [
                "解析用户问题。",
                "未能稳定识别 metric，先查看匹配知识条目。",
                "补充更具体的指标名、时间范围或业务对象后再调用 get_data。",
            ]

        return RetrievalResult(
            question=question,
            recommended_tool=recommended_tool,
            suggested_args=suggested_args,
            missing_args=missing_args,
            explanation_zh=explanation_zh,
            explanation_en=explanation_en,
            tool_request=tool_request,
            agent_steps=agent_steps,
            matched_docs=matched_docs,
        )

    def _infer_metric(self, question: str) -> str | None:
        lowered = question.lower()
        for alias, metric_name in self.metric_alias_index.items():
            if alias and alias in lowered:
                return metric_name
        for metric_name, hints in METRIC_HINTS.items():
            for hint in hints:
                if hint.lower() in lowered:
                    return metric_name
        return None

    def _infer_query_mode_and_missing_args(
        self,
        question: str,
        metric_spec: dict[str, Any] | None = None,
    ) -> tuple[str | None, list[str]]:
        lowered = question.lower()
        default_mode = (metric_spec or {}).get("default_query_mode", "latest")
        if len(re.findall(r"\d{4}-\d{2}-\d{2}", question)) >= 2:
            return "range", ["start_time", "end_time"]
        if any(token in lowered for token in RANGE_HINTS):
            return "range", ["start_time", "end_time"]
        if any(token in lowered for token in LIST_HINTS):
            return "list", []
        if any(token in lowered for token in LATEST_HINTS):
            return "latest", []
        return default_mode, []

    def _extract_time_args(self, question: str) -> dict[str, str]:
        matches = re.findall(r"\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}:\d{2}Z?)?", question)
        if len(matches) >= 2:
            return {
                "start_time": self._normalize_time(matches[0]),
                "end_time": self._normalize_time(matches[1]),
            }
        return {}

    @staticmethod
    def _normalize_time(value: str) -> str:
        normalized = value.replace(" ", "T")
        if "T" not in normalized:
            normalized += "T00:00:00Z"
        elif not normalized.endswith("Z"):
            normalized += "Z"
        return normalized

    def _retrieve(self, question: str, metric: str | None, query_mode: str | None, top_k: int) -> list[dict[str, Any]]:
        question_terms = self._tokenize(question)
        scored: list[tuple[int, dict[str, Any]]] = []
        for entry in self.entries:
            score = 0
            if metric and entry.get("metric") == metric:
                score += 8
            if query_mode and entry.get("query_mode") == query_mode:
                score += 4

            text = " ".join(
                [
                    entry.get("title_zh", ""),
                    entry.get("title_en", ""),
                    entry.get("summary_zh", ""),
                    entry.get("summary_en", ""),
                    entry.get("content_zh", ""),
                    entry.get("content_en", ""),
                    " ".join(entry.get("keywords_zh", [])),
                    " ".join(entry.get("keywords_en", [])),
                ]
            ).lower()
            for term in question_terms:
                if term and term in text:
                    score += 1
            if score > 0:
                scored.append((score, entry))

        scored.sort(key=lambda item: (-item[0], item[1]["doc_id"]))
        results = []
        for _, entry in scored[:top_k]:
            results.append(
                {
                    "doc_id": entry["doc_id"],
                    "doc_type": entry["doc_type"],
                    "title_zh": entry["title_zh"],
                    "title_en": entry["title_en"],
                    "summary_zh": entry["summary_zh"],
                    "summary_en": entry["summary_en"],
                    "example_request": entry.get("example_request"),
                }
            )
        return results

    @staticmethod
    def _build_agent_steps(metric: str, query_mode: str | None, missing_args: list[str]) -> list[str]:
        steps = [
            "解析自然语言问题，识别目标指标。",
            f"将指标映射为 metric=`{metric}`。",
        ]
        if query_mode:
            steps.append(f"根据问题意图选择 query_mode=`{query_mode}`。")
        if missing_args:
            steps.append(f"发现还缺少参数：{', '.join(missing_args)}。")
            steps.append("等待补充缺失参数后再正式调用 get_data。")
        else:
            steps.append("组装 get_data 请求参数。")
            steps.append("调用 get_data 并返回结果。")
        return steps

    @staticmethod
    def _tokenize(text: str) -> list[str]:
        lowered = text.lower()
        cjk_chunks = re.findall(r"[\u4e00-\u9fff]{1,8}", lowered)
        latin_chunks = re.findall(r"[a-z0-9_]+", lowered)
        return cjk_chunks + latin_chunks

    @staticmethod
    def _build_explanation_zh(metric: str, query_mode: str | None, missing_args: list[str]) -> str:
        base = f"建议使用工具 get_data，metric 选 `{metric}`"
        if query_mode:
            base += f"，query_mode 选 `{query_mode}`"
        if missing_args:
            base += f"。不过当前还缺少参数：{', '.join(missing_args)}。"
        else:
            base += "。"
        return base

    @staticmethod
    def _build_explanation_en(metric: str, query_mode: str | None, missing_args: list[str]) -> str:
        base = f"Use tool get_data with metric `{metric}`"
        if query_mode:
            base += f" and query_mode `{query_mode}`"
        if missing_args:
            base += f". Missing arguments: {', '.join(missing_args)}."
        else:
            base += "."
        return base
