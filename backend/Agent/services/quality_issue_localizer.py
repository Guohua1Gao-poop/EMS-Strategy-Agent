from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .language_service import is_chinese


@dataclass(frozen=True)
class IssueTemplate:
    code: str
    patterns: tuple[str, ...]
    zh_message: str
    en_message: str
    zh_impact: str
    en_impact: str
    zh_action: str
    en_action: str


ISSUE_TEMPLATES = (
    IssueTemplate(
        code="load_residual_model_missing",
        patterns=("Load residual ML model is not configured",),
        zh_message="负荷残差机器学习模型未配置，本次预测仅使用基线模型。",
        en_message="Load residual ML model is not configured; this forecast uses the baseline model only.",
        zh_impact="负荷预测对突发波动的修正能力较弱，成本和峰值改善幅度需要谨慎看待。",
        en_impact="The load forecast has weaker correction for short-term deviations, so cost and peak improvements should be treated cautiously.",
        zh_action="配置负荷残差模型，或在确认策略前查看近期负荷偏差。",
        en_action="Configure the load residual model, or review recent load forecast error before applying the draft.",
    ),
    IssueTemplate(
        code="weather_unavailable",
        patterns=("Weather source is unavailable", "weather_not_configured"),
        zh_message="天气数据源不可用，光伏预测会退回历史或保守曲线。",
        en_message="Weather data is unavailable; PV forecast falls back to historical or conservative curves.",
        zh_impact="若明天辐照变化较大，PV 出力和充放电收益可能偏离试算结果。",
        en_impact="If irradiance changes materially, PV output and dispatch value may differ from this trial result.",
        zh_action="接入天气数据源，或在执行前复核 PV 预测曲线。",
        en_action="Connect a weather source, or review the PV forecast curve before execution.",
    ),
    IssueTemplate(
        code="pv_fallback",
        patterns=("PV history/weather is unavailable", "PV forecast falls back"),
        zh_message="PV 历史或天气输入不足，光伏预测使用保守替代曲线。",
        en_message="PV history or weather input is insufficient; PV forecast uses a conservative fallback curve.",
        zh_impact="自发自用和收益优化效果可能受 PV 预测偏差影响。",
        en_impact="Self-consumption and profit optimization may be affected by PV forecast error.",
        zh_action="补齐 PV 历史/天气输入，或降低对收益提升幅度的预期。",
        en_action="Provide PV history/weather input, or discount expected profit improvement.",
    ),
    IssueTemplate(
        code="pv_tilt_defaulted",
        patterns=("no pv_tilt_deg", "latitude-based default tilt"),
        zh_message="光伏组件倾角未配置，PV 物理预测使用基于纬度的默认倾角。",
        en_message="PV module tilt is not configured; the physical PV forecast uses a latitude-based default tilt.",
        zh_impact="PV 出力预测可能与现场实际安装倾角有偏差，进而影响自发自用和收益试算精度。",
        en_impact="PV output may deviate from the real installation tilt, affecting self-consumption and profit estimates.",
        zh_action="补充站点 pv_tilt_deg 后重新试算；未补充前请把 PV 预测作为参考值。",
        en_action="Add site pv_tilt_deg and recalculate; treat the PV forecast as reference-only until then.",
    ),
    IssueTemplate(
        code="pv_azimuth_defaulted",
        patterns=("no pv_azimuth_deg", "south-facing modules"),
        zh_message="光伏组件方位角未配置，PV 物理预测默认按朝南组件估算。",
        en_message="PV module azimuth is not configured; the physical PV forecast assumes south-facing modules.",
        zh_impact="如果现场组件不是正南朝向，PV 出力高峰时段和总发电量可能偏离试算。",
        en_impact="If modules are not south-facing, PV peak timing and total generation may deviate from the trial result.",
        zh_action="补充站点 pv_azimuth_deg 后重新试算；或人工复核 PV 预测曲线。",
        en_action="Add site pv_azimuth_deg and recalculate, or manually review the PV forecast curve.",
    ),
    IssueTemplate(
        code="telemetry_unavailable",
        patterns=("Realtime telemetry is unavailable", "telemetry_snapshot_unavailable", "latest BMS/PCS snapshot is not connected"),
        zh_message="实时遥测不可用或未完整接入，当前 SoC/PCS 状态可能来自默认或降级来源。",
        en_message="Realtime telemetry is unavailable or incomplete; current SoC/PCS status may come from fallback sources.",
        zh_impact="若实际 SoC 或 PCS 可用功率不同，MPC 计划的可执行性会下降。",
        en_impact="If actual SoC or PCS availability differs, MPC dispatch feasibility is reduced.",
        zh_action="确认 BMS/PCS 实时数据接入后再应用策略。",
        en_action="Confirm BMS/PCS realtime data integration before applying the strategy.",
    ),
    IssueTemplate(
        code="pcs_mode_inferred",
        patterns=(
            "Grid mode status is unavailable; inferred offgrid",
            "PCS availability is inferred from cloud pcs_status",
        ),
        zh_message="PCS 并离网/可用状态不是由专用状态字典直接确认，本次使用遥测口径推断。",
        en_message="PCS grid-mode or availability status is inferred from telemetry rather than a site-specific status dictionary.",
        zh_impact="如果现场 PCS 状态字典或功率方向定义不同，负荷代理值和 MPC 可执行边界可能偏离真实状态。",
        en_impact="If the PCS status dictionary or power direction differs on site, load proxy values and MPC feasibility limits may deviate.",
        zh_action="接入或校准 PCS 并离网状态、运行状态字典和功率方向定义。",
        en_action="Connect or calibrate PCS grid-mode, run-status dictionary, and power-direction mapping.",
    ),
    IssueTemplate(
        code="demo_site_config",
        patterns=("demo defaults", "site_config_demo", "MVP demo defaults"),
        zh_message="部分站点能力参数来自 demo/default 配置，不应直接视为生产级设备配置。",
        en_message="Some site capability values come from demo/default configuration and should not be treated as production equipment settings.",
        zh_impact="功率上限、电池容量或安全边界可能与真实设备不一致。",
        en_impact="Power limits, battery capacity, or safety limits may differ from the real equipment.",
        zh_action="用专业站点配置替换 demo/default 参数后重新试算。",
        en_action="Replace demo/default values with professional site configuration and recalculate.",
    ),
    IssueTemplate(
        code="backtest_unavailable",
        patterns=("Backtest metrics are unavailable",),
        zh_message="当前缺少回测指标，模型可信度主要依赖数据源质量判断。",
        en_message="Backtest metrics are unavailable; model confidence relies mainly on source quality.",
        zh_impact="无法量化近期预测误差，节省/削峰效果的置信度较低。",
        en_impact="Recent forecast error is not quantified, so savings/peak-reduction confidence is lower.",
        zh_action="补充回测评估，或将该结果作为试算而非最终承诺。",
        en_action="Add backtest evaluation, or treat this result as a trial estimate rather than a guarantee.",
    ),
    IssueTemplate(
        code="horizon_step_alignment",
        patterns=(
            "Requested horizon is not an exact multiple of resolution_seconds",
            "horizon_minutes is not an exact multiple of resolution_seconds",
            "Forecast records count is",
        ),
        zh_message="预测窗口与控制步长不完全对齐，系统已对齐到下一个时间步。",
        en_message="The requested horizon is not exactly aligned to the control step; the output is aligned to the next time grid step.",
        zh_impact="通常只影响窗口末端几分钟的覆盖范围，对主体试算趋势影响较小。",
        en_impact="This usually affects only the final few minutes of coverage and has limited impact on the main trial trend.",
        zh_action="如需消除该提示，请将截止时间或时长设置为控制步长的整数倍。",
        en_action="Use a deadline or duration that is an exact multiple of the control step to remove this warning.",
    ),
    IssueTemplate(
        code="load_history_unavailable",
        patterns=("Load history is unavailable", "load forecast uses current/default proxy"),
        zh_message="负荷历史输入不足，负荷预测使用当前值或默认代理曲线。",
        en_message="Load history is unavailable; load forecast uses a current/default proxy profile.",
        zh_impact="负荷基线更依赖代理假设，削峰和成本改善幅度需要更谨慎看待。",
        en_impact="The load baseline depends more on proxy assumptions, so peak and cost improvements should be treated cautiously.",
        zh_action="补齐历史负荷数据，或对关键时段负荷曲线进行人工复核。",
        en_action="Provide load history, or manually review the load curve for key periods.",
    ),
    IssueTemplate(
        code="load_source_proxy",
        patterns=("load_source=", "proxy_or_default_uncalibrated", "load_formula"),
        zh_message="负荷来源为代理或公式估算，尚未完成校准。",
        en_message="Load input comes from proxy or formula estimation and is not fully calibrated.",
        zh_impact="负荷基线偏差会直接影响峰值、成本和充放电计划。",
        en_impact="Load baseline error directly affects peak, cost, and dispatch planning.",
        zh_action="校准负荷计算口径，或对关键时段进行人工复核。",
        en_action="Calibrate the load calculation method, or manually review key periods.",
    ),
    IssueTemplate(
        code="pcs_power_context_only",
        patterns=("PCS power is loaded for quality context",),
        zh_message="PCS 功率已用于质量判断，但预测服务本身不直接强制 MPC 功率约束。",
        en_message="PCS power is loaded for quality context, but ForecastService does not directly enforce MPC power limits.",
        zh_impact="最终功率边界仍以 Builder 生成的 MPC 配置和校验结果为准。",
        en_impact="Final power boundaries still come from the Builder-generated MPC config and validators.",
        zh_action="确认 Builder 侧 PCS 充放电上限来自专业站点配置或实时可用功率。",
        en_action="Confirm Builder-side PCS charge/discharge limits come from professional site configuration or realtime availability.",
    ),
    IssueTemplate(
        code="target_terminal_soc_default",
        patterns=("target_terminal_soc is missing",),
        zh_message="未提供目标终止 SoC，本次使用默认值 60%。",
        en_message="Target terminal SoC is missing; this run uses the default value of 60%.",
        zh_impact="策略会倾向于在窗口结束时保留一定电量，但该目标未经过用户确认。",
        en_impact="The strategy tends to keep energy at the end of the window, but this target was not explicitly confirmed by the user.",
        zh_action="如需更激进收益或更高备用电量，请明确终止 SoC 目标。",
        en_action="Specify a terminal SoC target if you want more aggressive profit or higher reserve.",
    ),
    IssueTemplate(
        code="grid_import_cap_feasibility_correction",
        patterns=("feasibility_correction:grid_import_cap_kw",),
        zh_message="购电功率上限已按预测负荷和站点能力进行可行性修正。",
        en_message="Grid import cap was adjusted for feasibility using forecast load and site capability.",
        zh_impact="原先的页面值可能过低，直接进入利润优化会导致 MPC 无可行解。",
        en_impact="The page value may be too low for profit optimization and could make MPC infeasible if used directly.",
        zh_action="请复核本次建议的购电上限；如需强制削峰，请明确指定削峰目标。",
        en_action="Review the recommended import cap; specify a peak-shaving target if the low cap must be enforced.",
    ),
    IssueTemplate(
        code="target_terminal_soc_feasibility_correction",
        patterns=("feasibility_correction:target_terminal_soc",),
        zh_message="目标终止 SoC 已按站点安全 SoC 边界进行可行性修正。",
        en_message="Target terminal SoC was adjusted to stay within the site's safe SoC boundary.",
        zh_impact="原先目标低于站点最低 SoC 时，MPC 会在收益和电池安全约束之间出现冲突。",
        en_impact="A target below the site minimum SoC creates a conflict between profit and battery safety constraints.",
        zh_action="如需更深放电，请先由运维人员确认站点 SoC 安全下限。",
        en_action="If deeper discharge is required, have an operator confirm the site's safe SoC lower bound first.",
    ),
    IssueTemplate(
        code="soc_init_above_site_max",
        patterns=("feasibility_context:soc_init_above_site_max",),
        zh_message="当前 SoC 高于站点默认最高 SoC，本次计算已按当前状态进行可行性处理。",
        en_message="Current SoC is above the site's default maximum SoC; this run accounts for the current state.",
        zh_impact="这不是页面可配置项，但会影响 MPC 初始约束和后续 SoC 回落策略。",
        en_impact="This is not a page setting, but it affects initial MPC constraints and the follow-up SoC recovery plan.",
        zh_action="建议在应用策略前复核电池 SoC 和站点最高 SoC 安全边界。",
        en_action="Review the battery SoC and site maximum SoC boundary before applying the strategy.",
    ),
)


def localize_quality_issues(
    warnings: list[str],
    errors: list[str],
    missing_inputs: list[dict[str, Any]],
    language: str,
    limit: int | None = None,
    include_internal: bool = False,
) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    for error in errors:
        issues.append(_issue_from_raw(str(error), "error", "mpc_input_builder", language))
    for item in missing_inputs:
        raw = str(item.get("reason") or item.get("field") or item)
        issue = _issue_from_raw(raw, "error", str(item.get("category") or "missing_input"), language)
        issue["field"] = item.get("field")
        issue["ui_action"] = item.get("ui_action")
        issues.append(issue)
    for warning in warnings:
        if not include_internal and not is_public_quality_warning(str(warning)):
            continue
        issues.append(_issue_from_raw(str(warning), "warning", _source_from_warning(str(warning)), language))

    deduped = _dedupe_issues(issues)
    return deduped if limit is None else deduped[:limit]


def public_quality_warnings(warnings: list[str]) -> list[str]:
    return list(dict.fromkeys(str(item) for item in warnings if is_public_quality_warning(str(item))))


def is_public_quality_warning(raw: str) -> bool:
    return not _is_audit_only_warning(raw) and not _is_internal_quality_diagnostic(raw)


def _issue_from_raw(raw: str, severity: str, source: str, language: str) -> dict[str, Any]:
    template = _match_template(raw)
    if template:
        zh = is_chinese(language)
        return {
            "code": template.code,
            "severity": severity,
            "source": source,
            "message": template.zh_message if zh else template.en_message,
            "user_impact": template.zh_impact if zh else template.en_impact,
            "action": template.zh_action if zh else template.en_action,
            "raw_message": raw,
        }
    if is_chinese(language):
        message = "存在一项未归类的数据质量提示，需要复核输入来源。"
        user_impact = "该问题可能影响试算结果的可信度。"
        action = "建议复核数据源或重新试算。"
    else:
        message = raw
        user_impact = "This issue may affect the reliability of the trial result."
        action = "Review the data source or recalculate before applying."
    return {
        "code": _fallback_code(raw),
        "severity": severity,
        "source": source,
        "message": message,
        "user_impact": user_impact,
        "action": action,
        "raw_message": raw,
    }


def _match_template(raw: str) -> IssueTemplate | None:
    lowered = raw.lower()
    for template in ISSUE_TEMPLATES:
        if any(pattern.lower() in lowered for pattern in template.patterns):
            return template
    return None


def _source_from_warning(raw: str) -> str:
    lowered = raw.lower()
    if "forecast" in lowered or "load_" in lowered or "pv" in lowered or "weather" in lowered:
        return "forecast_service"
    if "telemetry" in lowered or "bms" in lowered or "pcs" in lowered:
        return "telemetry"
    if "site_config" in lowered or "site capability" in lowered:
        return "site_config"
    return "mpc_input_builder"


def _is_audit_only_warning(raw: str) -> bool:
    lowered = raw.lower()
    if not lowered.startswith("forecastservice telemetry source is "):
        return False
    return not any(marker in lowered for marker in ("unavailable", "missing", "demo", "default"))


def _is_internal_quality_diagnostic(raw: str) -> bool:
    lowered = raw.lower()
    return any(
        pattern in lowered
        for pattern in (
            "load residual ml model is not configured",
            "forecast uses baseline only",
            "load history is unavailable",
            "load forecast uses current/default proxy",
            "load_source=",
            "proxy_or_default_uncalibrated",
            "load_formula",
            "site capability limits come from demo defaults",
            "site config uses explicit demo defaults",
            "demo defaults",
            "site_config_demo",
            "mvp demo defaults",
            "realtime telemetry is unavailable",
            "telemetry_snapshot_unavailable",
            "forecast quality is downgraded",
            "latest bms/pcs snapshot is not connected",
            "weather source is unavailable",
            "weather_unavailable",
            "pv history/weather is unavailable",
            "pv forecast falls back",
            "pv forecast uses a conservative",
            "backtest metrics are unavailable",
            "backtest mape is high",
            "model confidence",
            "grid mode status is unavailable; inferred offgrid",
            "pcs availability is inferred from cloud pcs_status",
            "pcs power is loaded for quality context",
            "target_terminal_soc is missing; builder uses explicit mvp strategy default",
            "control_window is missing; builder uses full-day mvp control window",
        )
    )


def _fallback_code(raw: str) -> str:
    text = re.sub(r"[^a-z0-9]+", "_", raw.lower()).strip("_")
    return (text[:48] or "quality_issue").strip("_")


def _dedupe_issues(issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    result: list[dict[str, Any]] = []
    for issue in issues:
        key = _dedupe_key(issue)
        raw_message = str(issue.get("raw_message") or "").strip()
        if key in seen:
            _append_raw_message(seen[key], raw_message)
            continue
        if raw_message:
            issue["raw_messages"] = [raw_message]
        seen[key] = issue
        result.append(issue)
    return result


def _dedupe_key(issue: dict[str, Any]) -> tuple[str, str, str, str]:
    code = str(issue.get("code") or "")
    severity = str(issue.get("severity") or "")
    field = str(issue.get("field") or "")
    if code and not code.startswith("quality_issue"):
        return (severity, code, field, "")
    return (
        severity,
        str(issue.get("source") or ""),
        str(issue.get("message") or ""),
        field,
    )


def _append_raw_message(issue: dict[str, Any], raw_message: str) -> None:
    if not raw_message:
        return
    raw_messages = issue.setdefault("raw_messages", [])
    if isinstance(raw_messages, list) and raw_message not in raw_messages:
        raw_messages.append(raw_message)
