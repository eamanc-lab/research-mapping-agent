# CLAUDE.md — Research Mapping Agent

> 单文件背景档：项目是什么、长什么样、每个设计为什么这么定。
> 题目原文见 [`题目.md`](题目.md)；逐点对照解决方案见 [`挑战题方案.md`](挑战题方案.md)。
> 接手前先读这三个文件，不必再向用户索要背景。

---

## 一、项目背景

- **性质**：ColaOS「AI Agent 工程师」面试挑战题的交付工程。从一段模糊的招聘/调研需求出发，跑通
  检索 → 候选筛选 → 证据归因 → 质量复核 → 报告（Markdown + 结构化 JSON）。
- **核心立意**：题目明说「不是考谁 prompt 更长」。评的是**工作流拆解、中间状态管理、不确定信息
  处理、用工程手段压幻觉与失败风险**。所以本工程一切取舍都向「让模型输出稳定可控」倾斜。
- **框架**：**自研精简 Agent 框架，不用 LangChain/LangGraph**。思路移植自用户自己的「粉象 AI
  Brain」Java Agent 框架（Agent Loop + Tool Use + 可插拔件 + 类 LLM-log 的 trace store）。
- **去向**：将作为**开源仓库**提交。故密钥零硬编码、`.env` 不入库、规范优先。
- **技术栈**：Python；主循环=通义千问 `qwen-plus`（DashScope OpenAI 兼容模式）+ Reviewer=
  Google Gemini `gemini-2.5-flash`（OpenAI 兼容端点，跨模型；OpenAI gpt-4o-mini 仍可一行切回）；
  FastAPI + SSE（token 流式）；原生 JS 单页 = **Claude-app 式单线程对话**（叙述/追问
  逐 token 流出 + 内联折叠工具卡片 + 右侧报告/轨迹/重放 artifact 面板，「树影」主题，零前端框架）。
- **场景输入示例**：「找 5 位在 AI Agent / RAG / LangGraph 方向有实战经验的中文开发者」。

## 二、项目结构

```
core/                 框架内核（与业务节点解耦）
  agent_loop.py       ReAct 主循环 + RunContext + follow_up()（会话追问）+ _persist()
  schema.py           全部 Pydantic 模型（LLMResponse/Candidate/RankedCandidate/ReviewVerdict/FinalReport…）
  config.py           Config + 环境变量优先、.env 兜底的密钥加载；评分权重校验
  trace.py            SQLite TraceStore（run / llm_call_log / event / conversation）+ SSE 进程内发布订阅
  tool.py             Tool 抽象（节点即工具的注册壳）
  errors.py           分类异常
  llm/                可插拔模型层
    base.py           LLMClient 抽象（统一线协议 = OpenAI Chat Completions）+ generate_stream（仅对话层 token 流式，默认实现回退到 generate）
    openai_compatible.py  千问/Gemini/OpenAI 实际客户端（同一线协议，只差 base_url + key）
    decorators.py     装饰器三明治：Fallback(Logging(Retry(raw)))；4xx 不重试，429/5xx 重试
    factory.py        build_bundle / build_mock_bundle（mock_mode 仅看主模型；reviewer_mock 独立）
    mock.py           MockLLMClient（脚本 + 启发式，无 key 可跑通/可测）
    utils.py          extract_json / parse_model / llm_json（喂回自修，修复时放宽 max_tokens）
nodes/                六大职责 + 翻译工具，每个都是一个 Tool（非固定管线）
  planner.py searcher.py extractor.py ranker.py reviewer.py reporter.py
  translator.py（按需出多语言报告，保持 reporter 无 LLM）  _common.py
datasources/          base（SearchProvider/SearchCache/ProviderError）+ ddgs（site:白名单）/
                      wikipedia / github / gitee / huggingface / juejin / arxiv + local_mock 离线
                      （signal_score 先验：作者本人 surfaces > 元搜索）
prompts/              planner/extractor/ranker/reviewer/system_orchestrator 提示词（与代码分离）
web/                  server.py（FastAPI：/api/run /api/stream(SSE) /api/followup /api/llm_call /api/replay_call）
                      index.html + static/app.js + app.css（Claude-app 单线程：hero 空态→对话线程
                      ；token 流式叙述 + 内联工具卡片；右侧 artifact 面板三态=报告/全量轨迹/单调用详情+重放）
tests/                test_framework + test_cases(case1-7,投毒矩阵) + test_hardening + test_web + eval.py（共 34 用例，全 hermetic）
                      fixtures/mock_corpus.json
examples/             sample_input.md / sample_report.md / sample_result.json
cli.py config.yaml pyproject.toml README.md .env.example
```

## 三、核心设计与出发点（每个「为什么这么定」）

| 设计 | 出发点 / 背景 |
|------|---------------|
| **自研框架，不用 LangGraph** | 题目允许自实现状态机；自研能完整展示「我懂 Agent 怎么转」，且复用用户已验证的粉象 AI Brain 范式。固定 DAG 不算真 Agent。 |
| **节点即工具，Orchestrator 编排** | 六核心 Tool + `translate_report`（多语言追问场景），Agent 在循环里**自行决定调用顺序**（系统提示给「默认推荐工作流」但允许偏离，如 Reviewer 判证据不足 → 自己回头二次搜索；用户问"出日语报告" → 调 translate_report 不重跑流程）。对应评估维度「状态流/可扩展性/避免单条长 prompt」(20%)。 |
| **模型可插拔 + OpenAI 统一契约** | 所有模型逻辑过 `llm/base.LLMClient` + factory，节点零硬编码 provider。OpenAI Chat Completions 作线协议 → 任意兼容厂商即插即用。 |
| **主/审跨模型** | 主循环千问、Reviewer 用 Google Gemini（走 OpenAI 兼容端点）——**模型不能给自己的幻觉打分**。换厂家只动 `config.yaml` 的 `reviewer.provider / model`（已注册 `gemini` builder，OpenAI 仍保留）；无 reviewer key 时如实降级单模型并在报告标注，不假装。 |
| **装饰器三明治** | `Fallback(Logging(Retry(raw)))` 把重试/日志/兜底与业务正交解耦；4xx（含阿里内容审核 `data_inspection_failed`）不重试，429/超时/5xx 才重试，省 token 省时间。 |
| **结构化校验贯穿 + 自修复** | LLM 每个结构化输出过 Pydantic，失败走 `llm_json` 喂回自修 + 兜底，绝不让脏 JSON 流进下游。对应加分项「Zod/Pydantic 校验」。 |
| **反幻觉四层**（便宜→贵，代码可验证） | ① evidence-bound 提示（每字段须带 source_id + 原文 quote）→ ② **确定性引用校验**（代码层零 token，剥离悬空引用、无证据即丢弃，ROI 最高）→ ③ 跨模型 Reviewer（查 claim-quote 支撑/过度匹配，可触发二次搜索）→ ④ **置信度门控**（单源/低置信降权，`reporter.py` 强制标 `low`）。`test_case3` 投毒实证：悬空引用被层②100% 拦截。 |
| **抽取分批 + 单批故障隔离** | Extractor 是最易幻觉步骤；大 payload 易触发内容审核或截断。按批抽取，单批失败不拖垮整轮，all-batches-failed 才告警。 |
| **混合排序** | Ranker 出 5 维定性子分 + 理由（LLM 擅长「判断」），**代码做加权聚合算总分**（确定性、可复现、可审计——模型不该猜总分）。 |
| **Trace 全程落库** | SQLite 存 run/llm_call/event/conversation → 可观测、可复现、可调试；UI Trace 行可点开看完整 LLM 出入参并重放。对应加分项「可观测性」+ 评估「测试与评估」。 |
| **token 流式（仅对话层）** | `generate_stream` 让 orchestrator 叙述 + 追问答案逐 token 打字机式流出（Claude-app 手感）；**结构化节点（planner/extractor/ranker/reviewer）仍走 `generate` 整体返回过 Pydantic**——半截 JSON 无法校验，那里流式只会牺牲正确性。装饰器三明治为流式扩展：首 chunk 前可重试/切换 provider，已吐 token 不可回滚；Logging 累积后仍落**一条完整** llm_call_log（replay/可观测与同步路径完全一致）。token 走 trace 临时通道（不落库，省 SQLite），权威全文由 `final_answer` 事件 + llm_call_log 持久化。 |
| **会话追问（差异化亮点）** | 整段 run 上下文持久化，用户在**同一对话线程**对报告**分层渐进追问**（`/api/followup` + `agent_loop.follow_up`，答案 token 流式）。这是让评审眼睛一亮的点：把「人在环路」做成可对话澄清，而非一次性产出。 |
| **失败恢复全覆盖** | 搜索失败兜底、JSON 解析失败自修、非法输出 Pydantic 拦截、死循环阀门、安全网报告。对应加分项「失败恢复」。 |
| **成本控制** | 搜索 SQLite 缓存（provider,query）、来源总量封顶、待排序候选封顶、max_tokens 受控、4xx 不空转重试（含 429 `insufficient_quota` fail-fast，不浪费 3 次循环）、**单 run token 预算 + history 模板压缩**（上一轮 prompt_tokens > 60K 或 messages ≥ 30 触发，从 ctx 渲染 to-date summary 替换中间冗余 tool dump，零 LLM 成本）、**前缀缓存可插拔抽象**（`LLMClient.hint_cacheable_prefix`，OpenAI 兼容 no-op 依赖隐式，未来扩 QwenNative/Anthropic 显式 cache 不动调用点）。对应加分项「成本控制」。 |
| **无 key 可跑** | MockLLMClient（脚本 + 启发式）让评审零配置即可复现；25 个 pytest 全 hermetic。 |

## 四、不可破坏的设计约束（红线）

- **节点即工具，非死管线**：六职责都是 Tool，Orchestrator 在 Agent Loop 自行编排。不要改回固定 if-else 流水线。
- **模型可插拔**：模型逻辑必经 `core/llm/base.LLMClient` + factory，节点禁硬编码 provider。OpenAI Chat Completions 是统一线协议。
- **结构化校验贯穿**：LLM 结构化输出都过 Pydantic（`core/schema.py`），失败走 `llm_json` 自修 + 兜底，不绕过。
- **流式只限对话层**：`generate_stream` 仅供 orchestrator 叙述 / 追问；结构化节点必须 `generate` 整体返回再校验，**不要**把节点 JSON 改成流式（半截 JSON 无法 Pydantic 校验）。Logging 装饰器无论流式与否都只落**一条完整** llm_call_log。
- **History 压缩走确定性，不调 LLM**：`agent_loop._maybe_compact` 用 ctx 渲染 to-date summary 替换中间冗余 tool dump（system + user[0] + 最近 tool_call/tool_result 配对保留），不调 LLM——ctx 已是权威 state，让 LLM 复述只会引入新幻觉。截断点必须保证 tool_call/result 配对完整，否则破坏 OpenAI tool-calling 协议。
- **前缀缓存抽象不可下沉到调用点**：`LLMClient.hint_cacheable_prefix` 是 base 接口，OpenAI 兼容 client 是 no-op 依赖隐式 cache。Orchestrator 调用点永远 provider-agnostic（"调一次接口"）；要支持显式 cache 是**新增实现类**而不是在调用点分发——这就是题目"可插拔"的真实落地。
- **Reporter 永远不调 LLM**：模板渲染零幻觉表面。多语言交付走 `translate_report` 单独工具（保住 reporter 的无 LLM 红线），不要把翻译逻辑塞回 reporter 内部。
- **反幻觉四层不可削（且已"长牙"，勿退化）**：① evidence-bound 提示 → ② **确定性 grounding**（`nodes/_common.py`：source_id 存在 ∧ quote 为来源原文逐字子串 ∧ url 一致；`extractor` 与 `reviewer` 双层执行）→ ③ 跨模型 Reviewer **fail-closed**（漏审/LLM 异常 → `unreviewed`，**绝不默认 pass**）→ ④ 置信门控 + ranker `evidence_ids` 过滤到候选自身证据。**不要把②退回"只查 source_id"**，那是被评审挑出的 P0 老洞。
- **二次搜索＝确定性安全网，非死管线**：`needs_second_search` 由 Agent 自主消化；仅当它未消化就想收尾且轮数允许时，`agent_loop` 拦截**一次**强制 `search_web`。不要改成强制全流程（踩架构红线），也不要删掉这个兜底。
- **Trace 不可静默**：新增关键步骤要 `tracer.log_event`；TraceStore 是**每线程 SQLite 连接**（web 多线程），写加锁、读各连接，勿退回单连接共享。
- **安全不可削**：前端 Markdown 链接必须过 URL scheme 白名单（拒 `javascript:` 等）；`/api/replay_call` 仅本机 + 限额；`/api/run` 有并发上限 + token 预算硬顶。开源交付前轮换 `.env` 真 key。
- **配置零硬编码**：走 `config.yaml` / 环境变量；`scoring_weights` 的 key 集必须 == `DIMENSIONS`（config 有校验）；密钥**先读环境变量，无再读 `.env`**；`.env` 与 `.claude/` 永不入库。无 key 必须能 mock 跑通。

## 五、关键事实速查（改文档前先核对，勿凭记忆）

- 五个评分维度与权重：`direction_match .25 / engineering_depth .25 / risk_management .15 / work_habits .15 / influence_evidence .20`（和必为 1.0，config 有校验）。
- **七类真实信息源 + 离线兜底**（默认 providers 顺序 = 按 signal_score 降序）：
  `github`(0.95) / `huggingface`(0.95) / `gitee`(0.90) / `arxiv`(0.85) /
  `juejin`(0.65) / `wikipedia`(0.55) / `ddgs`(0.40，已加 site: 白名单)；
  外加 `local_mock` 离线。每个 SourceDoc 带 `signal_score` 字段（`core.schema.SOURCE_SIGNAL`），
  extractor 按 signal_score 降序送入 LLM；reviewer 标注"证据全部低信号源"为软风险。
  GitHub/Gitee 取证已加深（owner profile / 顶仓 README / 更丰富元数据，enrichment 失败优雅降级）。
- 测试：`pytest` **33** 个用例（test_framework + test_cases case1-7 含投毒矩阵 + test_hardening
  二次搜索全链路 / 伪 url / 各 provider 5xx 与异常 / **history 压缩触发** /
  **translate_report 引用保留** / **DDGS site: 白名单注入** / **extractor signal_score 排序** /
  **reviewer 低信号源 risk** + test_web FastAPI smoke）+ `tests/eval.py`，均 hermetic、须全绿/PASS。
- 共识优化已落地（详见 `优化报告.md`+`runs/_debate.md`）：P0-1 quote/URL grounding、P0-2 ranker evidence_ids 校验、P0-3 Reviewer fail-closed、二次搜索安全网、URL 白名单、replay 鉴权限额、缓存 success/error 语义、TraceStore 每线程连接、并发上限/cancel、token 预算、中文维度名、附录元信息。
- 仍未做（刻意，诚实标注）：**向量检索=有意未做**（§任务三-4 给 10 万级方案）；**eval 进阶指标 / 前端 inspect by-id** = 后续 P2，未做完不得在文档写"已做"。
- HITL 邮件确认**已实现**（`nodes/outreach.py` + `/api/outreach/approve` + UI 待审 card；`OutreachDraft.approved` 默认 False，仅用户显式确认才入报告）。真实样例 artifact `examples/real-sample-2026-05-22/` 已加（真 key 快照 + README 说明非确定性）。
- examples/ 是 **MOCK 离线产物**（文件内已醒目标注），重生成须置空环境变量否则 `.env` 会回填真 key 走真实联网。

## 六、验证（改动后必跑，再交付）

```bash
python -m pytest -q          # 34 用例必须全绿
python -m tests.eval         # 必须 PASS（schema/引用/反幻觉/二次搜索）
python cli.py --serve        # 手测 UI（树影主题、追问、Trace 重放）
```

## 七、协作约定

- 全程中文输出。
- 密钥环境变量优先、`.env` 兜底；README 写清规范；开源前提醒用户轮换 `.env` 里的真 key。
- 提交/推送仅在用户明确要求时；提交信息结尾加 `Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>`；提交前断言无 `.env`/`.claude/`/`.db`/`.png` 入暂存。
- 文档「一点要符合事实」：任何「已实现」须能在标注文件核验，未实现项明确列出，不硬编码会失效的数字（如 commit 数）。
