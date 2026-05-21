> ⚠️ **本文件为 MOCK 离线示例**（无 API key 时的确定性产物，候选人来自内置离线语料 `tests/fixtures/mock_corpus.json`，**非真实推荐**）。真实运行请配置 `DASHSCOPE_API_KEY` 后执行 README 命令；真实结果随检索时点变化，不固定。

# Research Mapping Report

**需求**：我们想找 5 位在 AI Agent / RAG / LangGraph 方向有实战经验的中文开发者，最好有 GitHub、博客或公开项目

> 针对「我们想找 5 位在 AI Agent / RAG / LangGraph 方向有实战经验的中文开发者，最好有 GitHub、博客或公开项目」共检索 7 个来源，去重并以 evidence-bound 方式抽取，经确定性引用校验与Reviewer 复核，最终推荐 5 位候选人：林清 (Lin Qing)、赵宇 (Zhao Yu)、孙绮 (Sun Qi)、罗一帆 (Luo Yifan)、韦然 (Wei Ran)。未通过复核者已剔除或降级，所有结论均带可溯源引用。

## 推荐候选人

### 1. 林清 (Lin Qing)  ·  综合 74.7 / 100  ·  置信度 medium
`gh:linqing-rag`

| 维度 | 分数 | 依据 |
|---|---:|---|
| 方向匹配 | 74 | 由信号推断：direction_match [S1] |
| 工程深度 | 80 | 由信号推断：engineering_depth [S1] |
| 风险意识 | 85 | 由信号推断：risk_management [S1] |
| 工程习惯 | 74 | 由信号推断：work_habits [S1] |
| 影响力证据 | 81 | 由信号推断：influence_evidence [S1] |

**技术方向**：RAG · AI Agent

**技能图谱**：rag · retrieval · reranker · evaluation

**代表作品**：
- [ragline](https://github.com/linqing-rag/ragline) — 模块化 RAG 框架，内置评测与 reranker
- [rag-evals](https://github.com/linqing-rag/rag-evals) — RAG 召回/忠实度评测集

**公开链接**：[https://github.com/linqing-rag](https://github.com/linqing-rag) · [https://linqing.dev/blog](https://linqing.dev/blog)

**推荐理由**：林清 (Lin Qing) 在 RAG, AI Agent 方向有公开作品佐证。（置信门控 ×0.95：medium 置信/证据有限）

**证据（可溯源）**：
- [S1](https://github.com/linqing-rag/ragline) “linqing-rag/ragline: a modular RAG framework with built-in faithfulness eval, 2.1k stars, 480 commits in the last year, tests and docs present.”

**风险 / 不确定性**：
- 框架更新快，API 仍在演进

### 2. 赵宇 (Zhao Yu)  ·  综合 71.7 / 100  ·  置信度 medium
`gh:zhao-agent`

| 维度 | 分数 | 依据 |
|---|---:|---|
| 方向匹配 | 74 | 由信号推断：direction_match [S2] |
| 工程深度 | 80 | 由信号推断：engineering_depth [S2] |
| 风险意识 | 85 | 由信号推断：risk_management [S2] |
| 工程习惯 | 68 | 由信号推断：work_habits [S2] |
| 影响力证据 | 70 | 由信号推断：influence_evidence [S2] |

**技术方向**：AI Agent · LangGraph

**技能图谱**：agent · langgraph · state machine · orchestration

**代表作品**：
- [flowmind](https://github.com/zhao-agent/flowmind) — 基于状态机的多智能体编排库，LangGraph 风格
- [flowmind-examples](https://github.com/zhao-agent/flowmind-examples) — 可运行的 agent 编排示例集

**公开链接**：[https://github.com/zhao-agent](https://github.com/zhao-agent) · [https://zhaoyu.tech](https://zhaoyu.tech)

**推荐理由**：赵宇 (Zhao Yu) 在 AI Agent, LangGraph 方向有公开作品佐证。（置信门控 ×0.95：medium 置信/证据有限）

**证据（可溯源）**：
- [S2](https://github.com/zhao-agent/flowmind) “zhao-agent/flowmind: a state-machine multi-agent orchestration library, 1.6k stars, active issues with timely maintainer replies.”

**风险 / 不确定性**：
- 单一维护者，巴士因子较低

### 3. 孙绮 (Sun Qi)  ·  综合 65.5 / 100  ·  置信度 medium
`gh:sunqi-tools`

| 维度 | 分数 | 依据 |
|---|---:|---|
| 方向匹配 | 74 | 由信号推断：direction_match [S5] |
| 工程深度 | 65 | 由信号推断：engineering_depth [S5] |
| 风险意识 | 85 | 由信号推断：risk_management [S5] |
| 工程习惯 | 66 | 由信号推断：work_habits [S5] |
| 影响力证据 | 58 | 由信号推断：influence_evidence [S5] |

**技术方向**：AI Agent · Tool Use

**技能图谱**：function calling · tool use · schema · pydantic

**代表作品**：
- [toolforge](https://github.com/sunqi-tools/toolforge) — 从 Pydantic 模型自动生成 function-calling schema 的库

**公开链接**：[https://github.com/sunqi-tools](https://github.com/sunqi-tools) · [https://sunqi.dev](https://sunqi.dev)

**推荐理由**：孙绮 (Sun Qi) 在 AI Agent, Tool Use 方向有公开作品佐证。（置信门控 ×0.95：medium 置信/证据有限）

**证据（可溯源）**：
- [S5](https://github.com/sunqi-tools/toolforge) “sunqi-tools/toolforge: auto-generates function-calling schemas from Pydantic models, 1.1k stars, strong test suite.”

**风险 / 不确定性**：
- 与具体框架耦合度需评估

### 4. 罗一帆 (Luo Yifan)  ·  综合 64.6 / 100  ·  置信度 medium
`gh:luo-vecdb`

| 维度 | 分数 | 依据 |
|---|---:|---|
| 方向匹配 | 74 | 由信号推断：direction_match [S7] |
| 工程深度 | 65 | 由信号推断：engineering_depth [S7] |
| 风险意识 | 85 | 由信号推断：risk_management [S7] |
| 工程习惯 | 50 | 由信号推断：work_habits [S7] |
| 影响力证据 | 64 | 由信号推断：influence_evidence [S7] |

**技术方向**：RAG · Retrieval

**技能图谱**：hybrid retrieval · bm25 · dense · vector

**代表作品**：
- [hybrid-retrieval](https://github.com/luo-vecdb/hybrid-retrieval) — BM25 + dense 混合检索与两段式排序

**公开链接**：[https://github.com/luo-vecdb](https://github.com/luo-vecdb)

**推荐理由**：罗一帆 (Luo Yifan) 在 RAG, Retrieval 方向有公开作品佐证。（置信门控 ×0.95：medium 置信/证据有限）

**证据（可溯源）**：
- [S7](https://github.com/luo-vecdb/hybrid-retrieval) “luo-vecdb/hybrid-retrieval: BM25+dense hybrid retrieval with two-stage ranking, 1.4k stars, benchmark scripts included.”

**风险 / 不确定性**：
- 主要为研究原型，生产化程度一般

### 5. 韦然 (Wei Ran)  ·  综合 63.8 / 100  ·  置信度 medium
`gh:wei-prompt`

| 维度 | 分数 | 依据 |
|---|---:|---|
| 方向匹配 | 74 | 由信号推断：direction_match [S6] |
| 工程深度 | 65 | 由信号推断：engineering_depth [S6] |
| 风险意识 | 85 | 由信号推断：risk_management [S6] |
| 工程习惯 | 63 | 由信号推断：work_habits [S6] |
| 影响力证据 | 51 | 由信号推断：influence_evidence [S6] |

**技术方向**：Prompt Engineering · AI Agent

**技能图谱**：prompt · evaluation · guardrails

**代表作品**：
- [prompt-lab](https://github.com/wei-prompt/prompt-lab) — 提示词实验与守护栏（结构化校验）工具

**公开链接**：[https://github.com/wei-prompt](https://github.com/wei-prompt) · [https://weiran.blog](https://weiran.blog)

**推荐理由**：韦然 (Wei Ran) 在 Prompt Engineering, AI Agent 方向有公开作品佐证。（置信门控 ×0.95：medium 置信/证据有限）

**证据（可溯源）**：
- [S6](https://github.com/wei-prompt/prompt-lab) “wei-prompt/prompt-lab: prompt experimentation with structured-output guardrails, 860 stars, active blog with engineering write-ups.”

**风险 / 不确定性**：
- 项目以个人实验为主，团队协作记录少

## 方法论
plan_research → search_web → extract_candidates（evidence-bound + 确定性引用校验）→ score_and_rank（LLM 出维度子分 + 代码加权聚合）→ review_candidates（确定性引用校验 + 跨模型 Reviewer）→ write_report

## 整体风险与不确定性
- 同名混淆
- 单一来源不足以佐证
- 活跃度可能已过时
- 当前为 mock 模式：示例数据，非真实联网检索。配置 DASHSCOPE_API_KEY 后为真实结果。
- 成本观测：LLM 调用 11 次，累计约 270 tokens（缓存命中 0），单轮预算上限 200,000

## 来源附录
- **[S1]** [林清 (Lin Qing)](https://github.com/linqing-rag/ragline) — *经离线示例数据检索* · 抓取于 2026-05-19T17:29:42+00:00
  > linqing-rag/ragline: a modular RAG framework with built-in faithfulness eval, 2.1k stars, 480 commits in the last year, tests and docs present.
- **[S2]** [赵宇 (Zhao Yu)](https://github.com/zhao-agent/flowmind) — *经离线示例数据检索* · 抓取于 2026-05-19T17:29:42+00:00
  > zhao-agent/flowmind: a state-machine multi-agent orchestration library, 1.6k stars, active issues with timely maintainer replies.
- **[S3]** [沐岩 (Mu Yan)](https://github.com/muyan-cc/claude-code-kit) — *经离线示例数据检索* · 抓取于 2026-05-19T17:29:42+00:00
  > muyan-cc/claude-code-kit: a curated Claude Code skills & hooks toolkit, 980 stars, thorough README, weekly releases.
- **[S4]** [陈墨 (Chen Mo)](https://github.com/chen-llmops/agent-eval) — *经离线示例数据检索* · 抓取于 2026-05-19T17:29:42+00:00
  > chen-llmops/agent-eval: an agent regression-evaluation framework with rubric support, 720 stars, CI and tests configured.
- **[S5]** [孙绮 (Sun Qi)](https://github.com/sunqi-tools/toolforge) — *经离线示例数据检索* · 抓取于 2026-05-19T17:29:42+00:00
  > sunqi-tools/toolforge: auto-generates function-calling schemas from Pydantic models, 1.1k stars, strong test suite.
- **[S6]** [韦然 (Wei Ran)](https://github.com/wei-prompt/prompt-lab) — *经离线示例数据检索* · 抓取于 2026-05-19T17:29:42+00:00
  > wei-prompt/prompt-lab: prompt experimentation with structured-output guardrails, 860 stars, active blog with engineering write-ups.
- **[S7]** [罗一帆 (Luo Yifan)](https://github.com/luo-vecdb/hybrid-retrieval) — *经离线示例数据检索* · 抓取于 2026-05-19T17:29:42+00:00
  > luo-vecdb/hybrid-retrieval: BM25+dense hybrid retrieval with two-stage ranking, 1.4k stars, benchmark scripts included.

