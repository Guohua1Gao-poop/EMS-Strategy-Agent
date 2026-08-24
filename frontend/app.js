const runtimeConfig = window.AGENT_API_CONFIG && typeof window.AGENT_API_CONFIG === "object"
  ? window.AGENT_API_CONFIG
  : {};
const runtimeApiBase = typeof runtimeConfig.apiBase === "string"
  ? normalizeApiBase(runtimeConfig.apiBase)
  : null;
const runtimeApiKey = typeof runtimeConfig.apiKey === "string" && runtimeConfig.apiKey.trim()
  ? runtimeConfig.apiKey.trim()
  : null;
const LOCAL_REALTIME_API_BASE = "http://127.0.0.1:18180";
const LOCAL_LEGACY_API_BASE = "http://127.0.0.1:8012";
const FRONTEND_ONLY_API_BASE_PATTERN = /127\.0\.0\.1:(8000|8001|8002|18181)\b/;
let storedApiBaseRaw = localStorage.getItem("AGENT_API_BASE");
if (storedApiBaseRaw && FRONTEND_ONLY_API_BASE_PATTERN.test(storedApiBaseRaw)) {
  localStorage.removeItem("AGENT_API_BASE");
  storedApiBaseRaw = null;
}
const configuredApiBaseRaw = storedApiBaseRaw || runtimeApiBase;
const configuredApiBase = configuredApiBaseRaw !== null
  && configuredApiBaseRaw !== undefined
  && !FRONTEND_ONLY_API_BASE_PATTERN.test(configuredApiBaseRaw)
  ? configuredApiBaseRaw
  : null;
if (storedApiBaseRaw && configuredApiBaseRaw && configuredApiBase === null) {
  localStorage.removeItem("AGENT_API_BASE");
}
const defaultApiBases = [
  ...(runtimeApiBase !== null && !FRONTEND_ONLY_API_BASE_PATTERN.test(runtimeApiBase) ? [runtimeApiBase] : []),
  LOCAL_REALTIME_API_BASE,
  LOCAL_LEGACY_API_BASE,
].filter((base, index, values) => values.indexOf(base) === index);
const apiBases = configuredApiBase !== null
  ? [configuredApiBase, ...defaultApiBases].filter(
      (base, index, values) => values.indexOf(base) === index
    )
  : defaultApiBases;
let activeApiBase = apiBases[0];
const API_KEY = localStorage.getItem("AGENT_API_KEY") || runtimeApiKey || "";
const API_FAST_TIMEOUT_MS = 15000;
const API_FORECAST_TIMEOUT_MS = 120000;
const API_WORKFLOW_TIMEOUT_MS = 60000;
const API_INTENT_TIMEOUT_MS = 300000;
const API_MPC_TIMEOUT_MS = 300000;
const USER_ID = localStorage.getItem("AGENT_USER_ID") || runtimeConfig.userId || "frontend_user";
const DEFAULT_SITE_ID = "HFHYZHEMSV3";
const siteContext = resolveSiteContext();
let SITE_ID = siteContext.siteId;

function normalizeApiBase(value) {
  const text = String(value || "").trim();
  if (!text || text === "/" || text === "." || text.toLowerCase() === "same-origin") return "";
  return text.replace(/\/+$/, "");
}

function resolveSiteContext(overrides = {}) {
  const candidates = [
    siteIdCandidate(overrides.siteId, "override"),
    siteIdCandidate(siteIdFromQuery(), "url_query"),
    siteIdCandidate(siteIdFromPath(), "url_path"),
    siteIdCandidate(runtimeConfig.siteId, "runtime_config"),
    siteIdCandidate(localStorage.getItem("AGENT_SITE_ID"), "local_storage"),
    siteIdCandidate(DEFAULT_SITE_ID, "default"),
  ].filter(Boolean);
  return candidates[0] || { siteId: DEFAULT_SITE_ID, source: "default", isFallback: true };
}

function siteIdCandidate(value, source) {
  const siteId = normalizeSiteId(value);
  if (!siteId) return null;
  return { siteId, source, isFallback: source === "default" };
}

function normalizeSiteId(value) {
  const text = String(value || "").trim();
  if (!text || text === "undefined" || text === "null") return "";
  return decodeURIComponent(text).trim();
}

function siteIdFromQuery() {
  const params = new URLSearchParams(window.location.search || "");
  return (
    params.get("site_id") ||
    params.get("siteId") ||
    params.get("station_id") ||
    params.get("stationId") ||
    params.get("plant_id") ||
    params.get("plantId")
  );
}

function siteIdFromPath() {
  const path = window.location.pathname || "";
  const patterns = [
    /\/(?:sites|site|stations|station|plants|plant)\/([^/?#]+)/i,
    /\/([^/?#]+)\/(?:strategy|strategies|optimization|optimisation)(?:\/|$)/i,
  ];
  for (const pattern of patterns) {
    const match = path.match(pattern);
    if (match?.[1]) return match[1];
  }
  return "";
}

function conversationStorageKey(siteId = SITE_ID) {
  return `AGENT_CONVERSATION_HISTORY_${siteId}_${USER_ID}`;
}

function agentPanelWidthStorageKey(siteId = SITE_ID) {
  return `AGENT_PANEL_WIDTH_${siteId}_${USER_ID}`;
}
const TARGET_TERMINAL_SOC_REFERENCE = 0.6;
const DISPLAY_CURRENCY = "EUR";
const DISPLAY_PRICE_UNIT = "EUR/kWh";
const CHART_SERIES_DEFS = {
  load_kw: {
    label: "Load",
    title: "Forecast load demand",
    tone: "load",
    swatch: "solid",
  },
  pv_kw: {
    label: "PV output",
    title: "PV forecast on the power axis",
    tone: "pv",
    swatch: "solid",
  },
  baseline_import_kw: {
    label: "Grid import",
    title: "Baseline grid import before MPC adjustment",
    tone: "grid",
    swatch: "dashed",
  },
  after_import_kw: {
    label: "Grid Import",
    title: "MPC grid import power",
    tone: "gridimport",
    swatch: "solid",
  },
  grid_export_kw: {
    label: "Grid Export",
    title: "MPC grid export power",
    tone: "export",
    swatch: "solid",
  },
  charge_kw: {
    label: "Charge",
    title: "Battery charging power",
    tone: "charge",
    swatch: "bar",
  },
  discharge_kw: {
    label: "Discharge",
    title: "Battery discharging power",
    tone: "discharge",
    swatch: "bar",
  },
  net_battery_kw: {
    label: "Net Battery",
    title: "Net battery power; positive is charging, negative is discharging",
    tone: "netbattery",
    swatch: "dashed",
  },
  step_cost: {
    label: "Step Cost",
    title: "Interval net grid energy cost",
    tone: "stepcost",
    swatch: "band",
  },
  grid_import_cap_kw: {
    label: "Import cap",
    title: "Configured grid import limit",
    tone: "limit",
    swatch: "dashdot",
  },
  soc: {
    label: "SoC",
    title: "Battery state of charge",
    tone: "soc",
    swatch: "solid",
  },
  price_buy: {
    label: "Buy",
    title: "Electricity purchase price",
    tone: "price",
    swatch: "solid",
  },
  price_sell: {
    label: "Sell",
    title: "Electricity export price",
    tone: "sell",
    swatch: "dashed",
  },
  weather: {
    label: "Weather band",
    title: "Weather risk strip along the time axis",
    tone: "weather",
    swatch: "band",
  },
  target_end: {
    label: "Target end",
    title: "Forecast or control horizon end time",
    tone: "target",
    swatch: "dotted",
  },
};
const INTERNAL_QUALITY_PATTERNS = [
  "load residual ml model",
  "forecast uses baseline only",
  "backtest metrics",
  "backtest mape",
  "model confidence",
  "grid mode status is unavailable",
  "inferred offgrid",
  "pcs availability is inferred",
  "负荷残差",
  "机器学习模型",
  "回测指标",
  "模型可信度",
  "并离网/可用状态",
  "遥测口径推断",
];

INTERNAL_QUALITY_PATTERNS.push(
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
  "pcs power is loaded for quality context",
  "target_terminal_soc is missing",
  "control_window is missing"
);
const agentRail = document.querySelector(".agent-rail");
const agentPanel = document.querySelector(".agent-panel");
const agentResizeHandle = document.querySelector(".agent-resize-handle");
const closeAgent = document.querySelector(".close-agent");
const scrim = document.querySelector(".agent-scrim");
const agentForm = document.querySelector(".agent-input");
const agentInput = document.getElementById("agentInputField") || agentForm.querySelector("input");
const agentSendButton = document.getElementById("agentSendButton") || agentForm.querySelector("button[type=submit]");
const chatLog = document.querySelector(".chat-log");
const chatHistory = document.getElementById("chatHistory");
const agentInputLocked = document.getElementById("agentInputLocked");
const newChatButton = document.getElementById("newChatButton");
const proposalCard = document.querySelector("#proposalCard");
const applyProposal = document.querySelector("#applyProposal");
const recalculate = document.querySelector("#recalculate");
const quickPrompts = document.querySelectorAll(".quick-prompts button");
const refreshForecast = document.querySelector("#refreshForecast");
const expandChart = document.querySelector("#expandChart");
const chartModal = document.querySelector(".chart-modal");
const closeModal = document.querySelector(".close-modal");
const scaleToggles = document.querySelectorAll(".scale-toggle");
const zoomInChart = document.querySelector("#zoomInChart");
const zoomOutChart = document.querySelector("#zoomOutChart");
const resetChartZoom = document.querySelector("#resetChartZoom");
const saveStrategy = document.querySelector("#saveStrategy");

const agentStatus = document.querySelector("#agentStatus");
const intentCard = document.querySelector("#intentCard");
const confirmIntent = document.querySelector("#confirmIntent");
const reviseIntent = document.querySelector("#reviseIntent");

const intentView = {
  status: document.querySelector("#intentStatus"),
  goal: document.querySelector("#intentGoal"),
  reviewList: document.querySelector("#intentReviewList"),
  parameterExplanation: document.querySelector("#intentParameterExplanation"),
  parameterRationaleList: document.querySelector("#intentParameterRationaleList"),
  prompt: document.querySelector("#intentPrompt"),
};

const proposalView = {
  status: document.querySelector("#proposalStatus"),
  metrics: document.querySelector("#proposalMetrics"),
  qualityAlert: document.querySelector("#proposalQualityAlert"),
  qualityTitle: document.querySelector("#proposalQualityTitle"),
  qualityMessage: document.querySelector("#proposalQualityMessage"),
  recommendedConfig: document.querySelector("#recommendedConfig"),
  diffList: document.querySelector("#diffList"),
  reason: document.querySelector("#proposalReason"),
  explanation: document.querySelector("#proposalExplanation"),
  explanationSummary: document.querySelector("#proposalExplanationSummary"),
  explanationList: document.querySelector("#proposalExplanationList"),
  effectList: document.querySelector("#proposalEffectList"),
  configuredTrend: document.querySelector("#configuredTrendReview"),
  configuredChart: document.querySelector("#configuredTrendChart"),
  configuredLegend: document.querySelector("#configuredTrendLegend"),
  configuredSummary: document.querySelector("#configuredTrendSummary"),
  configuredInsights: document.querySelector("#configuredTrendInsights"),
  configuredRiskNotes: document.querySelector("#configuredTrendRiskNotes"),
};

const forecastView = {
  site: document.querySelector("#siteDisplayName"),
  updated: document.querySelector("#forecastUpdated"),
  telemetry: document.querySelector("#telemetryUpdated"),
  title: document.querySelector("#forecastTitle"),
  peak: document.querySelector("#metricPeak"),
  cost: document.querySelector("#metricCost"),
  risk: document.querySelector("#metricRisk"),
  qualityAlert: document.querySelector("#forecastQualityAlert"),
  qualityTitle: document.querySelector("#forecastQualityTitle"),
  qualityMessage: document.querySelector("#forecastQualityMessage"),
  weatherStrip: document.querySelector("#weatherStrip"),
  weatherCondition: document.querySelector("#weatherCondition"),
  weatherRain: document.querySelector("#weatherRain"),
  weatherCloud: document.querySelector("#weatherCloud"),
  weatherPvImpact: document.querySelector("#weatherPvImpact"),
  weatherSourceState: document.querySelector("#weatherSourceState"),
  weatherAdvice: document.querySelector("#weatherAdvice"),
};

const chartView = {
  mini: document.querySelector("#forecastChart"),
  large: document.querySelector("#largeChart"),
  miniLegend: document.querySelector("#forecastChartLegend"),
  largeLegend: document.querySelector("#largeChartLegend"),
  priceUnitLabel: document.querySelector("#priceUnitLabel"),
  sectionTabs: document.querySelector(".chart-tabs"),
};

const fields = {
  primaryStrategy: document.querySelector("#primaryStrategy"),
  secondaryFocus: document.querySelector("#secondaryFocus"),
  gridImportCap: document.querySelector("#gridImportCap"),
  gridExportCap: document.querySelector("#gridExportCap"),
  reserveMinimum: document.querySelector("#reserveMinimum"),
  maximumDischarge: document.querySelector("#maximumDischarge"),
  targetTerminalSoc: document.querySelector("#targetTerminalSoc"),
  startTime: document.querySelector("#startTime"),
  endTime: document.querySelector("#endTime"),
};
const targetSocRecommendation = document.querySelector("#targetSocRecommendation");
const maxPowerField = document.querySelector("#maxPower");
const globalTargetPowerField = document.querySelector("#globalTargetPower");
const optimizationOptions = document.querySelectorAll(".optimization-option");
const batteryOperationInputs = document.querySelectorAll('input[name="batteryOperation"]');
const powerTargetInputs = document.querySelectorAll('input[name="powerTarget"]');
const globalPowerTargetInputs = document.querySelectorAll('input[name="globalPowerTarget"]');
const allowGridChargingInputs = document.querySelectorAll('input[name="allowGridCharging"]');
const slotSummaryList = document.querySelector("#slotSummaryList");
const summaryCount = document.querySelector("#summaryCount");
const summarySubtitle = document.querySelector("#summarySubtitle");
const addTimeSlot = document.querySelector("#addTimeSlot");
const saveTimeSlot = document.querySelector("#saveTimeSlot");
const resetTimeSlot = document.querySelector("#resetTimeSlot");
const debugPhaseFields = {
  a: document.querySelector("#debugPhaseA"),
  b: document.querySelector("#debugPhaseB"),
  c: document.querySelector("#debugPhaseC"),
};
const debugRun = document.querySelector("#debugRun");
const debugStop = document.querySelector("#debugStop");
const manualConfig = document.querySelector(".manual-config");

const summary = {
  status: document.querySelector("#summaryStatus"),
  primary: document.querySelector("#summaryPrimary"),
  import: document.querySelector("#summaryImport"),
  reserve: document.querySelector("#summaryReserve"),
  targetSoc: document.querySelector("#summaryTargetSoc"),
  tag: document.querySelector("#summaryTag"),
};

const defaultTimeSlots = [
  {
    id: "slot-1",
    days: ["mon", "tue", "wed", "thu", "fri"],
    start: "08:00",
    end: "19:00",
    operation: "charge",
    maxPowerKw: 100,
    controlTarget: "Peak Shaving Power",
    targetPowerKw: 80,
    allowGridCharging: true,
    socLimitPct: 90,
  },
  {
    id: "slot-2",
    days: ["mon", "tue", "wed", "thu", "fri"],
    start: "08:00",
    end: "19:00",
    operation: "discharge",
    maxPowerKw: 100,
    controlTarget: "Peak Shaving Power",
    targetPowerKw: 80,
    allowGridCharging: true,
    socLimitPct: 90,
  },
  {
    id: "slot-3",
    days: ["mon", "tue", "wed", "thu", "fri"],
    start: "08:00",
    end: "19:00",
    operation: "discharge",
    maxPowerKw: 100,
    controlTarget: "Peak Shaving Power",
    targetPowerKw: 80,
    allowGridCharging: true,
    socLimitPct: 90,
  },
];

const slotState = {
  slots: defaultTimeSlots.map((slot) => ({ ...slot, days: [...slot.days] })),
  editingSlotId: defaultTimeSlots[0]?.id || null,
  nextSlotNumber: defaultTimeSlots.length + 1,
};

const debugState = {
  operation: "run",
};

const modeScopedState = {
  peak_shaving: {
    slots: defaultTimeSlots.map((slot) => ({ ...slot, days: [...slot.days] })),
  },
  balanced: {
    globalPowerControlTarget: "Peak Shaving Power",
    globalTargetPowerKw: 80,
    slots: [],
  },
  debug: {
    operation: "run",
    phase_a_power_kw: 30,
    phase_b_power_kw: 30,
    phase_c_power_kw: 30,
  },
};

const state = {
  phase: "idle",
  lastObjective: "",
  intent: null,
  confirmedIntent: null,
  proposal: null,
  draft: null,
  saved: null,
  forecastHorizonMinutes: 24 * 60,
  forecastHorizonEndTime: null,
  forecastHorizonSource: "default",
  forecastPackage: null,
  chartData: null,
  chartScaleMode: "fit-data",
  largeChartZoom: 1,
  conversationHistory: loadConversationHistory(),
  approvedReviewCards: new Set(),
};

function openAgent() {
  agentPanel.classList.add("open");
  agentPanel.setAttribute("aria-hidden", "false");
  agentRail.setAttribute("aria-expanded", "true");
  scrim.hidden = false;
}

function closeAgentPanel() {
  agentPanel.classList.remove("open");
  agentPanel.setAttribute("aria-hidden", "true");
  agentRail.setAttribute("aria-expanded", "false");
  scrim.hidden = true;
}

const AGENT_PANEL_DEFAULT_WIDTH = 700;
const AGENT_PANEL_MIN_WIDTH = 600;
const AGENT_PANEL_MAX_WIDTH = 1050;

function agentPanelWidthBounds() {
  const viewport = Math.max(0, window.innerWidth || AGENT_PANEL_DEFAULT_WIDTH);
  const max = Math.max(AGENT_PANEL_MIN_WIDTH, Math.min(AGENT_PANEL_MAX_WIDTH, Math.floor(viewport - 80), Math.floor(viewport * 0.82)));
  return {
    min: Math.min(AGENT_PANEL_MIN_WIDTH, max),
    max,
  };
}

function clampAgentPanelWidth(value) {
  const { min, max } = agentPanelWidthBounds();
  const width = Number(value);
  if (!Number.isFinite(width)) return Math.min(AGENT_PANEL_DEFAULT_WIDTH, max);
  return Math.max(min, Math.min(max, Math.round(width)));
}

function currentAgentPanelWidth() {
  const inline = Number.parseFloat(agentPanel?.style.getPropertyValue("--agent-panel-width"));
  if (Number.isFinite(inline)) return inline;
  const stored = Number(localStorage.getItem(agentPanelWidthStorageKey()));
  return Number.isFinite(stored) ? stored : AGENT_PANEL_DEFAULT_WIDTH;
}

function setAgentPanelWidth(value, { persist = false } = {}) {
  if (!agentPanel) return;
  const width = clampAgentPanelWidth(value);
  const { min, max } = agentPanelWidthBounds();
  agentPanel.style.setProperty("--agent-panel-width", `${width}px`);
  if (agentResizeHandle) {
    agentResizeHandle.setAttribute("aria-valuemin", String(min));
    agentResizeHandle.setAttribute("aria-valuemax", String(max));
    agentResizeHandle.setAttribute("aria-valuenow", String(width));
  }
  if (persist) localStorage.setItem(agentPanelWidthStorageKey(), String(width));
}

function initializeAgentPanelResize() {
  setAgentPanelWidth(currentAgentPanelWidth());
  if (!agentResizeHandle || !agentPanel) return;
  let resizing = false;
  let activePointerId = null;

  const resizeFromClientX = (clientX, persist = false) => {
    setAgentPanelWidth((window.innerWidth || AGENT_PANEL_DEFAULT_WIDTH) - clientX, { persist });
  };

  agentResizeHandle.addEventListener("pointerdown", (event) => {
    if (window.matchMedia("(max-width: 760px)").matches) return;
    if (event.button !== undefined && event.button !== 0) return;
    event.preventDefault();
    resizing = true;
    activePointerId = event.pointerId;
    agentPanel.classList.add("resizing");
    document.body.classList.add("agent-panel-resizing");
    agentResizeHandle.setPointerCapture?.(event.pointerId);
    resizeFromClientX(event.clientX);
  });

  agentResizeHandle.addEventListener("pointermove", (event) => {
    if (!resizing) return;
    event.preventDefault();
    resizeFromClientX(event.clientX);
  });

  const stopResize = (event) => {
    if (!resizing) return;
    resizing = false;
    agentPanel.classList.remove("resizing");
    document.body.classList.remove("agent-panel-resizing");
    if (activePointerId !== null) agentResizeHandle.releasePointerCapture?.(activePointerId);
    activePointerId = null;
    if (event?.clientX !== undefined) resizeFromClientX(event.clientX, true);
    else setAgentPanelWidth(currentAgentPanelWidth(), { persist: true });
  };

  agentResizeHandle.addEventListener("pointerup", stopResize);
  agentResizeHandle.addEventListener("pointercancel", stopResize);
  agentResizeHandle.addEventListener("keydown", (event) => {
    const step = event.shiftKey ? 60 : 24;
    if (event.key === "ArrowLeft") {
      event.preventDefault();
      setAgentPanelWidth(currentAgentPanelWidth() + step, { persist: true });
    } else if (event.key === "ArrowRight") {
      event.preventDefault();
      setAgentPanelWidth(currentAgentPanelWidth() - step, { persist: true });
    } else if (event.key === "Home") {
      event.preventDefault();
      setAgentPanelWidth(agentPanelWidthBounds().min, { persist: true });
    } else if (event.key === "End") {
      event.preventDefault();
      setAgentPanelWidth(agentPanelWidthBounds().max, { persist: true });
    }
  });

  window.addEventListener("resize", () => {
    setAgentPanelWidth(currentAgentPanelWidth());
  });
}

function setPhase(phase) {
  state.phase = phase;
  const busy = ["parsing_intent", "confirming_intent", "prechecking", "calculating", "applying_draft", "saving"].includes(phase);
  const isConversationComplete = ["proposal_ready", "failed_blocked", "draft_applied"].includes(phase);

  // 对话完成后锁定输入
  if (isConversationComplete) {
    agentForm.classList.add("conversation-locked");
    agentInput.disabled = true;
    agentSendButton.disabled = true;
    agentInputLocked.hidden = false;
    quickPrompts.forEach((b) => { b.disabled = true; });
  } else {
    agentForm.classList.remove("conversation-locked");
    agentInput.disabled = busy;
    agentSendButton.disabled = busy;
    agentInputLocked.hidden = true;
    quickPrompts.forEach((b) => { b.disabled = busy; });
  }

  confirmIntent.disabled = busy || !state.intent || !!state.confirmedIntent;
  applyProposal.disabled =
    busy ||
    !state.proposal ||
    !!state.draft ||
    !["ready", "warning"].includes(state.proposal.status) ||
    (state.approvedReviewCards instanceof Set && state.approvedReviewCards.size === 0);
  recalculate.disabled = busy || !state.confirmedIntent;
  saveStrategy.disabled = busy;
}

async function setActiveSite(siteId, options = {}) {
  const next = normalizeSiteId(siteId);
  if (!next) return;
  const previous = SITE_ID;
  const changed = next !== SITE_ID;
  siteContext.siteId = next;
  siteContext.source = options.source || siteContext.source || "runtime";
  siteContext.isFallback = Boolean(options.isFallback);
  SITE_ID = next;
  if (["url_query", "url_path", "runtime_config", "event", "post_message", "api_single_site"].includes(siteContext.source)) {
    localStorage.setItem("AGENT_SITE_ID", SITE_ID);
  }
  if (changed || options.reload) {
    resetStateForSiteChange(previous, SITE_ID);
    await loadInitialContext();
  } else {
    await loadSiteContext();
  }
}

function resetStateForSiteChange(previousSiteId, nextSiteId) {
  state.phase = "idle";
  state.lastObjective = "";
  state.intent = null;
  state.confirmedIntent = null;
  state.proposal = null;
  state.draft = null;
  state.saved = null;
  state.forecastPackage = null;
  state.chartData = null;
  state.approvedReviewCards = new Set();
  state.conversationHistory = loadConversationHistory(nextSiteId);
  intentCard.hidden = true;
  proposalCard.hidden = true;
  renderQualityAlert(forecastView, null);
  renderQualityAlert(proposalView, null);
  renderWeatherStrip(null);
  renderChartEmpty(chartView.mini, "Loading forecast...");
  renderChartEmpty(chartView.large, "Loading forecast...");
  if (forecastView.site) forecastView.site.textContent = nextSiteId;
  if (forecastView.updated) forecastView.updated.textContent = "Loading...";
  if (forecastView.peak) forecastView.peak.textContent = "--";
  if (forecastView.cost) forecastView.cost.textContent = "--";
  if (forecastView.risk) forecastView.risk.textContent = "--";
  if (previousSiteId && previousSiteId !== nextSiteId) {
    appendSystemMessage(`Switched site context to ${nextSiteId}.`);
  }
  setAgentPanelWidth(currentAgentPanelWidth());
  updateSummary();
  setPhase("idle");
}

function appendSystemMessage(text) {
  const article = document.createElement("article");
  article.className = "agent-message";
  renderMessageContent(article, text);
  chatLog.appendChild(article);
  article.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

async function loadInitialContext() {
  await adoptOnlyAvailableSiteWhenAppropriate();
  await Promise.allSettled([loadSiteContext(), loadCurrentStrategy(), loadForecast()]);
}

async function adoptOnlyAvailableSiteWhenAppropriate() {
  if (!["local_storage", "default"].includes(siteContext.source)) return;
  try {
    const payload = await requestJson("/api/v1/sites");
    const items = Array.isArray(payload?.items) ? payload.items : [];
    const available = items
      .map((item) => normalizeSiteId(item?.site_id))
      .filter(Boolean);
    if (available.length === 1 && available[0] !== SITE_ID) {
      siteContext.siteId = available[0];
      siteContext.source = "api_single_site";
      siteContext.isFallback = false;
      SITE_ID = available[0];
      localStorage.setItem("AGENT_SITE_ID", SITE_ID);
      state.conversationHistory = loadConversationHistory(SITE_ID);
    }
  } catch {
    // Keep configured fallback when site list is unavailable.
  }
}

async function loadSiteContext() {
  if (forecastView.site) forecastView.site.textContent = SITE_ID;
  try {
    const payload = await requestJson(`/api/v1/sites/${SITE_ID}`);
    const label = formatSiteLabel(payload);
    if (forecastView.site) forecastView.site.textContent = label || SITE_ID;
  } catch {
    if (forecastView.site) forecastView.site.textContent = SITE_ID;
    if (!siteContext.isFallback) {
      showStatus(`Site context ${SITE_ID} is unavailable. Check site_id from the host page.`, "error");
    }
  }
}

async function loadCurrentStrategy() {
  try {
    const payload = await requestJson(`/sites/${SITE_ID}/strategy/current`);
    if (payload.draft && payload.draft.draft_strategy) {
      state.draft = {
        draft_id: payload.draft.draft_id,
        proposal_id: payload.draft.proposal_id,
        draft_strategy: payload.draft.draft_strategy,
      };
      applyStrategyToForm(payload.draft.draft_strategy, false);
      updateSummary();
      return;
    }
    if (payload.saved && payload.saved.saved_strategy) {
      state.saved = payload.saved;
      applyStrategyToForm(payload.saved.saved_strategy, false);
      updateSummary();
      return;
    }
    updateSummary();
  } catch (error) {
    showStatus(`Backend current strategy is unavailable: ${error.message}`, "warning");
  }
}

async function loadForecast(options = {}) {
  try {
    const forceRefresh = options.forceRefresh === true;
    const horizon = getActiveHorizonIntent();
    const params = new URLSearchParams({
      horizon_minutes: String(horizon.minutes),
      horizon_source: horizon.source || "duration",
      timezone: "Asia/Shanghai",
    });
    if (horizon.endTime) params.set("horizon_end_time", horizon.endTime);
    if (forceRefresh) params.set("force_refresh", "true");
    const payload = await requestJson(`/sites/${SITE_ID}/forecast?${params.toString()}`);
    setActiveHorizonFromPayload(payload, horizon.minutes);
    state.forecastPackage = payload.forecast || null;
    forecastView.updated.textContent = payload.generated_at ? `Updated ${formatDateTime(payload.generated_at)}` : "Forecast ready";
    renderTelemetryStatus(payload);
    forecastView.title.textContent = formatHorizonTitle(
      state.forecastHorizonMinutes,
      state.forecastHorizonSource,
      state.forecastHorizonEndTime
    );
    forecastView.risk.textContent = payload.quality_status || payload.status || "--";
    forecastView.cost.textContent = payload.records_count ? `${payload.records_count} pts` : "--";
    renderQualityAlert(forecastView, buildForecastQualityAlert(payload));
    renderWeatherStrip(payload.weather_summary || state.forecastPackage?.weather_summary || state.forecastPackage?.audit_context?.weather_summary);
    try {
      renderForecastChartsFromPackage(state.forecastPackage);
    } catch (chartError) {
      console.error("Forecast chart rendering failed", chartError);
      state.chartData = null;
      renderChartEmpty(chartView.mini, "Forecast chart is unavailable.");
      renderChartEmpty(chartView.large, "Forecast chart is unavailable.");
      showStatus(`Forecast chart is unavailable: ${chartError.message}`, "warning");
    }
    return state.forecastPackage;
  } catch (error) {
    forecastView.updated.textContent = "Backend offline";
    renderTelemetryStatus(null);
    forecastView.risk.textContent = "--";
    renderQualityAlert(forecastView, null);
    renderWeatherStrip(null);
    state.forecastPackage = null;
    state.chartData = null;
    renderChartEmpty(chartView.mini, "Forecast data is unavailable.");
    renderChartEmpty(chartView.large, "Forecast data is unavailable.");
    showStatus(`Forecast is unavailable: ${error.message}`, "warning");
    return null;
  }
}

function renderTelemetryStatus(payload) {
  if (!forecastView.telemetry) return;
  const age = telemetryAgeSeconds(payload || {});
  const generatedAt = telemetryGeneratedAt(payload || {});
  const hasSnapshot = Boolean(
    payload?.forecast?.audit_context?.telemetry_snapshot?.source_version
    && !String(payload.forecast.audit_context.telemetry_snapshot.source_version).includes("unavailable")
  );
  if (!hasSnapshot || age === null) {
    forecastView.telemetry.textContent = "Unavailable";
    forecastView.telemetry.title = "Realtime telemetry is unavailable for this forecast.";
    return;
  }
  const stale = age > 180;
  forecastView.telemetry.textContent = stale ? `Stale ${formatShortDuration(age)}` : `Live ${formatShortDuration(age)}`;
  forecastView.telemetry.title = generatedAt
    ? `Realtime telemetry snapshot: ${formatDateTime(generatedAt)}; age ${formatShortDuration(age)}.`
    : `Realtime telemetry age: ${formatShortDuration(age)}.`;
  forecastView.telemetry.dataset.state = stale ? "stale" : "live";
}

async function refreshForecastChart() {
  if (!refreshForecast) return;
  const previousText = refreshForecast.textContent;
  refreshForecast.disabled = true;
  refreshForecast.textContent = "Refreshing...";
  showStatus("Refreshing forecast chart with latest weather and price data...");
  try {
    const forecastPackage = await loadForecast({ forceRefresh: true });
    if (forecastPackage) {
      clearStatus();
      showStatus("Forecast chart refreshed.", "success");
    }
  } finally {
    refreshForecast.disabled = false;
    refreshForecast.textContent = previousText || "Refresh Forecast";
  }
}

function renderWeatherStrip(summary) {
  const strip = forecastView.weatherStrip;
  if (!strip) return;
  const hasWeatherContent = summary && typeof summary === "object" && [
    summary.condition_label,
    summary.summary_text,
    summary.risk_level,
    summary.pv_impact_level,
    summary.precip_total_mm,
    summary.cloud_cover_avg_pct,
  ].some((value) => value !== null && value !== undefined && value !== "");
  const status = String(summary?.status || (hasWeatherContent ? "available" : "")).toLowerCase();
  if (!summary || typeof summary !== "object" || (status && status !== "available" && !hasWeatherContent)) {
    strip.hidden = true;
    return;
  }
  strip.hidden = false;
  forecastView.weatherCondition.textContent = weatherConditionLabel(summary.condition_label);
  forecastView.weatherRain.textContent = summary.precip_total_mm === null || summary.precip_total_mm === undefined
    ? "--"
    : `${roundForDisplay(summary.precip_total_mm)} mm`;
  forecastView.weatherCloud.textContent = summary.cloud_cover_avg_pct === null || summary.cloud_cover_avg_pct === undefined
    ? "--"
    : `${roundForDisplay(summary.cloud_cover_avg_pct)}%`;
  forecastView.weatherPvImpact.textContent = levelLabel(summary.pv_impact_level);
  if (forecastView.weatherSourceState) {
    forecastView.weatherSourceState.textContent = weatherSourceStateText(summary);
    forecastView.weatherSourceState.title = weatherSourceStateTitle(summary);
  }
  const advice = weatherAdviceText(summary);
  forecastView.weatherAdvice.textContent = advice;
  forecastView.weatherAdvice.title = summary.summary_text || advice;
  strip.dataset.risk = String(summary.risk_level || "unknown").toLowerCase();
  strip.setAttribute("aria-label", `天气预测：${advice}`);
}

function weatherSourceStateText(summary = {}) {
  const metadata = summary.metadata && typeof summary.metadata === "object" ? summary.metadata : {};
  const cached = metadata.cached === true;
  const degraded = metadata.degraded === true;
  const age = finiteNumber(summary.weather_age_seconds);
  if (cached) return age === null ? "Cached" : `Cached ${formatShortDuration(age)}`;
  if (degraded) return "Lightweight live";
  return "Live";
}

function weatherSourceStateTitle(summary = {}) {
  const metadata = summary.metadata && typeof summary.metadata === "object" ? summary.metadata : {};
  const pieces = [];
  if (metadata.cached === true) pieces.push("Weather uses last successful Open-Meteo cache.");
  if (metadata.degraded === true) pieces.push("Full weather request failed; lightweight Open-Meteo response is used.");
  if (metadata.fallback_reason) pieces.push(String(metadata.fallback_reason));
  if (Number.isFinite(Number(summary.weather_age_seconds))) {
    pieces.push(`Age ${formatShortDuration(Number(summary.weather_age_seconds))}.`);
  }
  return pieces.join(" ") || "Weather response is live.";
}

function formatShortDuration(seconds) {
  const value = Number(seconds);
  if (!Number.isFinite(value) || value < 0) return "--";
  if (value < 60) return `${Math.round(value)}s`;
  const minutes = value / 60;
  if (minutes < 120) return `${Math.round(minutes)}m`;
  const hours = minutes / 60;
  return `${roundForDisplay(hours)}h`;
}

function renderQualityAlert(view, alert) {
  const box = view?.qualityAlert;
  if (!box) return;
  if (!alert) {
    box.hidden = true;
    box.removeAttribute("data-severity");
    box.removeAttribute("title");
    if (view.qualityTitle) view.qualityTitle.textContent = "";
    if (view.qualityMessage) view.qualityMessage.textContent = "";
    return;
  }
  box.hidden = false;
  box.dataset.severity = alert.severity || "warning";
  if (alert.detail) {
    box.title = alert.detail;
  } else {
    box.removeAttribute("title");
  }
  if (view.qualityTitle) view.qualityTitle.textContent = alert.title || "Data quality alert";
  if (view.qualityMessage) view.qualityMessage.textContent = alert.message || "";
}

function buildForecastQualityAlert(payload = {}) {
  return buildQualityAlert(payload, "forecast");
}

function buildProposalQualityAlert(payload = {}) {
  return buildQualityAlert(payload, "proposal");
}

function buildQualityAlert(payload = {}, context = "forecast") {
  const items = collectQualityItems(payload);
  const staleItem = items.find((item) => isTelemetryStaleText(item.raw) || isTelemetryStaleText(item.text));
  const ageSeconds = telemetryAgeSeconds(payload);
  const staleThreshold = telemetryStaleThresholdSeconds(staleItem?.raw || staleItem?.text);
  if (staleItem || (Number.isFinite(ageSeconds) && ageSeconds > staleThreshold)) {
    return telemetryStaleQualityAlert(payload, staleItem, context);
  }

  const unavailableItem = items.find((item) => isTelemetryUnavailableText(item.raw) || isTelemetryUnavailableText(item.text));
  if (unavailableItem) return telemetryUnavailableQualityAlert(payload, unavailableItem, context);

  const error = items.find((item) => item.severity === "error" && shouldShowQualityAlertItem(item));
  if (error) return genericQualityAlert(error, payload, context);

  const warning = items.find((item) => item.severity === "warning" && shouldShowQualityAlertItem(item));
  if (warning) return genericQualityAlert(warning, payload, context);

  return null;
}

function collectQualityItems(payload = {}) {
  const items = [];
  const addArray = (values, severity, source) => {
    if (!Array.isArray(values)) return;
    values.forEach((value) => {
      if (value === null || value === undefined || value === "") return;
      items.push({ severity, source, raw: String(value), text: String(value) });
    });
  };

  addArray(payload.errors, "error", "response");
  addArray(payload.data_quality?.errors, "error", "data_quality");
  addArray(payload.quality_report?.errors, "error", "quality_report");
  addArray(payload.forecast?.quality_report?.errors, "error", "forecast_quality");

  addArray(payload.warnings, "warning", "response");
  addArray(payload.data_quality?.warnings, "warning", "data_quality");
  addArray(payload.quality_report?.warnings, "warning", "quality_report");
  addArray(payload.forecast?.quality_report?.warnings, "warning", "forecast_quality");

  const issues = [
    ...(Array.isArray(payload.data_quality?.issues) ? payload.data_quality.issues : []),
    ...(Array.isArray(payload.quality_report?.issues) ? payload.quality_report.issues : []),
    ...(Array.isArray(payload.forecast?.quality_report?.issues) ? payload.forecast.quality_report.issues : []),
  ];
  issues.forEach((issue) => {
    if (!issue || typeof issue !== "object") return;
    const raw = String(issue.raw_message || issue.message || issue.action || "");
    const text = qualityIssueDisplayText(issue, raw);
    if (!raw && !text) return;
    items.push({
      severity: issue.severity === "error" ? "error" : "warning",
      source: issue.source || "quality_issue",
      raw,
      text,
    });
  });

  return dedupeQualityItems(items);
}

function qualityIssueDisplayText(issue, raw) {
  const message = String(issue?.message || "");
  if (!message) return raw;
  const generic = message.toLowerCase().includes("unclassified") || message.includes("未归类");
  return generic && raw ? raw : message;
}

function dedupeQualityItems(items) {
  const seen = new Set();
  return items.filter((item) => {
    const key = `${item.severity}:${item.raw || item.text}`.toLowerCase();
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

function shouldShowQualityAlertItem(item) {
  return item.severity === "error" || isTelemetryQualityText(item.raw) || isTelemetryQualityText(item.text) || isPublicQualityText(item.text || item.raw);
}

function telemetryStaleQualityAlert(payload = {}, item = {}, context = "forecast") {
  const language = qualityAlertLanguage(payload);
  const zh = isChineseLanguage(language);
  const ageSeconds = telemetryAgeSeconds(payload);
  const thresholdSeconds = telemetryStaleThresholdSeconds(item?.raw || item?.text);
  const latestText = telemetryGeneratedAt(payload);
  const ageText = formatQualityDuration(ageSeconds, language);
  const thresholdText = formatQualityDuration(thresholdSeconds, language);
  const title = zh ? "数据质量告警" : "Data quality alert";
  const latestPart = latestText
    ? zh
      ? `最新数据时间 ${formatDateTime(latestText)}，`
      : `latest telemetry time ${formatDateTime(latestText)}, `
    : "";
  const agePart = ageText
    ? zh
      ? `已滞后约 ${ageText}，`
      : `about ${ageText} behind, `
    : "";
  const action = context === "proposal"
    ? zh
      ? "MPC 试算应暂停或降级处理。"
      : "MPC calculation should be paused or downgraded."
    : zh
      ? "预测曲线和后续 MPC 试算需要谨慎使用。"
      : "Forecast curves and subsequent MPC calculation should be treated cautiously.";
  const message = zh
    ? `云端遥测数据已停止更新：${latestPart}${agePart}超过 ${thresholdText} 安全阈值。${action}`
    : `Cloud telemetry has stopped updating: ${latestPart}${agePart}exceeding the ${thresholdText} safety threshold. ${action}`;
  return {
    severity: "error",
    title,
    message,
    detail: item?.raw || item?.text || "",
  };
}

function telemetryUnavailableQualityAlert(payload = {}, item = {}, context = "forecast") {
  const language = qualityAlertLanguage(payload);
  const zh = isChineseLanguage(language);
  const title = zh ? "数据质量告警" : "Data quality alert";
  const action = context === "proposal"
    ? zh
      ? "请确认云端采集、TDengine 写入和 BMS/PCS 实时数据链路后再应用策略。"
      : "Confirm cloud collection, TDengine writes, and BMS/PCS realtime data before applying the strategy."
    : zh
      ? "当前预测已降级，后续 MPC 试算需要谨慎使用。"
      : "The forecast is downgraded; subsequent MPC calculation should be treated cautiously.";
  return {
    severity: item?.severity === "error" ? "error" : "warning",
    title,
    message: zh ? `云端遥测数据不可用或未完整接入。${action}` : `Cloud telemetry is unavailable or incomplete. ${action}`,
    detail: item?.raw || item?.text || "",
  };
}

function genericQualityAlert(item = {}, payload = {}, context = "forecast") {
  const language = qualityAlertLanguage(payload);
  const zh = isChineseLanguage(language);
  const severity = item.severity === "error" ? "error" : "warning";
  const title = zh
    ? severity === "error"
      ? "数据质量告警"
      : "数据质量提示"
    : severity === "error"
      ? "Data quality alert"
      : "Data quality note";
  const raw = item.text || item.raw || "";
  const prefix = zh ? (severity === "error" ? "数据质量异常：" : "数据质量提示：") : "";
  const suffix = context === "proposal" && severity === "error"
    ? zh
      ? " 请先复核数据来源后再继续试算。"
      : " Review the data source before continuing calculation."
    : "";
  return {
    severity,
    title,
    message: `${prefix}${raw}${suffix}`,
    detail: item.raw || "",
  };
}

function qualityAlertLanguage(payload = {}) {
  return (
    payload.response_language ||
    payload.proposal_explanation?.language ||
    payload.data_quality?.language ||
    state.confirmedIntent?.response_language ||
    state.intent?.response_language ||
    state.intent?.proposal_intent?.response_language ||
    "zh-CN"
  );
}

function telemetryAgeSeconds(payload = {}) {
  return firstFiniteNumber(
    payload.forecast?.quality_report?.freshness?.telemetry_age_seconds,
    payload.quality_report?.freshness?.telemetry_age_seconds,
    payload.forecast?.audit_context?.telemetry_snapshot?.telemetry_age_seconds,
    payload.forecast?.audit_context?.telemetry_age_seconds,
    payload.data_quality?.freshness?.telemetry_age_seconds
  );
}

function telemetryGeneratedAt(payload = {}) {
  return firstText(
    payload.forecast?.audit_context?.telemetry_snapshot?.generated_at,
    payload.forecast?.audit_context?.telemetry_generated_at,
    payload.forecast?.telemetry_snapshot?.generated_at,
    payload.data_quality?.telemetry_generated_at
  );
}

function firstFiniteNumber(...values) {
  for (const value of values) {
    const number = Number(value);
    if (Number.isFinite(number)) return number;
  }
  return null;
}

function firstText(...values) {
  for (const value of values) {
    if (typeof value === "string" && value.trim()) return value.trim();
  }
  return "";
}

function isTelemetryQualityText(value) {
  return isTelemetryStaleText(value) || isTelemetryUnavailableText(value);
}

function isTelemetryStaleText(value) {
  const text = String(value || "").toLowerCase();
  return text.includes("realtime telemetry is older than") || (text.includes("telemetry") && text.includes("older than"));
}

function isTelemetryUnavailableText(value) {
  const text = String(value || "").toLowerCase();
  return (
    text.includes("realtime telemetry is unavailable") ||
    text.includes("telemetry_snapshot_unavailable") ||
    text.includes("latest bms/pcs snapshot is not connected")
  );
}

function telemetryStaleThresholdSeconds(value) {
  const match = String(value || "").match(/older than\s+(\d+(?:\.\d+)?)\s+seconds/i);
  const parsed = match ? Number(match[1]) : 180;
  return Number.isFinite(parsed) && parsed > 0 ? parsed : 180;
}

function formatQualityDuration(seconds, language = "zh-CN") {
  const value = Number(seconds);
  if (!Number.isFinite(value)) return "";
  const zh = isChineseLanguage(language);
  if (value < 60) return zh ? `${roundForDisplay(value)} 秒` : `${roundForDisplay(value)} seconds`;
  const minutes = value / 60;
  if (minutes < 120) return zh ? `${roundForDisplay(minutes)} 分钟` : `${roundForDisplay(minutes)} minutes`;
  const hours = minutes / 60;
  return zh ? `${roundForDisplay(hours)} 小时` : `${roundForDisplay(hours)} hours`;
}

function levelLabel(value) {
  const key = String(value || "").toLowerCase();
  return {
    low: "Low",
    medium: "Medium",
    high: "High",
    unknown: "--",
  }[key] || value || "--";
}

function weatherAdviceText(summary) {
  if (!summary || typeof summary !== "object") return "--";
  const windows = weatherWindowsText(summary.affected_windows, 2);
  const windowReason = weatherWindowReason(summary.affected_windows);
  const condition = weatherConditionLabel(summary.condition_label);
  const risk = levelLabel(summary.risk_level);
  const pvImpact = levelLabel(summary.pv_impact_level);
  if (windows) {
    return `${windows} ${windowReason}; risk ${risk.toLowerCase()}, PV impact ${pvImpact.toLowerCase()}.`;
  }
  return `Next 24h ${condition.toLowerCase()}; risk ${risk.toLowerCase()}, PV impact ${pvImpact.toLowerCase()}.`;
}

function weatherConditionLabel(value) {
  const raw = String(value || "").trim();
  const normalized = raw.toLowerCase();
  const map = {
    "晴好": "Clear",
    "少云到多云": "Partly cloudy",
    "多云": "Cloudy",
    "小雨或零星降水": "Light rain",
    "有降雨": "Rain",
    "强降雨": "Heavy rain",
    "大风": "Windy",
  };
  return map[raw] || {
    clear: "Clear",
    sunny: "Clear",
    cloudy: "Cloudy",
    rain: "Rain",
    windy: "Windy",
  }[normalized] || raw || "--";
}

function weatherWindowsText(windows, limit = 2) {
  if (!Array.isArray(windows)) return "";
  return windows
    .filter((item) => item && item.start && item.end)
    .slice(0, limit)
    .map((item) => `${item.start}-${item.end}`)
    .join(", ");
}

function weatherWindowReason(windows) {
  if (!Array.isArray(windows) || !windows.length) return "weather window";
  const types = new Set();
  windows.slice(0, 2).forEach((item) => {
    if (Array.isArray(item?.types)) item.types.forEach((type) => types.add(String(type)));
    if (item?.type) types.add(String(item.type));
  });
  if (types.has("heavy_rain") || types.has("heavy-rain")) return "heavy rain window";
  if (types.has("rain")) return "rain window";
  if (types.has("wind")) return "wind window";
  if (types.has("high_cloud") || types.has("high-cloud")) return "high-cloud window";
  return "weather window";
}

function showStatus(message, tone = "info") {
  agentStatus.textContent = message;
  agentStatus.className = `agent-status ${tone === "info" ? "" : tone}`.trim();
  agentStatus.hidden = false;
}

function clearStatus() {
  agentStatus.hidden = true;
  agentStatus.textContent = "";
  agentStatus.className = "agent-status";
}

function appendMessage(text, type = "agent") {
  const article = document.createElement("article");
  article.className = type === "user" ? "user-message" : "agent-message";
  renderMessageContent(article, text);
  chatLog.appendChild(article);
  article.scrollIntoView({ behavior: "smooth", block: "nearest" });
  rememberConversationMessage(type === "user" ? "user" : "assistant", text);
}

function renderMessageContent(container, text) {
  const rawText = String(text || "");
  if (
    rawText.includes("初步指标范围建议：")
    || rawText.includes("Initial indicator ranges:")
    || rawText.includes("明天天气预测状态：")
    || rawText.includes("Weather forecast status:")
  ) {
    renderStructuredPrecheck(container, rawText);
    return;
  }
  const segments = rawText
    .split(/\n{2,}/)
    .map((item) => item.trim())
    .filter(Boolean);
  const values = segments.length ? segments : [rawText];
  values.forEach((segment) => appendMessageParagraph(container, segment));
}

function renderStructuredPrecheck(container, text) {
  const lines = String(text || "").split(/\r?\n/);
  let index = 0;
  while (index < lines.length) {
    const line = lines[index].trim();
    if (!line) {
      index += 1;
      continue;
    }

    if (isPrecheckHeading(line)) {
      appendPrecheckHeading(container, line);
      index += 1;
      if (line === "初步指标范围建议：" || line === "Initial indicator ranges:") {
        const list = document.createElement("ul");
        list.className = "precheck-list";
        while (index < lines.length) {
          const itemLine = lines[index].trim();
          if (!itemLine) {
            index += 1;
            continue;
          }
          if (isPrecheckHeading(itemLine) || itemLine.startsWith("原因是：") || itemLine.startsWith("Reason:")) break;
          const item = document.createElement("li");
          item.textContent = itemLine;
          list.appendChild(item);
          index += 1;
        }
        if (list.children.length) container.appendChild(list);
      }
      continue;
    }

    appendMessageParagraph(container, line, line.startsWith("请确认") || line.startsWith("Please confirm") ? "precheck-confirm" : "");
    index += 1;
  }
}

function isPrecheckHeading(line) {
  return [
    "我结合未来 24h 预测初步判断：",
    "明天天气预测状态：",
    "对 MPC 配置的影响：",
    "模式选择说明：",
    "我建议采用模式组合：",
    "初步指标范围建议：",
    "My initial judgement from the next-24-hour forecast:",
    "Weather forecast status:",
    "Impact on MPC configuration:",
    "Impact on the current MPC precheck:",
    "Mode selection:",
    "Recommended mode combination:",
    "Initial indicator ranges:",
  ].includes(line);
}

function appendPrecheckHeading(container, text) {
  const heading = document.createElement("p");
  heading.className = "precheck-heading";
  heading.textContent = text;
  container.appendChild(heading);
}

function appendMessageParagraph(container, text, className = "") {
  const paragraph = document.createElement("p");
  paragraph.textContent = text;
  if (className) paragraph.className = className;
  container.appendChild(paragraph);
}

function loadConversationHistory(siteId = SITE_ID) {
  try {
    const parsed = JSON.parse(localStorage.getItem(conversationStorageKey(siteId)) || "[]");
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter((item) => item && ["user", "assistant"].includes(item.role) && typeof item.content === "string")
      .slice(-12);
  } catch {
    return [];
  }
}

function rememberConversationMessage(role, content) {
  const text = String(content || "").trim();
  if (!text) return;
  state.conversationHistory = [
    ...state.conversationHistory,
    { role, content: text },
  ].slice(-12);
  localStorage.setItem(conversationStorageKey(), JSON.stringify(state.conversationHistory));
}

function conversationHistoryForRequest() {
  return state.conversationHistory.slice(-10);
}

// ── Conversation Archiving & New Chat ──

function archiveCurrentConversation() {
  if (!state.intent && !state.proposal) return;

  const chatMessages = [];
  const articles = chatLog.querySelectorAll("article");
  articles.forEach((a) => {
    const isUser = a.classList.contains("user-message");
    const text = a.textContent.trim();
    if (text) chatMessages.push({ role: isUser ? "user" : "agent", content: text });
  });

  const summary = {
    id: "conv_" + Date.now(),
    timestamp: new Date().toISOString(),
    objective: state.lastObjective || (state.intent?.user_objective) || "",
    mode: state.proposal?.proposed_strategy?.mode || state.intent?.proposal_intent?.mode || "",
    socEnd: state.proposal?.impact_metrics?.terminal_soc || 0,
    messages: chatMessages,
    hasProposal: !!state.proposal,
    proposalStatus: state.proposal?.status || "",
  };

  const archives = loadArchivedConversations();
  archives.unshift(summary);
  if (archives.length > 20) archives.length = 20;
  localStorage.setItem(archivedConversationsKey(), JSON.stringify(archives));

  renderHistoryList();
}

function loadArchivedConversations() {
  try {
    const parsed = JSON.parse(localStorage.getItem(archivedConversationsKey()) || "[]");
    return Array.isArray(parsed) ? parsed : [];
  } catch { return []; }
}

function archivedConversationsKey() {
  return `agent_archived_conversations_${SITE_ID || "default"}`;
}

function startNewChat() {
  archiveCurrentConversation();

  // Clear current conversation
  chatLog.querySelectorAll("article").forEach((a) => a.remove());
  // Restore welcome message
  const welcome = document.createElement("article");
  welcome.className = "agent-message";
  welcome.innerHTML = "<p>Tell me your objective. I can prepare a strategy draft, explain the reason, show expected impact, and wait for your confirmation before touching the form.</p>";
  chatLog.appendChild(welcome);

  // Reset state
  state.intent = null;
  state.confirmedIntent = null;
  state.proposal = null;
  state.draft = null;
  state.lastObjective = "";
  state.approvedReviewCards = new Set();
  intentCard.hidden = true;
  proposalCard.hidden = true;

  // Unlock input
  agentForm.classList.remove("conversation-locked");
  agentInput.disabled = false;
  agentSendButton.disabled = false;
  agentInputLocked.hidden = true;
  agentInput.value = "";
  agentInput.focus();

  setPhase("idle");
  clearStatus();
}

function renderHistoryList() {
  if (!chatHistory) return;
  const archives = loadArchivedConversations();
  if (!archives.length) {
    chatHistory.hidden = true;
    return;
  }
  chatHistory.hidden = false;
  chatHistory.innerHTML = "<h3 style='font-size:13px;margin:0 0 8px;color:#64748b'>History</h3>";

  archives.forEach((conv) => {
    const group = document.createElement("div");
    group.className = "history-group";
    const time = new Date(conv.timestamp);
    const timeStr = time.toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
    const objPreview = (conv.objective || "Strategy configuration").slice(0, 60);
    const modeLabel = conv.mode || "";
    const socInfo = conv.socEnd ? `SOC ${(conv.socEnd * 100).toFixed(0)}%` : "";

    group.innerHTML = `
      <div class="history-group-header">
        <span class="history-group-title">${escapeHtml(objPreview)}</span>
        <span class="history-summary-stats">
          ${modeLabel ? `<span>${escapeHtml(modeLabel)}</span>` : ""}
          ${socInfo ? `<span>${escapeHtml(socInfo)}</span>` : ""}
        </span>
        <span class="history-group-meta">${timeStr}</span>
        <span class="history-group-chevron">&#9660;</span>
      </div>
      <div class="history-group-body">
        ${conv.messages.map((m) => `<div class="${m.role === "user" ? "user-message" : "agent-message"}">${escapeHtml(m.content.slice(0, 200))}</div>`).join("")}
      </div>
    `;

    const header = group.querySelector(".history-group-header");
    header.addEventListener("click", () => {
      group.classList.toggle("open");
    });

    chatHistory.appendChild(group);
  });
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str;
  return div.innerHTML;
}

async function requestJson(path, options = {}) {
  const bases = [activeApiBase, ...apiBases.filter((base) => base !== activeApiBase)];
  let lastError = null;
  const { timeoutMs, ...fetchOptions } = options;
  const requestTimeoutMs = timeoutMs || timeoutForPath(path);
  for (const base of bases) {
    const controller = new AbortController();
    const timeoutId = window.setTimeout(() => {
      try {
        controller.abort(new DOMException("Request timed out.", "TimeoutError"));
      } catch {
        controller.abort();
      }
    }, requestTimeoutMs);
    try {
      const response = await fetch(`${base}${path}`, {
        ...fetchOptions,
        signal: controller.signal,
        headers: {
          "Content-Type": "application/json",
          ...authHeadersForRequest(base, path),
          ...(fetchOptions.headers || {}),
        },
      });
      window.clearTimeout(timeoutId);
      const payload = await response.json().catch(() => ({}));
      if (response.ok) {
        activeApiBase = base;
        return payload;
      }
      const detail = payload.detail || response.statusText || "Request failed";
      const error = new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
      error.noFallback = response.status !== 404;
      if (response.status === 404 && base !== bases[bases.length - 1]) {
        lastError = error;
        continue;
      }
      throw error;
    } catch (error) {
      window.clearTimeout(timeoutId);
      if (isRequestAbortError(error, controller)) {
        const timeoutError = new Error(
          `请求超时：${requestLabelForPath(path)} 已等待 ${formatTimeoutDuration(requestTimeoutMs)}，后端仍未返回。请稍后重试，或检查后端/LLM/天气电价接口响应。`
        );
        timeoutError.noFallback = true;
        timeoutError.cause = error;
        throw timeoutError;
      }
      if (error.noFallback) throw error;
      lastError = error;
      if (base === bases[bases.length - 1]) break;
    }
  }
  throw lastError || new Error("Strategy Agent API is unavailable.");
}

function authHeadersForRequest(base, path) {
  if (!API_KEY) return {};
  const normalizedBase = String(base || "");
  const normalizedPath = String(path || "");
  if (normalizedBase.endsWith("/api/v1") || normalizedPath.startsWith("/api/v1/")) {
    return { Authorization: `Bearer ${API_KEY}` };
  }
  return {};
}

function timeoutForPath(path) {
  if (path.includes("/strategy/proposals")) return API_MPC_TIMEOUT_MS;
  if (path.includes("/forecast")) return API_FORECAST_TIMEOUT_MS;
  if (path.includes("/agent/intent")) return API_INTENT_TIMEOUT_MS;
  if (
    path.includes("/mpc-input/precheck") ||
    path.includes("/strategy/draft") ||
    path.includes("/strategy/validate") ||
    path.includes("/strategy/save")
  ) {
    return API_WORKFLOW_TIMEOUT_MS;
  }
  return API_FAST_TIMEOUT_MS;
}

function isRequestAbortError(error, controller) {
  return (
    error?.name === "AbortError" ||
    error?.name === "TimeoutError" ||
    controller.signal.aborted ||
    String(error?.message || "").toLowerCase().includes("signal is aborted")
  );
}

function formatTimeoutDuration(timeoutMs) {
  if (timeoutMs >= 60000 && timeoutMs % 60000 === 0) return `${timeoutMs / 60000} 分钟`;
  if (timeoutMs >= 1000 && timeoutMs % 1000 === 0) return `${timeoutMs / 1000} 秒`;
  return `${timeoutMs} ms`;
}

function requestLabelForPath(path) {
  if (path.includes("/agent/intent")) return "意图解析";
  if (path.includes("/strategy/proposals")) return "MPC 策略计算";
  if (path.includes("/forecast")) return "预测数据刷新";
  if (path.includes("/mpc-input/precheck")) return "MPC 数据预检查";
  if (path.includes("/strategy/draft")) return "策略草稿生成";
  if (path.includes("/strategy/validate")) return "策略校验";
  if (path.includes("/strategy/save")) return "策略保存";
  return "Agent API 请求";
}

function initializeSiteContextBridge() {
  const explicitSite = ["url_query", "url_path", "runtime_config"].includes(siteContext.source);
  if (explicitSite) {
    localStorage.setItem("AGENT_SITE_ID", SITE_ID);
  }

  window.addEventListener("mpc-agent:set-site", (event) => {
    const detail = event?.detail && typeof event.detail === "object" ? event.detail : {};
    const nextSiteId = detail.siteId || detail.site_id || detail.stationId || detail.station_id;
    setActiveSite(nextSiteId, { source: "event" }).catch((error) => {
      showStatus(`Site switch failed: ${error.message}`, "error");
    });
  });

  window.addEventListener("message", (event) => {
    const data = event?.data;
    if (!data || typeof data !== "object") return;
    const type = String(data.type || data.event || "");
    if (!["mpc-agent:set-site", "strategy-agent:set-site", "site-context"].includes(type)) return;
    const nextSiteId = data.siteId || data.site_id || data.stationId || data.station_id;
    setActiveSite(nextSiteId, { source: "post_message" }).catch((error) => {
      showStatus(`Site switch failed: ${error.message}`, "error");
    });
  });
}

function numberValue(value) {
  if (value === "" || value === null || value === undefined) return undefined;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : undefined;
}

function percentInputToRatio(value) {
  const parsed = numberValue(value);
  return parsed === undefined ? undefined : parsed / 100;
}

function isSelfConsumptionMode() {
  return fields.primaryStrategy.value === "Maximize self-consumption";
}

function isDebugMode() {
  return fields.primaryStrategy.value === "Debug mode";
}

function getGlobalControlTarget() {
  return selectedRadioValue(globalPowerTargetInputs) || "Peak Shaving Power";
}

function getGlobalTargetPowerKw() {
  return numberValue(globalTargetPowerField?.value) ?? numberValue(fields.gridImportCap.value) ?? 0;
}

function getDebugPowerConfig() {
  return {
    operation: debugState.operation,
    phase_a_power_kw: numberValue(debugPhaseFields.a?.value) ?? 0,
    phase_b_power_kw: numberValue(debugPhaseFields.b?.value) ?? 0,
    phase_c_power_kw: numberValue(debugPhaseFields.c?.value) ?? 0,
  };
}

function applyModeUi() {
  const selfMode = isSelfConsumptionMode();
  const debugMode = isDebugMode();
  manualConfig?.classList.toggle("mode-self-consumption", selfMode);
  manualConfig?.classList.toggle("mode-debug", debugMode);
  manualConfig?.classList.toggle("mode-peak-shaving", !selfMode && !debugMode);
  if (selfMode && globalTargetPowerField && !globalTargetPowerField.value) {
    globalTargetPowerField.value = fields.gridImportCap.value || "80";
  }
  if (selfMode && !selectedRadioValue(globalPowerTargetInputs)) {
    setRadioValue(globalPowerTargetInputs, "Peak Shaving Power");
  }
}

function activeModeKey() {
  if (isDebugMode()) return "debug";
  if (isSelfConsumptionMode()) return "balanced";
  return "peak_shaving";
}

function snapshotCurrentModeState() {
  const mode = activeModeKey();
  if (mode === "debug") {
    modeScopedState.debug = getDebugPowerConfig();
    return;
  }
  const slots = slotState.slots.map((slot) => ({ ...slot, days: [...slot.days] }));
  if (mode === "balanced") {
    modeScopedState.balanced = {
      globalPowerControlTarget: getGlobalControlTarget(),
      globalTargetPowerKw: getGlobalTargetPowerKw(),
      slots,
    };
    return;
  }
  modeScopedState.peak_shaving = { slots };
}

function restoreModeState(mode = activeModeKey(), highlight = false) {
  if (mode === "debug") {
    const config = modeScopedState.debug || {};
    applyDebugConfigToForm({ debug_mode: config, debug_operation: config.operation }, highlight);
    renderTimeSlots();
    updateSummary();
    return;
  }
  const scoped = mode === "balanced" ? modeScopedState.balanced : modeScopedState.peak_shaving;
  const slots = Array.isArray(scoped?.slots) && scoped.slots.length
    ? scoped.slots.map((slot) => ({ ...slot, days: [...slot.days] }))
    : [readCurrentSlotFromForm()];
  slotState.slots = slots;
  slotState.nextSlotNumber = nextSlotNumberFromSlots(slots);
  slotState.editingSlotId = slots[0]?.id || null;
  if (mode === "balanced") {
    setRadioValue(globalPowerTargetInputs, scoped.globalPowerControlTarget || "Peak Shaving Power");
    setFieldValue(globalTargetPowerField, scoped.globalTargetPowerKw ?? 80, highlight);
  }
  if (slots[0]) writeSlotToForm(slots[0], highlight);
  syncBridgeFieldsFromSlot(slots[0] || readCurrentSlotFromForm());
  renderTimeSlots();
  updateSummary();
}

function getSelectedDays() {
  return Array.from(document.querySelectorAll(".days-field input:checked")).map((input) => input.value);
}

function getPageFormState(options = {}) {
  const { includeTargetTerminalSoc = true } = options;
  if (isDebugMode()) {
    const debugConfig = getDebugPowerConfig();
    return {
      mode: "debug",
      secondary_focus: secondaryToFocus(fields.secondaryFocus.value),
      debug_mode: debugConfig,
      debug_operation: debugConfig.operation,
      phase_a_power_kw: debugConfig.phase_a_power_kw,
      phase_b_power_kw: debugConfig.phase_b_power_kw,
      phase_c_power_kw: debugConfig.phase_c_power_kw,
    };
  }

  const activeSlot = readCurrentSlotFromForm();
  const timeSlots = mergedSlotsWithCurrent(activeSlot);
  const globalTarget = getGlobalControlTarget();
  const globalTargetPowerKw = getGlobalTargetPowerKw();
  const selfMode = isSelfConsumptionMode();
  const formState = {
    mode: primaryToMode(fields.primaryStrategy.value),
    secondary_focus: secondaryToFocus(fields.secondaryFocus.value),
    grid_import_cap_kw: selfMode
      ? globalTarget === "Peak Shaving Power"
        ? globalTargetPowerKw
        : undefined
      : numberValue(activeSlot.targetPowerKw),
    grid_export_cap_kw: selfMode
      ? globalTarget === "Sell-to-Grid Power"
        ? globalTargetPowerKw
        : undefined
      : numberValue(fields.gridExportCap.value),
    reserve_minimum_pct: numberValue(fields.reserveMinimum.value),
    maximum_discharge_pct: numberValue(fields.maximumDischarge.value),
    global_power_control_target: globalTarget,
    global_target_power_kw: globalTargetPowerKw,
    power_control_target_applies_to_all_slots: selfMode,
    time_slots: timeSlots.map(slotToStrategyPayload),
    control_window: {
      start: activeSlot.start || "00:00",
      end: activeSlot.end || "23:59",
      days: activeSlot.days,
    },
  };
  if (includeTargetTerminalSoc) {
    formState.target_terminal_soc = percentInputToRatio(activeSlot.socLimitPct);
  }
  return formState;
}

function primaryToMode(value) {
  if (value === "Peak shaving") return "peak_shaving";
  if (value === "Cost optimization") return "profit";
  if (value === "Maximize self-consumption") return "balanced";
  if (value === "Debug mode") return "debug";
  return undefined;
}

function modeToPrimary(value) {
  if (value === "profit") return "Cost optimization";
  if (value === "peak_shaving") return "Peak shaving";
  if (value === "balanced") return "Maximize self-consumption";
  if (value === "lifetime") return "Peak shaving";
  if (value === "debug" || value === "debug_mode" || value === "manual_debug") return "Debug mode";
  return "";
}

function modeLabel(value) {
  const labels = {
    profit: "Cost optimization",
    peak_shaving: "Peak shaving",
    balanced: "Maximize self-consumption",
    lifetime: "Peak shaving",
    balanced: "Maximize self-consumption",
    lifetime: "Peak shaving",
    debug: "Debug Mode",
    debug_mode: "Debug Mode",
    manual_debug: "Debug Mode",
  };
  return labels[value] || value || "--";
}

function intentObjectiveLabel(intent = {}) {
  const mode = String(intent.mode || "");
  const objectives = Array.isArray(intent.objectives) ? new Set(intent.objectives.map((item) => String(item))) : new Set();
  const labels = [];

  if (mode === "debug" || objectives.has("manual_debug")) labels.push("Debug mode");
  if (mode === "profit" || objectives.has("cost_optimization")) labels.push("Cost / Profit optimization");
  if (mode === "lifetime" || objectives.has("battery_protection")) labels.push("Safety / Battery protection");
  if (mode === "balanced" || objectives.has("maximize_self_consumption") || objectives.has("minimize_grid_export")) {
    labels.push("Maximise Self-consumption");
  }
  if (mode === "peak_shaving" || objectives.has("reduce_peak") || objectives.has("valley_filling")) {
    labels.push("Peak shaving / Valley filling");
  }

  return [...new Set(labels)].slice(0, 3).join(" + ") || modeLabel(mode);
}

function intentStrategyModesLabel(intent = {}) {
  const modes = intentStrategyModes(intent);
  return modes.length ? modes.map(strategyModeLabel).join(" + ") : "--";
}

function intentStrategyModes(intent = {}) {
  const modes = [];
  const pushMode = (value) => {
    const normalized = normalizeIntentStrategyMode(value);
    if (normalized && !modes.includes(normalized)) modes.push(normalized);
  };
  if (Array.isArray(intent.allowed_modes)) intent.allowed_modes.forEach(pushMode);
  if (!modes.length) {
    if (intent.mode === "profit") {
      pushMode("peak_shaving");
      pushMode("balanced");
    } else {
      pushMode(intent.mode);
    }
  }
  return modes;
}

function normalizeIntentStrategyMode(value) {
  const text = String(value || "").trim().toLowerCase();
  // 15-mode support — maps all business modes
  const modeMap = {
    "balanced": "balanced", "balance": "balanced",
    "self_consumption": "self_consumption", "self-consumption": "self_consumption",
    "maximize_self_consumption": "self_consumption", "maximise_self_consumption": "self_consumption",
    "maximize self-consumption": "self_consumption", "maximise self-consumption": "self_consumption",
    "peak_shaving": "peak_shaving", "peak-shaving": "peak_shaving", "peak shaving": "peak_shaving",
    "peak shaving & valley filling": "peak_shaving",
    "profit": "profit", "profit_maximization": "profit_maximization", "cost": "profit",
    "cost_optimization": "profit", "arbitrage": "profit",
    "lifetime": "battery_lifetime", "battery_lifetime": "battery_lifetime",
    "battery_protection": "battery_lifetime",
    "weather_reserve": "weather_reserve", "storm": "weather_reserve",
    "islanding_emergency": "islanding_emergency", "islanding": "islanding_emergency",
    "islanding_critical_soc": "islanding_emergency",
    "negative_price": "negative_price", "zero_export": "zero_export",
    "carbon_avoidance": "carbon_avoidance", "vpp_tracking": "vpp_tracking",
    "reactive_power": "reactive_power", "export_limit": "export_limit",
    "anti_arbitrage": "anti_arbitrage", "power_quality": "power_quality",
    "debug": "debug", "debug_mode": "debug", "debug mode": "debug", "manual_debug": "debug",
  };
  return modeMap[text] || text;
}

function strategyModeLabel(mode) {
  const labels = {
    "balanced": "Maximise Self-consumption",
    "self_consumption": "Maximise Self-consumption",
    "peak_shaving": "Peak Shaving & Valley Filling",
    "weather_reserve": "Extreme Weather Defense",
    "profit": "Profit / Arbitrage Priority",
    "profit_maximization": "Profit / Arbitrage Priority",
    "battery_lifetime": "Battery Lifetime Protection",
    "islanding_emergency": "Islanding Emergency Survival",
    "islanding_critical_soc": "Islanding Emergency Survival",
    "negative_price": "Negative Price Arbitrage",
    "zero_export": "Zero Export Compliance",
    "carbon_avoidance": "Carbon Intensity Avoidance",
    "vpp_tracking": "VPP Frequency Tracking",
    "reactive_power": "Reactive Power Control",
    "export_limit": "Export Limit Compliance",
    "anti_arbitrage": "Anti-Arbitrage Compliance",
    "power_quality": "Power Quality Protection",
    "debug": "Debug Mode",
  };
  return labels[mode] || mode;
}

function formatWindow(window) {
  if (!window) return "--";
  const days = Array.isArray(window.days) && window.days.length ? window.days.join(", ") : "all days";
  return `${window.start || "--"}-${window.end || "--"}, ${days}`;
}

function formatIntentWindow(intent) {
  const controlWindow = intent?.control_window;
  const source = intent?.horizon_source || "default";
  if (source === "deadline" && intent?.horizon_end_time) {
    const day = controlWindowDayLabel(controlWindow, intent.horizon_end_time);
    const windowText = controlWindow ? ` (${formatWindow(controlWindow)})` : "";
    return `Until ${day} ${formatTimeOnly(intent.horizon_end_time)}${windowText}`;
  }
  if (source === "range" && controlWindow) {
    const days = Array.isArray(controlWindow.days) && controlWindow.days.length ? controlWindow.days.join(", ") : controlWindowDayLabel(controlWindow, intent?.horizon_end_time);
    return `${days} ${controlWindow.start || "--"}-${controlWindow.end || "--"}`;
  }
  if (source === "duration") {
    return formatHorizonTitle(intent?.horizon_minutes ?? (Number(intent?.horizon_hours) || 24) * 60, source, intent?.horizon_end_time);
  }
  return formatWindow(controlWindow);
}

function renderIntent(payload) {
  console.log('[INTENT RECEIVED]', {
    status: payload.status,
    scenario: payload.intent_precheck?.scenario,
    master_profile: payload.intent_precheck?.master_profile,
    safety_level: payload.intent_precheck?.safety_level,
    signals: payload.intent_precheck?.safety_signals,
    mode: payload.proposal_intent?.mode,
    objectives: payload.proposal_intent?.objectives,
    constraints: payload.proposal_intent?.constraints,
    reserve_windows: payload.proposal_intent?.reserve_soc_windows,
    indicators: (payload.intent_precheck?.indicator_ranges || []).map(i => i.label + ': ' + i.recommendation),
  });
  state.intent = payload;
  state.confirmedIntent = null;
  state.proposal = null;
  state.draft = null;
  state.saved = null;
  proposalCard.hidden = true;
  clearStatus();

  const intent = payload.proposal_intent || {};
  setActiveHorizonFromPayload(intent, state.forecastHorizonMinutes);
  intentCard.hidden = false;
  intentView.status.textContent = "Needs confirmation";
  intentView.status.className = "";
  intentView.parameterExplanation.open = false;
  const precheckText = intentPrecheckText(payload);
  renderIntentBrief(payload, intent);
  renderIntentReviewSummary(payload, intent);
  intentView.prompt.textContent = payload.confirm_prompt || "Continue with this goal?";
  renderIntentParameterExplanation(payload, intent);
  // 将前端下拉框同步为 Agent V8 推断的模式，防止旧配置污染后续请求
  const v8Mode = intent.mode;
  if (v8Mode) {
    const primaryLabel = modeToPrimary(v8Mode);
    if (primaryLabel && fields.primaryStrategy.value !== primaryLabel) {
      fields.primaryStrategy.value = primaryLabel;
      console.log('[MODE SYNC] Agent V8 returned', v8Mode, '→ dropdown set to', primaryLabel);
    }
  }
  forecastView.title.textContent = formatHorizonTitle(
    state.forecastHorizonMinutes,
    state.forecastHorizonSource,
    state.forecastHorizonEndTime
  );

  appendMessage(precheckText || "I parsed your objective. Please review the intent before I calculate a strategy proposal.");
  loadForecast().catch((error) => {
    showStatus(`Forecast is unavailable for ${formatHorizonTitle(state.forecastHorizonMinutes)}: ${error.message}`, "warning");
  });
  intentCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
  setPhase("intent_needs_confirmation");
}

function intentPrecheckText(payload = {}) {
  const value = payload.intent_precheck;
  if (value && typeof value.text === "string" && value.text.trim()) return value.text.trim();
  return "";
}

function renderIntentBrief(payload, intent = {}) {
  const precheck = payload?.intent_precheck || {};
  const brief = precheck.understanding || payload?.interpreted_goal || intentObjectiveLabel(intent);
  intentView.goal.textContent = brief || "Please confirm how I understood the goal.";
}

function renderIntentReviewSummary(payload, intent = {}) {
  const items = intentReviewItems(payload, intent);
  if (!intentView.reviewList) return;
  intentView.reviewList.replaceChildren();
  items.forEach((item) => {
    const row = document.createElement("div");
    const dt = document.createElement("dt");
    const dd = document.createElement("dd");
    dt.textContent = item.label || fieldLabel(item.field);
    dd.textContent = displayIntentReviewValue(item, intent);
    row.append(dt, dd);
    intentView.reviewList.appendChild(row);
  });
}

function intentReviewItems(payload, intent = {}) {
  const items = Array.isArray(payload?.intent_review_items) ? payload.intent_review_items : [];
  if (items.length) return items;
  const rationales = Array.isArray(payload?.intent_parameter_rationales) ? payload.intent_parameter_rationales : [];
  if (rationales.length) return rationales;
  return buildFallbackIntentRationales(intent);
}

function displayIntentReviewValue(item, intent = {}, fallback = "--") {
  if (!item) return fallback;
  if (item.display_value !== null && item.display_value !== undefined && item.display_value !== "") {
    return String(item.display_value);
  }
  return formatIntentRationaleValue(item, intent) || fallback;
}

function renderClarification(payload) {
  state.intent = null;
  state.confirmedIntent = null;
  intentCard.hidden = true;
  proposalCard.hidden = true;
  const questions = payload.questions || [];
  const text = questions.length
    ? questions.map((item) => `${item.question} ${item.options.join(" / ")}`).join(" ")
    : payload.interpreted_goal || "I need one more detail before calculating.";
  appendMessage(text);
  showStatus("The Agent needs clarification before MPC can run.", "warning");
  setPhase("needs_clarification");
}

function renderList(container, items) {
  container.replaceChildren();
  const values = items.length ? items : ["No special assumptions returned."];
  values.forEach((item) => {
    const li = document.createElement("li");
    li.textContent = item;
    container.appendChild(li);
  });
}

async function parseIntent(userText) {
  state.lastObjective = userText;
  setPhase("parsing_intent");
  showStatus("Parsing objective with Strategy Agent...");
  const payload = await requestJson(`/sites/${SITE_ID}/agent/intent`, {
    method: "POST",
    body: JSON.stringify({
      user_objective: userText,
      page_form_state: {},
      conversation_history: [],
      timezone: "Asia/Shanghai",
      usage_mode: "proposal",
    }),
  });
  if (payload.status === "needs_clarification") {
    renderClarification(payload);
    return;
  }
  renderIntent(payload);
}

async function handleAgentInput(text) {
  // 有未确认 intent 时，如果用户输入了完全不同的需求，开新意图
  if (state.intent && !state.confirmedIntent && state.phase === "intent_needs_confirmation") {
    // 简短追问（<20字）→ followup；长篇新需求 → 新 intent
    if (text.length < 20) {
      await followupIntent(text);
      return;
    }
  }
  await parseIntent(text);
}

async function followupIntent(text) {
  setPhase("parsing_intent");
  showStatus("Understanding your follow-up...");
  const payload = await requestJson(`/sites/${SITE_ID}/agent/intent/${state.intent.intent_id}/followup`, {
    method: "POST",
    body: JSON.stringify({
      message: text,
      page_form_state: {},
      conversation_history: [],
      timezone: "Asia/Shanghai",
    }),
  });

  if (payload.action === "confirm" || payload.confirm_ready) {
    if (payload.message) appendMessage(payload.message);
    await confirmCurrentIntent();
    return;
  }
  if (payload.action === "updated_intent" && payload.intent) {
    if (payload.message) appendMessage(payload.message);
    state.lastObjective = mergeFollowupObjective(state.lastObjective, text);
    renderIntent(payload.intent);
    return;
  }
  if (payload.action === "new_intent") {
    if (payload.message) appendMessage(payload.message);
    await parseIntent(text);
    return;
  }
  if (payload.action === "cancel") {
    state.intent = null;
    state.confirmedIntent = null;
    intentCard.hidden = true;
    appendMessage(payload.message || "Cancelled the current intent.");
    clearStatus();
    setPhase("idle");
    return;
  }
  appendMessage(payload.message || "I can explain or revise the current precheck direction.");
  clearStatus();
  setPhase("intent_needs_confirmation");
}

function mergeFollowupObjective(original, update) {
  const base = String(original || "").trim();
  const addition = String(update || "").trim();
  if (!base) return addition;
  if (!addition) return base;
  return `${base}\n用户补充或修改：${addition}`;
}

async function confirmCurrentIntent() {
  if (!state.intent) return;
  setPhase("confirming_intent");
  showStatus("Confirming intent...");
  const payload = await requestJson(`/sites/${SITE_ID}/agent/intent/${state.intent.intent_id}/confirm`, {
    method: "POST",
    body: JSON.stringify({
      confirmed: true,
      user_id: USER_ID,
      page_form_state: {},
    }),
  });
  state.confirmedIntent = payload.confirmed_intent;
  console.log('[CONFIRMED INTENT]', {
    mode: payload.confirmed_intent?.mode,
    objectives: payload.confirmed_intent?.objectives,
    constraints: payload.confirmed_intent?.constraints,
    reserve_windows: payload.confirmed_intent?.reserve_soc_windows,
  });
  intentView.status.textContent = "Confirmed";
  intentView.status.className = "ready";
  appendMessage("Goal confirmed. I will now check data readiness and calculate the MPC proposal.");
  await calculateProposal();
}

async function calculateProposal() {
  if (!state.confirmedIntent) {
    showStatus("Confirm the intent before calculating a proposal.", "warning");
    return;
  }

  const horizon = getActiveHorizonIntent();
  const forecastVersion = await ensureForecastVersionForProposal(horizon);
  if (!forecastVersion) return;

  setPhase("prechecking");
  showStatus("Checking site data, telemetry and the displayed forecast package...");
  const commonPayload = {
    confirmed_intent: state.confirmedIntent,
    intent_id: state.confirmedIntent.intent_id || state.intent?.intent_id,
    page_form_state: {},
    forecast_version: forecastVersion,
    horizon_hours: horizon.hours,
    horizon_minutes: horizon.minutes,
    horizon_end_time: horizon.endTime,
    horizon_source: horizon.source,
    resolution_seconds: 900,
    timezone: "Asia/Shanghai",
  };

  const precheck = await requestJson(`/sites/${SITE_ID}/mpc-input/precheck`, {
    method: "POST",
    body: JSON.stringify(commonPayload),
  });

  if (!["ready", "warning", "pass"].includes(precheck.status)) {
    renderPrecheckBlocked(precheck);
    return;
  }

  setPhase("calculating");
  showStatus("Running MPC proposal calculation with the forecast shown in the chart...");
  const proposal = await requestJson(`/sites/${SITE_ID}/strategy/proposals`, {
    method: "POST",
    body: JSON.stringify({
      ...commonPayload,
      user_objective: state.lastObjective,
      run_mpc: true,
    }),
  });
  renderProposal(proposal);
}

function renderPrecheckBlocked(precheck) {
  const missing = precheck.missing_inputs || [];
  const warnings = precheck.warnings || [];
  const errors = precheck.errors || [];
  const lines = [
    ...missing.map((item) => `${item.field}: ${item.reason || item.ui_action || item.category}`),
    ...errors,
    ...warnings,
  ];
  proposalCard.hidden = true;
  showStatus(lines.length ? lines.join(" ") : "MPC proposal is blocked by missing inputs.", "error");
  setPhase("missing_required_inputs");
}

function renderProposal(payload) {
  console.log('[PROPOSAL RECEIVED]', {
    status: payload.status,
    strategy_mode: payload.proposed_strategy?.mode,
    grid_import: payload.proposed_strategy?.grid_import_cap_kw,
    groups: (payload.strategy_bundle?.groups || []).map(g => ({mode: g.mode, title: g.title})),
    active_mode: payload.strategy_bundle?.active_mode,
    peak_reduction: payload.impact_metrics?.peak_reduction_kw,
    daily_savings: payload.impact_metrics?.cost_savings_eur,
    errors: payload.errors,
  });
  state.proposal = payload;
  state.draft = null;
  state.saved = null;
  state.approvedReviewCards = new Set();
  proposalCard.hidden = false;
  clearStatus();

  const isReady = ["ready", "warning"].includes(payload.status);
  proposalView.status.textContent = payload.status === "warning" ? "Warning" : isReady ? "Ready" : "Blocked";
  proposalView.status.className = payload.status === "warning" ? "" : isReady ? "ready" : "failed";
  renderQualityAlert(proposalView, buildProposalQualityAlert(payload));

  renderProposalMetrics(payload.impact_metrics || {}, payload.cost_unit || payload.currency, payload);
  const language = proposalLanguage(payload);

  renderRecommendedConfig(payload);
  renderDiffList(payload.proposed_changes || []);
  const explanation = payload.proposal_explanation || {};
  const blockedText = proposalBlockedReason(payload);
  proposalView.reason.textContent = blockedText || explanation.summary || payload.reason || "MPC proposal completed.";
  if (applyProposal) applyProposal.textContent = isChineseLanguage(language) ? "应用已审核策略" : "Apply reviewed strategy";
  renderProposalExplanation(explanation, payload.proposed_changes || [], language);
  updateForecastMetricsFromProposal(payload);
  renderProposalCharts(payload);
  renderStrategyTable(payload);
  renderConfiguredTrendReview(payload);

  appendMessage(
    isReady
      ? "Strategy proposal is ready. Review the configuration cards and reasons before applying it to the form."
      : blockedText || "MPC proposal is blocked. Review the data readiness message before retrying."
  );
  proposalCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
  setPhase(isReady ? "proposal_ready" : "failed_blocked");
}

function renderProposalMetrics(metrics, costUnit = DISPLAY_CURRENCY, payload = {}) {
  metrics = normalizeMoneyMetrics(metrics, costUnit);
  costUnit = DISPLAY_CURRENCY;
  const calculated = hasCalculatedMetrics(metrics);
  const missingText = calculated ? "--" : "Not calculated";
  const values = [
    {
      label: "Peak reduction",
      value: calculated ? formatKw(metrics.peak_reduction_kw) : missingText,
    },
    {
      label: "Daily savings",
      value: calculated ? formatMoney(metrics.estimated_savings, costUnit) : missingText,
      title: demandProrationTitle(metrics, costUnit),
    },
    {
      label: "Energy savings",
      value: hasMetricValue(metrics.energy_savings) ? formatMoney(metrics.energy_savings, costUnit) : missingText,
    },
    {
      label: "Demand savings/day",
      value: hasMetricValue(metrics.demand_savings) ? formatMoney(metrics.demand_savings, costUnit) : missingText,
      title: demandProrationTitle(metrics, costUnit),
    },
    {
      label: "Battery cost",
      value: hasMetricValue(metrics.mpc_degradation_cost) ? formatMoney(-Math.abs(Number(metrics.mpc_degradation_cost)), costUnit) : missingText,
    },
    {
      label: "Minimum SoC",
      value: calculated ? formatPctFromRatio(metrics.min_soc) : missingText,
    },
    {
      label: "Terminal SoC",
      value: calculated ? formatPctFromRatio(metrics.terminal_soc) : missingText,
    },
  ];
  proposalView.metrics.replaceChildren();
  values.forEach(({ label, value, title }) => {
    const div = document.createElement("div");
    const span = document.createElement("span");
    const strong = document.createElement("strong");
    span.textContent = label;
    strong.textContent = value;
    if (title) div.title = title;
    div.append(span, strong);
    proposalView.metrics.appendChild(div);
  });
  proposalView.metrics.hidden = false;
  proposalView.metrics.title = calculated ? "" : metricBlockedReason(payload);
}

function hasCalculatedMetrics(metrics = {}) {
  return ["peak_reduction_kw", "estimated_savings", "min_soc", "terminal_soc"].some(
    (key) => metrics[key] !== null && metrics[key] !== undefined
  );
}

function hasMetricValue(value) {
  return value !== null && value !== undefined && Number.isFinite(Number(value));
}

function demandProrationTitle(metrics = {}, costUnit = DISPLAY_CURRENCY) {
  if (!hasMetricValue(metrics.demand_savings)) return "";
  const days = hasMetricValue(metrics.demand_charge_proration_days)
    ? roundForDisplay(metrics.demand_charge_proration_days)
    : 1;
  const monthly = hasMetricValue(metrics.demand_savings_monthly_equivalent)
    ? ` Monthly demand impact: ${formatMoney(metrics.demand_savings_monthly_equivalent, costUnit)}.`
    : "";
  return `Demand charge is prorated to ${days} day(s) for this horizon.${monthly}`;
}

function metricBlockedReason(payload = {}) {
  const blocked = proposalBlockedReason(payload);
  if (blocked) return `MPC metrics were not calculated: ${blocked}`;
  const errors = [
    ...(Array.isArray(payload?.mpc_run?.errors) ? payload.mpc_run.errors : []),
    ...(Array.isArray(payload?.data_quality?.errors) ? payload.data_quality.errors : []),
    ...(Array.isArray(payload?.errors) ? payload.errors : []),
  ];
  const first = errors.find(Boolean);
  return first ? `MPC metrics were not calculated: ${first}` : "MPC metrics were not calculated.";
}

function proposalBlockedReason(payload = {}) {
  const status = String(payload?.status || "").toLowerCase();
  const isBlocked = status && !["ready", "warning"].includes(status);
  if (!isBlocked) return "";
  const candidates = [
    payload?.mpc_run?.blocked_reason,
    payload?.proposal_explanation?.blocked_reason,
    payload?.proposal_explanation?.summary,
    payload?.reason,
  ];
  for (const value of candidates) {
    if (typeof value === "string" && value.trim()) return value.trim();
  }
  const errors = [
    ...(Array.isArray(payload?.mpc_run?.errors) ? payload.mpc_run.errors : []),
    ...(Array.isArray(payload?.data_quality?.errors) ? payload.data_quality.errors : []),
    ...(Array.isArray(payload?.errors) ? payload.errors : []),
  ];
  const first = errors.find((item) => typeof item === "string" && item.trim());
  return first ? first.trim() : "";
}

function proposalStrategy(payload = {}) {
  return payload.recommended_strategy || payload.proposed_strategy || {};
}

function proposalLanguage(payload = state.proposal || {}) {
  return (
    payload.response_language ||
    payload.proposal_explanation?.language ||
    payload.data_quality?.language ||
    state.confirmedIntent?.response_language ||
    state.intent?.response_language ||
    state.intent?.proposal_intent?.response_language ||
    "en-US"
  );
}

function renderRecommendedConfig(payload = {}) {
  const strategy = proposalStrategy(payload);
  const language = proposalLanguage(payload);
  const cards = reviewCardsForPayload(payload, strategy);
  proposalView.recommendedConfig.replaceChildren();
  proposalView.recommendedConfig.classList.add("strategy-review-list");
  if (!cards.length) {
    const empty = document.createElement("p");
    empty.className = "review-empty";
    empty.textContent = isChineseLanguage(language) ? "未返回可审核的配置卡片。" : "No reviewed configuration card returned.";
    proposalView.recommendedConfig.appendChild(empty);
    return;
  }
  cards.forEach((card) => state.approvedReviewCards.add(card.id));
  groupReviewCards(cards).forEach((group) => proposalView.recommendedConfig.appendChild(createReviewGroup(group, language)));
}

function reviewCardsForPayload(payload = {}, strategy = {}) {
  const fromPayload = Array.isArray(payload.review_cards) ? payload.review_cards : [];
  const cards = fromPayload.length ? fromPayload : fallbackReviewCards(strategy);
  const resolved = resolveReviewCardConflicts(cards.map(normalizeReviewCard).filter((card) => Object.keys(card.config).length));
  return sortReviewCardsForTimeline(resolved);
}

function normalizeReviewCard(card = {}) {
  const type = String(card.type || "time_slot");
  const allowed = reviewCardAllowedFields(type);
  const rawConfig = card.config && typeof card.config === "object" ? card.config : {};
  const config = {};
  const originalStart = rawConfig.start;
  const originalEnd = rawConfig.end;
  Object.entries(rawConfig).forEach(([key, value]) => {
    if (allowed.has(key) && value !== null && value !== undefined) config[key] = value;
  });
  if (type === "time_slot" || type === "reserve_soc") normalizeReviewTimeSlotConfig(config, rawConfig);
  return {
    id: String(card.id || `${type}-${Math.random().toString(16).slice(2)}`),
    type,
    title: card.title || reviewCardTitle(type),
    reason: String(card.reason || ""),
    originalStart,
    originalEnd,
    groupId: String(card.group_id || ""),
    groupMode: String(card.group_mode || ""),
    groupTitle: String(card.group_title || ""),
    forecastBasis: card.forecast_basis || null,
    expectedEffect: String(card.expected_effect || ""),
    requiresDebugConfirmation: Boolean(card.requires_debug_confirmation),
    config,
  };
}

function normalizeReviewTimeSlotConfig(config = {}, source = {}) {
  const start = formatReviewTime(config.start || source.start);
  const end = formatReviewTime(config.end || source.end);
  if (start) config.start = start;
  if (end) config.end = end;
  if (!start || !end || start !== end) return config;
  const stepSeconds = Number(source.step_seconds || source.window?.step_seconds || 900);
  const stepMinutes = Math.max(15, Math.round((Number.isFinite(stepSeconds) ? stepSeconds : 900) / 60));
  config.end = formatMinutesForReview(minutesFromReviewTime(start) + stepMinutes);
  return config;
}

function formatReviewTime(value) {
  const minutes = minutesFromReviewTime(value);
  if (minutes === undefined) return "";
  return formatMinutesForReview(minutes);
}

function minutesFromReviewTime(value) {
  const text = String(value || "").slice(0, 5);
  if (!text.includes(":")) return undefined;
  const [hour, minute] = text.split(":").map((item) => Number.parseInt(item, 10));
  if (!Number.isFinite(hour) || !Number.isFinite(minute)) return undefined;
  if (hour < 0 || hour > 23 || minute < 0 || minute > 59) return undefined;
  return hour * 60 + minute;
}

function formatMinutesForReview(value) {
  const total = ((value % 1440) + 1440) % 1440;
  return `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
}

function reviewCardAllowedFields(type) {
  const fieldsByType = {
    mode: ["optimization_mode", "secondary_focus", "grid_export_cap_kw", "reserve_minimum_pct", "maximum_discharge_pct"],
    global_target: ["global_power_control_target", "global_target_power_kw"],
    time_slot: ["days", "start", "end", "operation", "allow_grid_charging", "max_power_kw", "control_target", "target_power_kw", "soc_limit_pct"],
    reserve_soc: ["days", "start", "end", "soc_min_pct"],
    debug_mode: ["operation", "phase_a_power_kw", "phase_b_power_kw", "phase_c_power_kw"],
  };
  return new Set(fieldsByType[type] || fieldsByType.time_slot);
}

function resolveReviewCardConflicts(cards = []) {
  const candidates = cards
    .map((card, index) => ({ card, index }))
    .filter((item) => item.card.type === "time_slot" && reviewCardSlotRanges(item.card).length)
    .sort((left, right) => compareReviewCardPriority(right, left));
  if (!candidates.length) return cards;

  const accepted = [];
  candidates.forEach((candidate) => {
    if (accepted.some((item) => reviewCardsOverlap(candidate.card, item.card))) return;
    accepted.push(candidate);
  });

  const acceptedTimeIndexes = new Set(accepted.map((item) => item.index));
  const originalTimeGroupIds = new Set(
    candidates
      .filter((item) => item.card.groupMode && item.card.groupMode !== "debug")
      .map((item) => item.card.groupId)
  );
  const keptTimeGroupIds = new Set(
    accepted
      .filter((item) => item.card.groupMode && item.card.groupMode !== "debug")
      .map((item) => item.card.groupId)
  );

  return cards.filter((card, index) => {
    if (card.type === "time_slot") return acceptedTimeIndexes.has(index);
    if (card.groupMode && card.groupMode !== "debug" && originalTimeGroupIds.has(card.groupId) && !keptTimeGroupIds.has(card.groupId)) {
      return false;
    }
    return true;
  });
}

function sortReviewCardsForTimeline(cards = []) {
  const groupOrder = new Map();
  const groupFirstTime = new Map();
  cards.forEach((card, index) => {
    const groupKey = reviewCardGroupKey(card, index);
    if (!groupOrder.has(groupKey)) groupOrder.set(groupKey, groupOrder.size);
    if (card.type !== "time_slot" && card.type !== "reserve_soc") return;
    const order = reviewCardTimeOrder(card);
    if (order === undefined) return;
    groupFirstTime.set(groupKey, Math.min(groupFirstTime.get(groupKey) ?? order, order));
  });

  const typeOrder = { mode: 0, global_target: 1, debug_mode: 1, reserve_soc: 2, time_slot: 3 };
  return cards
    .map((card, index) => ({ card, index }))
    .sort((left, right) => {
      const leftKey = reviewTimelineSortKey(left.card, left.index, groupOrder, groupFirstTime, typeOrder);
      const rightKey = reviewTimelineSortKey(right.card, right.index, groupOrder, groupFirstTime, typeOrder);
      for (let index = 0; index < leftKey.length; index += 1) {
        if (leftKey[index] !== rightKey[index]) return leftKey[index] - rightKey[index];
      }
      return 0;
    })
    .map((item) => item.card);
}

function reviewTimelineSortKey(card = {}, index = 0, groupOrder = new Map(), groupFirstTime = new Map(), typeOrder = {}) {
  const groupKey = reviewCardGroupKey(card, index);
  const groupIndex = groupOrder.get(groupKey) ?? index;
  const cardTypeOrder = typeOrder[card.type] ?? 9;
  const cardTime = reviewCardTimeOrder(card);
  if (cardTime !== undefined) return [cardTime, 1, groupIndex, cardTypeOrder, index];
  const groupTime = groupFirstTime.get(groupKey);
  if (groupTime !== undefined) return [groupTime, 0, groupIndex, cardTypeOrder, index];
  return [10000000 + groupIndex, 2, groupIndex, cardTypeOrder, index];
}

function reviewCardGroupKey(card = {}, index = 0) {
  return String(card.groupId || card.groupMode || "default-review-group");
}

function reviewCardTimeOrder(card = {}) {
  if (card.type !== "time_slot" && card.type !== "reserve_soc") return undefined;
  const starts = reviewCardSlotRanges(card).map(([start]) => start);
  return starts.length ? Math.min(...starts) : undefined;
}

function compareReviewCardPriority(left = {}, right = {}) {
  const leftCard = left.card || {};
  const rightCard = right.card || {};
  const leftScore = reviewCardScore(leftCard);
  const rightScore = reviewCardScore(rightCard);
  if (leftScore !== rightScore) return leftScore - rightScore;
  const operationPriority = { discharge: 2, charge: 1, active: 1 };
  const leftOperation = operationPriority[String(leftCard.config?.operation || "charge").toLowerCase()] || 1;
  const rightOperation = operationPriority[String(rightCard.config?.operation || "charge").toLowerCase()] || 1;
  if (leftOperation !== rightOperation) return leftOperation - rightOperation;
  const modePriority = { peak_shaving: 2, balanced: 1, debug: 0 };
  const leftMode = modePriority[normalizeModeKey(leftCard.groupMode || leftCard.config?.optimization_mode)] || 0;
  const rightMode = modePriority[normalizeModeKey(rightCard.groupMode || rightCard.config?.optimization_mode)] || 0;
  if (leftMode !== rightMode) return leftMode - rightMode;
  return (Number(right.index) || 0) - (Number(left.index) || 0);
}

function reviewCardScore(card = {}) {
  const text = [
    typeof card.forecastBasis === "string" ? card.forecastBasis : "",
    card.expectedEffect || "",
    card.reason || "",
  ].join(" ");
  const match = text.match(/\bscore\s+([0-9]+(?:\.[0-9]+)?)/i);
  return match ? Number(match[1]) : 0;
}

function reviewCardsOverlap(left = {}, right = {}) {
  const leftRanges = reviewCardSlotRanges(left);
  const rightRanges = reviewCardSlotRanges(right);
  return leftRanges.some(([leftStart, leftEnd]) =>
    rightRanges.some(([rightStart, rightEnd]) => leftStart < rightEnd && rightStart < leftEnd)
  );
}

function reviewCardSlotRanges(card = {}) {
  const config = card.config || {};
  const start = minutesFromReviewTime(config.start);
  let end = minutesFromReviewTime(config.end);
  if (start === undefined || end === undefined) return [];
  if (start === end) end = start + 15;
  return reviewTimeRangesForDays(normalizeDays(config.days || []), start, end);
}

function reviewTimeRangesForDays(days = [], start = 0, end = 0) {
  const dayOrder = { mon: 0, tue: 1, wed: 2, thu: 3, fri: 4, sat: 5, sun: 6 };
  const normalizedDays = Array.isArray(days) && days.length ? days : Object.keys(dayOrder);
  const ranges = [];
  normalizedDays.forEach((day) => {
    const dayIndex = dayOrder[day];
    if (!Number.isFinite(dayIndex)) return;
    const base = dayIndex * 1440;
    if (end > start && end <= 1440) {
      ranges.push([base + start, base + end]);
      return;
    }
    const wrappedEnd = ((end % 1440) + 1440) % 1440;
    ranges.push([base + start, base + 1440]);
    if (wrappedEnd > 0) {
      const nextDayIndex = (dayIndex + 1) % 7;
      ranges.push([nextDayIndex * 1440, nextDayIndex * 1440 + wrappedEnd]);
    }
  });
  return ranges;
}

function reviewCardTitle(type, language = proposalLanguage()) {
  if (isChineseLanguage(language)) {
    if (type === "mode") return "优化模式";
    if (type === "global_target") return "功率控制目标";
    if (type === "reserve_soc") return "SOC 保持窗口";
    if (type === "debug_mode") return "Debug Mode 配置";
    return "时间段";
  }
  if (type === "mode") return "Optimization Mode";
  if (type === "global_target") return "Power control target";
  if (type === "reserve_soc") return "SOC Reserve Window";
  if (type === "debug_mode") return "Debug Mode Configuration";
  return "Time Slot";
}

function fallbackReviewCards(strategy = {}) {
  const mode = strategy.mode || "peak_shaving";
  const cards = [
    {
      id: "optimization-mode",
      type: "mode",
      title: "Optimization Mode",
      config: {
        optimization_mode: modeLabel(mode),
        secondary_focus: focusToSecondary(strategy.secondary_focus) || strategy.secondary_focus,
        grid_export_cap_kw: strategy.grid_export_cap_kw,
        reserve_minimum_pct: strategy.reserve_minimum_pct,
        maximum_discharge_pct: strategy.maximum_discharge_pct,
      },
      reason: "This card mirrors the optimization mode and hidden bridge settings used by the page.",
    },
  ];
  if (mode === "debug" || strategy.debug_mode) {
    const debugConfig = strategy.debug_mode && typeof strategy.debug_mode === "object" ? strategy.debug_mode : {};
    cards.push({
      id: "debug-mode",
      type: "debug_mode",
      title: "Debug Mode Configuration",
      config: {
        operation: strategy.debug_operation || debugConfig.operation || "run",
        phase_a_power_kw: debugConfig.phase_a_power_kw ?? strategy.phase_a_power_kw,
        phase_b_power_kw: debugConfig.phase_b_power_kw ?? strategy.phase_b_power_kw,
        phase_c_power_kw: debugConfig.phase_c_power_kw ?? strategy.phase_c_power_kw,
      },
      reason: "Approval will update the Debug Mode Run/Stop state and phase power controls.",
    });
    return cards;
  }
  if (mode === "balanced") {
    cards.push({
      id: "global-power-target",
      type: "global_target",
      title: "Power control target",
      config: {
        global_power_control_target: strategy.global_power_control_target || "Peak Shaving Power",
        global_target_power_kw: strategy.global_target_power_kw ?? strategy.grid_import_cap_kw,
      },
      reason: "This global target applies to all self-consumption time slots.",
    });
  }
  const reserveDays = normalizeDays(strategy.control_window?.days || []);
  if (Array.isArray(strategy.reserve_soc_windows)) {
    strategy.reserve_soc_windows.forEach((window, index) => {
      if (!window || typeof window !== "object") return;
      cards.push({
        id: `reserve-soc-${index + 1}`,
        type: "reserve_soc",
        title: "SOC Reserve Window",
        config: {
          days: normalizeDays(window.days || reserveDays),
          start: window.start,
          end: window.end,
          soc_min_pct: pctLikeValue(window.soc_min_pct ?? window.soc_min),
        },
        reason: "The confirmed objective requires this SOC reserve window.",
      });
    });
  }
  normalizeStrategyTimeSlots(strategy.time_slots, strategy).forEach((slot, index) => {
    const selfMode = mode === "balanced";
    cards.push({
      id: `time-slot-${index + 1}`,
      type: "time_slot",
      title: `Time Slot ${index + 1}`,
      config: selfMode
        ? {
            days: slot.days,
            start: slot.start,
            end: slot.end,
            allow_grid_charging: slot.allowGridCharging,
            max_power_kw: slot.maxPowerKw,
            soc_limit_pct: slot.socLimitPct,
          }
        : {
            days: slot.days,
            start: slot.start,
            end: slot.end,
            operation: slot.operation,
            max_power_kw: slot.maxPowerKw,
            control_target: slot.controlTarget,
            target_power_kw: slot.targetPowerKw,
            soc_limit_pct: slot.socLimitPct,
          },
      reason: "Approval will write this reviewed time-slot rule to the page.",
    });
  });
  return cards;
}

function groupReviewCards(cards = []) {
  const groups = [];
  cards.forEach((card) => {
    const id = card.groupId || "default-review-group";
    const mode = reviewCardModeForGroup(card);
    const previous = groups[groups.length - 1];
    if (!previous || previous.id !== id) {
      groups.push({
        id,
        mode,
        title: card.groupTitle || reviewGroupTitle(mode),
        cards: [card],
      });
      return;
    }
    if (!previous.mode && mode) previous.mode = mode;
    if (!previous.title && (card.groupTitle || mode)) previous.title = card.groupTitle || reviewGroupTitle(mode);
    previous.cards.push(card);
  });
  return groups;
}

function reviewCardModeForGroup(card = {}) {
  return card.groupMode || normalizeModeKey(card.config?.optimization_mode) || "";
}

function createReviewGroup(group, language = proposalLanguage()) {
  const section = document.createElement("section");
  section.className = "strategy-review-group";
  section.dataset.reviewGroupId = group.id;
  if (group.mode) section.dataset.reviewGroupMode = group.mode;

  const head = document.createElement("div");
  head.className = "review-group-head";
  const title = document.createElement("strong");
  title.textContent = localizeReviewGroupTitle(group.title, group.mode, language);
  const badge = document.createElement("span");
  badge.textContent = reviewGroupBadge(group.mode, language);
  head.append(title, badge);
  section.appendChild(head);

  group.cards.forEach((card) => section.appendChild(createReviewCard(card, language)));
  return section;
}

function reviewGroupTitle(mode, language = proposalLanguage()) {
  const zh = isChineseLanguage(language);
  const labels = {
    "balanced": zh ? "自发自用" : "Maximise Self-consumption",
    "self_consumption": zh ? "自发自用" : "Maximise Self-consumption",
    "profit": zh ? "利润/套利优先" : "Profit / Arbitrage Priority",
    "peak_shaving": zh ? "削峰填谷" : "Peak Shaving & Valley Filling",
    "weather_reserve": zh ? "极端天气防御" : "Extreme Weather Defense",
    "profit": zh ? "利润/套利优先" : "Profit / Arbitrage Priority",
    "profit_maximization": zh ? "利润/套利优先" : "Profit / Arbitrage Priority",
    "battery_lifetime": zh ? "电池寿命保护" : "Battery Lifetime Protection",
    "islanding_emergency": zh ? "孤岛生存" : "Islanding Emergency",
    "islanding_critical_soc": zh ? "孤岛生存" : "Islanding Emergency",
    "negative_price": zh ? "负电价强吞" : "Negative Price Arbitrage",
    "zero_export": zh ? "零逆流合规" : "Zero Export Compliance",
    "carbon_avoidance": zh ? "碳强度规避" : "Carbon Intensity Avoidance",
    "vpp_tracking": zh ? "VPP调频" : "VPP Frequency Tracking",
    "reactive_power": zh ? "无功治理" : "Reactive Power Control",
    "export_limit": zh ? "限制消纳" : "Export Limit",
    "anti_arbitrage": zh ? "防套利合规" : "Anti-Arbitrage",
    "power_quality": zh ? "电能质量" : "Power Quality",
    "debug": zh ? "Debug Mode" : "Debug Mode",
  };
  return labels[mode] || modeLabel(mode) || (zh ? "综合策略" : "Mixed Strategy");
}

function localizeReviewGroupTitle(title, mode, language = proposalLanguage()) {
  if (!isChineseLanguage(language)) return title || reviewGroupTitle(mode, language);
  return reviewGroupTitle(mode, language);
}

function reviewGroupBadge(mode, language = proposalLanguage()) {
  const zh = isChineseLanguage(language);
  const labels = {
    "balanced": zh ? "自发自用" : "Self-consumption",
    "self_consumption": zh ? "自发自用" : "Self-consumption",
    "peak_shaving": zh ? "削峰" : "Peak shaving",
    "weather_reserve": zh ? "防御" : "Defense",
    "profit": zh ? "套利" : "Arbitrage",
    "profit_maximization": zh ? "套利" : "Arbitrage",
    "battery_lifetime": zh ? "寿命" : "Lifetime",
    "islanding_emergency": zh ? "孤岛" : "Islanding",
    "islanding_critical_soc": zh ? "孤岛" : "Islanding",
    "negative_price": zh ? "负电价" : "NegPrice",
    "zero_export": zh ? "零逆流" : "ZeroExport",
    "carbon_avoidance": zh ? "碳规避" : "Carbon",
    "vpp_tracking": zh ? "VPP" : "VPP",
    "reactive_power": zh ? "无功" : "Reactive",
    "export_limit": zh ? "限消纳" : "ExportLim",
    "anti_arbitrage": zh ? "防套利" : "AntiArb",
    "power_quality": zh ? "电能" : "PowerQ",
    "debug": zh ? "调试" : "Debug",
  };
  return labels[mode] || (zh ? "削峰" : "Peak");
}

function createReviewCard(card, language = proposalLanguage()) {
  const article = document.createElement("article");
  article.className = `strategy-review-card ${card.type}`;
  article.dataset.reviewCardId = card.id;
  if (card.groupId) article.dataset.reviewGroupId = card.groupId;
  if (card.groupMode) article.dataset.reviewGroupMode = card.groupMode;

  const head = document.createElement("div");
  head.className = "review-card-head";
  const approval = document.createElement("label");
  approval.className = "review-card-approval";
  const checkbox = document.createElement("input");
  checkbox.type = "checkbox";
  checkbox.checked = state.approvedReviewCards.has(card.id);
  checkbox.dataset.reviewCardToggle = card.id;
  const approvalText = document.createElement("span");
  approvalText.textContent = isChineseLanguage(language) ? "审核通过" : "Approve";
  approval.append(checkbox, approvalText);
  const title = document.createElement("strong");
  title.textContent = localizeReviewCardTitle(card.title, card.type, language);
  const badge = document.createElement("span");
  badge.textContent = reviewCardBadge(card.type, language);
  head.append(approval, title, badge);

  const details = document.createElement("dl");
  details.className = "review-card-details";
  reviewCardFieldOrder(card.type)
    .filter((field) => Object.prototype.hasOwnProperty.call(card.config, field))
    .forEach((field) => appendReviewDetail(details, reviewFieldLabel(field, card.type, language), formatReviewValue(field, card.config[field], language)));

  article.append(head, details);
  if (card.reason) {
    const reason = document.createElement("p");
    reason.className = "review-card-reason";
    reason.textContent = normalizeReviewTimeText(localizeReviewText(card.reason, language), card.config, card);
    article.appendChild(reason);
  }
  const basisText = formatForecastBasis(card.forecastBasis, language);
  if (basisText) {
    const basis = document.createElement("p");
    basis.className = "review-card-basis";
    basis.textContent = basisText;
    article.appendChild(basis);
  }
  if (card.expectedEffect) {
    const effect = document.createElement("p");
    effect.className = "review-card-effect";
    effect.textContent = normalizeReviewTimeText(localizeReviewText(card.expectedEffect, language), card.config, card);
    article.appendChild(effect);
  }
  return article;
}

function normalizeReviewTimeText(text, config = {}, card = {}) {
  if (!text || !config.start || !config.end) return text || "";
  const previousEnd = formatReviewTime(card.originalEnd) || config.start;
  const previousStart = formatReviewTime(card.originalStart) || config.start;
  if (previousStart !== previousEnd || previousStart === config.end) return text || "";
  const previous = `${previousStart}-${previousStart}`;
  const current = `${config.start}-${config.end}`;
  return String(text).split(previous).join(current);
}

function localizeReviewCardTitle(title, type, language = proposalLanguage()) {
  if (!isChineseLanguage(language)) return title || reviewCardTitle(type, language);
  const text = String(title || "");
  if (/Time Slot\s+\d+/i.test(text)) return text.replace(/Time Slot/i, "时间段");
  if (text === "Optimization Mode") return "优化模式";
  if (text === "Power control target") return "功率控制目标";
  if (text === "SOC Reserve Window") return "SOC 保持窗口";
  if (text === "Debug Mode Configuration") return "Debug Mode 配置";
  return title || reviewCardTitle(type, language);
}

function localizeReviewText(text, language = proposalLanguage()) {
  if (!isChineseLanguage(language) || !text) return text || "";
  const exact = {
    "This card mirrors the optimization mode and hidden bridge settings used by the page.": "该卡片对应页面当前的优化模式和隐藏桥接字段。",
    "Approval will update the Debug Mode Run/Stop state and phase power controls.": "审核通过后会更新 Debug Mode 的 Run/Stop 状态和三相功率控件。",
    "This global target applies to all self-consumption time slots.": "该全局目标会作用于所有自发自用时间段。",
    "Approval will write this reviewed time-slot rule to the page.": "审核通过后会把该时间段规则写入页面。",
    "Selected by strategy scoring from load, tariff, SOC, and MPC charge/discharge signals.": "该配置由策略评分选出，评分依据包括负荷、电价、SoC 和 MPC 充放电信号。",
    "Selected by strategy scoring from PV surplus, grid export, SOC, and MPC charging signals.": "该配置由策略评分选出，评分依据包括 PV 富余、上网功率、SoC 和 MPC 充电信号。",
    "Approval switches the page to this mode before applying the reviewed controls.": "确认后会先切换到该页面模式，再应用已审核的控制参数。",
    "All self-consumption slots will use this single page-level power target.": "所有自发自用时间段都会使用这个页面级功率目标。",
    "Discharge in this window to reduce forecast import peaks while respecting the SOC limit.": "在该窗口放电以降低预测购电峰值，同时遵守 SOC 限制。",
    "Charge before the peak window so the battery has usable energy for peak shaving.": "在峰值窗口前充电，为后续削峰保留可用电量。",
    "The confirmed objective requires this SOC reserve window.": "已确认目标要求保留这个 SOC 窗口。",
    "Use forecast high-import windows and MPC discharge tendency to reduce peak demand.": "利用预测高购电窗口和 MPC 放电趋势降低峰值需求。",
    "Keep self-consumption active in this window and limit grid charging according to the page control.": "在该窗口启用自发自用控制，并按页面设置限制电网充电。",
    "Use forecast PV surplus windows to improve local energy consumption before export.": "利用预测 PV 富余窗口提升本地消纳，减少直接上网。",
    "Apply manual Run/Stop and phase power settings only for commissioning or debugging.": "仅应用用于调试或投运测试的手动 Run/Stop 和相功率设置。",
    "Charge in this high-value preparation window so later discharge or reserve needs have enough energy.": "在该高价值准备窗口充电，为后续放电或备用需求保留足够电量。",
    "Enable self-consumption controls in this PV or MPC-charge window to reduce export or later grid purchase.": "在该 PV 或 MPC 充电窗口启用自发自用控制，以减少上网或后续购电。",
    "Discharge in this peak/high-value window to reduce grid import, demand exposure, or high-price purchase.": "在该峰值或高价值窗口放电，以减少购电、需量暴露或高价购电。",
  };
  return exact[text] || text;
}

function formatForecastBasis(value, language = proposalLanguage()) {
  if (!value) return "";
  if (typeof value === "string") return value;
  if (typeof value !== "object") return "";
  const zh = isChineseLanguage(language);
  const parts = [];
  if (value.max_baseline_import_kw !== null && value.max_baseline_import_kw !== undefined) {
    parts.push(`${zh ? "预测购电峰值" : "Forecast import peak"} ${roundForDisplay(value.max_baseline_import_kw)} kW`);
  }
  if (value.max_pv_surplus_kw !== null && value.max_pv_surplus_kw !== undefined) {
    parts.push(`${zh ? "PV 富余" : "PV surplus"} ${roundForDisplay(value.max_pv_surplus_kw)} kW`);
  }
  if (value.min_soc !== null && value.min_soc !== undefined) {
    parts.push(`${zh ? "MPC 最低 SoC" : "MPC min SoC"} ${formatPctFromRatio(value.min_soc)}`);
  }
  return parts.length ? `${zh ? "预测依据" : "Forecast basis"}: ${parts.join(zh ? "，" : ", ")}.` : "";
}

function reviewCardBadge(type, language = proposalLanguage()) {
  if (isChineseLanguage(language)) {
    if (type === "mode") return "模式";
    if (type === "global_target") return "全局";
    if (type === "reserve_soc") return "SOC";
    if (type === "debug_mode") return "调试";
    return "时间段";
  }
  if (type === "mode") return "Mode";
  if (type === "global_target") return "Global";
  if (type === "reserve_soc") return "SOC";
  if (type === "debug_mode") return "Debug";
  return "Time slot";
}

function reviewCardFieldOrder(type) {
  if (type === "mode") return ["optimization_mode", "secondary_focus", "grid_export_cap_kw", "reserve_minimum_pct", "maximum_discharge_pct"];
  if (type === "global_target") return ["global_power_control_target", "global_target_power_kw"];
  if (type === "reserve_soc") return ["days", "start", "end", "soc_min_pct"];
  if (type === "debug_mode") return ["operation", "phase_a_power_kw", "phase_b_power_kw", "phase_c_power_kw"];
  return ["days", "start", "end", "operation", "allow_grid_charging", "max_power_kw", "control_target", "target_power_kw", "soc_limit_pct"];
}

function appendReviewDetail(list, label, value) {
  const row = document.createElement("div");
  const dt = document.createElement("dt");
  const dd = document.createElement("dd");
  dt.textContent = label;
  dd.textContent = value;
  row.append(dt, dd);
  list.appendChild(row);
}

function reviewFieldLabel(field, type, language = proposalLanguage()) {
  const labels = isChineseLanguage(language)
    ? {
        optimization_mode: "优化模式",
        secondary_focus: "辅助关注点",
        grid_export_cap_kw: "上网功率上限",
        reserve_minimum_pct: "最小保留电量",
        maximum_discharge_pct: "最大放电深度",
        global_power_control_target: "功率控制目标",
        global_target_power_kw: "目标功率",
        days: "日期",
        start: "开始时间",
        end: "结束时间",
        operation: type === "debug_mode" ? "运行状态" : "电池动作",
        allow_grid_charging: "允许电网充电",
        max_power_kw: "最大充/放电功率",
        control_target: "功率控制目标",
        target_power_kw: "目标功率",
        soc_limit_pct: "SOC 限制",
        soc_min_pct: "SOC 下限",
        phase_a_power_kw: "A 相功率",
        phase_b_power_kw: "B 相功率",
        phase_c_power_kw: "C 相功率",
      }
    : {
    optimization_mode: "Optimization Mode",
    secondary_focus: "Secondary focus",
    grid_export_cap_kw: "Grid export cap",
    reserve_minimum_pct: "Reserve minimum",
    maximum_discharge_pct: "Maximum discharge",
    global_power_control_target: "Power control target",
    global_target_power_kw: "Target Power",
    days: "Days",
    start: "Start Time",
    end: "End Time",
    operation: type === "debug_mode" ? "Operation" : "Battery Operation",
    allow_grid_charging: "Allow Grid Charging",
    max_power_kw: "Max Charge / Discharge Power",
    control_target: "Power control target",
    target_power_kw: "Target Power",
    soc_limit_pct: "SOC Limit",
    soc_min_pct: "SOC minimum",
    phase_a_power_kw: "Phase A Power",
    phase_b_power_kw: "Phase B Power",
    phase_c_power_kw: "Phase C Power",
  };
  return labels[field] || field;
}

function formatReviewValue(field, value, language = proposalLanguage()) {
  const zh = isChineseLanguage(language);
  if (field === "days") return formatDaysLabelLocalized(Array.isArray(value) ? value : [], language);
  if (field === "operation") return localizedOperation(value, language);
  if (field === "allow_grid_charging") return value === false ? (zh ? "否" : "No") : zh ? "是" : "Yes";
  if (field === "optimization_mode") return localizedModeValue(value, language);
  if (field === "secondary_focus") return localizedSecondaryFocus(value, language);
  if (field === "global_power_control_target" || field === "control_target") return localizedPowerTarget(value, language);
  if (field.endsWith("_power_kw") || field === "max_power_kw" || field === "target_power_kw" || field === "global_target_power_kw" || field === "grid_export_cap_kw") {
    return `${roundForDisplay(value)} kW`;
  }
  if (field.endsWith("_pct") || field === "soc_limit_pct" || field === "reserve_minimum_pct" || field === "maximum_discharge_pct") {
    return `${roundForDisplay(value)}%`;
  }
  return String(value ?? "--");
}

function formatDaysLabelLocalized(days = [], language = proposalLanguage()) {
  if (!isChineseLanguage(language)) return formatDaysLabel(days);
  const labels = { mon: "周一", tue: "周二", wed: "周三", thu: "周四", fri: "周五", sat: "周六", sun: "周日" };
  const normalized = normalizeDays(days);
  return normalized.map((day) => labels[day] || day).join("，") || "未选择日期";
}

function localizedOperation(value, language = proposalLanguage()) {
  const text = String(value || "").trim().toLowerCase();
  if (!isChineseLanguage(language)) return capitalize(value);
  if (text === "charge") return "充电";
  if (text === "discharge") return "放电";
  if (text === "run") return "运行";
  if (text === "stop") return "停止";
  return String(value || "--");
}

function localizedModeValue(value, language = proposalLanguage()) {
  const text = String(value || "").trim().toLowerCase();
  if (!isChineseLanguage(language)) return String(value ?? "--");
  if (text.includes("islanding") || text.includes("emergency") || text.includes("survival")) return "孤岛生存";
  if (text.includes("self-consumption") || text.includes("self consumption")) return "自发自用";
  if (text.includes("profit") || text.includes("arbitrage")) return "利润/套利";
  if (text.includes("battery") || text.includes("lifetime")) return "电池寿命保护";
  if (text.includes("weather") || text.includes("storm")) return "极端天气防御";
  if (text.includes("debug")) return "Debug Mode";
  if (text.includes("peak")) return "削峰填谷";
  return String(value ?? "--");
}

function localizedSecondaryFocus(value, language = proposalLanguage()) {
  const text = String(value || "").trim();
  if (!isChineseLanguage(language)) return String(value ?? "--");
  const normalized = text.toLowerCase();
  if (normalized === "minimize_grid_export" || normalized === "minimize grid export") return "减少上网";
  if (normalized === "reduce_evening_peak" || normalized === "reduce evening peak") return "降低晚高峰";
  if (normalized === "protect_battery_health" || normalized === "protect battery health") return "保护电池健康";
  return text || "--";
}

function localizedPowerTarget(value, language = proposalLanguage()) {
  const text = String(value || "").trim();
  if (!isChineseLanguage(language)) return text || "--";
  if (text === "Peak Shaving Power") return "削峰功率";
  if (text === "Sell-to-Grid Power") return "上网功率";
  return text || "--";
}

function renderIntentParameterExplanation(payload, intent) {
  const items = intentReviewItems(payload, intent);

  intentView.parameterExplanation.hidden = !items.length;
  intentView.parameterRationaleList.replaceChildren();
  items.slice(0, 8).map((item) => normalizeIntentRationaleItem(item, intent)).forEach((item) => {
    const row = document.createElement("div");
    const title = document.createElement("strong");
    const value = document.createElement("span");
    const why = document.createElement("p");
    const effect = document.createElement("p");

    title.textContent = item.label || fieldLabel(item.field);
    value.textContent = formatIntentRationaleValue(item, intent);
    why.textContent = item.why || "";
    effect.textContent = item.effect || "";
    if (effect.textContent) effect.className = "rationale-effect";

    row.append(title, value);
    if (why.textContent) row.appendChild(why);
    if (effect.textContent) row.appendChild(effect);
    intentView.parameterRationaleList.appendChild(row);
  });
}

function formatIntentRationaleValue(item = {}, intent = {}) {
  if (item.display_value !== null && item.display_value !== undefined && item.display_value !== "") {
    return String(item.display_value);
  }
  if (item.field === "mode") {
    return intentObjectiveLabel({ ...intent, mode: item.value || intent.mode });
  }
  if (item.field === "allowed_modes") {
    return intentStrategyModesLabel({ ...intent, allowed_modes: Array.isArray(item.value) ? item.value : intent.allowed_modes });
  }
  return formatRationaleValue(item.field, item.value);
}

function normalizeIntentRationaleItem(item, intent = {}) {
  if (item?.field !== "target_terminal_soc") return item;
  if (item.value !== null && item.value !== undefined && item.value !== "") return item;
  return {
    ...item,
    value: intentTargetTerminalSoc(intent),
    why: item.why || fallbackTargetSocWhy("agent_reference_default", TARGET_TERMINAL_SOC_REFERENCE),
    effect: item.effect || fallbackTargetSocEffect("agent_reference_default"),
  };
}

function buildFallbackIntentRationales(intent = {}) {
  const mode = intent.mode || "balanced";
  const windowSource = intent.horizon_source || "default";
  const targetSoc = intentTargetTerminalSoc(intent);
  const targetSocSource = intent.target_terminal_soc_source || (hasExplicitIntentTargetSoc(intent) ? "user_objective" : "agent_reference_default");

  return [
    {
      field: "mode",
      label: "Objective",
      value: mode,
      why: fallbackModeWhy(mode),
      effect: "I will use this objective to set the priority order among tariff, load, PV forecast, and battery constraints.",
    },
    {
      field: "secondary_focus",
      label: "Secondary focus",
      value: intent.secondary_focus || defaultSecondaryFocus(intent),
      why: "I translate the primary objective into the form-level secondary focus so you can confirm the operating emphasis.",
      effect: "The same secondary focus is carried into the proposal card and form update.",
    },
    {
      field: "grid_import_cap_kw",
      label: "Grid import cap",
      value: intent.grid_import_cap_kw,
      why: fallbackOptionalConfigWhy(intent.grid_import_cap_kw, "grid import cap"),
      effect: fallbackOptionalConfigEffect(intent.grid_import_cap_kw, "Grid import cap"),
    },
    {
      field: "grid_export_cap_kw",
      label: "Grid export cap",
      value: intent.grid_export_cap_kw,
      why: fallbackOptionalConfigWhy(intent.grid_export_cap_kw, "grid export cap"),
      effect: fallbackOptionalConfigEffect(intent.grid_export_cap_kw, "Grid export cap"),
    },
    {
      field: "reserve_minimum_pct",
      label: "Reserve minimum",
      value: intent.reserve_minimum_pct,
      why: fallbackOptionalConfigWhy(intent.reserve_minimum_pct, "reserve minimum"),
      effect: fallbackOptionalConfigEffect(intent.reserve_minimum_pct, "Reserve minimum"),
    },
    {
      field: "maximum_discharge_pct",
      label: "Maximum discharge",
      value: intent.maximum_discharge_pct,
      why: fallbackOptionalConfigWhy(intent.maximum_discharge_pct, "maximum discharge"),
      effect: fallbackOptionalConfigEffect(intent.maximum_discharge_pct, "Maximum discharge"),
    },
    {
      field: "target_terminal_soc",
      label: "Target terminal SoC",
      value: targetSoc,
      why: fallbackTargetSocWhy(targetSocSource, targetSoc),
      effect: fallbackTargetSocEffect(targetSocSource),
    },
    {
      field: "control_window",
      label: "Window",
      value: intent.control_window,
      why:
        windowSource === "default"
          ? "I do not see a narrower control period in your goal, so I will use the full-day window to cover tariff, load, and PV variation."
          : "I found a time expression in your goal, so I will convert it into an MPC control window that can be calculated.",
      effect: "This helps me avoid optimizing only a local period while hurting total savings or terminal SoC stability.",
    },
  ];
}

function defaultSecondaryFocus(intent = {}) {
  if (intent.battery_preference === "conservative" || intent.mode === "lifetime") return "protect_battery_health";
  if (intent.mode === "profit") return "minimize_grid_export";
  if (intent.mode === "peak_shaving") return "reduce_evening_peak";
  return "reduce_evening_peak";
}

function fallbackOptionalConfigWhy(value, label) {
  if (value !== null && value !== undefined && value !== "") {
    return `I detected the ${label} in the goal and will carry it into the confirmed strategy intent.`;
  }
  return `I did not see an explicit ${label}, so the proposal will use the current form or site configuration.`;
}

function fallbackOptionalConfigEffect(value, label) {
  if (value !== null && value !== undefined && value !== "") {
    return `${label} will be shown again in the proposal before any form update is applied.`;
  }
  return `${label} will be filled by the proposal calculation and shown for confirmation.`;
}

function hasExplicitIntentTargetSoc(intent = {}) {
  return intent.target_terminal_soc !== null && intent.target_terminal_soc !== undefined;
}

function intentTargetTerminalSoc(intent = {}) {
  return hasExplicitIntentTargetSoc(intent) ? intent.target_terminal_soc : TARGET_TERMINAL_SOC_REFERENCE;
}

function fallbackModeWhy(mode) {
  const reasons = {
    profit: "I understand this goal as prioritizing lower cost, better revenue, or cost optimization, so I will start with a cost/profit MPC objective.",
    peak_shaving: "I understand this goal as prioritizing peak shaving or demand control, so I will start with a peak-shaving MPC objective.",
    lifetime: "I understand this goal as prioritizing battery lifetime or health, so I will start with battery protection.",
    balanced: "I do not see one metric that must dominate, so I will balance savings, peak control, and battery protection.",
  };
  return reasons[mode] || "I will choose this optimization objective from your goal and the current form state.";
}

function fallbackBatteryWhy(preference) {
  const reasons = {
    conservative: "I understand that you want a more conservative, lower-risk, or battery-protective strategy, so I will use a safer battery setting.",
    aggressive: "I understand that you care more about savings or effect, so I will let the battery participate more actively within constraints.",
    normal: "I do not see a request for conservative or aggressive behavior, so I will use a normal setting that balances savings, cycle wear, and reserve energy.",
  };
  return reasons[preference] || "I will infer battery preference from your wording and the default operating policy.";
}

function fallbackRiskWhy(preference) {
  const reasons = {
    low: "I understand that you want a conservative or low-risk strategy, so I will use a low risk preference.",
    high: "I understand that you care more about savings or impact and did not add conservative constraints, so I will allow a higher risk preference.",
    medium: "I do not see a request for very low risk or maximum-return behavior, so I will use a medium risk preference.",
  };
  return reasons[preference] || "I will infer risk preference from your goal and battery preference.";
}

function fallbackTargetSocWhy(source, value) {
  if (source === "page_form_state") {
    return `I do not see a new ending SoC requirement in your goal, so I will reuse the current form value of ${formatPctFromRatio(value)} as the reference.`;
  }
  if (source === "user_objective") {
    return "I found an ending SoC or target battery level in your goal, so I will use it as the battery state target at the end of the window.";
  }
  return "I do not see a required ending SoC in your goal, so I will use 60% as a reference value that balances savings with operating reserve.";
}

function fallbackTargetSocEffect(source) {
  if (source === "page_form_state") {
    return "This keeps my interpretation aligned with the current page configuration instead of unexpectedly changing an existing strategy boundary.";
  }
  if (source === "user_objective") {
    return "This keeps me from optimizing short-term savings only; I will also try to return to the SoC level you confirmed.";
  }
  return "During the trial, I will use 60% as the window-ending reference target so the plan does not chase short-term savings by leaving too little battery reserve; you can revise it if needed.";
}

function renderDiffList(changes) {
  proposalView.diffList.replaceChildren();
  if (!changes.length) {
    const div = document.createElement("div");
    const span = document.createElement("span");
    const strong = document.createElement("strong");
    span.textContent = "No field changes";
    strong.textContent = "The current form already matches the proposed strategy.";
    div.append(span, strong);
    proposalView.diffList.appendChild(div);
    return;
  }
  changes.forEach((change) => {
    const div = document.createElement("div");
    const span = document.createElement("span");
    const strong = document.createElement("strong");
    span.textContent = fieldLabel(change.field);
    strong.textContent = `${formatChangeValue(change.field, change.current_value)} -> ${formatChangeValue(change.field, change.proposed_value)}`;
    div.append(span, strong);
    proposalView.diffList.appendChild(div);
  });
}

function renderProposalExplanation(explanation, changes, language = proposalLanguage()) {
  const rationales = Array.isArray(explanation?.parameter_rationales) ? explanation.parameter_rationales : [];
  const effects = [
    ...(Array.isArray(explanation?.expected_effects) ? explanation.expected_effects : []),
    ...(Array.isArray(explanation?.tradeoffs) ? explanation.tradeoffs : []),
  ].filter((item) => item && isPublicQualityText(item));
  const fallbackRationales = changes
    .filter((change) => change.reason)
    .map((change) => ({
      label: fieldLabel(change.field),
      value: change.proposed_value,
      why: change.reason,
      effect: "",
      confidence: "",
    }));
  const items = rationales.length ? rationales : fallbackRationales;

  proposalView.explanation.hidden = !items.length && !effects.length;
  proposalView.explanation.open = false;
  if (proposalView.explanationSummary) {
    proposalView.explanationSummary.textContent = isChineseLanguage(language) ? "查看参数细节说明" : "View parameter rationale";
  }
  proposalView.explanationList.replaceChildren();
  items.slice(0, 8).forEach((item) => {
    const row = document.createElement("div");
    const title = document.createElement("strong");
    const value = document.createElement("span");
    const why = document.createElement("p");
    const effect = document.createElement("p");

    title.textContent = item.label || fieldLabel(item.field);
    value.textContent = formatRationaleValue(item.field, item.value);
    why.textContent = item.why || "";
    effect.textContent = item.effect || "";
    if (effect.textContent) effect.className = "rationale-effect";

    row.append(title, value);
    if (why.textContent) row.appendChild(why);
    if (effect.textContent) row.appendChild(effect);
    proposalView.explanationList.appendChild(row);
  });

  proposalView.effectList.replaceChildren();
  effects.slice(0, 5).forEach((effect) => {
    const li = document.createElement("li");
    li.textContent = effect;
    proposalView.effectList.appendChild(li);
  });
  proposalView.effectList.hidden = !effects.length;
}

function renderConfiguredTrendReview(payload) {
  const chartData = payload?.chart_data || {};
  const analysis = payload?.chart_analysis || {};
  const hasSeries = Array.isArray(chartData.series) && chartData.series.length;
  const insights = Array.isArray(analysis.insights) ? analysis.insights.filter(Boolean) : [];
  let timelineInsights = Array.isArray(analysis.timeline_insights) ? analysis.timeline_insights.filter(Boolean) : [];
  if (!timelineInsights.length && hasSeries) {
    timelineInsights = buildLocalTimelineInsights(payload, chartData, proposalLanguage(payload));
  }
  const riskNotes = Array.isArray(analysis.risk_notes) ? analysis.risk_notes.filter((item) => item && isPublicQualityText(item)) : [];

  proposalView.configuredTrend.hidden = !hasSeries && !timelineInsights.length && !insights.length && !riskNotes.length && !analysis.summary;
  if (proposalView.configuredTrend.hidden) return;

  proposalView.configuredSummary.textContent = analysis.summary || "Configured trend is ready for review.";
  if (hasSeries) {
    const configuredChartData = normalizeChartDataCurrency({
      ...chartData,
      currency: chartData.currency || payload.currency,
      cost_unit: chartData.cost_unit || payload.cost_unit || payload.currency,
      price_unit: chartData.price_unit || payload.price_unit,
      chart_mode: "mpc_result",
      mpc_computed: true,
    });
    renderTrendChart(proposalView.configuredChart, configuredChartData, "mini", {
      scaleMode: state.chartScaleMode,
      updatePriceUnitLabel: false,
      legendContainer: proposalView.configuredLegend,
    });
  } else {
    renderChartEmpty(proposalView.configuredChart, "Configured trend data is unavailable.", {
      legendContainer: proposalView.configuredLegend,
    });
  }

  renderConfiguredInsightList(
    proposalView.configuredInsights,
    timelineInsights,
    insights.length ? insights : configuredTrendFallbackInsights(payload)
  );
  proposalView.configuredRiskNotes.hidden = !riskNotes.length;
  if (riskNotes.length) {
    renderList(proposalView.configuredRiskNotes, riskNotes);
  } else {
    proposalView.configuredRiskNotes.replaceChildren();
  }
}

function renderConfiguredInsightList(container, timelineInsights = [], fallbackItems = []) {
  container.replaceChildren();
  if (timelineInsights.length) {
    timelineInsights.forEach((item) => {
      const language = proposalLanguage();
      const details = configuredInsightDetails(item, language);
      const metrics = configuredInsightMetrics(item);
      const li = document.createElement("li");
      li.className = "configured-timeline-insight";
      const panel = document.createElement("details");
      panel.className = "configured-timeline-insight-panel";
      const head = document.createElement("summary");
      head.className = "configured-insight-card-summary";
      const titleWrap = document.createElement("div");
      titleWrap.className = "configured-insight-head";
      const title = document.createElement("strong");
      title.textContent = configuredInsightTitle(item);
      titleWrap.appendChild(title);
      if (metrics.length) {
        const metricLine = document.createElement("span");
        metricLine.className = "configured-insight-metrics";
        metricLine.textContent = metrics.join(" · ");
        titleWrap.appendChild(metricLine);
      }
      head.appendChild(titleWrap);
      const body = document.createElement("div");
      body.className = "configured-insight-card-body";
      const text = document.createElement("p");
      text.className = "configured-insight-summary";
      text.textContent = String(item.text || "");
      body.appendChild(text);
      if (details.length) {
        const detailPanel = document.createElement("details");
        detailPanel.className = "configured-insight-detail-panel";
        const summary = document.createElement("summary");
        summary.textContent = isChineseLanguage(language) ? "查看图像节点细节" : "View chart node details";
        const detailList = document.createElement("ul");
        detailList.className = "configured-insight-detail-list";
        details.forEach((detail) => {
          const detailItem = document.createElement("li");
          detailItem.textContent = detail;
          detailList.appendChild(detailItem);
        });
        detailPanel.append(summary, detailList);
        body.appendChild(detailPanel);
      }
      panel.append(head, body);
      li.appendChild(panel);
      container.appendChild(li);
    });
    return;
  }
  renderList(container, fallbackItems);
}

function configuredInsightTitle(item = {}) {
  const language = proposalLanguage();
  const fallback = isChineseLanguage(language) ? "趋势节点" : "Trend node";
  const window = item.start && item.end ? `${item.start}-${item.end}` : item.start || fallback;
  const mode = localizeReviewGroupTitle("", item.mode, language);
  const operation = item.operation ? localizedOperation(item.operation, language) : "";
  return [window, mode, operation].filter(Boolean).join(" · ");
}

function configuredInsightDetails(item = {}, language = proposalLanguage()) {
  const details = Array.isArray(item.details)
    ? item.details.map((detail) => String(detail || "").trim()).filter(Boolean)
    : [];
  if (details.length) return details;

  const zh = isChineseLanguage(language);
  const rows = [];
  if (Number.isFinite(Number(item.avg_before_import_kw)) && Number.isFinite(Number(item.avg_after_import_kw))) {
    rows.push(
      zh
        ? `平均层面：Before 约 ${formatKw(item.avg_before_import_kw)}，After 约 ${formatKw(item.avg_after_import_kw)}。`
        : `Average level: Before is about ${formatKw(item.avg_before_import_kw)}, and After is about ${formatKw(item.avg_after_import_kw)}.`
    );
  }
  if (Number.isFinite(Number(item.peak_import_reduction_kw))) {
    const value = Number(item.peak_import_reduction_kw);
    rows.push(
      zh
        ? `局部峰值变化：${value >= 0 ? "降低" : "增加"}约 ${formatKw(Math.abs(value))}。`
        : `Local peak change: ${value >= 0 ? "reduced" : "increased"} by about ${formatKw(Math.abs(value))}.`
    );
  }
  if (Number.isFinite(Number(item.soc_change_pct))) {
    const value = Number(item.soc_change_pct);
    rows.push(
      zh
        ? `SoC 联动：窗口内 ${value >= 0 ? "上升" : "下降"}约 ${roundForDisplay(Math.abs(value))}%，用于判断该策略是在储能还是释放电量。`
        : `SOC response: it ${value >= 0 ? "rises" : "falls"} by about ${roundForDisplay(Math.abs(value))}%, showing whether the strategy stores or releases energy.`
    );
  }
  if (Number.isFinite(Number(item.avg_price_buy))) {
    rows.push(
      zh
        ? `电价背景：平均买电价约 ${roundForDisplay(item.avg_price_buy)}，可用于判断该窗口是准备充电还是削峰放电更合适。`
        : `Price context: average buy price is about ${roundForDisplay(item.avg_price_buy)}, useful for checking whether this window suits preparation charging or peak discharge.`
    );
  }
  return rows;
}

function configuredInsightMetrics(item = {}) {
  const parts = [];
  const zh = isChineseLanguage(proposalLanguage());
  if (Number.isFinite(Number(item.avg_import_reduction_kw))) {
    const value = Number(item.avg_import_reduction_kw);
    parts.push(`${zh ? (value >= 0 ? "平均购电降低" : "平均购电增加") : value >= 0 ? "Import reduced" : "Import added"} ${formatKw(Math.abs(value))}`);
  }
  if (Number.isFinite(Number(item.peak_import_reduction_kw))) {
    const value = Number(item.peak_import_reduction_kw);
    if (Math.abs(value) > 0.01) parts.push(`${zh ? (value >= 0 ? "局部峰值降低" : "局部峰值增加") : value >= 0 ? "Peak reduced" : "Peak added"} ${formatKw(Math.abs(value))}`);
  }
  if (Number.isFinite(Number(item.soc_change_pct))) {
    const value = Number(item.soc_change_pct);
    parts.push(`SoC ${value >= 0 ? "+" : ""}${roundForDisplay(value)}%`);
  }
  if (Number.isFinite(Number(item.avg_price_buy))) {
    parts.push(`${zh ? "平均电价" : "Avg price"} ${roundForDisplay(item.avg_price_buy)}`);
  }
  return parts;
}

function buildLocalTimelineInsights(payload = {}, chartData = {}, language = proposalLanguage(payload)) {
  const series = normalizeLocalTimelineSeries(chartData.series);
  if (!series.length) return [];
  const stepMinutes = localTimelineStepMinutes(series, chartData);
  const slots = collectLocalTimelineSlots(payload, stepMinutes);
  return slots
    .map((slot) => buildLocalSlotInsight(slot, series, chartData, language))
    .filter(Boolean)
    .slice(0, 12);
}

function normalizeLocalTimelineSeries(rawSeries) {
  return normalizeChartSeries(rawSeries)
    .map((point) => {
      const date = new Date(point.time);
      if (Number.isNaN(date.getTime())) return null;
      return {
        ...point,
        _day: ["sun", "mon", "tue", "wed", "thu", "fri", "sat"][date.getDay()],
        _minute: date.getHours() * 60 + date.getMinutes(),
        _clock: `${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`,
      };
    })
    .filter(Boolean)
    .sort((a, b) => (Number(a._timeMs) || 0) - (Number(b._timeMs) || 0));
}

function localTimelineStepMinutes(series = [], chartData = {}) {
  const explicitSeconds = Number(chartData.step_seconds ?? chartData.resolution_seconds ?? chartData.interval_seconds);
  if (Number.isFinite(explicitSeconds) && explicitSeconds > 0) {
    return Math.max(15, Math.round(explicitSeconds / 60));
  }
  const times = series.map((point) => Number(point._timeMs)).filter(Number.isFinite).sort((a, b) => a - b);
  const diffs = [];
  for (let index = 1; index < times.length; index += 1) {
    const diff = times[index] - times[index - 1];
    if (diff > 0) diffs.push(diff);
  }
  if (!diffs.length) return 15;
  return Math.max(15, Math.round(Math.min(...diffs) / 60000));
}

function collectLocalTimelineSlots(payload = {}, stepMinutes = 15) {
  const slots = [];
  const seen = new Set();
  const addSlot = (slot, meta = {}) => {
    const normalized = normalizeLocalTimelineSlot(slot, meta, stepMinutes);
    if (!normalized) return;
    const key = [
      normalized.mode,
      normalized.start,
      normalized.end,
      normalized.operation,
      normalized.days.join(","),
    ].join("|");
    if (seen.has(key)) return;
    seen.add(key);
    slots.push(normalized);
  };

  (Array.isArray(payload.strategy_bundle?.groups) ? payload.strategy_bundle.groups : []).forEach((group) => {
    const strategy = group?.strategy || {};
    (Array.isArray(strategy.time_slots) ? strategy.time_slots : []).forEach((slot) => {
      addSlot(slot, {
        mode: group.mode || strategy.mode,
        title: group.title,
        expectedEffect: slot.expected_effect || group.expected_effect,
        forecastBasis: slot.forecast_basis || group.forecast_basis,
        days: strategy.control_window?.days,
      });
    });
  });

  const strategy = proposalStrategy(payload);
  if (strategy && typeof strategy === "object") {
    if (strategy.mode_strategies && typeof strategy.mode_strategies === "object") {
      Object.entries(strategy.mode_strategies).forEach(([mode, modeStrategy]) => {
        (Array.isArray(modeStrategy?.time_slots) ? modeStrategy.time_slots : []).forEach((slot) => {
          addSlot(slot, {
            mode: modeStrategy.mode || mode,
            title: reviewGroupTitle(normalizeModeKey(modeStrategy.mode || mode)),
            expectedEffect: slot.expected_effect,
            forecastBasis: slot.forecast_basis,
            days: modeStrategy.control_window?.days,
          });
        });
      });
    }
    (Array.isArray(strategy.time_slots) ? strategy.time_slots : []).forEach((slot) => {
      addSlot(slot, {
        mode: strategy.active_mode || strategy.mode,
        title: reviewGroupTitle(normalizeModeKey(strategy.active_mode || strategy.mode)),
        expectedEffect: slot.expected_effect,
        forecastBasis: slot.forecast_basis,
        days: strategy.control_window?.days,
      });
    });
  }

  (Array.isArray(payload.review_cards) ? payload.review_cards : []).forEach((card) => {
    if (String(card?.type || "") !== "time_slot") return;
    addSlot(card.config || {}, {
      id: card.id,
      mode: card.group_mode,
      title: card.group_title,
      reason: card.reason,
      expectedEffect: card.expected_effect,
      forecastBasis: card.forecast_basis,
    });
  });

  return resolveLocalTimelineSlotConflicts(slots);
}

function normalizeLocalTimelineSlot(slot = {}, meta = {}, stepMinutes = 15) {
  const start = formatReviewTime(slot.start || slot.control_window?.start);
  const rawEnd = formatReviewTime(slot.end || slot.control_window?.end);
  const startMinute = minutesFromReviewTime(start);
  let endMinute = minutesFromReviewTime(rawEnd);
  if (!start || !rawEnd || startMinute === undefined || endMinute === undefined) return null;
  const zeroDuration = startMinute === endMinute;
  if (zeroDuration) endMinute = startMinute + stepMinutes;
  const mode = normalizeModeKey(meta.mode || slot.mode || slot.group_mode) || normalizeModeKey(slot.optimization_mode) || "peak_shaving";
  return {
    id: String(meta.id || slot.id || `${mode}-${start}-${rawEnd}`),
    mode,
    title: meta.title || slot.group_title || reviewGroupTitle(mode),
    days: normalizeDays(slot.days || slot.control_window?.days || meta.days || []),
    start,
    end: formatMinutesForReview(endMinute),
    rawEnd,
    startMinute,
    endMinute,
    zeroDuration,
    operation: String(slot.operation || slot.status || "").toLowerCase() === "discharge" ? "discharge" : "charge",
    max_power_kw: numberValue(slot.max_power_kw ?? slot.maxPowerKw),
    control_target: slot.control_target || slot.controlTarget || "",
    target_power_kw: numberValue(slot.target_power_kw ?? slot.targetPowerKw),
    soc_limit_pct: numberValue(slot.soc_limit_pct ?? slot.socLimitPct),
    allow_grid_charging: slot.allow_grid_charging ?? slot.allowGridCharging,
    expectedEffect: meta.expectedEffect || slot.expected_effect || "",
    forecastBasis: meta.forecastBasis || slot.forecast_basis || "",
    optimization_score: numberValue(slot.optimization_score),
  };
}

function resolveLocalTimelineSlotConflicts(slots = []) {
  const accepted = [];
  const candidates = slots
    .map((slot, index) => ({ ...slot, _order: index }))
    .sort((left, right) => compareLocalTimelineSlotPriority(right, left));
  candidates.forEach((candidate) => {
    if (accepted.some((slot) => localTimelineSlotsOverlap(candidate, slot))) return;
    accepted.push(candidate);
  });
  return accepted
    .sort((left, right) => localTimelineSlotDisplayOrder(left) - localTimelineSlotDisplayOrder(right) || left._order - right._order)
    .map((slot) => {
      const clean = { ...slot };
      delete clean._order;
      return clean;
    });
}

function compareLocalTimelineSlotPriority(left = {}, right = {}) {
  const leftScore = Number.isFinite(Number(left.optimization_score)) ? Number(left.optimization_score) : 0;
  const rightScore = Number.isFinite(Number(right.optimization_score)) ? Number(right.optimization_score) : 0;
  if (leftScore !== rightScore) return leftScore - rightScore;
  const operationPriority = { discharge: 2, charge: 1 };
  const leftOperation = operationPriority[left.operation] || 0;
  const rightOperation = operationPriority[right.operation] || 0;
  if (leftOperation !== rightOperation) return leftOperation - rightOperation;
  const modePriority = { peak_shaving: 2, balanced: 1, debug: 0 };
  const leftMode = modePriority[left.mode] || 0;
  const rightMode = modePriority[right.mode] || 0;
  if (leftMode !== rightMode) return leftMode - rightMode;
  return (Number(right._order) || 0) - (Number(left._order) || 0);
}

function localTimelineSlotsOverlap(left = {}, right = {}) {
  if (left.mode === "debug" || right.mode === "debug") return false;
  const leftRanges = localTimelineSlotRanges(left);
  const rightRanges = localTimelineSlotRanges(right);
  return leftRanges.some(([leftStart, leftEnd]) =>
    rightRanges.some(([rightStart, rightEnd]) => leftStart < rightEnd && rightStart < leftEnd)
  );
}

function localTimelineSlotRanges(slot = {}) {
  const dayOrder = { mon: 0, tue: 1, wed: 2, thu: 3, fri: 4, sat: 5, sun: 6 };
  const days = Array.isArray(slot.days) && slot.days.length ? slot.days : Object.keys(dayOrder);
  const start = Number(slot.startMinute);
  let end = Number(slot.endMinute);
  if (!Number.isFinite(start) || !Number.isFinite(end)) return [];
  if (end === start) end = start + 15;
  const ranges = [];
  days.forEach((day) => {
    const dayIndex = dayOrder[day];
    if (!Number.isFinite(dayIndex)) return;
    const base = dayIndex * 1440;
    if (end > start && end <= 1440) {
      ranges.push([base + start, base + end]);
      return;
    }
    const wrappedEnd = ((end % 1440) + 1440) % 1440;
    ranges.push([base + start, base + 1440]);
    if (wrappedEnd > 0) {
      const nextDayIndex = (dayIndex + 1) % 7;
      ranges.push([nextDayIndex * 1440, nextDayIndex * 1440 + wrappedEnd]);
    }
  });
  return ranges;
}

function localTimelineSlotDisplayOrder(slot = {}) {
  const dayOrder = { mon: 0, tue: 1, wed: 2, thu: 3, fri: 4, sat: 5, sun: 6 };
  const days = Array.isArray(slot.days) && slot.days.length ? slot.days : ["mon"];
  const firstDay = Math.min(...days.map((day) => dayOrder[day]).filter(Number.isFinite));
  return (Number.isFinite(firstDay) ? firstDay : 0) * 1440 + (Number(slot.startMinute) || 0);
}

function buildLocalSlotInsight(slot = {}, series = [], chartData = {}, language = proposalLanguage()) {
  const points = localTimelinePointsForSlot(series, slot);
  if (!points.length) return null;
  const avgBefore = averageFinite(points.map((point) => point.baseline_import_kw));
  const avgAfter = averageFinite(points.map((point) => point.after_import_kw));
  const avgReduction = Number.isFinite(avgBefore) && Number.isFinite(avgAfter)
    ? avgBefore - avgAfter
    : averageFinite(points.map((point) => localTimelinePointDelta(point)));
  const peakBefore = maxFinite(points.map((point) => point.baseline_import_kw));
  const peakAfter = maxFinite(points.map((point) => point.after_import_kw));
  const peakReduction = Number.isFinite(peakBefore) && Number.isFinite(peakAfter) ? peakBefore - peakAfter : undefined;
  const firstSocPoint = points.find((point) => Number.isFinite(Number(point.soc)));
  const lastSocPoint = [...points].reverse().find((point) => Number.isFinite(Number(point.soc)));
  const startSoc = firstSocPoint ? Number(firstSocPoint.soc) : undefined;
  const endSoc = lastSocPoint ? Number(lastSocPoint.soc) : undefined;
  const socChangePct = Number.isFinite(startSoc) && Number.isFinite(endSoc) ? (endSoc - startSoc) * 100 : undefined;
  const avgPrice = averageFinite(points.map((point) => point.price_buy));
  const maxPrice = maxFinite(points.map((point) => point.price_buy));
  const clearest = clearestLocalTimelinePoint(points);
  return {
    start: slot.start,
    end: slot.end,
    mode: slot.mode,
    operation: slot.operation,
    control_target: slot.control_target,
    avg_before_import_kw: avgBefore,
    avg_after_import_kw: avgAfter,
    avg_import_reduction_kw: avgReduction,
    peak_import_reduction_kw: peakReduction,
    soc_change_pct: socChangePct,
    avg_price_buy: avgPrice,
    text: localTimelineSummaryText(slot, {
      avgBefore,
      avgAfter,
      avgReduction,
      socChangePct,
      clearest,
    }, language),
    details: localTimelineDetailRows(slot, points, {
      avgBefore,
      avgAfter,
      avgReduction,
      peakBefore,
      peakAfter,
      peakReduction,
      startSoc,
      endSoc,
      socChangePct,
      avgPrice,
      maxPrice,
      clearest,
      chartData,
    }, language),
  };
}

function localTimelinePointsForSlot(series = [], slot = {}) {
  const inWindow = (point) => {
    const minute = Number(point._minute);
    if (!Number.isFinite(minute)) return false;
    const start = Number(slot.startMinute);
    const end = Number(slot.endMinute);
    if (!Number.isFinite(start) || !Number.isFinite(end)) return false;
    if (end > 1440) return minute >= start || minute < end % 1440;
    if (end <= start) return minute >= start || minute < end;
    return minute >= start && minute < end;
  };
  const dayMatches = (point) => !slot.days?.length || slot.days.includes(point._day);
  let points = series.filter((point) => dayMatches(point) && inWindow(point));
  if (!points.length && slot.days?.length) {
    points = series.filter(inWindow);
  }
  if (!points.length && slot.zeroDuration) {
    points = series.filter((point) => dayMatches(point) && point._minute === slot.startMinute);
  }
  return points.sort((a, b) => (Number(a._timeMs) || 0) - (Number(b._timeMs) || 0));
}

function localTimelineSummaryText(slot = {}, metrics = {}, language = proposalLanguage()) {
  const zh = isChineseLanguage(language);
  const mode = localTimelineModeLabel(slot.mode, language);
  const operation = localTimelineOperationLabel(slot.operation, language);
  const window = `${slot.start}-${slot.end}`;
  const avg = Number.isFinite(metrics.avgBefore) && Number.isFinite(metrics.avgAfter)
    ? zh
      ? `Before/After 平均购电由 ${formatKw(metrics.avgBefore)} 变为 ${formatKw(metrics.avgAfter)}，${localTimelineChangeText(metrics.avgReduction, language)}`
      : `Before/After average import moves from ${formatKw(metrics.avgBefore)} to ${formatKw(metrics.avgAfter)}, ${localTimelineChangeText(metrics.avgReduction, language)}`
    : zh
      ? "Before/After 曲线已按该窗口匹配"
      : "Before/After curves are matched to this strategy window";
  const node = metrics.clearest
    ? zh
      ? `关键节点 ${metrics.clearest._clock} 的曲线差异最明显`
      : `the clearest curve change appears at ${metrics.clearest._clock}`
    : zh
      ? "该窗口可用于核对曲线变化"
      : "this window can be used to review the curve response";
  const soc = Number.isFinite(metrics.socChangePct)
    ? zh
      ? `SoC ${metrics.socChangePct >= 0 ? "上升" : "下降"}约 ${roundForDisplay(Math.abs(metrics.socChangePct))}%`
      : `SOC ${metrics.socChangePct >= 0 ? "rises" : "falls"} by about ${roundForDisplay(Math.abs(metrics.socChangePct))}%`
    : "";
  if (zh) return `${window}：${mode}窗口执行${operation}，${avg}；${node}${soc ? `，${soc}` : ""}。`;
  return `${window}: ${mode} runs ${operation}; ${avg}; ${node}${soc ? `, and ${soc}` : ""}.`;
}

function localTimelineDetailRows(slot = {}, points = [], metrics = {}, language = proposalLanguage()) {
  const zh = isChineseLanguage(language);
  const rows = [];
  const startPoint = points[0];
  const endPoint = points[points.length - 1];
  const priceUnit = normalizePriceUnit(metrics.chartData?.price_unit, metrics.chartData?.currency);
  const mode = localTimelineModeLabel(slot.mode, language);
  const operation = localTimelineOperationLabel(slot.operation, language);
  if (Number.isFinite(metrics.avgBefore) && Number.isFinite(metrics.avgAfter)) {
    rows.push(
      zh
        ? `窗口平均：Before 约 ${formatKw(metrics.avgBefore)}，After 约 ${formatKw(metrics.avgAfter)}，${localTimelineChangeText(metrics.avgReduction, language)}。这说明该时间段的购电曲线整体${Number(metrics.avgReduction) >= 0 ? "下移" : "上移"}，需要结合电池动作和 SoC 一起判断。`
        : `Window average: Before is about ${formatKw(metrics.avgBefore)}, After is about ${formatKw(metrics.avgAfter)}, ${localTimelineChangeText(metrics.avgReduction, language)}. This shows the grid-import curve is generally ${Number(metrics.avgReduction) >= 0 ? "lower" : "higher"} in this window, which should be checked together with battery action and SOC.`
    );
  }
  if (startPoint) {
    rows.push(
      zh
        ? `起点 ${startPoint._clock}：负荷 ${formatKw(startPoint.load_kw)}，PV ${formatKw(startPoint.pv_kw)}，Before ${formatKw(startPoint.baseline_import_kw)}，After ${formatKw(startPoint.after_import_kw)}，SoC ${localTimelineSocText(startPoint.soc)}，买电价 ${localTimelinePriceText(startPoint.price_buy, priceUnit)}。这是判断策略进入窗口时曲线状态的基准节点。`
        : `Start ${startPoint._clock}: load ${formatKw(startPoint.load_kw)}, PV ${formatKw(startPoint.pv_kw)}, Before ${formatKw(startPoint.baseline_import_kw)}, After ${formatKw(startPoint.after_import_kw)}, SOC ${localTimelineSocText(startPoint.soc)}, buy price ${localTimelinePriceText(startPoint.price_buy, priceUnit)}. This is the baseline node for checking how the strategy enters the window.`
    );
  }
  if (metrics.clearest) {
    const delta = localTimelinePointDelta(metrics.clearest);
    rows.push(
      zh
        ? `最明显的调节点在 ${metrics.clearest._clock}：Before 与 After 相差约 ${formatKw(Math.abs(delta))}，After 比 Before ${delta >= 0 ? "更低" : "更高"}。这里对应${localTimelineOperationEffect(slot, delta, language)}，所以图上会出现这一段曲线分离。`
        : `The clearest adjustment point is ${metrics.clearest._clock}: Before and After differ by about ${formatKw(Math.abs(delta))}, and After is ${delta >= 0 ? "lower" : "higher"} than Before. This corresponds to ${localTimelineOperationEffect(slot, delta, language)}, so the two curves separate around this node.`
    );
  }
  if (endPoint) {
    rows.push(
      zh
        ? `窗口末端 ${endPoint._clock}：Before ${formatKw(endPoint.baseline_import_kw)}，After ${formatKw(endPoint.after_import_kw)}，SoC ${localTimelineSocText(endPoint.soc)}。与起点对比，SoC ${localTimelineSocMoveText(metrics.socChangePct, language)}，可以验证该策略是在储能准备、削峰放电，还是维持自发自用控制。`
        : `At the end of the window ${endPoint._clock}: Before ${formatKw(endPoint.baseline_import_kw)}, After ${formatKw(endPoint.after_import_kw)}, SOC ${localTimelineSocText(endPoint.soc)}. Compared with the start, SOC ${localTimelineSocMoveText(metrics.socChangePct, language)}, which helps verify whether the strategy is preparing energy, discharging for peak shaving, or maintaining self-consumption control.`
    );
  }
  rows.push(
    zh
      ? `策略动作：${mode}在 ${slot.start}-${slot.end} 执行${operation}，最大功率约 ${formatKw(slot.max_power_kw)}，控制目标为 ${slot.control_target || "--"}。因此图像上的合理效果是：${localTimelineExpectedCurveEffect(slot, metrics.avgReduction, language)}`
      : `Strategy action: ${mode} runs ${operation} from ${slot.start} to ${slot.end}, with max power about ${formatKw(slot.max_power_kw)} and control target ${slot.control_target || "--"}. The expected chart effect is: ${localTimelineExpectedCurveEffect(slot, metrics.avgReduction, language)}`
  );
  if (Number.isFinite(metrics.avgPrice)) {
    rows.push(
      zh
        ? `电价背景：窗口平均买电价约 ${localTimelinePriceText(metrics.avgPrice, priceUnit)}，最高约 ${localTimelinePriceText(metrics.maxPrice, priceUnit)}。电价信息用于判断当前动作是在低价或光伏富余时储能，还是在高价/高负荷时减少购电。`
        : `Price context: average buy price is about ${localTimelinePriceText(metrics.avgPrice, priceUnit)}, with a local high around ${localTimelinePriceText(metrics.maxPrice, priceUnit)}. Price context helps decide whether the action is storing energy in a low-price/PV-surplus window or reducing purchase during high-price/high-load periods.`
    );
  }
  const basis = localTimelineBasisText(slot, language);
  if (basis) rows.push(basis);
  return rows;
}

function localTimelinePointDelta(point = {}) {
  const before = Number(point.baseline_import_kw);
  const after = Number(point.after_import_kw);
  if (!Number.isFinite(before) || !Number.isFinite(after)) return NaN;
  return before - after;
}

function clearestLocalTimelinePoint(points = []) {
  return points
    .map((point) => ({ point, delta: localTimelinePointDelta(point) }))
    .filter((item) => Number.isFinite(item.delta))
    .sort((a, b) => Math.abs(b.delta) - Math.abs(a.delta))[0]?.point || null;
}

function averageFinite(values = []) {
  const finite = values.map(Number).filter(Number.isFinite);
  if (!finite.length) return undefined;
  return finite.reduce((sum, value) => sum + value, 0) / finite.length;
}

function maxFinite(values = []) {
  const finite = values.map(Number).filter(Number.isFinite);
  return finite.length ? Math.max(...finite) : undefined;
}

function localTimelineModeLabel(mode, language = proposalLanguage()) {
  const normalized = normalizeModeKey(mode);
  const zh = isChineseLanguage(language);
  const labels = {
    "balanced": zh ? "自发自用" : "Self-consumption",
    "self_consumption": zh ? "自发自用" : "Self-consumption",
    "peak_shaving": zh ? "削峰填谷" : "Peak shaving",
    "weather_reserve": zh ? "极端天气防御" : "Weather defense",
    "profit": zh ? "利润/套利" : "Profit",
    "profit_maximization": zh ? "利润/套利" : "Profit",
    "battery_lifetime": zh ? "电池寿命保护" : "Battery life",
    "islanding_emergency": zh ? "孤岛生存" : "Islanding",
    "debug": "Debug Mode",
  };
  return labels[normalized] || (zh ? normalized : normalized);
}

function localTimelineOperationLabel(operation, language = proposalLanguage()) {
  const text = String(operation || "").toLowerCase() === "discharge" ? "discharge" : "charge";
  if (isChineseLanguage(language)) return text === "discharge" ? "放电" : "充电";
  return text === "discharge" ? "discharge" : "charge";
}

function localTimelineChangeText(value, language = proposalLanguage()) {
  const number = Number(value);
  if (!Number.isFinite(number)) return isChineseLanguage(language) ? "变化幅度暂不可计算" : "with change not yet available";
  if (isChineseLanguage(language)) return `平均购电${number >= 0 ? "降低" : "增加"}约 ${formatKw(Math.abs(number))}`;
  return `average import ${number >= 0 ? "decreases" : "increases"} by about ${formatKw(Math.abs(number))}`;
}

function localTimelineSocText(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return "--";
  return `${roundForDisplay(number * 100)}%`;
}

function localTimelineSocMoveText(value, language = proposalLanguage()) {
  const number = Number(value);
  if (!Number.isFinite(number)) return isChineseLanguage(language) ? "变化暂不可计算" : "change is not yet available";
  if (isChineseLanguage(language)) return `${number >= 0 ? "上升" : "下降"}约 ${roundForDisplay(Math.abs(number))}%`;
  return `${number >= 0 ? "rises" : "falls"} by about ${roundForDisplay(Math.abs(number))}%`;
}

function localTimelinePriceText(value, unit = DISPLAY_PRICE_UNIT) {
  const number = Number(value);
  if (!Number.isFinite(number)) return "--";
  return `${roundForDisplay(number)} ${normalizePriceUnit(unit)}`;
}

function localTimelineOperationEffect(slot = {}, delta = 0, language = proposalLanguage()) {
  const discharge = slot.operation === "discharge";
  const reduced = Number(delta) >= 0;
  if (isChineseLanguage(language)) {
    if (discharge) return reduced ? "电池放电削峰，使 After 购电曲线下降" : "放电窗口内叠加了负荷或约束变化，使 After 曲线没有明显下降";
    return reduced ? "自发自用或限购电控制减少了外部购电" : "电池充电/储能准备，使 After 购电曲线短时上升";
  }
  if (discharge) return reduced ? "battery discharge reducing the After import curve" : "a discharge window combined with load or constraint changes, so After is not clearly lower";
  return reduced ? "self-consumption or import-limiting control reducing external purchase" : "battery charging or energy preparation, so the After import curve temporarily rises";
}

function localTimelineExpectedCurveEffect(slot = {}, avgReduction = 0, language = proposalLanguage()) {
  const discharge = slot.operation === "discharge";
  const reduced = Number(avgReduction) >= 0;
  if (isChineseLanguage(language)) {
    if (discharge) return reduced ? "After 购电曲线应低于 Before，峰值被压低，SoC 会同步下降。" : "该放电窗口可能受约束或负荷抬升影响，需要重点查看 SoC 和目标功率是否限制了削峰效果。";
    return reduced ? "After 曲线仍然降低，说明自发自用控制或 PV 吸收抵消了购电需求。" : "After 曲线可能高于 Before，这是充电储能的正常表现，后续应通过 SoC 上升或后段削峰收益来验证。";
  }
  if (discharge) return reduced ? "After import should stay below Before, local peaks should be lower, and SOC should fall with discharge." : "The discharge window may be constrained or offset by rising load, so SOC and target power should be checked.";
  return reduced ? "After still drops, which indicates self-consumption control or PV absorption offsets purchase demand." : "After may sit above Before, which is normal for preparation charging; it should be validated by SOC increase or later peak reduction.";
}

function localTimelineBasisText(slot = {}, language = proposalLanguage()) {
  const parts = [];
  const effect = localizeReviewText(slot.expectedEffect, language);
  if (effect) parts.push(effect);
  if (slot.forecastBasis && typeof slot.forecastBasis === "string") parts.push(slot.forecastBasis);
  if (Number.isFinite(Number(slot.optimization_score))) {
    parts.push(`${isChineseLanguage(language) ? "评分" : "score"} ${roundForDisplay(slot.optimization_score)}`);
  }
  if (!parts.length) return "";
  return isChineseLanguage(language)
    ? `策略依据：${parts.join("；")}`
    : `Strategy basis: ${parts.join("; ")}`;
}

function configuredTrendFallbackInsights(payload) {
  const metrics = payload?.impact_metrics || {};
  const items = [];
  if (metrics.baseline_peak_kw !== null && metrics.baseline_peak_kw !== undefined && metrics.mpc_peak_kw !== null && metrics.mpc_peak_kw !== undefined) {
    items.push(`Grid import peak changes from ${formatKw(metrics.baseline_peak_kw)} to ${formatKw(metrics.mpc_peak_kw)}.`);
  }
  if (metrics.min_soc !== null && metrics.min_soc !== undefined || metrics.terminal_soc !== null && metrics.terminal_soc !== undefined) {
    items.push(`Minimum SoC is ${formatPctFromRatio(metrics.min_soc)} and terminal SoC is ${formatPctFromRatio(metrics.terminal_soc)}.`);
  }
  return items.length ? items : ["Review the before / after import, SoC and price curves before applying the draft."];
}

function getActiveHorizonIntent() {
  const source =
    state.confirmedIntent ||
    state.intent?.proposal_intent ||
    {
      horizon_minutes: state.forecastHorizonMinutes,
      horizon_hours: Math.ceil(state.forecastHorizonMinutes / 60),
      horizon_end_time: state.forecastHorizonEndTime,
      horizon_source: state.forecastHorizonSource,
    };
  const minutes = normalizeHorizonMinutes(source.horizon_minutes ?? (Number(source.horizon_hours) || 24) * 60);
  return {
    minutes,
    hours: Math.max(1, Math.ceil(minutes / 60)),
    endTime: source.horizon_end_time || null,
    source: source.horizon_source || "duration",
  };
}

function forecastPackageId(forecastPackage = state.forecastPackage) {
  return forecastPackage?.forecast_id || forecastPackage?.forecastId || forecastPackage?.id || null;
}

function forecastPackageMatchesHorizon(forecastPackage, horizon) {
  if (!forecastPackage || !horizon) return false;
  const packageMinutes = normalizeHorizonMinutes(
    forecastPackage.horizon_minutes ??
      (forecastPackage.horizon_hours ? Number(forecastPackage.horizon_hours) * 60 : state.forecastHorizonMinutes)
  );
  if (packageMinutes !== horizon.minutes) return false;
  const packageSource = String(forecastPackage.horizon_source || state.forecastHorizonSource || "duration");
  const requestedSource = String(horizon.source || "duration");
  if (packageSource !== requestedSource) return false;
  const packageEndTime = forecastPackage.horizon_end_time || null;
  const requestedEndTime = horizon.endTime || null;
  return String(packageEndTime || "") === String(requestedEndTime || "");
}

async function ensureForecastVersionForProposal(horizon) {
  let forecastVersion = forecastPackageId();
  if (forecastVersion && forecastPackageMatchesHorizon(state.forecastPackage, horizon)) {
    return forecastVersion;
  }

  setPhase("forecasting");
  showStatus("Refreshing the forecast chart before MPC calculation...");
  const refreshed = await loadForecast();
  forecastVersion = forecastPackageId(refreshed);
  if (!forecastVersion) {
    showStatus("Forecast data is unavailable, so MPC calculation was not started.", "error");
    setPhase("failed_blocked");
    return null;
  }
  if (!forecastPackageMatchesHorizon(refreshed, horizon)) {
    // 预测 horizon 变化时自动适配，不阻断流程
    setActiveHorizonFromPayload(refreshed, state.forecastHorizonMinutes);
    showStatus("Forecast horizon updated after refresh; continuing with MPC calculation.", "warning");
  }
  return forecastVersion;
}

function setActiveHorizonFromPayload(payload, fallbackMinutes = 24 * 60) {
  const minutes = normalizeHorizonMinutes(payload?.horizon_minutes ?? (payload?.horizon_hours ? Number(payload.horizon_hours) * 60 : fallbackMinutes));
  state.forecastHorizonMinutes = minutes;
  state.forecastHorizonEndTime = payload?.horizon_end_time || null;
  state.forecastHorizonSource = payload?.horizon_source || "duration";
}

function normalizeHorizonMinutes(value) {
  const parsed = Number(value);
  if (!Number.isFinite(parsed) || parsed <= 0) return 24 * 60;
  return Math.max(1, Math.min(24 * 60, Math.round(parsed)));
}

function formatHorizonTitle(minutes, source = "duration", endTime = null) {
  const safeMinutes = normalizeHorizonMinutes(minutes);
  if (source === "deadline" && endTime) {
    return `Until ${formatDateTime(endTime)}`;
  }
  if (source === "range" && endTime) {
    return `Range ending ${formatDateTime(endTime)}`;
  }
  if (safeMinutes < 60) return `Next ${safeMinutes} minutes`;
  const hours = safeMinutes / 60;
  if (Number.isInteger(hours)) return `Next ${hours} hours`;
  return `Next ${roundForDisplay(hours)} hours`;
}

function renderForecastChartsFromPackage(forecastPackage) {
  const records = Array.isArray(forecastPackage?.records) ? forecastPackage.records : [];
  if (!records.length) {
    state.chartData = null;
    renderChartEmpty(chartView.mini, "No forecast records returned.");
    renderChartEmpty(chartView.large, "No forecast records returned.");
    return;
  }

  const previewSoc = currentSocFromForecastPackage(forecastPackage);
  const sourceCurrency = chartSourceCurrency(forecastPackage);
  const series = records.map((record) => {
    const load = finiteNumber(record.load_forecast_kw) ?? 0;
    const pv = finiteNumber(record.pv_forecast_kw) ?? 0;
    return {
      time: record.time,
      load_kw: load,
      pv_kw: pv,
      baseline_import_kw: Math.max(load - pv, 0),
      after_import_kw: null,
      soc: normalizeSoc(record.soc ?? previewSoc),
      price_buy: convertCurrencyValue(finiteNumber(record.price_buy), sourceCurrency),
      price_sell: convertCurrencyValue(finiteNumber(record.price_sell), sourceCurrency),
      confidence: chartMetaObject(record.confidence),
      sources: chartMetaObject(record.sources),
      methods: chartMetaObject(record.methods),
      is_predicted: chartMetaObject(record.is_predicted),
    };
  });
  const minutes = normalizeHorizonMinutes(forecastPackage.horizon_minutes ?? (forecastPackage.horizon_hours ? Number(forecastPackage.horizon_hours) * 60 : state.forecastHorizonMinutes));
  state.chartData = {
    horizon_hours: Math.max(1, Math.ceil(minutes / 60)),
    horizon_minutes: minutes,
    horizon_end_time: forecastPackage.horizon_end_time || state.forecastHorizonEndTime,
    horizon_source: forecastPackage.horizon_source || state.forecastHorizonSource,
    generated_at: forecastPackage.generated_at || null,
    currency: DISPLAY_CURRENCY,
    cost_unit: DISPLAY_CURRENCY,
    price_unit: DISPLAY_PRICE_UNIT,
    chart_mode: "forecast_preview",
    mpc_computed: false,
    grid_import_cap_kw: numberValue(fields.gridImportCap.value),
    soc_reference: previewSoc,
    weather_summary: forecastPackage.weather_summary || forecastPackage.audit_context?.weather_summary || null,
    weather_series: Array.isArray(forecastPackage.weather_series) ? forecastPackage.weather_series : [],
    series,
  };
  renderMiniChart(state.chartData);
  renderLargeChart(state.chartData);
}

function currentSocFromForecastPackage(forecastPackage) {
  const auditContext = forecastPackage?.audit_context || {};
  return normalizeSoc(auditContext.current_soc ?? auditContext.soc ?? forecastPackage?.current_soc);
}

function renderProposalCharts(payload) {
  // 获取MPC结果 (SOC + after_import_kw)
  const mpcSeries = Array.isArray(payload.chart_data?.series) ? payload.chart_data.series : [];
  if (!mpcSeries.length) {
    // 无MPC数据, 保持现有预报图不变
    return;
  }

  // 构建 time->mpc 查找表
  const mpcByTime = {};
  mpcSeries.forEach((r) => {
    if (r.time) mpcByTime[r.time] = r;
  });

  // 在现有预报数据上叠加MPC结果
  const forecastData = state.chartData;
  if (forecastData && Array.isArray(forecastData.series)) {
    forecastData.series.forEach((point) => {
      const mpc = mpcByTime[point.time];
      if (mpc) {
        point.soc = mpc.soc;
        point.after_import_kw = mpc.after_import_kw;
      }
    });
    forecastData.chart_mode = "mpc_result";
    forecastData.mpc_computed = true;
    renderMiniChart(forecastData);
    renderLargeChart(forecastData);
  }
}

function renderMiniChart(chartData) {
  renderTrendChart(chartView.mini, chartData, "mini", {
    scaleMode: state.chartScaleMode,
    legendContainer: chartView.miniLegend,
  });
}

function renderLargeChart(chartData) {
  renderTrendChart(chartView.large, chartData, "large", {
    scaleMode: state.chartScaleMode,
    zoom: state.largeChartZoom,
    legendContainer: chartView.largeLegend,
  });
}

function renderStrategyTable(payload) {
  const container = document.getElementById("strategyHourlyTable");
  if (!container) return;
  const rows = payload?.hourly_summary;
  if (!rows || !Array.isArray(rows) || !rows.length) {
    container.innerHTML = "";
    return;
  }
  let html = "<h3>MPC Hourly Strategy</h3><div class='table-scroll'><table><thead><tr>";
  html += "<th>Hour</th><th>SOC</th><th>Charge</th><th>Buy</th><th>Sell</th><th>Price</th><th>Note</th>";
  html += "</tr></thead><tbody>";
  for (const r of rows) {
    html += `<tr>
      <td>${String(r.hour).padStart(2,"0")}:00</td>
      <td>${(r.soc||0).toFixed(3)}</td>
      <td>${(r.ch_kw||0).toFixed(1)}</td>
      <td>${(r.buy_kw||0).toFixed(1)}</td>
      <td>${(r.sell_kw||0).toFixed(1)}</td>
      <td>${(r.price||0).toFixed(3)}</td>
      <td>${r.note||""}</td>
    </tr>`;
  }
  html += "</tbody></table></div>";
  container.innerHTML = html;
}

function chartLegendContainerForSvg(svg) {
  if (!svg) return null;
  if (svg.id === "forecastChart") return chartView.miniLegend;
  if (svg.id === "largeChart") return chartView.largeLegend;
  if (svg.id === "configuredTrendChart") return proposalView.configuredLegend;
  return null;
}

function chartLegendItem(key, overrides = {}) {
  const definition = CHART_SERIES_DEFS[key] || {};
  return {
    key,
    label: definition.label || key,
    title: definition.title || "",
    tone: definition.tone || key.replace(/_/g, "-"),
    swatch: definition.swatch || "solid",
    ...overrides,
  };
}

function renderChartLegend(container, items = []) {
  if (!container) return;
  const seen = new Set();
  const uniqueItems = [];
  items.forEach((item) => {
    const key = typeof item === "string" ? item : item?.key;
    if (!key || seen.has(key)) return;
    seen.add(key);
    uniqueItems.push(typeof item === "string" ? chartLegendItem(key) : chartLegendItem(key, item));
  });

  container.replaceChildren();
  container.hidden = !uniqueItems.length;
  uniqueItems.forEach((item) => {
    const entry = document.createElement("span");
    entry.className = "legend-item";
    entry.dataset.series = item.key;
    if (item.title) entry.title = item.title;

    const swatch = document.createElement("i");
    swatch.className = `legend-swatch legend-swatch-${item.tone} legend-swatch-${item.swatch}`;
    swatch.setAttribute("aria-hidden", "true");

    const label = document.createElement("span");
    label.className = "legend-label";
    label.textContent = item.label;

    entry.append(swatch, label);
    container.appendChild(entry);
  });
}

function formatAxisTime(value, includeDate = false) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "--";
  const time = date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  if (!includeDate) return time;
  const day = date.toLocaleDateString([], { month: "2-digit", day: "2-digit" });
  return `${day} ${time}`;
}

function renderTrendChart(svg, chartData, size, options = {}) {
  if (!svg) return;
  const legendContainer = options.legendContainer || chartLegendContainerForSvg(svg);
  const series = normalizeChartSeries(chartData?.series);
  if (!series.length) {
    renderChartEmpty(svg, "No forecast records returned.", { legendContainer });
    return;
  }

  const isMini = size === "mini";
  const mpcMode = chartHasMpcResults(chartData);
  const width = isMini ? 640 : 1400;
  const height = chartHeightForMode(isMini, mpcMode);
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.replaceChildren();
  svg.appendChild(svgElement("title", {}, `${formatHorizonTitle(chartData?.horizon_minutes, chartData?.horizon_source, chartData?.horizon_end_time)} forecast trend`));

  const stepHours = chartStepHours(series, chartData);
  series.forEach((point) => enrichChartPoint(point, stepHours, mpcMode));

  const left = isMini ? 74 : 108;
  const right = isMini ? 604 : 1340;
  const panels = professionalChartPanels(isMini, left, right, normalizePriceUnit(chartData?.price_unit, chartData?.currency), mpcMode);
  if (svg === chartView.mini || svg === chartView.large) {
    updateChartSectionTabs(panels);
  }
  const { price, inputs, battery, soc, grid } = panels;
  if (options.updatePriceUnitLabel !== false && chartView.priceUnitLabel) chartView.priceUnitLabel.textContent = `Price ${price.unit}`;

  const scaleMode = options.scaleMode || "fit-data";
  const priceRange = chartRange(series, ["price_buy", "price_sell"], null, 0.1);
  const inputRange = chartRange(series, ["load_kw", "pv_kw"], null, 1, null, { zoom: options.zoom || 1 });
  const batteryRange = mpcMode
    ? chartRange(series, ["charge_kw", "discharge_plot_kw", "net_battery_kw"], null, 1)
    : null;
  const socRange = mpcMode ? chartRange(series, ["soc"], null, 1, { min: 0, max: 1 }) : null;
  const gridRange = mpcMode
    ? chartRange(series, ["after_import_kw", "grid_export_kw", "step_cost"], null, 1, null, { zoom: options.zoom || 1 })
    : null;
  const timeDomain = chartTimeDomain(series, chartData);

  drawPanel(svg, price, priceRange, isMini ? 2 : 3, "(a)");
  drawPanel(svg, inputs, inputRange, isMini ? 2 : 3, "(b)");
  if (mpcMode) {
    drawPanel(svg, battery, batteryRange, isMini ? 2 : 3, "(c)");
    drawZeroLine(svg, battery, batteryRange, "chart-zero-line");
    drawPanel(svg, soc, socRange, 2, "(d)");
    drawPanel(svg, grid, gridRange, isMini ? 2 : 3, "(e)");
  }
  // 收集所有panel用于时间轴竖线
  const allPanels = { price, inputs };
  if (mpcMode) Object.assign(allPanels, { battery, soc, grid });
  drawTimeAxis(svg, series, { left, right, y: panels.axisY, panels: allPanels }, isMini, timeDomain);

  const renderedKeys = new Set();
  const markRendered = (key, rendered) => {
    if (rendered) renderedKeys.add(key);
  };

  markRendered("price_buy", drawLine(svg, series, "price_buy", price, priceRange, timeDomain, "chart-line price-line"));
  markRendered("price_sell", drawLine(svg, series, "price_sell", price, priceRange, timeDomain, "chart-line price-sell-line"));
  markRendered("load_kw", drawLine(svg, series, "load_kw", inputs, inputRange, timeDomain, "chart-line load-line"));
  markRendered("pv_kw", drawArea(svg, series, "pv_kw", inputs, inputRange, timeDomain, "pv-area"));
  markRendered("pv_kw", drawLine(svg, series, "pv_kw", inputs, inputRange, timeDomain, "chart-line pv-line"));
  if (mpcMode) {
    markRendered("net_battery_kw", drawLine(svg, series, "net_battery_kw", battery, batteryRange, timeDomain, "chart-line net-battery-line"));
    markRendered("charge_kw", drawSignedBars(svg, series, "charge_kw", battery, batteryRange, timeDomain, "chart-bar charge-bar"));
    markRendered("discharge_kw", drawSignedBars(svg, series, "discharge_plot_kw", battery, batteryRange, timeDomain, "chart-bar discharge-bar"));
    markRendered("soc", drawLine(svg, series, "soc", soc, socRange, timeDomain, "chart-line soc-line"));
    markRendered("after_import_kw", drawLine(svg, series, "after_import_kw", grid, gridRange, timeDomain, "chart-line grid-import-actual-line"));
    markRendered("grid_export_kw", drawLine(svg, series, "grid_export_kw", grid, gridRange, timeDomain, "chart-line grid-export-line"));
    markRendered("step_cost", drawArea(svg, series, "step_cost", grid, gridRange, timeDomain, "step-cost-area"));
  }
  renderChartLegend(
    legendContainer,
    chartLegendKeysForMode(mpcMode).filter((key) => renderedKeys.has(key))
  );
  const interactionPanel = mpcMode ? grid : inputs;
  const interactionRange = mpcMode ? gridRange : inputRange;
  drawChartInteraction(
    svg,
    series,
    { left, right, top: price.top, bottom: panels.interactionBottom },
    interactionPanel,
    interactionRange,
    timeDomain,
    price.unit,
    chartData?.weather_series,
    { mpcMode }
  );
}

function chartHasMpcResults(chartData = {}) {
  if (chartData?.mpc_computed === true || chartData?.chart_mode === "mpc_result") return true;
  if (chartData?.mpc_computed === false || chartData?.chart_mode === "forecast_preview") return false;
  return normalizeChartSeries(chartData?.series).some((point) =>
    ["after_import_kw", "grid_export_kw", "charge_kw", "discharge_kw", "net_battery_kw", "step_cost"].some(
      (key) => finiteNumber(point[key]) !== null
    )
  );
}

function chartHeightForMode(isMini, mpcMode) {
  if (mpcMode) return isMini ? 700 : 1020;
  return isMini ? 480 : 600;
}

function chartLegendKeysForMode(mpcMode) {
  const previewKeys = ["price_buy", "price_sell", "load_kw", "pv_kw"];
  if (!mpcMode) return previewKeys;
  return [
    ...previewKeys,
    "net_battery_kw",
    "charge_kw",
    "discharge_kw",
    "soc",
    "after_import_kw",
    "grid_export_kw",
    "step_cost",
  ];
}

function updateChartSectionTabs(panels) {
  if (!chartView.sectionTabs) return;
  const labels = [
    panels.price?.label && "Electricity Price",
    panels.inputs?.label && "Forecast Inputs",
    panels.battery?.label && "Battery Power",
    panels.soc?.label && "State of Charge",
    panels.grid?.label && "Grid Interaction",
  ].filter(Boolean);
  chartView.sectionTabs.replaceChildren(
    ...labels.map((label, index) => {
      const item = document.createElement("span");
      if (index === 0) item.id = "priceUnitLabel";
      item.textContent = index === 0 ? `Price ${panels.price.unit}` : label;
      return item;
    })
  );
  chartView.priceUnitLabel = chartView.sectionTabs.querySelector("#priceUnitLabel");
}

function professionalChartPanels(isMini, left, right, priceUnit, mpcMode = true) {
  if (!mpcMode) {
    if (isMini) {
      return {
        price: { left, right, top: 30, bottom: 190, label: "Electricity Price", unit: priceUnit },
        inputs: { left, right, top: 250, bottom: 410, label: "Forecast: Load & PV", unit: "kW" },
        axisY: 450,
        interactionBottom: 410,
      };
    }
    return {
      price: { left, right, top: 48, bottom: 250, label: "Electricity Price", unit: priceUnit },
      inputs: { left, right, top: 310, bottom: 512, label: "Forecast: Load & PV", unit: "kW" },
      axisY: 560,
      interactionBottom: 512,
    };
  }
  // 所有子图等高等宽 — 论文级布局
  if (isMini) {
    const H = 112; const G = 14; // 每个子图高度112px, 间距14px
    return {
      price:  { left, right, top: 30, bottom: 30 + H, label: "Electricity Price", unit: priceUnit },
      inputs: { left, right, top: 30 + H + G, bottom: 30 + H + G + H, label: "Forecast: Load & PV", unit: "kW" },
      battery:{ left, right, top: 30 + 2*(H+G), bottom: 30 + 2*(H+G) + H, label: "Battery Power", unit: "kW" },
      soc:    { left, right, top: 30 + 3*(H+G), bottom: 30 + 3*(H+G) + H, label: "State of Charge", unit: "SOC" },
      grid:   { left, right, top: 30 + 4*(H+G), bottom: 30 + 4*(H+G) + H, label: "Grid Import & Cost", unit: "kW" },
      axisY: 30 + 5*(H+G) + 8,
      interactionBottom: 30 + 4*(H+G) + H,
    };
  }
  const H = 160; const G = 20; // 每个子图高度160px, 间距20px
  return {
    price:  { left, right, top: 48, bottom: 48 + H, label: "Electricity Price", unit: priceUnit },
    inputs: { left, right, top: 48 + H + G, bottom: 48 + H + G + H, label: "Forecast: Load & PV", unit: "kW" },
    battery:{ left, right, top: 48 + 2*(H+G), bottom: 48 + 2*(H+G) + H, label: "Battery Power", unit: "kW" },
    soc:    { left, right, top: 48 + 3*(H+G), bottom: 48 + 3*(H+G) + H, label: "State of Charge", unit: "SOC" },
    grid:   { left, right, top: 48 + 4*(H+G), bottom: 48 + 4*(H+G) + H, label: "Grid Import & Cost", unit: "kW" },
    axisY: 48 + 5*(H+G) + 12,
    interactionBottom: 48 + 4*(H+G) + H,
  };
}

function chartStepHours(series, chartData = {}) {
  const fromResolution = Number(chartData?.resolution_seconds);
  if (Number.isFinite(fromResolution) && fromResolution > 0) return fromResolution / 3600;
  const points = series
    .map((point) => Number(point._timeMs))
    .filter(Number.isFinite)
    .sort((a, b) => a - b);
  const gaps = [];
  for (let index = 1; index < points.length; index += 1) {
    const gap = points[index] - points[index - 1];
    if (gap > 0) gaps.push(gap);
  }
  if (gaps.length) return Math.min(...gaps) / 3600000;
  return 0.25;
}

function enrichChartPoint(point, stepHours, mpcMode = true) {
  const load = finiteNumber(point.load_kw) ?? 0;
  const pv = finiteNumber(point.pv_kw) ?? 0;
  const baseline = finiteNumber(point.baseline_import_kw) ?? Math.max(load - pv, 0);
  const after = finiteNumber(point.after_import_kw);
  const price = finiteNumber(point.price_buy);
  const sellPrice = finiteNumber(point.price_sell);
  const exportPower = finiteNumber(point.grid_export_kw) ?? 0;
  const charge = finiteNumber(point.charge_kw) ?? 0;
  const discharge = finiteNumber(point.discharge_kw) ?? 0;
  point.grid_export_kw = mpcMode ? exportPower : null;
  point.charge_kw = mpcMode ? charge || null : null;
  point.discharge_kw = mpcMode ? discharge || null : null;
  point.discharge_plot_kw = mpcMode && discharge ? -discharge : null;
  point.net_battery_kw = mpcMode ? finiteNumber(point.net_battery_kw) ?? (charge || discharge ? charge - discharge : null) : null;
  point.step_cost = mpcMode ? finiteNumber(point.step_cost) : null;
  if (mpcMode && point.step_cost === null && Number.isFinite(price)) {
    point.step_cost = ((after ?? baseline) * price - exportPower * (sellPrice ?? 0)) * stepHours;
  }
}

function renderChartEmpty(svg, message, options = {}) {
  if (!svg) return;
  renderChartLegend(options.legendContainer || chartLegendContainerForSvg(svg), []);
  const width = svg.id === "largeChart" ? 1400 : 640;
  const height = svg.id === "largeChart" ? 1020 : 700;
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.replaceChildren(svgElement("text", { x: width / 2, y: height / 2, "text-anchor": "middle", class: "chart-empty-label" }, message));
}

function normalizeChartSeries(rawSeries) {
  if (!Array.isArray(rawSeries)) return [];
  return rawSeries
    .map((point) => {
      const load = finiteNumber(point.load_kw);
      const pv = finiteNumber(point.pv_kw);
      const baseline = finiteNumber(point.baseline_import_kw);
      return {
        time: point.time,
        load_kw: load,
        pv_kw: pv,
        baseline_import_kw: baseline ?? Math.max((load ?? 0) - (pv ?? 0), 0),
        after_import_kw: finiteNumber(point.after_import_kw),
        grid_export_kw: finiteNumber(point.grid_export_kw),
        grid_net_kw: finiteNumber(point.grid_net_kw),
        charge_kw: finiteNumber(point.charge_kw),
        discharge_kw: finiteNumber(point.discharge_kw),
        net_battery_kw: finiteNumber(point.net_battery_kw),
        step_cost: finiteNumber(point.step_cost),
        soc: normalizeSoc(point.soc),
        price_buy: finiteNumber(point.price_buy),
        price_sell: finiteNumber(point.price_sell),
        confidence: chartMetaObject(point.confidence),
        sources: chartMetaObject(point.sources),
        methods: chartMetaObject(point.methods),
        is_predicted: chartMetaObject(point.is_predicted),
        _timeMs: parseChartTime(point.time),
      };
    })
    .filter((point) => point.time);
}

function chartMetaObject(value) {
  return value && typeof value === "object" && !Array.isArray(value) ? value : {};
}

function normalizeChartDataCurrency(chartData = {}) {
  const sourceCurrency = chartSourceCurrency(chartData);
  const series = Array.isArray(chartData.series)
    ? chartData.series.map((point) => ({
        ...point,
        price_buy: convertCurrencyValue(point.price_buy, sourceCurrency),
        price_sell: convertCurrencyValue(point.price_sell, sourceCurrency),
      }))
    : [];
  return {
    ...chartData,
    currency: DISPLAY_CURRENCY,
    cost_unit: DISPLAY_CURRENCY,
    price_unit: DISPLAY_PRICE_UNIT,
    series,
  };
}

function chartSourceCurrency(payload = {}) {
  return normalizeRawCurrency(payload.currency || payload.cost_unit || payload.audit_context?.currency || payload.price_unit);
}

function convertCurrencyValue(value, sourceCurrency) {
  if (value === null || value === undefined || value === "") return value;
  const number = Number(value);
  if (!Number.isFinite(number)) return value;
  return number;
}

function normalizeMoneyMetrics(metrics = {}, sourceCurrency = DISPLAY_CURRENCY) {
  if (!metrics || typeof metrics !== "object") return {};
  const moneyFields = [
    "estimated_savings",
    "energy_savings",
    "demand_savings",
    "mpc_degradation_cost",
    "demand_savings_monthly_equivalent",
    "baseline_energy_cost",
    "mpc_energy_cost",
    "baseline_demand_cost_prorated",
    "mpc_demand_cost_prorated",
    "demand_charge_rate_per_kw_month",
    "baseline_total_cost",
    "mpc_total_cost",
  ];
  const converted = { ...metrics };
  moneyFields.forEach((field) => {
    if (converted[field] !== null && converted[field] !== undefined) {
      converted[field] = convertCurrencyValue(converted[field], sourceCurrency);
    }
  });
  return converted;
}

function normalizeSoc(value) {
  const number = finiteNumber(value);
  if (number === null) return null;
  return number > 1 ? number / 100 : number;
}

function finiteNumber(value) {
  if (value === null || value === undefined || value === "") return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

function chartRange(series, keys, extraValue = null, fallbackMax = 1, fixed = null, options = {}) {
  if (fixed) return fixed;
  const values = [];
  series.forEach((point) => {
    keys.forEach((key) => {
      const value = Number(point[key]);
      if (Number.isFinite(value)) values.push(value);
    });
  });
  const extra = Number(extraValue);
  if (Number.isFinite(extra)) values.push(extra);
  if (!values.length) return { min: 0, max: fallbackMax };
  const min = Math.min(0, ...values);
  const max = Math.max(...values, fallbackMax);
  const padding = Math.max((max - min) * 0.12, fallbackMax * 0.05);
  const zoom = Math.max(1, Math.min(6, Number(options.zoom) || 1));
  const paddedMax = max + padding;
  return { min, max: zoom > 1 ? Math.max(fallbackMax, paddedMax / zoom) : paddedMax };
}

function chartTimeDomain(series, chartData) {
  const timeValues = series.map((point) => point._timeMs).filter(Number.isFinite);
  if (!timeValues.length) return { startMs: 0, endMs: Math.max(1, series.length - 1), useTime: false };
  const firstRecordMs = Math.min(...timeValues);
  const lastRecordMs = Math.max(...timeValues);
  const generatedMs = parseChartTime(chartData?.generated_at);
  const endMs = parseChartTime(chartData?.horizon_end_time);
  let startMs = firstRecordMs;
  if (Number.isFinite(generatedMs) && generatedMs < firstRecordMs) startMs = generatedMs;
  let finalMs = lastRecordMs;
  if (Number.isFinite(endMs) && endMs >= startMs) finalMs = Math.max(finalMs, endMs);
  if (finalMs <= startMs) finalMs = startMs + 60 * 1000;
  const totalHours = (finalMs - startMs) / 3600000;
  return { startMs, endMs: finalMs, useTime: true, totalHours };
}

function parseChartTime(value) {
  if (!value) return NaN;
  const time = new Date(value).getTime();
  return Number.isFinite(time) ? time : NaN;
}

function drawPanel(svg, bounds, range, ticks, subplotLabel = "") {
  // 面板背景 (交替浅色底)
  const bgIndex = parseInt(subplotLabel?.replace(/[^0-9]/g, "")) || 0;
  if (bgIndex > 0 && bgIndex % 2 === 0) {
    svg.appendChild(svgElement("rect", {
      x: bounds.left, y: bounds.top,
      width: bounds.right - bounds.left,
      height: bounds.bottom - bounds.top,
      class: "chart-panel-bg",
    }));
  }

  // Y轴标签 (左侧竖排)
  const labelY = (bounds.top + bounds.bottom) / 2;
  const yTitleX = bounds.left - 44;
  const titleText = svgElement("text", {
    x: yTitleX, y: labelY,
    class: "chart-y-axis-title",
    "text-anchor": "middle",
    transform: `rotate(-90, ${yTitleX}, ${labelY})`,
  }, bounds.unit);
  svg.appendChild(titleText);

  // 子图标注 (a)-(e) 左上角 — 白底圆角标签
  if (subplotLabel) {
    const labelW = 28; const labelH = 18;
    svg.appendChild(svgElement("rect", {
      x: bounds.left + 2, y: bounds.top + 2,
      width: labelW, height: labelH, rx: 4,
      class: "chart-subplot-badge",
    }));
    appendText(svg, bounds.left + 2 + labelW / 2, bounds.top + 2 + labelH / 2 + 1, subplotLabel, "chart-subplot-label", "middle");
  }

  // 水平网格线
  const majorTicks = ticks;
  const minorTicks = ticks * 2;
  for (let i = 0; i <= minorTicks; i += 1) {
    const ratio = minorTicks === 0 ? 0 : i / minorTicks;
    const y = bounds.top + (bounds.bottom - bounds.top) * ratio;
    const isMajor = i % 2 === 0;
    svg.appendChild(svgElement("line", {
      x1: bounds.left, x2: bounds.right, y1: y, y2: y,
      class: isMajor ? "chart-grid-line chart-grid-major" : "chart-grid-line chart-grid-minor",
    }));
  }

  // Y轴刻度值
  for (let i = 0; i <= majorTicks; i += 1) {
    const ratio = majorTicks === 0 ? 0 : i / majorTicks;
    const y = bounds.top + (bounds.bottom - bounds.top) * ratio;
    const value = range.max - (range.max - range.min) * ratio;
    appendText(svg, bounds.left - 6, y + 4, formatAxisNumber(value, bounds.unit), "chart-y-label", "end");
  }

  // 轴线
  svg.appendChild(svgElement("line", { x1: bounds.left, x2: bounds.left, y1: bounds.top, y2: bounds.bottom, class: "chart-axis-line" }));
  svg.appendChild(svgElement("line", { x1: bounds.left, x2: bounds.right, y1: bounds.bottom, y2: bounds.bottom, class: "chart-axis-line" }));
}

function drawTimeAxis(svg, series, axis, compact, timeDomain) {
  const totalHours = timeDomain?.totalHours || 24;
  const tickInterval = totalHours <= 12 ? 2 : totalHours <= 24 ? 3 : 4;
  const majorTickCount = Math.floor(totalHours / tickInterval) + 1;

  const panels = axis.panels;
  const panelBottom = panels ? Math.max(...Object.values(panels).map(p => p.bottom || 0)) : axis.y;
  const panelTop = panels ? Math.min(...Object.values(panels).map(p => p.top || 999)) : 0;

  // 顶部边框线
  svg.appendChild(svgElement("line", {
    x1: axis.left, x2: axis.right, y1: panelTop, y2: panelTop,
    class: "chart-axis-line",
  }));

  for (let i = 0; i < majorTickCount; i += 1) {
    const ratio = majorTickCount <= 1 ? 0 : i / (majorTickCount - 1);
    const x = axis.left + (axis.right - axis.left) * ratio;
    const anchor = i === 0 ? "start" : i === majorTickCount - 1 ? "end" : "middle";
    let label = "--";
    if (timeDomain?.useTime) {
      const value = timeDomain.startMs + (timeDomain.endMs - timeDomain.startMs) * ratio;
      label = formatAxisTime(value, i === majorTickCount - 1);
    } else {
      const index = Math.min(series.length - 1, Math.round((series.length - 1) * ratio));
      label = formatAxisTime(series[index]?.time, i === majorTickCount - 1);
    }

    // 竖线 (贯穿所有子图)
    svg.appendChild(svgElement("line", {
      x1: x, x2: x, y1: panelTop, y2: panelBottom,
      class: "chart-grid-line chart-grid-vmajor",
    }));

    // X轴刻度标记
    svg.appendChild(svgElement("line", {
      x1: x, x2: x, y1: panelBottom, y2: panelBottom + 6,
      class: "chart-axis-line",
    }));
    appendText(svg, x, panelBottom + 18, label, "chart-x-label", anchor);
  }

  // X轴标签
  const xLabelY = panelBottom + 36;
  appendText(svg, (axis.left + axis.right) / 2, xLabelY, "Time (HH:MM)", "chart-x-axis-title", "middle");
}

function drawLine(svg, series, key, bounds, range, timeDomain, className) {
  const points = series
    .map((point, index) => {
      const value = Number(point[key]);
      if (!Number.isFinite(value)) return null;
      return {
        x: xForPoint(point, index, series.length, bounds, timeDomain),
        y: yForValue(value, range.min, range.max, bounds, true),
      };
    })
    .filter(Boolean);
  if (points.length === 1) {
    const seriesClass = className.split(" ").filter((item) => item !== "chart-line").join(" ");
    svg.appendChild(svgElement("circle", { cx: points[0].x, cy: points[0].y, r: 4, class: `chart-single-point ${seriesClass}` }));
    return true;
  }
  if (points.length < 2) return false;
  svg.appendChild(svgElement("path", { d: `M${points.map((point) => `${point.x} ${point.y}`).join(" L")}`, class: className }));
  return true;
}

function drawArea(svg, series, key, bounds, range, timeDomain, className) {
  const baselineY = yForValue(0, range.min, range.max, bounds, true);
  const points = series
    .map((point, index) => {
      const value = Number(point[key]);
      if (!Number.isFinite(value)) return null;
      return {
        x: xForPoint(point, index, series.length, bounds, timeDomain),
        y: yForValue(value, range.min, range.max, bounds, true),
      };
    })
    .filter(Boolean);
  if (points.length < 2) return false;
  const d = [
    `M${points[0].x} ${baselineY}`,
    `L${points.map((point) => `${point.x} ${point.y}`).join(" L")}`,
    `L${points[points.length - 1].x} ${baselineY}`,
    "Z",
  ].join(" ");
  svg.appendChild(svgElement("path", { d, class: className }));
  return true;
}

function drawSignedBars(svg, series, key, bounds, range, timeDomain, className) {
  const values = series
    .map((point, index) => ({
      value: Number(point[key]),
      x: xForPoint(point, index, series.length, bounds, timeDomain),
    }))
    .filter((point) => Number.isFinite(point.value) && Math.abs(point.value) > 0.0001);
  if (!values.length) return false;
  const zeroY = yForValue(0, range.min, range.max, bounds, true);
  const chartWidth = Math.max(1, bounds.right - bounds.left);
  const inferredWidth = series.length > 1 ? chartWidth / Math.max(series.length - 1, 1) : chartWidth;
  const barWidth = Math.max(2, Math.min(12, inferredWidth * 0.56));
  values.forEach((point) => {
    const y = yForValue(point.value, range.min, range.max, bounds, true);
    const rectY = Math.min(y, zeroY);
    const height = Math.max(1, Math.abs(zeroY - y));
    svg.appendChild(svgElement("rect", {
      x: point.x - barWidth / 2,
      y: rectY,
      width: barWidth,
      height,
      rx: 1.5,
      class: className,
    }));
  });
  return true;
}

function drawTargetEnd(svg, value, bounds, timeDomain, compact) {
  const endMs = parseChartTime(value);
  if (!timeDomain?.useTime || !Number.isFinite(endMs) || endMs < timeDomain.startMs || endMs > timeDomain.endMs) return false;
  const x = xForTime(endMs, bounds, timeDomain);
  svg.appendChild(svgElement("line", { x1: x, x2: x, y1: bounds.top, y2: bounds.bottom, class: "chart-deadline-line" }));
  const anchor = x > bounds.right - (compact ? 42 : 76) ? "end" : "start";
  appendChartPillLabel(
    svg,
    anchor === "end" ? x - 5 : x + 5,
    bounds.top + 13,
    compact ? "End" : "Target end",
    "chart-deadline-label",
    anchor,
    { minX: bounds.left + 4, maxX: bounds.right - 4 }
  );
  return true;
}

function drawZeroLine(svg, bounds, range, className = "chart-zero-line") {
  if (!range || range.min >= 0 || range.max <= 0) return false;
  const y = yForValue(0, range.min, range.max, bounds, true);
  svg.appendChild(svgElement("line", {
    x1: bounds.left,
    x2: bounds.right,
    y1: y,
    y2: y,
    class: className,
  }));
  return true;
}

function drawZeroPriceLine(svg, bounds, range) {
  if (!range || range.min >= 0 || range.max <= 0) return false;
  const y = yForValue(0, range.min, range.max, bounds, true);
  svg.appendChild(svgElement("line", {
    x1: bounds.left,
    x2: bounds.right,
    y1: y,
    y2: y,
    class: "price-zero-line",
  }));
  appendText(svg, bounds.right - 4, y - 4, "0", "chart-zero-label", "end");
  return true;
}

function drawNegativePriceBands(svg, series, bounds, timeDomain) {
  if (!timeDomain?.useTime || !Array.isArray(series) || !series.length) return false;
  const points = series
    .map((point) => ({
      timeMs: Number(point._timeMs),
      negative: Number(point.price_buy) < 0,
    }))
    .filter((point) => Number.isFinite(point.timeMs));
  if (!points.some((point) => point.negative)) return false;
  const stepMs = chartSeriesStepMs(points);
  let rendered = false;
  points.forEach((point) => {
    if (!point.negative) return;
    const startMs = Math.max(timeDomain.startMs, point.timeMs);
    const endMs = Math.min(timeDomain.endMs, point.timeMs + stepMs);
    if (endMs <= startMs) return;
    const x1 = xForTime(startMs, bounds, timeDomain);
    const x2 = xForTime(endMs, bounds, timeDomain);
    svg.appendChild(svgElement("rect", {
      x: x1,
      y: bounds.top,
      width: Math.max(2, x2 - x1),
      height: bounds.bottom - bounds.top,
      class: "negative-price-band",
    }));
    rendered = true;
  });
  return rendered;
}

function chartSeriesStepMs(points) {
  const sorted = points.map((item) => item.timeMs).sort((a, b) => a - b);
  const gaps = [];
  for (let index = 1; index < sorted.length; index += 1) {
    const gap = sorted[index] - sorted[index - 1];
    if (gap > 0) gaps.push(gap);
  }
  return gaps.length ? Math.min(...gaps) : 15 * 60 * 1000;
}

function drawWeatherTimeline(svg, rawSeries, axis, timeDomain, compact) {
  if (!timeDomain?.useTime || !Array.isArray(rawSeries) || !rawSeries.length) return false;
  const points = rawSeries
    .map((item) => ({
      timeMs: parseChartTime(item.time),
      riskType: weatherRiskType(item),
    }))
    .filter((item) => Number.isFinite(item.timeMs) && item.riskType)
    .sort((a, b) => a.timeMs - b.timeMs);
  if (!points.length) return false;

  const stepMs = weatherStepMs(points);
  const height = compact ? 3 : 5;
  const y = axis.y - height / 2;
  const segments = [];
  points.forEach((point) => {
    const startMs = Math.max(timeDomain.startMs, point.timeMs);
    const endMs = Math.min(timeDomain.endMs, point.timeMs + stepMs);
    if (endMs <= startMs) return;
    const previous = segments[segments.length - 1];
    if (previous && previous.riskType === point.riskType && startMs <= previous.endMs + 1) {
      previous.endMs = Math.max(previous.endMs, endMs);
      return;
    }
    segments.push({ startMs, endMs, riskType: point.riskType });
  });
  let rendered = false;
  segments.forEach((segment) => {
    const x1 = xForTime(segment.startMs, axis, timeDomain);
    const x2 = xForTime(segment.endMs, axis, timeDomain);
    svg.appendChild(svgElement("rect", {
      x: x1,
      y,
      width: Math.max(2, x2 - x1),
      height,
      rx: compact ? 2 : 3,
      class: `weather-band weather-${segment.riskType}`,
    }));
    rendered = true;
  });
  return rendered;
}

function weatherRiskType(item) {
  const direct = String(item?.risk_type || "").trim();
  if (direct && direct !== "null" && direct !== "undefined") return direct.replace(/_/g, "-");
  const precip = finiteNumber(item?.precip_mm) ?? 0;
  const cloud = finiteNumber(item?.cloud_cover_pct);
  const wind = finiteNumber(item?.wind_speed_m_s);
  if (precip >= 3) return "heavy-rain";
  if (precip >= 0.5) return "rain";
  if (wind !== null && wind >= 15) return "wind";
  if (cloud !== null && cloud >= 85) return "high-cloud";
  return "";
}

function weatherStepMs(points) {
  const sorted = points.map((item) => item.timeMs).sort((a, b) => a - b);
  const gaps = [];
  for (let index = 1; index < sorted.length; index += 1) {
    const gap = sorted[index] - sorted[index - 1];
    if (gap > 0) gaps.push(gap);
  }
  return gaps.length ? Math.min(...gaps) : 15 * 60 * 1000;
}

function drawLimit(svg, value, bounds, range) {
  const number = Number(value);
  if (!Number.isFinite(number)) return false;
  if (number > range.max) {
    return false;
  }
  if (number < range.min) {
    return false;
  }
  const y = yForValue(number, range.min, range.max, bounds);
  svg.appendChild(svgElement("line", { x1: bounds.left, x2: bounds.right, y1: y, y2: y, class: "limit-line" }));
  appendChartPillLabel(
    svg,
    bounds.right - 5,
    Math.max(bounds.top + 13, y - 12),
    `Cap ${formatAxisNumber(number, "kW")}`,
    "chart-limit-label",
    "end",
    { minX: bounds.left + 4, maxX: bounds.right - 4 }
  );
  return true;
}

function drawChartInteraction(
  svg,
  series,
  overlayBounds,
  powerBounds,
  powerRange,
  timeDomain,
  priceUnit = DISPLAY_PRICE_UNIT,
  weatherSeries = [],
  options = {}
) {
  const mpcMode = options.mpcMode !== false;
  const cursor = svgElement("line", {
    x1: overlayBounds.left,
    x2: overlayBounds.left,
    y1: overlayBounds.top,
    y2: overlayBounds.bottom,
    class: "chart-cursor",
    hidden: "true",
  });
  const marker = svgElement("circle", { cx: overlayBounds.left, cy: overlayBounds.top, r: 4, class: "chart-marker", hidden: "true" });
  const tooltip = svgElement("g", { class: "chart-tooltip", hidden: "true" });
  const tooltipHeight = mpcMode ? 146 : 98;
  tooltip.appendChild(svgElement("rect", { x: 0, y: 0, width: 318, height: tooltipHeight, rx: 6, class: "chart-tooltip-box" }));
  const tooltipLines = [0, 1, 2, 3, 4, 5, 6, 7].map((line) => {
    const text = svgElement("text", { x: 10, y: 18 + line * 16, class: line === 0 ? "chart-tooltip-title" : "chart-tooltip-text" });
    tooltip.appendChild(text);
    return text;
  });
  const overlay = svgElement("rect", {
    x: overlayBounds.left,
    y: overlayBounds.top,
    width: overlayBounds.right - overlayBounds.left,
    height: overlayBounds.bottom - overlayBounds.top,
    class: "chart-overlay",
  });

  overlay.addEventListener("mousemove", (event) => {
    const point = svg.createSVGPoint();
    point.x = event.clientX;
    point.y = event.clientY;
    const cursorPoint = point.matrixTransform(svg.getScreenCTM().inverse());
    const ratio = Math.max(0, Math.min(1, (cursorPoint.x - overlayBounds.left) / (overlayBounds.right - overlayBounds.left)));
    const index = closestSeriesIndex(series, ratio, timeDomain);
    const item = series[index];
    const x = xForPoint(item, index, series.length, powerBounds, timeDomain);
    const markerValue = mpcMode ? item.after_import_kw ?? item.baseline_import_kw : Math.max(finiteNumber(item.pv_kw) ?? 0, finiteNumber(item.load_kw) ?? 0);
    const y = yForValue(markerValue, powerRange.min, powerRange.max, powerBounds, true);
    cursor.setAttribute("x1", x);
    cursor.setAttribute("x2", x);
    marker.setAttribute("cx", x);
    marker.setAttribute("cy", y);
    cursor.hidden = false;
    marker.hidden = false;

    const tooltipX = Math.min(x + 12, overlayBounds.right - 324);
    const tooltipY = Math.max(overlayBounds.top + 6, y - (mpcMode ? 88 : 58));
    tooltip.setAttribute("transform", `translate(${tooltipX} ${tooltipY})`);
    tooltipLines[0].textContent = formatDateTime(item.time);
    tooltipLines[1].textContent = `Load ${formatChartKw(item.load_kw)} / PV ${formatChartKw(item.pv_kw)}`;
    tooltipLines[2].textContent = `Buy ${formatChartPrice(item.price_buy, priceUnit)} / Sell ${formatChartPrice(item.price_sell, priceUnit)}${Number(item.price_buy) < 0 ? " / negative price" : ""}`;
    if (mpcMode) {
      tooltipLines[3].textContent = `Battery net ${formatChartKw(item.net_battery_kw)} / charge ${formatChartKw(item.charge_kw)}`;
      tooltipLines[4].textContent = `Discharge ${formatChartKw(item.discharge_kw)} / SoC ${formatChartSoc(item.soc)}`;
      tooltipLines[5].textContent = `Grid import ${formatChartKw(item.after_import_kw)} / export ${formatChartKw(item.grid_export_kw)}`;
      tooltipLines[6].textContent = `Step cost ${formatChartMoneyValue(item.step_cost)}`;
      tooltipLines[7].textContent = `${weatherTooltipText(weatherForTime(weatherSeries, item._timeMs))} / ${chartSourceTooltipText(item).replace(/^Source /, "")}`;
    } else {
      tooltipLines[3].textContent = `${weatherTooltipText(weatherForTime(weatherSeries, item._timeMs))} / ${chartSourceTooltipText(item).replace(/^Source /, "")}`;
      tooltipLines.slice(4).forEach((line) => {
        line.textContent = "";
      });
    }
    tooltip.hidden = false;
  });
  overlay.addEventListener("mouseleave", () => {
    cursor.hidden = true;
    marker.hidden = true;
    tooltip.hidden = true;
  });

  svg.append(cursor, marker, tooltip, overlay);
}

function chartSourceTooltipText(item = {}) {
  const sources = chartMetaObject(item.sources);
  const methods = chartMetaObject(item.methods);
  const predicted = chartMetaObject(item.is_predicted);
  const parts = [
    chartSourcePart("Price", sources.price, methods.price, predicted.price),
    chartSourcePart("PV", sources.pv, methods.pv, predicted.pv),
  ].filter(Boolean);
  return parts.length ? `Source ${parts.join(" / ")}` : "Source --";
}

function chartSourcePart(label, source, method, predicted) {
  const sourceText = chartSourceName(source, method);
  if (!sourceText) return "";
  const stateText = predicted === true ? "pred" : predicted === false ? "real" : "";
  return `${label} ${sourceText}${stateText ? ` ${stateText}` : ""}`;
}

function chartSourceName(source, method) {
  const key = String(source || method || "").trim().toLowerCase();
  if (!key) return "";
  const labels = {
    entsoe_published: "ENTSO-E",
    entsoe_history_prediction: "history",
    pv_physical_history_blend: "Open-Meteo+history",
    open_meteo_physical: "Open-Meteo",
    load_proxy_profile: "load profile",
    load_history: "load history",
    tariff_forecast: "tariff forecast",
    published_day_ahead_price: "day-ahead",
    same_slot_recent_median_scaled: "history",
    open_meteo_physical_blended_with_historical_profile: "Open-Meteo+history",
    irradiance_temperature_physical_model: "Open-Meteo",
  };
  return labels[key] || key.replace(/_/g, " ");
}

function weatherForTime(weatherSeries, timeMs) {
  if (!Array.isArray(weatherSeries) || !Number.isFinite(timeMs)) return null;
  let closest = null;
  let closestDistance = Infinity;
  weatherSeries.forEach((item) => {
    const pointMs = parseChartTime(item?.time);
    if (!Number.isFinite(pointMs)) return;
    const distance = Math.abs(pointMs - timeMs);
    if (distance < closestDistance) {
      closest = item;
      closestDistance = distance;
    }
  });
  return closestDistance <= 45 * 60 * 1000 ? closest : null;
}

function weatherTooltipText(item) {
  if (!item) return "Weather --";
  const riskType = weatherRiskType(item);
  const rain = finiteNumber(item.precip_mm);
  const cloud = finiteNumber(item.cloud_cover_pct);
  const parts = [];
  if (riskType) parts.push(weatherRiskText(riskType));
  if (rain !== null) parts.push(`rain ${roundForDisplay(rain)} mm`);
  if (cloud !== null) parts.push(`cloud ${roundForDisplay(cloud)}%`);
  return `Weather ${parts.length ? parts.join(", ") : "normal"}`;
}

function weatherRiskText(value) {
  const key = String(value || "").replace(/_/g, "-");
  return {
    rain: "rain",
    "heavy-rain": "heavy rain",
    wind: "wind",
    "high-cloud": "high cloud",
    "mixed-weather": "mixed risk",
  }[key] || key || "normal";
}

function closestSeriesIndex(series, ratio, timeDomain) {
  if (!timeDomain?.useTime) return Math.min(series.length - 1, Math.round(ratio * (series.length - 1)));
  const targetMs = timeDomain.startMs + (timeDomain.endMs - timeDomain.startMs) * ratio;
  let closestIndex = 0;
  let closestDistance = Infinity;
  series.forEach((point, index) => {
    const timeMs = Number(point._timeMs);
    const distance = Number.isFinite(timeMs) ? Math.abs(timeMs - targetMs) : Math.abs(index - ratio * (series.length - 1));
    if (distance < closestDistance) {
      closestDistance = distance;
      closestIndex = index;
    }
  });
  return closestIndex;
}

function xForPoint(point, index, length, bounds, timeDomain) {
  if (timeDomain?.useTime && Number.isFinite(point?._timeMs)) return xForTime(point._timeMs, bounds, timeDomain);
  return xForIndex(index, length, bounds);
}

function xForTime(value, bounds, timeDomain) {
  const span = Math.max(timeDomain.endMs - timeDomain.startMs, 1);
  const ratio = Math.max(0, Math.min(1, (value - timeDomain.startMs) / span));
  return roundForDisplay(bounds.left + (bounds.right - bounds.left) * ratio);
}

function xForIndex(index, length, bounds) {
  if (length <= 1) return bounds.left;
  return roundForDisplay(bounds.left + ((bounds.right - bounds.left) * index) / (length - 1));
}

function yForValue(value, min, max, bounds, clamp = false) {
  const range = Math.max(max - min, 0.0001);
  const ratio = clamp ? Math.max(0, Math.min(1, (value - min) / range)) : (value - min) / range;
  return roundForDisplay(bounds.bottom - ratio * (bounds.bottom - bounds.top));
}

function appendText(svg, x, y, value, className, anchor = "start", extraAttrs = {}) {
  svg.appendChild(svgElement("text", { x, y, class: className, "text-anchor": anchor, ...extraAttrs }, value));
}

function appendChartPillLabel(svg, x, centerY, value, className, anchor = "start", options = {}) {
  const text = String(value || "");
  const paddingX = 7;
  const height = 18;
  const width = Math.max(Number(options.minWidth) || 34, text.length * (Number(options.charWidth) || 6.3) + paddingX * 2);
  let rectX = anchor === "end" ? x - width : anchor === "middle" ? x - width / 2 : x;
  const minX = Number(options.minX);
  const maxX = Number(options.maxX);
  if (Number.isFinite(minX) || Number.isFinite(maxX)) {
    const lower = Number.isFinite(minX) ? minX : rectX;
    const upper = Number.isFinite(maxX) ? maxX - width : rectX;
    rectX = Math.max(lower, Math.min(rectX, Math.max(lower, upper)));
  }
  const rectY = centerY - height / 2;
  const group = svgElement("g", { class: `chart-label-pill ${className}-pill` });
  group.appendChild(svgElement("rect", { x: rectX, y: rectY, width, height, rx: 4 }));
  group.appendChild(svgElement("text", { x: rectX + width / 2, y: centerY + 4, class: className, "text-anchor": "middle" }, text));
  svg.appendChild(group);
}

function svgElement(name, attrs = {}, text = null) {
  const element = document.createElementNS("http://www.w3.org/2000/svg", name);
  Object.entries(attrs).forEach(([key, value]) => {
    if (value !== null && value !== undefined) element.setAttribute(key, String(value));
  });
  if (text !== null && text !== undefined) element.textContent = String(text);
  return element;
}

function formatAxisNumber(value, unit) {
  if (unit === "%") return `${roundForDisplay(value * 100)}`;
  if (String(unit || "").includes("/kWh")) return `${roundForDisplay(value)}`;
  if (unit === "kW") return formatPowerNumber(value);
  return `${roundForDisplay(value)}`;
}

function formatChartKw(value) {
  return Number.isFinite(Number(value)) ? `${formatPowerNumber(value)} kW` : "--";
}

function formatChartAbsKw(value) {
  return Number.isFinite(Number(value)) ? `${formatPowerNumber(Math.abs(Number(value)))} kW` : "--";
}

function formatChartSoc(value) {
  return Number.isFinite(Number(value)) ? `${roundForDisplay(Number(value) * 100)}%` : "--";
}

function formatChartPrice(value, priceUnit = DISPLAY_PRICE_UNIT) {
  return Number.isFinite(Number(value)) ? `${roundForDisplay(value)} ${normalizePriceUnit(priceUnit)}` : "--";
}

function formatChartMoneyValue(value, unit = DISPLAY_CURRENCY) {
  return Number.isFinite(Number(value)) ? `${roundForDisplay(value)} ${normalizeCurrency(unit)}` : "--";
}

function updateForecastMetricsFromProposal(payload) {
  const metrics = payload.impact_metrics || {};
  const risk = payload.risk || {};
  forecastView.peak.textContent = formatKw(metrics.peak_reduction_kw);
  forecastView.cost.textContent = formatMoney(metrics.estimated_savings, payload.cost_unit || payload.currency);
  forecastView.risk.textContent = risk.level ? risk.level[0].toUpperCase() + risk.level.slice(1) : "--";
}

async function applyCurrentProposal() {
  if (!state.proposal) return;
  const approvedCardIds = [...state.approvedReviewCards];
  // 如果没有 review cards，自动批准所有（stub 后端无 cards）
  if (!approvedCardIds.length && reviewCardsForPayload(state.proposal, proposalStrategy(state.proposal)).length) {
    showStatus("Select at least one reviewed configuration card before applying.", "warning");
    return;
  }
  const approvedGroupModes = approvedModesFromCards(approvedCardIds);
  const debugSelected = approvedGroupModes.includes("debug");
  let debugConfirmed = false;
  if (debugSelected) {
    debugConfirmed = window.confirm("Debug Mode is for commissioning/manual testing. Apply the reviewed Debug Run/Stop and phase power controls?");
    if (!debugConfirmed) return;
  }
  setPhase("applying_draft");
  showStatus("Applying reviewed strategy to backend draft and local form...");
  const payload = await requestJson(`/sites/${SITE_ID}/strategy/draft`, {
    method: "PUT",
    body: JSON.stringify({
      proposal_id: state.proposal.proposal_id,
      apply_confirmed: true,
      user_id: USER_ID,
      approved_card_ids: approvedCardIds,
      approved_group_modes: approvedGroupModes,
      debug_confirmed: debugConfirmed,
    }),
  });
  state.draft = payload;
  state.saved = null;
  applyStrategyToForm(payload.draft_strategy || {}, true);
  updateSummary();
  proposalView.status.textContent = "Draft applied";
  proposalView.status.className = "ready";
  showStatus("Reviewed strategy applied to the form. Final save still requires Save strategy.");
  appendMessage("Confirmed. I applied the reviewed strategy to the form only. The strategy is still unsaved.");
  setPhase("draft_applied");
}

function approvedModesFromCards(cardIds = []) {
  const selected = new Set(cardIds);
  const cards = reviewCardsForPayload(state.proposal || {}, proposalStrategy(state.proposal || {}));
  const modes = [];
  cards.forEach((card) => {
    if (!selected.has(card.id)) return;
    const mode = normalizeModeKey(card.groupMode || card.config.optimization_mode);
    if (mode) modes.push(mode);
  });
  return [...new Set(modes)];
}

async function saveCurrentStrategy() {
  if (!isDebugMode()) {
    saveCurrentFormAsSlot({ preserveSavedState: true });
  }
  if (!state.draft || !state.draft.draft_id) {
    state.saved = {
      saved_strategy: getPageFormState(),
      saved_at: new Date().toISOString(),
      source: isDebugMode() ? "manual_debug_strategy" : "manual_time_slot_strategy",
    };
    state.draft = null;
    updateSummary();
    summary.status.textContent = "Applied";
    summary.tag.textContent = "Manual strategy applied";
    showStatus("Manual strategy applied locally. Agent proposals still require confirmation before saving.");
    setPhase("saved");
    return;
  }
  const confirmed = window.confirm("Save the applied draft strategy?");
  if (!confirmed) return;

  setPhase("saving");
  showStatus("Validating draft before save...");
  const proposalId = state.proposal?.proposal_id || state.draft.proposal_id;
  if (proposalId) {
    const validation = await requestJson(`/sites/${SITE_ID}/strategy/validate`, {
      method: "POST",
      body: JSON.stringify({
        proposal_id: proposalId,
        page_form_state: getPageFormState(),
      }),
    });
    if (["fail", "missing_required_inputs"].includes(validation.status)) {
      const issue = validation.errors?.[0] || validation.issues?.[0]?.reason || "Validation failed.";
      showStatus(issue, "error");
      setPhase("draft_applied");
      return;
    }
    if (validation.status === "warning") {
      showStatus("Validation returned warnings; saving with strong user confirmation...", "warning");
    }
  }

  const saved = await requestJson(`/sites/${SITE_ID}/strategy/save`, {
    method: "POST",
    body: JSON.stringify({
      draft_id: state.draft.draft_id,
      strong_confirmation: true,
      user_id: USER_ID,
      page_form_state: getPageFormState(),
    }),
  });
  state.saved = saved;
  summary.status.textContent = "Applied";
  summary.tag.textContent = "Saved strategy";
  showStatus("Strategy saved and audit record written.");
  appendMessage("Saved. The confirmed draft has been persisted by the backend strategy service.");
  setPhase("saved");
}

function applyStrategyToForm(strategy, highlight = true) {
  if (strategy && typeof strategy.mode_strategies === "object" && strategy.mode_strategies !== null) {
    applyModeStrategiesToScopedState(strategy.mode_strategies, strategy.active_mode || strategy.mode, highlight);
    return;
  }
  const hasDebugConfig =
    strategy.debug_mode !== undefined ||
    strategy.debug_operation !== undefined ||
    strategy.phase_a_power_kw !== undefined ||
    strategy.phase_b_power_kw !== undefined ||
    strategy.phase_c_power_kw !== undefined;
  if (strategy.mode !== undefined || hasDebugConfig) {
    const strategyMode = strategy.mode ?? "debug";
    fields.primaryStrategy.value = modeToPrimary(strategyMode);
    fields.secondaryFocus.value = focusToSecondary(strategy.secondary_focus) || secondaryFromMode(strategyMode);
    syncSelectedOptimizationMode(fields.primaryStrategy.value);
    if (highlight) {
      markChanged(fields.primaryStrategy);
      markChanged(fields.secondaryFocus);
    }
  }
  if (isDebugMode()) {
    applyDebugConfigToForm(strategy, highlight);
  }
  setFieldValue(fields.gridImportCap, strategy.grid_import_cap_kw, highlight);
  setFieldValue(maxPowerField, strategy.grid_import_cap_kw, highlight);
  setFieldValue(fields.gridExportCap, strategy.grid_export_cap_kw, highlight);
  setFieldValue(fields.reserveMinimum, strategy.reserve_minimum_pct, highlight);
  setFieldValue(fields.maximumDischarge, strategy.maximum_discharge_pct, highlight);
  setRatioFieldValue(fields.targetTerminalSoc, strategy.target_terminal_soc, highlight);
  if (strategy.global_power_control_target) {
    setRadioValue(globalPowerTargetInputs, strategy.global_power_control_target);
  }
  const globalTargetPower = strategy.global_target_power_kw ?? strategy.grid_import_cap_kw;
  setFieldValue(globalTargetPowerField, globalTargetPower, highlight && isSelfConsumptionMode());
  syncTargetSocRecommendation(strategy.target_terminal_soc_recommendation);

  const window = strategy.control_window || {};
  if (window.start) {
    fields.startTime.value = window.start;
    if (highlight) markChanged(fields.startTime);
  }
  if (window.end) {
    fields.endTime.value = window.end;
    if (highlight) markChanged(fields.endTime);
  }
  applyDays(normalizeDays(window.days || []), highlight);
  const importedSlots = normalizeStrategyTimeSlots(strategy.time_slots, strategy);
  if (importedSlots.length) {
    slotState.slots = importedSlots;
    slotState.nextSlotNumber = nextSlotNumberFromSlots(importedSlots);
    slotState.editingSlotId = importedSlots[0].id;
    writeSlotToForm(importedSlots[0], highlight);
    syncBridgeFieldsFromSlot(importedSlots[0]);
  } else if (highlight && !isDebugMode()) {
    saveCurrentFormAsSlot({ preserveSavedState: true });
  } else if (!isDebugMode()) {
    syncBridgeFieldsFromSlot(readCurrentSlotFromForm());
  }
  applyModeUi();
  renderTimeSlots();
}

function applyModeStrategiesToScopedState(modeStrategies = {}, activeMode = null, highlight = true) {
  Object.entries(modeStrategies).forEach(([mode, strategy]) => {
    if (!strategy || typeof strategy !== "object") return;
    const normalizedMode = normalizeModeKey(mode || strategy.mode);
    if (normalizedMode === "debug") {
      const config = strategy.debug_mode && typeof strategy.debug_mode === "object" ? strategy.debug_mode : {};
      modeScopedState.debug = {
        operation: normalizeDebugOperation(strategy.debug_operation ?? config.operation),
        phase_a_power_kw: numberValue(config.phase_a_power_kw ?? strategy.phase_a_power_kw) ?? 30,
        phase_b_power_kw: numberValue(config.phase_b_power_kw ?? strategy.phase_b_power_kw) ?? 30,
        phase_c_power_kw: numberValue(config.phase_c_power_kw ?? strategy.phase_c_power_kw) ?? 30,
      };
      return;
    }
    const slots = normalizeStrategyTimeSlots(strategy.time_slots, strategy);
    if (normalizedMode === "balanced") {
      modeScopedState.balanced = {
        globalPowerControlTarget: strategy.global_power_control_target || "Peak Shaving Power",
        globalTargetPowerKw: numberValue(strategy.global_target_power_kw ?? strategy.grid_import_cap_kw ?? strategy.grid_export_cap_kw) ?? 80,
        slots,
      };
      return;
    }
    modeScopedState[activeMode || "peak_shaving"] = {
      slots,
    };
  });
  const mode = normalizeModeKey(activeMode) || Object.keys(modeStrategies).map(normalizeModeKey).find(Boolean) || activeMode || "peak_shaving";
  fields.primaryStrategy.value = modeToPrimary(mode);
  fields.secondaryFocus.value = secondaryFromMode(mode);
  syncSelectedOptimizationMode(fields.primaryStrategy.value);
  restoreModeState(mode, highlight);
}

function normalizeModeKey(value) {
  const text = String(value || "").trim().toLowerCase();
  if (["profit", "cost optimization", "cost_optimization"].includes(text)) return "profit";
  if (["balanced", "balance", "self_consumption", "self-consumption", "maximize_self_consumption", "maximise_self_consumption", "maximize self-consumption", "maximise self-consumption"].includes(text)) return "balanced";
  if (["debug", "debug_mode", "debug mode", "manual_debug"].includes(text)) return "debug";
  if (["peak_shaving", "peak-shaving", "peak shaving", "peak shaving & valley filling", "lifetime"].includes(text)) return "peak_shaving";
  return "";
}

function normalizeStrategyTimeSlots(timeSlots, strategy = {}) {
  if (!Array.isArray(timeSlots)) return [];
  return timeSlots
    .map((slot, index) => {
      if (!slot || typeof slot !== "object") return null;
      const targetPower = numberValue(slot.target_power_kw ?? slot.targetPowerKw ?? strategy.global_target_power_kw ?? strategy.grid_import_cap_kw) ?? 0;
      const socLimit = pctLikeValue(slot.soc_limit_pct ?? slot.socLimitPct ?? strategy.target_terminal_soc) ?? 0;
      const operation = String(slot.operation || "").toLowerCase() === "discharge" ? "discharge" : "charge";
      return normalizeUiTimeSlot({
        id: String(slot.id || `slot-${index + 1}`),
        days: normalizeDays(slot.days || slot.control_window?.days || strategy.control_window?.days || []),
        start: slot.start || slot.control_window?.start || "00:00",
        end: slot.end || slot.control_window?.end || "23:59",
        operation,
        maxPowerKw: numberValue(slot.max_power_kw ?? slot.maxPowerKw ?? strategy.grid_import_cap_kw) ?? 0,
        controlTarget: slot.control_target || slot.controlTarget || strategy.global_power_control_target || "Peak Shaving Power",
        targetPowerKw: targetPower,
        allowGridCharging: booleanFromStrategyValue(slot.allow_grid_charging ?? slot.allowGridCharging, true),
        socLimitPct: socLimit,
      }, slot);
    })
    .filter(Boolean);
}

function normalizeUiTimeSlot(slot = {}, source = {}) {
  const clean = { ...slot };
  const start = minutesFromReviewTime(clean.start);
  const end = minutesFromReviewTime(clean.end);
  if (start !== undefined) clean.start = formatMinutesForReview(start);
  if (end !== undefined) clean.end = formatMinutesForReview(end);
  if (start === undefined || end === undefined || start !== end) return clean;
  const stepSeconds = Number(source.step_seconds || source.window?.step_seconds || source.resolution_seconds || 900);
  const stepMinutes = Math.max(15, Math.round((Number.isFinite(stepSeconds) ? stepSeconds : 900) / 60));
  clean.end = formatMinutesForReview(start + stepMinutes);
  return clean;
}

function nextSlotNumberFromSlots(slots) {
  const maxNumber = slots.reduce((max, slot) => {
    const match = String(slot.id || "").match(/^slot-(\d+)$/);
    return match ? Math.max(max, Number(match[1])) : max;
  }, slots.length);
  return maxNumber + 1;
}

function pctLikeValue(value) {
  const number = numberValue(value);
  if (number === undefined) return undefined;
  return number > 0 && number <= 1 ? roundForInput(number * 100) : roundForInput(number);
}

function booleanFromStrategyValue(value, fallback = false) {
  if (value === null || value === undefined || value === "") return fallback;
  if (typeof value === "boolean") return value;
  const text = String(value).trim().toLowerCase();
  if (["false", "no", "0", "off"].includes(text)) return false;
  if (["true", "yes", "1", "on"].includes(text)) return true;
  return fallback;
}

function setFieldValue(field, value, highlight = true) {
  if (!field) return;
  if (value === null || value === undefined) return;
  field.value = String(roundForInput(value));
  if (highlight) markChanged(field);
}

function setRatioFieldValue(field, value, highlight = true) {
  if (!field) return;
  if (value === null || value === undefined) return;
  field.value = String(roundForInput(Number(value) * 100));
  if (highlight) markChanged(field);
}

function normalizeDebugOperation(value) {
  return String(value || "run").trim().toLowerCase() === "stop" ? "stop" : "run";
}

function setDebugOperation(operation, options = {}) {
  debugState.operation = normalizeDebugOperation(operation);
  const running = debugState.operation === "run";
  debugRun?.classList.toggle("active", running);
  debugRun?.setAttribute("aria-pressed", String(running));
  debugStop?.classList.toggle("active", !running);
  debugStop?.setAttribute("aria-pressed", String(!running));
  if (!options.silent) markDebugDirty();
}

function applyDebugConfigToForm(strategy = {}, highlight = true) {
  const config = strategy.debug_mode && typeof strategy.debug_mode === "object" ? strategy.debug_mode : {};
  setDebugOperation(strategy.debug_operation ?? config.operation, { silent: true });
  setFieldValue(debugPhaseFields.a, config.phase_a_power_kw ?? config.phaseAPowerKw ?? strategy.phase_a_power_kw, highlight);
  setFieldValue(debugPhaseFields.b, config.phase_b_power_kw ?? config.phaseBPowerKw ?? strategy.phase_b_power_kw, highlight);
  setFieldValue(debugPhaseFields.c, config.phase_c_power_kw ?? config.phaseCPowerKw ?? strategy.phase_c_power_kw, highlight);
}

function formatDebugPower(value) {
  return `${roundForDisplay(value)} kW`;
}

function syncTargetSocRecommendation(recommendation) {
  if (!targetSocRecommendation) return;
  const recommended = recommendation && Number.isFinite(Number(recommendation.value))
    ? Number(recommendation.value)
    : null;
  if (recommended === null) {
    delete fields.targetTerminalSoc.dataset.agentRecommendedRatio;
    targetSocRecommendation.hidden = true;
    targetSocRecommendation.textContent = "";
    targetSocRecommendation.className = "field-note";
    return;
  }
  fields.targetTerminalSoc.dataset.agentRecommendedRatio = String(recommended);
  targetSocRecommendation.hidden = false;
  targetSocRecommendation.className = "field-note recommended";
  targetSocRecommendation.textContent = `Agent recommended ${formatPctFromRatio(recommended)} from the MPC result. You can edit it before saving.`;
}

function markTargetSocAdjusted() {
  if (!targetSocRecommendation || !fields.targetTerminalSoc.dataset.agentRecommendedRatio) return;
  targetSocRecommendation.hidden = false;
  targetSocRecommendation.className = "field-note adjusted";
  targetSocRecommendation.textContent = `User adjusted from Agent recommendation ${formatPctFromRatio(fields.targetTerminalSoc.dataset.agentRecommendedRatio)}.`;
}

function secondaryFromMode(mode) {
  if (mode === "peak_shaving") return "Reduce evening peak";
  if (mode === "lifetime") return "Protect battery health";
  if (mode === "profit") return "Minimize grid export";
  if (mode === "debug" || mode === "debug_mode" || mode === "manual_debug") return "Minimize grid export";
  return "Reduce evening peak";
}

function secondaryToFocus(value) {
  if (value === "Reduce evening peak") return "reduce_evening_peak";
  if (value === "Protect battery health") return "protect_battery_health";
  if (value === "Minimize grid export") return "minimize_grid_export";
  return undefined;
}

function focusToSecondary(value) {
  if (value === "reduce_evening_peak") return "Reduce evening peak";
  if (value === "protect_battery_health") return "Protect battery health";
  if (value === "minimize_grid_export") return "Minimize grid export";
  return "";
}

function normalizeDays(days) {
  if (!Array.isArray(days) || !days.length) return [];
  const validDays = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
  const normalized = days
    .map((day) => String(day).trim().toLowerCase())
    .map((day) => {
      if (day === "today") return dayOffset(0);
      if (day === "tomorrow") return dayOffset(1);
      return day;
    })
    .filter((day) => validDays.includes(day));
  return [...new Set(normalized)];
}

function todayDay() {
  return dayOffset(0);
}

function dayOffset(offset) {
  const date = new Date();
  date.setDate(date.getDate() + offset);
  return ["sun", "mon", "tue", "wed", "thu", "fri", "sat"][date.getDay()];
}

function applyDays(days, highlight = true) {
  document.querySelectorAll(".days-field input").forEach((input) => {
    input.checked = days.includes(input.value);
    if (highlight) markChanged(input.nextElementSibling);
  });
}

function readCurrentSlotFromForm() {
  const selfMode = isSelfConsumptionMode();
  return normalizeUiTimeSlot({
    id: slotState.editingSlotId || `slot-${slotState.nextSlotNumber}`,
    days: getSelectedDays().length ? getSelectedDays() : ["mon"],
    start: fields.startTime.value || "00:00",
    end: fields.endTime.value || "23:59",
    operation: selectedRadioValue(batteryOperationInputs) || "charge",
    maxPowerKw: numberValue(maxPowerField?.value) ?? 0,
    controlTarget: selfMode ? getGlobalControlTarget() : selectedRadioValue(powerTargetInputs) || "Peak Shaving Power",
    targetPowerKw: selfMode ? getGlobalTargetPowerKw() : numberValue(fields.gridImportCap.value) ?? 0,
    allowGridCharging: selectedRadioValue(allowGridChargingInputs) !== "no",
    socLimitPct: numberValue(fields.targetTerminalSoc.value) ?? 0,
  });
}

function mergedSlotsWithCurrent(currentSlot = readCurrentSlotFromForm()) {
  const slots = slotState.slots.map((slot) => ({ ...slot, days: [...slot.days] }));
  const existingIndex = slots.findIndex((slot) => slot.id === currentSlot.id);
  if (existingIndex >= 0) {
    slots[existingIndex] = { ...currentSlot, days: [...currentSlot.days] };
  } else {
    slots.push({ ...currentSlot, days: [...currentSlot.days] });
  }
  return slots;
}

function selectedRadioValue(inputs) {
  return Array.from(inputs || []).find((input) => input.checked)?.value;
}

function writeSlotToForm(slot, highlight = false) {
  const normalized = normalizeUiTimeSlot(slot);
  applyDays(normalizeDays(normalized.days || []), highlight);
  fields.startTime.value = normalized.start || "00:00";
  fields.endTime.value = normalized.end || "23:59";
  setRadioValue(batteryOperationInputs, normalized.operation || "charge");
  setRadioValue(powerTargetInputs, normalized.controlTarget || "Peak Shaving Power");
  setRadioValue(allowGridChargingInputs, normalized.allowGridCharging === false ? "no" : "yes");
  setFieldValue(maxPowerField, normalized.maxPowerKw, highlight);
  setFieldValue(fields.gridImportCap, normalized.targetPowerKw, highlight);
  setFieldValue(fields.targetTerminalSoc, normalized.socLimitPct, highlight);
  if (highlight) {
    markChanged(fields.startTime);
    markChanged(fields.endTime);
  }
}

function setRadioValue(inputs, value) {
  Array.from(inputs || []).forEach((input) => {
    input.checked = input.value === value;
  });
}

function saveCurrentFormAsSlot(options = {}) {
  const { preserveSavedState = false } = options;
  const slot = normalizeUiTimeSlot(readCurrentSlotFromForm());
  const existingIndex = slotState.slots.findIndex((item) => item.id === slot.id);
  if (existingIndex >= 0) {
    slotState.slots[existingIndex] = slot;
  } else {
    slotState.slots.push(slot);
    slotState.nextSlotNumber = Math.max(slotState.nextSlotNumber + 1, slotState.slots.length + 1);
    slotState.editingSlotId = slot.id;
  }
  syncBridgeFieldsFromSlot(slot);
  snapshotCurrentModeState();
  if (!preserveSavedState) markFormDirty();
  renderTimeSlots();
}

function syncBridgeFieldsFromSlot(slot = readCurrentSlotFromForm()) {
  if (isDebugMode()) {
    const config = getDebugPowerConfig();
    summary.primary.textContent = "Debug Mode";
    summary.import.textContent = formatDebugPower(config.phase_a_power_kw);
    summary.reserve.textContent = capitalize(config.operation);
    summary.targetSoc.textContent = [config.phase_a_power_kw, config.phase_b_power_kw, config.phase_c_power_kw]
      .map((value) => `${roundForDisplay(value)}`)
      .join(" / ");
    return;
  }
  summary.primary.textContent = fields.primaryStrategy.value || "Peak shaving";
  summary.import.textContent = `${isSelfConsumptionMode() ? getGlobalTargetPowerKw() : slot.targetPowerKw || 0} kW`;
  summary.reserve.textContent = `${slot.socLimitPct || 0}%`;
  summary.targetSoc.textContent = `${slot.socLimitPct || 0}%`;
}

function resetCurrentSlotForm() {
  const fallback = {
    id: slotState.editingSlotId,
    days: ["mon"],
    start: "09:24:53",
    end: "18:44:33",
    operation: "charge",
    maxPowerKw: 10,
    controlTarget: "Peak Shaving Power",
    targetPowerKw: 10,
    allowGridCharging: true,
    socLimitPct: 10,
  };
  writeSlotToForm(fallback, true);
  syncBridgeFieldsFromSlot(fallback);
  snapshotCurrentModeState();
  markFormDirty();
}

function addBlankTimeSlot() {
  slotState.editingSlotId = `slot-${slotState.nextSlotNumber}`;
  writeSlotToForm(
    {
      id: slotState.editingSlotId,
      days: ["mon"],
      start: "09:24:53",
      end: "18:44:33",
      operation: "charge",
      maxPowerKw: 10,
      controlTarget: "Peak Shaving Power",
      targetPowerKw: 10,
      allowGridCharging: true,
      socLimitPct: 10,
    },
    true
  );
  syncBridgeFieldsFromSlot(readCurrentSlotFromForm());
  snapshotCurrentModeState();
  markFormDirty();
}

function editTimeSlot(id) {
  const slot = slotState.slots.find((item) => item.id === id);
  if (!slot) return;
  slotState.editingSlotId = slot.id;
  writeSlotToForm(slot, true);
  syncBridgeFieldsFromSlot(slot);
}

function deleteTimeSlot(id) {
  slotState.slots = slotState.slots.filter((slot) => slot.id !== id);
  if (slotState.editingSlotId === id) {
    slotState.editingSlotId = slotState.slots[0]?.id || null;
    if (slotState.slots[0]) {
      writeSlotToForm(slotState.slots[0], true);
    } else {
      addBlankTimeSlot();
    }
  }
  snapshotCurrentModeState();
  markFormDirty();
  renderTimeSlots();
}

function renderTimeSlots() {
  if (!slotSummaryList) return;
  slotSummaryList.replaceChildren();
  if (isDebugMode()) {
    if (summaryCount) summaryCount.textContent = "1";
    if (summarySubtitle) summarySubtitle.textContent = "Testing Only";
    slotSummaryList.appendChild(createDebugSummaryCard());
    return;
  }
  if (summaryCount) summaryCount.textContent = String(slotState.slots.length);
  if (summarySubtitle) summarySubtitle.textContent = "All time slots in this strategy";
  if (isSelfConsumptionMode()) {
    slotSummaryList.appendChild(createGlobalSummaryCard());
  }
  slotState.slots.forEach((slot, index) => {
    slotSummaryList.appendChild(createSlotSummaryCard(slot, index, isSelfConsumptionMode()));
  });
}

function createGlobalSummaryCard() {
  const card = document.createElement("section");
  card.className = "global-summary-card";

  const heading = document.createElement("h3");
  heading.textContent = "Power control target ";
  const scope = document.createElement("span");
  scope.textContent = "(Applies to All Time Slots)";
  heading.appendChild(scope);

  const details = document.createElement("dl");
  const target = getGlobalControlTarget();
  const targetPower = `${roundForDisplay(getGlobalTargetPowerKw())} kW`;
  appendSummaryDetail(details, "Peak Shaving Power", target === "Peak Shaving Power" ? targetPower : "-(Not active)");
  appendSummaryDetail(details, "Sell-to-Grid Power", target === "Sell-to-Grid Power" ? targetPower : "-(Not active)");

  card.append(heading, details);
  return card;
}

function createDebugSummaryCard() {
  const card = document.createElement("section");
  card.className = "global-summary-card debug-summary-card";

  const details = document.createElement("dl");
  const config = getDebugPowerConfig();
  appendSummaryDetail(details, "Optimization Mode", "Debug Mode");
  appendSummaryDetail(details, "Operation", capitalize(config.operation));
  appendSummaryDetail(details, "Phase A Power", formatDebugPower(config.phase_a_power_kw));
  appendSummaryDetail(details, "Phase B Power", formatDebugPower(config.phase_b_power_kw));
  appendSummaryDetail(details, "Phase C Power", formatDebugPower(config.phase_c_power_kw));

  card.appendChild(details);
  return card;
}

function createSlotSummaryCard(slot, index, selfMode = isSelfConsumptionMode()) {
  slot = normalizeUiTimeSlot(slot);
  const article = document.createElement("article");
  article.className = "slot-summary-card";
  if (index > 0) article.classList.add("secondary-slot");
  article.dataset.slotId = slot.id;

  const head = document.createElement("div");
  head.className = "slot-summary-head";

  const badge = document.createElement("span");
  badge.className = "slot-index";
  badge.textContent = String(index + 1);

  const title = document.createElement("div");
  title.className = "slot-title";
  const days = document.createElement("strong");
  days.textContent = formatDaysLabel(slot.days);
  const time = document.createElement("span");
  time.textContent = `(${formatSlotTime(slot.start)}-${formatSlotTime(slot.end)})`;
  const operation = document.createElement("b");
  const operationClass = selfMode ? "active" : slot.operation === "discharge" ? "discharge" : "charge";
  operation.className = `operation-badge ${operationClass}`;
  operation.textContent = selfMode ? "Active" : capitalize(slot.operation);
  time.appendChild(operation);
  title.append(days, time);

  const actions = document.createElement("div");
  actions.className = "slot-card-actions";
  actions.append(createSlotIconButton("edit", slot.id), createSlotIconButton("delete", slot.id));

  head.append(badge, title, actions);

  const details = document.createElement("dl");
  details.className = "slot-details";
  const detailRows = selfMode
    ? [
        ["Allow Grid Charging", slot.allowGridCharging === false ? "No" : "Yes"],
        ["Max Power", `${roundForDisplay(slot.maxPowerKw)} kW`],
        ["SOC Limit", `${roundForDisplay(slot.socLimitPct)}%`],
      ]
    : [
        ["Max Power", `${roundForDisplay(slot.maxPowerKw)} kW`],
        ["Control Target", slot.controlTarget],
        ["Target Power", `${roundForDisplay(slot.targetPowerKw)} kW`],
        ["SOC Limit", `${roundForDisplay(slot.socLimitPct)}%`],
      ];
  detailRows.forEach(([label, value]) => appendSummaryDetail(details, label, value));

  article.append(head, details);
  return article;
}

function appendSummaryDetail(list, label, value) {
  const row = document.createElement("div");
  const dt = document.createElement("dt");
  const dd = document.createElement("dd");
  dt.textContent = label;
  dd.textContent = value;
  row.append(dt, dd);
  list.appendChild(row);
}

function createSlotIconButton(action, id) {
  const button = document.createElement("button");
  button.className = `slot-icon-button ${action}`;
  button.type = "button";
  button.dataset.action = action;
  button.dataset.slotId = id;
  button.setAttribute("aria-label", action === "edit" ? "Edit time slot" : "Delete time slot");
  button.innerHTML =
    action === "edit"
      ? '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg>'
      : '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v5"/><path d="M14 11v5"/></svg>';
  return button;
}

function formatDaysLabel(days = []) {
  const normalized = normalizeDays(days);
  const weekday = ["mon", "tue", "wed", "thu", "fri"];
  if (normalized.length === 7) return "All days";
  if (weekday.every((day) => normalized.includes(day)) && normalized.length === weekday.length) return "Mon-Fri";
  return normalized.map((day) => day.slice(0, 1).toUpperCase() + day.slice(1)).join(", ") || "No days";
}

function formatSlotTime(value) {
  const text = String(value || "--");
  return text.length > 5 ? text.slice(0, 5) : text;
}

function capitalize(value) {
  const text = String(value || "");
  return text ? text.slice(0, 1).toUpperCase() + text.slice(1) : "--";
}

function slotToStrategyPayload(slot) {
  const selfMode = isSelfConsumptionMode();
  const clean = normalizeUiTimeSlot(slot);
  return {
    days: clean.days,
    start: clean.start,
    end: clean.end,
    operation: clean.operation,
    status: selfMode ? "active" : clean.operation,
    max_power_kw: clean.maxPowerKw,
    control_target: selfMode ? getGlobalControlTarget() : clean.controlTarget,
    target_power_kw: selfMode ? getGlobalTargetPowerKw() : clean.targetPowerKw,
    allow_grid_charging: clean.allowGridCharging !== false,
    soc_limit_pct: clean.socLimitPct,
  };
}

function syncSelectedOptimizationMode(primaryValue) {
  optimizationOptions.forEach((button) => {
    const selected = button.dataset.primary === primaryValue;
    button.classList.toggle("selected", selected);
    button.setAttribute("aria-pressed", String(selected));
  });
  applyModeUi();
}

function fieldLabel(field) {
  const labels = {
    mode: "Primary strategy",
    secondary_focus: "Secondary focus",
    debug_mode: "Debug mode configuration",
    debug_operation: "Debug operation",
    phase_a_power_kw: "Phase A power",
    phase_b_power_kw: "Phase B power",
    phase_c_power_kw: "Phase C power",
    grid_import_cap_kw: "Grid import cap",
    grid_export_cap_kw: "Grid export cap",
    reserve_minimum_pct: "Reserve minimum",
    maximum_discharge_pct: "Maximum discharge",
    target_terminal_soc: "Target terminal SoC",
    terminal_soc_hard_min_ratio: "Terminal SoC hard minimum",
    control_window: "Control window",
  };
  return labels[field] || field;
}

function formatChangeValue(field, value) {
  if (value === null || value === undefined || value === "") return "Empty";
  if (field === "mode") return modeLabel(value);
  if (field === "secondary_focus") return focusToSecondary(value) || String(value);
  if (field === "debug_mode") {
    const config = value && typeof value === "object" ? value : {};
    return `${capitalize(config.operation)}: A ${formatDebugPower(config.phase_a_power_kw ?? 0)}, B ${formatDebugPower(
      config.phase_b_power_kw ?? 0
    )}, C ${formatDebugPower(config.phase_c_power_kw ?? 0)}`;
  }
  if (field === "debug_operation") return capitalize(value);
  if (field === "control_window") return formatWindow(value);
  if (field.startsWith("phase_") && field.endsWith("_power_kw")) return formatDebugPower(value);
  if (field.includes("cap_kw")) return `${roundForDisplay(value)} kW`;
  if (field.includes("pct") || field.includes("discharge")) return `${roundForDisplay(value)}%`;
  if (field.includes("soc")) return formatPctFromRatio(value);
  return String(value);
}

function formatRationaleValue(field, value) {
  if (value === null || value === undefined || value === "") return "--";
  if (field === "mode") return modeLabel(value);
  if (field === "secondary_focus") return focusToSecondary(value) || String(value);
  if (field === "debug_mode") return formatChangeValue(field, value);
  if (field === "debug_operation") return capitalize(value);
  if (field === "control_window") return formatWindow(value);
  if (field && field.startsWith("phase_") && field.endsWith("_power_kw")) return formatDebugPower(value);
  if (field && field.includes("cap_kw")) return `${roundForDisplay(value)} kW`;
  if (field && (field.includes("pct") || field.includes("discharge"))) return `${roundForDisplay(value)}%`;
  if (field && field.includes("soc")) return formatPctFromRatio(value);
  if (typeof value === "object") return formatWindow(value);
  return String(value);
}

function isPublicQualityText(value) {
  const text = String(value || "").toLowerCase();
  return !INTERNAL_QUALITY_PATTERNS.some((pattern) => text.includes(pattern.toLowerCase()));
}

function isChineseLanguage(language) {
  return String(language || "").toLowerCase().startsWith("zh");
}

function formatKw(value) {
  return value === null || value === undefined ? "--" : `${roundForDisplay(value)} kW`;
}

function formatMoney(value, costUnit = DISPLAY_CURRENCY) {
  if (value === null || value === undefined) return "--";
  const rounded = roundForDisplay(value);
  const unit = normalizeCurrency(costUnit);
  return Number(value) >= 0 ? `+${rounded} ${unit}` : `${rounded} ${unit}`;
}

function normalizeCurrency(value) {
  return DISPLAY_CURRENCY;
}

function normalizePriceUnit(value, currency = DISPLAY_CURRENCY) {
  return DISPLAY_PRICE_UNIT;
}

function normalizeRawCurrency(value) {
  const text = String(value || DISPLAY_CURRENCY).trim().toUpperCase().replace(/[^A-Z]/g, "");
  if (text.includes("EUR")) return "EUR";
  return DISPLAY_CURRENCY;
}

function formatPctFromRatio(value) {
  if (value === null || value === undefined) return "--";
  return `${roundForDisplay(Number(value) * 100)}%`;
}

function roundForDisplay(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return value;
  return Math.round(number * 100) / 100;
}

function roundForInput(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return value;
  return Math.round(number * 100) / 100;
}

function formatPowerNumber(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return value;
  const abs = Math.abs(number);
  if (abs > 0 && abs < 0.001) return number < 0 ? "-<0.001" : "<0.001";
  return trimFixed(number, abs > 0 && abs < 1 ? 3 : 2);
}

function trimFixed(number, decimals) {
  const rounded = Number(number.toFixed(decimals));
  return Object.is(rounded, -0) ? "0" : String(rounded);
}

function formatDateTime(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString([], {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatSiteLabel(payload = {}) {
  const config = payload.config && typeof payload.config === "object" ? payload.config : {};
  const name =
    payload.display_name ||
    payload.station_name ||
    config.display_name ||
    config.station_name ||
    config.site_alias ||
    payload.site_id ||
    SITE_ID;
  const location = payload.station_location || config.station_location || "";
  if (location && !String(name).toLowerCase().includes(String(location).toLowerCase())) {
    return `${name} (${location})`;
  }
  return String(name || SITE_ID);
}

function formatTimeOnly(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value || "--").slice(0, 5);
  return date.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
  });
}

function controlWindowDayLabel(window, fallbackTime = null) {
  if (window && Array.isArray(window.days) && window.days.length) {
    return window.days.join(", ");
  }
  if (!fallbackTime) return "all days";
  const date = new Date(fallbackTime);
  if (Number.isNaN(date.getTime())) return "all days";
  return ["sun", "mon", "tue", "wed", "thu", "fri", "sat"][date.getDay()];
}

function markChanged(element) {
  const wrapper = element.closest(".input-with-unit") || element;
  wrapper.classList.remove("changed-field");
  void wrapper.offsetWidth;
  wrapper.classList.add("changed-field");
}

function updateSummary() {
  if (isDebugMode()) {
    const config = getDebugPowerConfig();
    summary.status.textContent = state.saved ? "Applied" : state.draft ? "AI draft applied" : "Draft not saved";
    summary.primary.textContent = "Debug Mode";
    summary.import.textContent = formatDebugPower(config.phase_a_power_kw);
    summary.reserve.textContent = capitalize(config.operation);
    summary.targetSoc.textContent = [config.phase_a_power_kw, config.phase_b_power_kw, config.phase_c_power_kw]
      .map((value) => `${roundForDisplay(value)}`)
      .join(" / ");
    summary.tag.textContent = state.saved ? "Manual strategy applied" : state.draft ? "AI suggested draft" : "Testing only";
    if (summaryCount) summaryCount.textContent = "1";
    if (summarySubtitle) summarySubtitle.textContent = "Testing Only";
    return;
  }
  const currentSlot = readCurrentSlotFromForm();
  const importValue = isSelfConsumptionMode() ? getGlobalTargetPowerKw() : numberValue(fields.gridImportCap.value);
  summary.status.textContent = state.saved ? "Applied" : state.draft ? "AI draft applied" : "Draft not saved";
  summary.primary.textContent = fields.primaryStrategy.value || "Peak shaving";
  summary.import.textContent = importValue !== undefined ? `${roundForDisplay(importValue)} kW` : "Not set";
  summary.reserve.textContent = currentSlot.socLimitPct ? `${currentSlot.socLimitPct}%` : "Not set";
  summary.targetSoc.textContent = fields.targetTerminalSoc.value ? `${fields.targetTerminalSoc.value}%` : "Not set";
  summary.tag.textContent = state.saved ? "Manual strategy applied" : state.draft ? "AI suggested draft" : "Waiting for configuration";
  if (summaryCount) summaryCount.textContent = String(slotState.slots.length);
  if (summarySubtitle) summarySubtitle.textContent = "All time slots in this strategy";
}

function markGlobalTargetDirty() {
  syncBridgeFieldsFromSlot(readCurrentSlotFromForm());
  snapshotCurrentModeState();
  markFormDirty();
  renderTimeSlots();
}

function openChartModal() {
  syncChartControls();
  if (state.chartData) {
    renderLargeChart(state.chartData);
  }
  chartModal.hidden = false;
}

function closeChartModal() {
  chartModal.hidden = true;
}

function rerenderActiveCharts() {
  if (state.chartData) {
    renderMiniChart(state.chartData);
    if (!chartModal.hidden) renderLargeChart(state.chartData);
  }
  if (state.proposal && proposalView.configuredTrend && !proposalView.configuredTrend.hidden) {
    renderConfiguredTrendReview(state.proposal);
  }
}

function syncChartControls() {
  scaleToggles.forEach((toggle) => {
    toggle.querySelectorAll("[data-scale-mode]").forEach((button) => {
      const selected = button.dataset.scaleMode === state.chartScaleMode;
      button.classList.toggle("selected", selected);
      button.setAttribute("aria-pressed", String(selected));
    });
  });
  const zoomDisabled = state.chartScaleMode !== "fit-data";
  [zoomInChart, zoomOutChart, resetChartZoom].forEach((button) => {
    if (button) button.disabled = zoomDisabled;
  });
  if (resetChartZoom) resetChartZoom.setAttribute("aria-label", `Reset zoom, current ${roundForDisplay(state.largeChartZoom)}x`);
}

function setChartScaleMode(mode) {
  state.chartScaleMode = mode === "show-cap" ? "show-cap" : "fit-data";
  if (state.chartScaleMode === "show-cap") state.largeChartZoom = 1;
  syncChartControls();
  rerenderActiveCharts();
}

function setLargeChartZoom(nextZoom) {
  state.chartScaleMode = "fit-data";
  state.largeChartZoom = Math.max(1, Math.min(6, Number(nextZoom) || 1));
  syncChartControls();
  if (state.chartData && !chartModal.hidden) renderLargeChart(state.chartData);
}

agentRail.addEventListener("click", openAgent);
closeAgent.addEventListener("click", closeAgentPanel);
scrim.addEventListener("click", closeAgentPanel);
if (refreshForecast) {
  refreshForecast.addEventListener("click", () => {
    refreshForecastChart().catch((error) => {
      showStatus(`Forecast refresh failed: ${error.message}`, "error");
    });
  });
}
expandChart.addEventListener("click", openChartModal);
closeModal.addEventListener("click", closeChartModal);
scaleToggles.forEach((toggle) => {
  toggle.addEventListener("click", (event) => {
    const button = event.target.closest("[data-scale-mode]");
    if (button) setChartScaleMode(button.dataset.scaleMode);
  });
});
if (zoomInChart) {
  zoomInChart.addEventListener("click", () => setLargeChartZoom(state.largeChartZoom * 1.4));
}
if (zoomOutChart) {
  zoomOutChart.addEventListener("click", () => setLargeChartZoom(state.largeChartZoom / 1.4));
}
if (resetChartZoom) {
  resetChartZoom.addEventListener("click", () => setLargeChartZoom(1));
}
confirmIntent.addEventListener("click", () => {
  confirmCurrentIntent().catch((error) => {
    showStatus(error.message, "error");
    setPhase("intent_needs_confirmation");
  });
});
reviseIntent.addEventListener("click", () => {
  if (state.phase === "proposal_ready" || state.phase === "failed_blocked") {
    startNewChat();
    return;
  }
  intentCard.hidden = true;
  agentInput.focus();
  showStatus("Revise the objective in the input, then send it again.");
});
applyProposal.addEventListener("click", () => {
  applyCurrentProposal().catch((error) => {
    showStatus(error.message, "error");
    setPhase("proposal_ready");
  });
});
proposalView.recommendedConfig.addEventListener("change", (event) => {
  const checkbox = event.target.closest("[data-review-card-toggle]");
  if (!checkbox) return;
  if (checkbox.checked) {
    state.approvedReviewCards.add(checkbox.dataset.reviewCardToggle);
  } else {
    state.approvedReviewCards.delete(checkbox.dataset.reviewCardToggle);
  }
  setPhase(state.phase);
});
recalculate.addEventListener("click", () => {
  calculateProposal().catch((error) => {
    showStatus(error.message, "error");
    setPhase("proposal_ready");
  });
});
saveStrategy.addEventListener("click", () => {
  saveCurrentStrategy().catch((error) => {
    showStatus(error.message, "error");
    setPhase(state.draft ? "draft_applied" : "idle");
  });
});
saveTimeSlot.addEventListener("click", () => {
  saveCurrentFormAsSlot();
});
resetTimeSlot.addEventListener("click", resetCurrentSlotForm);
addTimeSlot.addEventListener("click", addBlankTimeSlot);
slotSummaryList.addEventListener("click", (event) => {
  const button = event.target.closest("[data-action][data-slot-id]");
  if (!button) return;
  if (button.dataset.action === "edit") editTimeSlot(button.dataset.slotId);
  if (button.dataset.action === "delete") deleteTimeSlot(button.dataset.slotId);
});
optimizationOptions.forEach((button) => {
  button.addEventListener("click", () => {
    snapshotCurrentModeState();
    fields.primaryStrategy.value = button.dataset.primary || "";
    fields.secondaryFocus.value = secondaryFromMode(primaryToMode(fields.primaryStrategy.value));
    syncSelectedOptimizationMode(fields.primaryStrategy.value);
    restoreModeState(activeModeKey(), true);
    syncBridgeFieldsFromSlot(readCurrentSlotFromForm());
    markFormDirty();
    renderTimeSlots();
  });
});

if (debugRun) {
  debugRun.addEventListener("click", () => setDebugOperation("run"));
}

if (debugStop) {
  debugStop.addEventListener("click", () => setDebugOperation("stop"));
}

agentForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const text = agentInput.value.trim();
  if (!text) return;
  appendMessage(text, "user");
  agentInput.value = "";
  handleAgentInput(text).catch((error) => {
    showStatus(error.message, "error");
    setPhase(state.intent && !state.confirmedIntent ? "intent_needs_confirmation" : "idle");
  });
});

quickPrompts.forEach((button) => {
  button.addEventListener("click", () => {
    const text = button.textContent.trim();
    appendMessage(text, "user");
    handleAgentInput(text).catch((error) => {
      showStatus(error.message, "error");
      setPhase(state.intent && !state.confirmedIntent ? "intent_needs_confirmation" : "idle");
    });
  });
});

if (newChatButton) {
  newChatButton.addEventListener("click", () => {
    startNewChat();
  });
}

Object.values(fields).forEach((field) => {
  field.addEventListener("input", () => {
    if (field === fields.targetTerminalSoc) {
      markTargetSocAdjusted();
      markTargetSocDirty();
      return;
    }
    markFormDirty();
  });
});

if (maxPowerField) {
  maxPowerField.addEventListener("input", markFormDirty);
}

Object.values(debugPhaseFields).forEach((field) => {
  if (field) field.addEventListener("input", markDebugDirty);
});

[...batteryOperationInputs, ...powerTargetInputs, ...allowGridChargingInputs].forEach((field) => {
  field.addEventListener("change", markFormDirty);
});

[...globalPowerTargetInputs].forEach((field) => {
  field.addEventListener("change", markGlobalTargetDirty);
});

if (globalTargetPowerField) {
  globalTargetPowerField.addEventListener("input", markGlobalTargetDirty);
}

document.querySelectorAll(".days-field input").forEach((field) => {
  field.addEventListener("change", markFormDirty);
});

function markFormDirty() {
  state.draft = null;
  state.saved = null;
  snapshotCurrentModeState();
  updateSummary();
}

function markDebugDirty() {
  state.draft = null;
  state.saved = null;
  snapshotCurrentModeState();
  updateSummary();
  renderTimeSlots();
}

function markTargetSocDirty() {
  if (!state.draft) {
    markFormDirty();
    return;
  }
  state.saved = null;
  updateSummary();
  setPhase("draft_applied");
}

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    closeChartModal();
    closeAgentPanel();
  }
});

setPhase("idle");
initializeSiteContextBridge();
initializeAgentPanelResize();
syncSelectedOptimizationMode(fields.primaryStrategy.value);
syncBridgeFieldsFromSlot(readCurrentSlotFromForm());
renderTimeSlots();
updateSummary();
syncChartControls();
renderHistoryList();
loadInitialContext();
