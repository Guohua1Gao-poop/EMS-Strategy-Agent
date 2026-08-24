# Enerlution Strategy Agent UI Prototype

本项目是一个能源站点“优化策略配置页面 + 右侧 Strategy Agent 助手”的静态 UI 原型。页面基于现有 Enerlution 风格设计，模拟用户通过 Agent 提问、生成策略草案、查看预测走势、确认后写入页面表单的完整交互。

## 项目目标

该 Agent 的目标不是替代用户直接下发控制策略，而是作为一个可解释、可确认、可追踪的策略配置副驾驶。

核心原则：

- Agent 可以读取当前页面上下文和后台预测数据。
- Agent 可以根据用户目标生成参数配置建议。
- Agent 必须先展示变更内容、原因、预估影响和下一步建议。
- Agent 只有在用户确认后，才会把建议写入页面表单。
- 最终策略保存仍由用户通过主页面 `Save strategy` 完成。

### 当前建设方向

| 项目 | 说明 |
| --- | --- |
| 文档目标 | 说明 Strategy Agent 前端和后端如何配合，形成可确认、可验证、可回放的策略 proposal 工作流 |
| 核心需求 | LLM 必须先理解用户意图并让用户确认；确认目标后才允许调用 ForecastService、MpcInputBuilder 和 MPC |
| 实施方向 | 将静态右侧 Agent 原型升级为真实后端编排入口：Intent confirmation -> Data readiness -> MPC proposal -> Draft apply -> Save |
| 最终效果 | 用户能看到 Agent 对目标的理解、数据质量、MPC 试算结果、风险和字段变更，并在两次确认后才写入草稿和保存 |

### 双确认原则

真实系统中必须拆成两次确认：

1. 目标确认：LLM 根据用户对话生成 `ProposalIntent`，展示理解、假设和待确认目标。用户确认后，才允许进入 MPC 试算。
2. 草稿确认：MPC 计算完成后，Agent 展示 proposed changes、原因、影响和风险。用户点击 `Apply to form` 后，只写入页面草稿，不直接保存。

在目标未确认前，后端不得调用 MPC，不得生成最终 proposed changes，不得写入页面草稿，也不得承诺收益。

## 当前实现效果

当前原型包含三个文件：

- `index.html`：页面结构、主表单、Agent 面板、预测图表弹窗。
- `styles.css`：页面视觉、响应式布局、Agent 抽屉、图表样式、字段高亮效果。
- `app.js`：Agent 打开关闭、对话模拟、建议生成、确认应用、表单联动、图表弹窗逻辑。

直接打开 `index.html` 即可预览，无需启动服务。

## 主页面功能

主页面复刻了优化策略配置页的主要结构：

- 顶部品牌区：`Enerlution`、语言、主题、角色信息。
- 页面导航：`Overview`、`Optimization strategies`、`Real-time inspect`、`Site settings`。
- 站点上下文：当前站点位置与页面标题。
- 策略配置表单：
  - Overall objective
  - Grid caps
  - Battery SoC bands
  - Peak / control window
- 右侧 Strategy summary：
  - 当前策略模式
  - 主策略
  - 电网输入限制
  - 电池保留电量
  - AI 草稿状态
- 底部操作按钮：
  - `Cancel changes`
  - `Save strategy`

## Agent 功能说明

右侧 `Strategy Agent` 是一个可外拉的智能助手面板。默认收起，只在页面右侧显示竖向入口。

点击 `Strategy Agent` 后，面板从右侧滑出，包含以下模块：

- 当前上下文：
  - Site
  - Forecast update time
  - Authority: Confirm before apply
- 未来趋势预览：
  - 未来 24 小时趋势图
  - 峰值输入降低比例
  - 自发自用提升比例
  - 风险等级
- 对话区：
  - 用户提问
  - Agent 分析结果
- Proposed changes：
  - 展示当前值到建议值的变化
  - 例如 `Empty -> 120 kW`
- Reason：
  - 解释为什么这样配置
- Next suggestion：
  - 给出后续建议或风险观察点
- 操作按钮：
  - `Recalculate`
  - `Apply to form`

## Agent 与页面联动流程

推荐的产品流程如下：

1. 用户打开右侧 Agent。
2. 用户输入目标，例如：`Help me configure a peak-shaving strategy for tonight.`
3. LLM 先解析用户目标，生成意图确认卡，例如“今晚 18:00-22:00 削峰，并采用偏保守电池策略”。
4. 用户确认目标，或要求 Agent 修改理解。
5. 用户确认后，Agent 后端执行数据预检、ForecastService、MpcInputBuilder 和 MPC 试算。
6. Agent 生成可验证策略草案。
7. Agent 展示参数变更列表：
   - Primary strategy
   - Secondary focus
   - Grid import cap
   - Grid export cap
   - Reserve minimum
   - Maximum discharge
   - Control window
8. Agent 展示配置原因、预估影响、数据质量和下一步建议。
9. 用户点击 `Apply to form`。
10. Agent 将建议值写入主页面表单。
11. 被修改字段出现蓝色高亮。
12. 右侧 `Strategy summary` 更新为 `AI draft applied`。
13. 用户检查后，点击主页面 `Save strategy` 保存。

## LLM 意图确认流程

用户自然语言不能直接进入 MPC。后端应先调用 Intent Parser，将对话解析为结构化 `ProposalIntent`。

```json
{
  "intent_id": "intent_20260602_001",
  "status": "needs_user_confirmation",
  "interpreted_goal": "今晚 18:00-22:00 优先削峰，同时采用偏保守的电池策略。",
  "proposal_intent": {
    "mode": "peak_shaving",
    "control_window": {
      "start": "18:00",
      "end": "22:00",
      "days": ["today"]
    },
    "battery_preference": "conservative",
    "risk_preference": "low"
  },
  "assumptions": [
    "按站点时区解释今晚。",
    "电池别放太狠理解为提高备用电量。"
  ],
  "confirm_prompt": "是否按这个目标继续试算？"
}
```

如果用户表达不清，例如“帮我优化一下”，Intent Parser 应返回 `needs_clarification`，前端展示追问选项，而不是调用 MPC。

```json
{
  "status": "needs_clarification",
  "questions": [
    {
      "field": "mode",
      "question": "你更希望优先降低电费、削峰，还是保护电池寿命？",
      "options": ["降低电费", "削峰", "保护电池", "综合平衡"]
    }
  ]
}
```

## 当前模拟的策略建议

原型中内置了一组模拟建议值：

| 参数 | 建议值 |
| --- | --- |
| Primary strategy | Maximize self-consumption |
| Secondary focus | Reduce evening peak |
| Grid import cap | 120 kW |
| Grid export cap | 40 kW |
| Reserve minimum | 20% |
| Maximum discharge | 85% |
| Control window | 18:00-22:00, Mon-Fri |

这些值用于演示 Agent 如何生成配置草案、等待确认并写入页面。

## 预测走势图设计

Agent 面板中包含一个未来 24 小时趋势预览图，用于解释策略建议的依据。

图表包含：

- Grid import
- PV forecast
- Battery trend
- Import cap line

点击 `Expand` 后，会打开更大的预测图弹窗。大图展示 Before / After 对比，用于说明应用策略草案前后的变化。

后续真实系统中，图表数据可以来自后台预测接口，例如：

- 负荷预测
- 光伏出力预测
- 电池 SoC 预测
- 电价预测
- 电网输入/输出功率预测
- 峰值费用风险预测

## 架构设计

当前原型是静态实现，但面向真实系统时可以拆分为以下架构：

```text
User
  |
  v
Strategy Configuration Page
  |
  |-- Form State
  |-- Strategy Summary
  |-- Save Strategy Action
  |
  v
Strategy Agent Panel
  |
  |-- Conversation UI
  |-- Page Context Reader
  |-- Proposal Renderer
  |-- Confirmation Controller
  |-- Forecast Chart Viewer
  |
  v
Agent Orchestration Layer
  |
  |-- Intent Understanding
  |-- Strategy Recommendation
  |-- Safety Rule Check
  |-- Explanation Generation
  |-- Next Step Suggestion
  |
  v
Backend Services
  |
  |-- Site Data
  |-- Forecast Service
  |-- Battery Model
  |-- Tariff / Cost Model
  |-- Strategy Validation
  |-- Audit Log
```

## 数据交互建议

真实系统中，Agent 与页面建议采用草稿式交互，而不是直接保存。

建议接口包括：

```text
POST /sites/{siteId}/agent/intent
解析用户自然语言目标，返回意图、假设、追问或确认请求

POST /sites/{siteId}/agent/intent/{intentId}/confirm
用户确认 Agent 对目标的理解，冻结 intent

POST /sites/{siteId}/mpc-input/precheck
检查站点配置、实时遥测、预测和页面草稿是否足够生成 MPC 输入

GET /sites/{siteId}/strategy/current
获取当前策略配置

GET /sites/{siteId}/forecast?range=24h
获取未来趋势预测

POST /sites/{siteId}/strategy/proposals
基于已确认 intent 和页面上下文生成 MPC 策略草案

POST /sites/{siteId}/strategy/validate
校验策略草案是否越限或存在风险

PUT /sites/{siteId}/strategy/draft
用户确认后写入草稿

POST /sites/{siteId}/strategy/save
最终保存策略
```

关键点是：`proposal`、`draft`、`save` 应该分开。

### 缺失数据和前端入口

后端 `precheck` 必须返回缺失项分类，前端根据分类显示不同入口。用户不能随意补设备真实能力，实时数据也不能手填。

| 缺失类型 | 示例 | 前端入口 | 谁能处理 |
| --- | --- | --- | --- |
| `professional_config` | 电池容量、PCS 额定功率、并网容量 | Site settings / Commissioning | 工程师、管理员 |
| `realtime_telemetry` | SoC、PCS 状态、告警 | Data readiness / Device status | 系统数据源或运维 |
| `external_rule` | tariff、电价、合同规则 | Tariff settings / Import | 财务、运维、管理员 |
| `user_strategy_input` | 控制窗口、用户 cap、策略目标 | Strategy form / Agent chat | 当前用户 |
| `fallback_available` | 预测使用 fallback | Agent data quality card | 用户可继续试算，但必须看到 warning |

所有缺失项都应进入 `quality_report`。如果缺失的是专业固定参数，前端只提供跳转和说明，不提供普通用户输入框。

## 安全与确认机制

能源策略配置属于会影响设备运行和经济收益的业务动作，因此建议分为三类权限：

| 行为 | 是否需要确认 | 示例 |
| --- | --- | --- |
| 读取和解释 | 不需要 | 查看预测、解释当前策略 |
| 写入表单草稿 | 需要确认 | Apply to form |
| 保存或下发策略 | 需要强确认 | Save strategy / Dispatch strategy |

Agent 面板中应该始终显示权限状态，例如：

```text
Authority: Confirm before apply
```

这样用户能明确知道 Agent 不会绕过确认直接修改配置。

## 后端 Agent 整体设计流程

真实后端建议把 Agent 做成“策略草案编排层”，而不是让大模型或对话逻辑直接修改控制策略。Agent 负责理解用户目标、组织页面上下文、调用 MPC 试算、解释结果、生成可确认草案；真正保存和下发仍由用户显式触发。

推荐整体链路如下：

```text
Strategy Configuration Page
  |
  |-- page form state
  |-- site id / current strategy
  |-- user objective
  v
Agent Backend
  |
  |-- API Layer
  |-- Agent Orchestrator
  |-- Intent Understanding
  |-- Proposal Builder
  |-- Safety Validator
  |-- MPC Runner Adapter
  |-- Explanation Builder
  |-- Draft / Audit Store
  v
MPC Controller Pipeline
  |
  |-- data_tool
  |-- validator_tool for input.json
  |-- mpc_tool
  |-- validator_tool for output.json
  |-- viz_tool
  v
Proposal Response
  |
  |-- proposed changes
  |-- reason
  |-- estimated impact
  |-- risk and validation result
  |-- chart data / artifacts
  |-- next suggestion
```

一次完整请求建议按以下顺序执行：

1. 前端提交用户目标、当前表单值、站点 ID、预测版本号。
2. Agent 读取当前策略、站点能力、电价、负荷、光伏和电池 SoC 等上下文。
3. Intent Understanding 将自然语言目标转成受控意图，例如 `profit`、`peak_shaving`、`balanced`、`lifetime`。
4. Proposal Builder 根据意图生成候选策略草案和字段变更 diff。
5. Safety Validator 先做确定性校验，例如功率上限、SoC 范围、时间窗口、必填字段和权限。
6. MPC Runner Adapter 使用候选参数调用 MPC pipeline 试算，不允许跳过校验步骤。
7. Explanation Builder 根据预测、MPC 输出和 KPI 生成原因、预估影响、风险说明和下一步建议。
8. 前端展示草案，等待用户点击 `Apply to form`。
9. 用户确认后调用草稿接口，只写入页面草稿或后台 draft，不直接 save。
10. 用户最终点击主页面 `Save strategy` 后，才保存策略并记录审计日志。

## MPC 接入约束

`MPC控制器主体` 应作为后端 Agent 的计算服务或本地适配器使用，建议保留 legacy controller 的稳定边界。Agent 不直接改写控制器内部逻辑，而是通过新增 adapter 包装现有工具模块。

关键约束：

- 必须保持 pipeline 顺序：data -> input validation -> MPC -> output validation -> visualization / metrics。
- JSON 是 Agent 和 MPC 之间的唯一数据接口。
- 每次 proposal 试算应使用独立 `run_id` 工作目录，例如 `Agent/var/runs/{runId}/input.json`、`output.json`、`plots/`，避免覆盖共享的 `data/processed` 文件。
- Excel 源文件应视为参考输入，不做原地修改。
- MPC 运行结果需要返回结构化指标，而不只返回图片，例如峰值降低、成本变化、SoC 最低值、末端 SoC、风险等级。

### 参数映射建议

| 页面字段 | Agent 内部字段 | MPC 参数或处理方式 |
| --- | --- | --- |
| Primary strategy: Cost optimization | `objective=profit` | `mode=profit` |
| Primary strategy: Peak shaving | `objective=peak_shaving` | `mode=peak_shaving` |
| Secondary focus: Protect battery health | `battery_priority=lifetime` | `mode=lifetime` 或提高退化权重 |
| Grid import cap | `grid_import_cap_kw` | `p_grid_buy_max_kw` |
| Grid export cap | `grid_export_cap_kw` | `p_grid_sell_max_kw` |
| Reserve minimum | `soc_min_pct` | 当前 controller 未完整暴露逐时 SoC 下限，短期作为安全校验和草稿字段，后续通过专门改造接入 |
| Maximum discharge | `max_discharge_pct` | 需要先明确业务含义，再映射到 SoC 或放电功率约束 |
| Control window | `control_window` | 短期用于解释和建议，后续可扩展为分时权重或分时约束 |

## 后端实施步骤

建议按 MVP 到可生产化的顺序推进：

1. 搭建后端骨架：在 `Agent` 目录创建 FastAPI 应用，划分 `api`、`schemas`、`services`、`repositories`、`adapters`。
2. 定义数据模型：创建 `StrategyContext`、`StrategyConfig`、`StrategyProposal`、`ProposedChange`、`ValidationIssue`、`ImpactMetrics`、`MpcRunResult` 等 schema。
3. 封装 MPC Runner：按 run_id 创建临时工作目录，调用 `data_tool`、`validator_tool`、`mpc_tool`、`viz_tool`，并保证失败时返回可解释错误。
4. 实现 proposal 接口：`POST /sites/{siteId}/strategy/proposals` 接收用户目标和页面上下文，返回草案、diff、原因、指标和图表数据。
5. 实现 validate 接口：`POST /sites/{siteId}/strategy/validate` 只做校验，不生成新草案，供 Recalculate 或 Save 前复核使用。
6. 实现 draft 接口：`PUT /sites/{siteId}/strategy/draft` 只在用户确认后写入草稿，并记录 proposal id、用户、时间和字段变化。
7. 实现 save 接口：`POST /sites/{siteId}/strategy/save` 需要强确认，只能保存已经验证通过的 draft。
8. 接入前端：将 `app.js` 中的固定 proposal 替换为真实接口调用，并加入 loading、error、validation warning、retry 状态。
9. 增加审计与回放：保存用户输入、Agent 建议、MPC 输入输出摘要、用户确认动作，支持后续追踪。
10. 后续优化：加入多轮修改、风险评分、Before / After 成本对比、策略版本管理和更细的电池约束参数。

## 视觉设计说明

整体视觉延续浅色 B 端控制台风格：

- 白色主背景
- 浅灰页面底色
- 蓝色作为主交互色
- 绿色表示收益、自发自用、电池友好
- 橙色表示峰值、注意事项
- 红色表示限制线、风险和越限

Agent 面板不采用强拟人化聊天机器人风格，而是设计为专业的策略配置助手。

## 后续可扩展方向

可以继续扩展以下能力：

- 根据用户输入动态生成不同策略草案。
- 接入真实后台预测数据。
- 增加策略风险评分。
- 增加 Before / After 成本对比。
- 增加策略保存前的强确认弹窗。
- 增加审计记录，例如谁在何时通过 Agent 应用了哪些建议。
- 支持多轮修改，例如“把这个方案调保守一点”。
- 增加异常提示，例如 SoC 不足、功率限制冲突、电价预测缺失。

## 本地预览

在文件夹中直接打开：

```text
index.html
```

即可查看页面。当前原型不依赖构建工具、框架或后端接口。

## 后端主体实现状态

当前仓库已经补齐 Strategy Agent 后端 MVP：

- `Agent/main.py`：FastAPI 应用入口。
- `Agent/api/routes.py`：README 中建议的 intent、precheck、forecast、proposal、validate、draft、save 接口。
- `Agent/services/llm_client.py`：GPT 意图解析入口，默认读取 `OPENAI_API_KEY` 和 `AGENT_GPT_MODEL`。
- `Agent/services/proposal_service.py`：编排 `MpcInputBuilder -> MPC input validator -> MPC runner -> output validator`。
- `Agent/repositories/agent_store.py`：JSON 文件审计与回放存储，写入 `Agent/var/agent/`。

本地启动：

```bash
pip install -r Agent/requirements.txt
uvicorn Agent.main:app --reload --host 127.0.0.1 --port 8000
```

GPT 配置：

```text
OPENAI_API_KEY=your_api_key
AGENT_GPT_MODEL=gpt-5.4
```

未配置 API key 时，后端会使用明确标记的 `offline_rule_fallback` 解析器，便于本地测试；生产环境应配置 OpenAI API key。

后端回归测试：

```bash
python -m unittest discover -s Agent/tests -v
python -m unittest discover -s Agent/mpc_input_builder/tests -v
```
