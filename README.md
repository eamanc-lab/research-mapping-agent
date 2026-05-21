# Research Mapping Agent

从一句模糊的招聘 / 调研需求出发，自动完成 **检索 → 抽取 → 打分排序 → 反幻觉复核 → 报告**，
产出**每个结论都可溯源**的 Markdown 报告与结构化 JSON。

不是用 LangChain / LangGraph，而是**自研一套精简 Agent 框架**（Agent Loop + Tool Use +
可插拔模型 + Trace），思路移植自我此前在某个 Java 工程里写过的 Agent 框架——
这道题的核心不是工具质量（数据可 mock），而是**用工程手段把模型输出管稳**。

```
                    ┌─────────── Agent Loop (ReAct) ───────────┐
  需求 ──▶ Orchestrator ──▶ 选择下一个 Tool ──▶ 执行 ──▶ 结果回填 ─┘ (循环, 硬轮数上限)
                    │
   节点即工具(非死管线): plan_research · search_web · extract_candidates
                       · score_and_rank · review_candidates · write_report
                       · translate_report · compose_outreach (HITL)
                    │
   可插拔模型: 主循环=通义千问  Reviewer=Gemini(OpenAI 兼容端点,跨模型反幻觉)  无 key=确定性 mock
                    │
   全程 Trace 落 SQLite: 可观测 / 可复写 / 可调试 (Web 控制台 + 回放)
```

### 一张图看 Agent 在干什么（真实运行截图）

![Agent 自主编排 · 多语言报告 · Reviewer 复核](docs/screenshots/agent_demo.png)

这张截图同时佐证了几件题目重点考察的事——**靠的不是固定 pipeline，而是 Agent 真的在自主编排**：

- **左侧 thread**：在 `Searcher` / `Reviewer` 之上，**多出了一个 `Translator · 多语言版本` 节点**——
  用户追问"改成法语"，Orchestrator 看到当前 ctx 已有报告，**自主选择**调
  `translate_report` 而**不再重跑** plan→search→extract→rank→review。固定 DAG
  做不到这件事（流程顺序写死），这正是题目"避免单条长 prompt / 状态流"考点要的"真 Agent"。
- **新弹出的 `🇫🇷 Français 报告` doc-card**：translator 工具产出的本地化副本，
  `[S#]` 引用 marker 全程保留（跨语言溯源不丢），点击可在右侧打开法语版。
- **Reviewer 工具卡的 verdicts JSON 展开**：可以直接看到 `pass / hallucination /
  insufficient_evidence` 逐人裁决，不是黑盒；右上角 `gemini/gemini-2.5-flash`
  tag 表明这次复核**真的跨到了 Gemini**（不是 mock）。
- **右侧 artifact 面板**：候选人 5 维评分 + 推荐理由 + 全部 `[S#]` 证据 + 可
  溯源链接，证据全是真实搜索结果，不是 hard-coded。
- **顶部"已确认到剪贴板" toast**：每个工具卡内部可一键复制完整 LLM 出入参，
  方便评审复现/反推一次具体调用。

每一步发生了什么、**用的是真模型还是 mock**、**走的是哪个 provider**——
trace 都落到 SQLite，整轮可在 UI 重放（见 [可观测性 / Trace](#架构与关键取舍)）。

### 另一张图：HITL 显式入口 + 联系话术草稿矩阵

![候选人推荐报告 · 联系话术 HITL launcher](docs/screenshots/agent_recommend.png)

这张截图佐证题目加分项「**Human-in-the-loop：生成联系话术或发送邮件前需要用户确认**」**真的做了显式 UI 入口**，不是埋在追问框里靠用户猜口令：

- **「联系话术（HITL）」面板**：报告落地后 4 位候选人 × 3 个 channel（email / github / linkedin）
  一键起草——channel 决定语气与长度（email ≤ 220 字含 Subject，DM ≤ 140 字）
- **默认 `approved=False`**：起草后弹出**琥珀色待审草稿卡片**（见 agent_demo.png），
  用户审阅文字 / 直接编辑 / 点「**✅ 确认草稿 · 写入最终报告**」之后，
  才被 reporter 写进报告「联系话术（人工已确认）」节 +
  `result.json.outreach[id].approved=true`。**未确认的草稿绝不入报告**——
  这就是 HITL 闭环在工程上的硬定义
- **草稿用自然链接而非内部 `[S#]` 标记**：邮件是要被复制出去发给候选人的，
  `S24` 这种是工程内部 source id 对外人无意义；prompt 强制让 LLM 用
  `[作品名](URL)` 这种 Markdown 链接，「所见即所发」。报告内部的 `[S#]`
  仍保留作为可溯源 cite-chip（点击展开证据），与对外发送的草稿是两套语义
- **底部边界声明**：「本工程不真实发送邮件 — `确认草稿`只是把它写进最终报告 +
  `result.json.outreach[id]`（approved=true）」——工程边界对评审说清楚，不假装"已发送"

---

## 安装与运行

```bash
# Python ≥ 3.10（与 pyproject.toml 同源；不依赖 3.11 的 tomllib）
pip install -r requirements.txt
# 或：pip install -e .            （等价，使用 pyproject）

# 1) CLI（无任何 key 也能跑：自动进入确定性 mock 离线模式）
python cli.py "我们想找 5 位在 AI Agent / RAG / LangGraph 方向有实战经验的中文开发者"
python cli.py "..." --json          # 输出结构化 JSON

# 2) Web 控制台（Claude-app 式单对话流：执行过程 token 流式 + 报告 artifact + 轨迹/重放）
python cli.py --serve               # → http://127.0.0.1:8000

# 3) 测试 & 评估
python -m pytest -q                 # 34 个用例（全 hermetic，不联网/不依赖 .env）
python -m tests.eval                # 质量评估（schema 合规 / 引用悬空率 / 反幻觉拦截 / 二次搜索）
```

### 配置 API Key（环境变量优先，开源安全）

**一个都不配也能跑**（自动 mock 模式）。需要真实模型时，**推荐用环境变量**——
`export` 一次即可，启动命令无需任何改动：

```bash
export DASHSCOPE_API_KEY=sk-xxx        # 主循环（通义千问 / 百炼，OpenAI 兼容）
export GEMINI_API_KEY=AIza_xxx         # 可选：Reviewer 跨模型反幻觉（Gemini OpenAI 兼容端点）
# export OPENAI_API_KEY=sk-xxx         # 备选：把 reviewer.provider 改回 openai 即用
export GITHUB_TOKEN=ghp_xxx            # 可选：解除 GitHub 检索限流
export GITEE_TOKEN=xxx                 # 可选：解除 Gitee 检索限流（中文开发者主战场）
python cli.py --serve
```

**密钥解析优先级（代码强制约定）**：

```
真实进程环境变量  >  .env 文件  >  未设置(→mock)
```

- 真实环境变量**永远优先**，`.env` 只在该变量未设置时兜底，**绝不覆盖**真实环境变量
  （见 `core/config.py` 的约定注释）。
- `.env` 仅为**本地便利**：`cp .env.example .env` 填值即可；它已被 `.gitignore`，
  **永不提交**，仓库只含 `.env.example`（空模板）。`git check-ignore .env` 可自验。
- 启动会打印一行**不含密钥值**的来源摘要，便于一眼确认：
  `[keys] DASHSCOPE_API_KEY=environment  GEMINI_API_KEY=dotenv  GITHUB_TOKEN=missing`
  （取值 `environment` / `dotenv` / `missing`）。
- 安全铁律：永不 `git add -f .env`；若不慎泄漏立即在平台轮换该 key。

| 变量 | 用途 | 缺失后果 |
|---|---|---|
| `DASHSCOPE_API_KEY` | 主循环（通义千问，OpenAI 兼容模式） | 该 provider 降级为 mock |
| `GEMINI_API_KEY` | Reviewer 默认 provider（Google Gemini，OpenAI 兼容端点） | Reviewer 降级为 mock |
| `OPENAI_API_KEY` | Reviewer 备选 provider（在 `config.yaml` 切回 openai 时启用） | 切回后才需要 |
| `GITHUB_TOKEN` | GitHub 检索（只读 PAT 即可） | 限流 ~10 次/分（仍可用） |
| `GITEE_TOKEN` | Gitee 检索（可选 PAT） | 匿名仍可用，PAT 提升频次 |

模型 / 轮数 / 评分权重 / 数据源全部在 `config.yaml`，**代码零硬编码**。
扩展豆包/DeepSeek 等：实现 `core/llm/base.LLMClient` 并在 `core/llm/factory._BUILDERS`
注册一行即可，其余不动。

---

## 架构与关键取舍

| 层 | 文件 | 设计 |
|---|---|---|
| 模型抽象 | `core/llm/` | 单接口 `LLMClient.generate`（+ 可选 `generate_stream` token 流式，**仅**用于对话叙述/追问；结构化节点仍整体返回过 Pydantic）；OpenAI Chat Completions 为统一线协议；千问走 DashScope `/compatible-mode/v1`。装饰器三明治 `Fallback(Logging(Retry(raw)))`——移植自此前 Java 工程里最高 ROI 的模式，流式下首 token 前可重试/兜底、Logging 仍落全量一条 |
| Agent Loop | `core/agent_loop.py` | ReAct；硬轮数上限；**tool_call/tool_result 强制配对回填（空也回填）**；连续同名调用→死循环阀强制出文本；无 tool_call 即终止；report 安全网 |
| Tool 抽象 | `core/tool.py` | `@tool` + Pydantic 入参 → 自动生成 function-calling schema（Pydantic 优雅替代此前 Java 工程里的反射方案）；dispatch 时校验，非法参数抛可恢复错误 |
| 结构化校验 | `core/schema.py` + `core/llm/utils.py` | 每个工具 I/O、最终报告都是 Pydantic 模型；LLM 输出 `model_validate`，失败把错误**喂回让模型自修一次**再兜底 |
| Trace | `core/trace.py` | SQLite 沿用此前 Java 工程里的 `llm_call_log` 思路：每次 LLM 请求/响应/usage/延迟/错误 + 时间线事件全入库；进程内 pub/sub 推 SSE。**可观测·可复写·可调试** |
| 节点 | `nodes/` | 6 个核心节点 + `translate_report` 多语言工具，各是一个 Tool；提示词分片在 `prompts/`（非单条巨型 prompt） |
| 数据源 | `datasources/` | `SearchProvider` 抽象 + `ProviderError`（区分 0 命中 vs 瞬时失败）+ 7 类真实源（GitHub/Gitee/HuggingFace/Juejin/arXiv/Wikipedia/DDGS（site: 白名单）） + `local_mock`；每条 `SourceDoc` 带 `signal_score` 先验；SQLite 按 (provider,query) 缓存 |

---

## 工程说明（任务三）

### 1. 为什么这样拆节点？哪些确定性、哪些交给 LLM？

**拆节点的原则是“按可失败性与可验证性切割”**：每个节点是一次**有明确输入输出契约
（Pydantic）的、可单独观测/重放/校验**的 Tool。它们**不是写死的管线**——
Orchestrator 在 Agent Loop 里根据情况自行编排（系统提示词只给“默认推荐工作流”，
但允许偏离，例如 Reviewer 判证据不足时自己回头再调 `search_web`）。固定流程就不算
真 Agent，这也是题目 20% 权重「避免单条长 prompt / 有状态流」的考点。

| 步骤 | 谁来做 | 理由 |
|---|---|---|
| 检索调用、去重、**引用存在性校验**、加权聚合、trace 落库、重试兜底 | **确定性代码** | 这些有唯一正确答案，交给 LLM 只会引入不确定性与幻觉 |
| 意图解析(Planner)、证据抽取(Extractor)、各维度定性子分(Ranker)、claim-quote 复核(Reviewer) | **LLM** | 这些是“判断”，没有确定算法 |
| 排序 | **混合** | LLM 出各维度子分+理由，**代码做加权聚合**——最终分可复现、可审计，不让模型猜总分 |

### 2. 哪一步最容易幻觉？如何发现与控制？

**最危险的是 `extract_candidates` 抽取步**——模型最容易把检索内容补全、合并、
编造来源/链接/人物。控制按“便宜→贵”分层：

1. **Evidence-bound 抽取（提示层）**：每个字段必须带 `source_id` + 原文 `quote`，
   找不到就留空，禁止猜（`prompts/extractor.md`）。
2. **确定性 grounding 校验（代码层，零 token，最高 ROI）**：每条 evidence 必须
   ① `source_id` 真实存在 ② `quote` **规范化后为该来源原文的逐字子串** ③ `url`
   为空或等于该来源 url——任一不过即机械剥离，无 grounded 证据的候选人直接丢弃
   （`nodes/extractor.py` + `nodes/_common.py`，Reviewer 节点同样作防御性二次校验）。
   **真 source_id + 伪造 quote/url 也会被拦**——这才是 evidence-bound 的"牙齿"。
   并落 `citation_drop` / `citation_strip` trace 事件。
3. **跨模型 Reviewer（节点层，fail-closed）**：主循环用千问、Reviewer 用 Google Gemini
   `gemini-2.5-flash`（走 OpenAI 兼容端点；OpenAI gpt-4o-mini 改一行 `config.yaml` 即切回）——
   模型不给自己的幻觉打分；逐候选裁决 `pass/hallucination/insufficient_evidence/
   over_match`；**漏审或 Reviewer LLM 异常 → 标 `unreviewed`（绝不默认 pass）**、
   降置信并在报告显著标注"未完成语义复核"；payload 注入来源原文/链接/维度分以便
   独立验真；确定性层另查重复身份/共享公链。
4. **置信度门控（排序层）**：单源/低置信候选总分乘惩罚因子；Ranker 的
   `evidence_ids` 也过滤到该候选自身证据，幻觉/错配 evidence 的维度降权并标注。

测试：`test_case3`（悬空引用）、`test_case5`（真 source_id+伪 quote）、`test_case6`
（ranker 幻觉 evidence_id）、`test_case7`（reviewer fail-closed）、`test_hardening`
（伪 url）+ `tests/eval.py`——投毒一律被拦截/剔除/降级。

### 3. 搜索结果矛盾 / 证据不足怎么办？

- **证据不足**：Reviewer 判 `insufficient_evidence` 并 `needs_research=true`，
  回传 `needs_second_search`。Orchestrator **自主决定**如何处理（保留 Agent 自主
  编排，不写死管线）；但若它在该标志未消化前就想 `write_report`/收尾且轮数仍允许，
  **确定性安全网拦截一次**强制先 `search_web(suggested_query)` 再抽取→排序→复核
  （`core/agent_loop.py`；`test_case2` + `test_hardening` 全链路断言二次搜索真的发生）。
- **来源矛盾 / 单一来源**：抽取要求 `confidence` 按独立来源数判定，单源强制 `low`；
  排序对 low 置信确定性降权；Reviewer 对"高置信单源"加风险标注、重复身份判 `over_match`；
  报告每条结论列 `[S#]` 引用与原文 quote，把"依据强弱"透明交给读者判断。
- **彻底无证据**：宁可少推荐/明说“证据不足”，也不补全——提示词与代码双重保证。

### 4. 如果要支持 10 万条候选人数据，检索/缓存/排序怎么改造？

当前 MVP 是**实时关键词检索**（题目只要求关键词或向量二选一，且无静态语料），
不引入向量库属有意为之（避免过度设计）。规模化到 10 万时：

- **检索（首选 OpenSearch / Elasticsearch）**：从"实时搜索"转为"**离线索引 + 在线召回**"。
  10 万量级文本 + 向量混合检索的工业界标准答案 = **OpenSearch**（Apache 2.0，
  原生支持 BM25 全文 + `knn_vector` 字段做 dense 向量 + 一个 `multi_match`
  查询就能跑混合）；如果用云就是 **AWS OpenSearch Service** 或者 **ES**。
  好处：成熟（千万级也跑得动）、有 Dashboards 调试、单节点起步，扩展时直接加分片。
  轻量替代：单机用 **pgvector**（已有 Postgres 时零运维）、或纯向量 **Qdrant / Milvus**
  （召回更快但要自己拼 BM25 + vector 的 RRF 融合）；离线测试用 **FAISS** 内存索引。
  我们的 `SearchProvider` 现仅 `search(query,top_k)` 接口，为新增
  `OpenSearchProvider` / `VectorSearchProvider` 留了**插入点**，但 bulk ingest /
  index build / candidate store / pagination 等**均未落地**——是方向性设计，非
  "已预留可直接扩"，不夸大。**混合召回**：BM25 + dense 向量 RRF 融合，**两段式**
  （OpenSearch 粗召回 Top-1k → 特征打分 Top-50）。
- **缓存**：现 SQLite 查询缓存升级多级——embedding 向量缓存（按文本哈希避免重复
  embedding 成本）、召回结果缓存（按 query 哈希）、LLM 评分缓存（按 candidate
  内容哈希）；热数据走 **Redis**（TTL + LRU），冷数据回 SQLite/OpenSearch。
- **排序**：绝不对 10 万逐个调 LLM。**两段式**：① **确定性特征打分**（stars /
  活跃度 / 方向 TF-IDF / blog 出版频率）粗筛到 Top-50；② **只对 Top-50 调 LLM**
  出 5 维子分 + 代码加权聚合（沿用当前设计）；③ Reviewer 把关最终 5 人。成本/延迟
  从 O(10w) 降到 O(50)，且"代码加权"保留可复现可审计。
- **数据本身**：SQLite 单文件可装 10 万行（加索引/FTS5），**换库的真实动因是
  向量检索与并发写**，不是体积。OpenSearch 起步在 10-30 万规模性价比最高，再大
  考虑分片 + 副本。

> 关于成本控制：system prompt + 工具 schema 固定置顶吃前缀缓存（OpenAI 自动 / 千问隐式，
> trace 里 `cached_tokens` 可观测）；轮数 ≤8、单工具结果截断、重试 ≤3 指数退避——均在 `config.yaml`。

---

### 实战加固（真实模型联调发现并修复）

用真实通义千问 key 联调时，真实数据量/内容暴露了三个 mock 永远测不到的问题，已修并补了回归测试：

1. **`mock_mode` 语义过粗**：Reviewer 无 key（无论 OpenAI 还是现在的 Gemini）降级 mock，曾把整个系统（含真实联网检索）拖成离线。
   改为 `mock_mode` 只反映主循环，新增 `reviewer_mock` 单独表示跨模型复核降级（报告/UI 如实标注）。
   回归测试 `test_factory_mock_mode_reflects_main_only`。
2. **真实 web 片段触发内容安全 `data_inspection_failed`(400)**：单次全量塞入直接失败。
   改为 **分批抽取 + 单批故障隔离**——一批被拦只丢这一小批，其余正常产出。
3. **无谓重试放大故障**：确定性 4xx（含内容安全）原会重试 3 次再 fallback，纯浪费配额/延迟。
   `RetryDecorator` 改为只重试瞬时错误（429/5xx/超时），4xx 立即 fail-fast 进 fallback。
4. **结构化输出被 max_tokens 截断**：ranker 给 N 个候选 ×5 维写理由，JSON 超
   2048 token 被腰斩 → 校验失败 → 整步失败、0 候选。改为 `max_tokens=4096`
   + ranker 提示词强制 minified/精简 + `llm_json` 修复轮加大 token 预算
   + ranker 入参防御性 cap，真 key 复跑已稳定产出带证据的候选人。

真实联调结果：真 qwen-plus 驱动 + 真实 DDGS 检索，evidence-bound 抽出真实 GitHub 开发者，
引用可溯源、零编造。

### 共识优化（Codex⇄Claude 双评审第二轮加固）

让 Codex(gpt-5.5) 以最挑剔评委身份全方位挑刺、逐行回源码客观对辩、2 轮达成共识
（全程留痕 `runs/_debate.md`，结论 `优化报告.md`），据此**已落地**：

- **P0-1 quote/URL grounding**：引用校验从"只查 source_id"升级为"必须是来源原文
  逐字子串 + url 一致"——这是反幻觉最大的洞，README §2 的"确定性校验"现已名副其实。
- **P0-2 ranker evidence_ids 校验**：维度分的 `evidence_ids` 过滤到候选自身证据，
  幻觉/错配引用降权标注；缺维度显式计 0 并标注（不再静默 0）。
- **P0-3 Reviewer fail-closed**：漏审 / Reviewer LLM 异常 → `unreviewed`（不再默认
  pass）、降置信、报告显著标注；payload 注入来源原文以便独立验真。
- **§3 二次搜索确定性安全网**（保留 Agent 自主编排，仅兜底拦截一次）。
- **工程/安全**：`/api/replay_call` 仅本机 + 体积/`max_tokens` 限额；前端 Markdown
  链接 **URL scheme 白名单**（拒 `javascript:` 等，防 XSS）；`config` 校验权重 key
  集；搜索缓存区分 success/error（瞬时故障不再被缓存 24h）；TraceStore **每线程
  SQLite 连接**；`/api/run` 并发上限 + `/api/cancel`；per-run **token 预算硬上限**
  与成本观测行；GitHub 取证加深（profile/README/owner）；`tool_calls>1` 协议守卫；
  安全网状态校验（不把"未跑流程"包装成 completed）。
- **测试补盲**：投毒矩阵（伪 quote/url/evidence_id）、二次搜索全链路、provider 失败
  路径、FastAPI smoke（含安全守卫）——`pytest` 由 11 增至 **23** 用例。

### 第五轮加固（HITL 邮件闭环 + 真实样例）

- **`compose_outreach` 工具**（`nodes/outreach.py`）：起草联系话术 `OutreachDraft`，
  默认 `approved=False`；自动过滤模型可能编造的非本候选证据 `[S#]`；走 reviewer leg。
- **`/api/outreach/approve` 端点**（loopback-only）：用户审阅后点确认 → 翻 approved
  + 时间戳 + 可选编辑后正文 → reporter 重新渲染报告，把已确认草稿写进
  "联系话术（人工已确认）" 节。**未确认绝不入报告**——这就是题目"发送前用户确认"。
- **UI 待审 card**：thread 里弹出**琥珀色 pending** card + 编辑 textarea + 「确认草稿」
  按钮；点确认 → 变绿叶 `.approved` 态 + 自动 refresh 报告。草稿正文用自然 Markdown
  链接而非内部 `[S#]` 标记（邮件是要复制出去发给候选人的，`S24` 这类 id 对外人无意义）。
- **真实样例 artifact** `examples/real-sample-2026-05-22/`：真 key 实测快照
  （3 候选 / 80 来源 / 含 fr 翻译）+ README 说明运行条件 + 真实联调暴露的 P2。
  题目"至少一份示例"现在 = MOCK 离线版 + 真实运行版双份。
- **测试再增 1** 至 **34**：`test_compose_outreach_drafts_with_approved_false_and_filters_citations`。

这一轮把题目加分项 7/7 全部 ✅ 闭环（HITL 邮件不再是部分变体）。

### 第四轮加固（搜索源增强 + Codex 二审落地）

- **搜索源 3 → 7 类**：新增 `Gitee`（中文开发者主战场）、`HuggingFace`（AI 圈
  authored surfaces）、`Juejin`（中文技术博客）、`arXiv`（学术深度信号）。
  保留 `GitHub` / `Wikipedia` / `DDGS`（DDGS 现加 `site:` 白名单 query 改写）。
- **`signal_score` 先验**（`core.schema.SOURCE_SIGNAL`）：作者本人 surfaces
  0.85-0.95，元搜索 0.4。**extractor 按 signal_score 降序送 LLM**（最强证据
  在最早 batch）；**reviewer 软风险**：证据全 < 0.5 标"全低信号源建议复核"。
- **`ProviderError` 区分 0 命中 vs 瞬时失败**：provider 5xx/network/parse →
  raise，searcher catch 后**不进 cache**（24h TTL 不再被一次 503 污染）。
  GitHub/Gitee 内部 main vs enrichment 分离，主请求严格抛、enrichment 优雅降级。
- **[Codex 二审] 6 项一并落地**：
  - P1 `_react` 压缩 messages 原地 `[:]= compacted`（follow_up 看得到压缩后历史）
  - P1 provider 失败不再静默缓存（同上）
  - P2 `compact_at_prompt_tokens` / `compact_at_message_count` 入 `Config`
  - P2 `pipeline_ran` 改 `ctx.search_count > 0`（合法 0 命中不再误标 incomplete）
  - P3 reporter 风险提示按 `cfg.reviewer.provider` 动态生成（不再写死 OPENAI）
  - P3 `.obsidian/` 入 `.gitignore`
- **测试再增 8 至 33**：每个新 provider 5xx + 异常路径、DDGS 白名单注入、
  extractor signal_score 排序、reviewer 低信号源 risk。

诚实声明（本轮新增、刻意标注）：① Planner 当前出长中英混合 query，让 GitHub/HF
等英文 API 实际命中变少——下一步要 query 分发；② Juejin 反爬 / Wikipedia 短期
403 是真 key smoke 撞到的，已 raise 不污染缓存，后续可加退避或换 endpoint。

### 第三轮加固（用户复盘对辩落地）

- **History 模板压缩**（`agent_loop._maybe_compact`）：上一轮 `prompt_tokens > 60K`
  或 `messages ≥ 30` 触发；保留 system + user[0] + 最近 tool_call/tool_result 配对，
  中间用 ctx 渲染的 to-date summary 替换。**零 LLM 成本**——ctx 是权威 state，无需
  让 LLM 复述。
- **`translate_report` 独立工具**：保住 reporter 无 LLM 红线，多语言追问场景调一次
  工具就出对应语言版本；prompt 强制保留 `[S#]` marker（跨语言仍可点回中文来源）。
- **前缀缓存可插拔抽象**（`LLMClient.hint_cacheable_prefix`）：OpenAI 兼容 client
  默认 no-op 依赖隐式；为 QwenNative / Anthropic 等显式 cache 厂商留扩展点——调用
  点（orchestrator）每轮调一次接口，**完全 provider-agnostic**，这就是"可插拔"
  的真实落地。报告内观测：缓存命中率从 19% → **30%**，按节点拆分（orchestrator 38% /
  extractor 10% / planner 0%）暴露 prefix 设计差异。
- **429 `insufficient_quota` fail-fast**：永久 quota 错误不再浪费 3 次重试，立即
  走 fallback chain（真实工程教训：OpenAI 账户额度耗尽时立即切到 Gemini）。
- **`max_rounds: 8→10`**：真 key 大查询观测到 search↔extract 循环需要余量。
- **ranker/reviewer raw_text 微调**：ranker 2000→3000；reviewer 优先 snippet，缺
  时 raw_text 截 2400。
- **测试再增 2** 至 **25**：`test_history_compaction_triggers_on_high_prompt_tokens` +
  `test_translate_report_stores_localized_md_preserving_citations`。

诚实声明（仍未做，刻意标注）：向量检索（有意不做，§任务三-4 给规模化方案）；HITL
邮件确认（交付的是会话追问变体）；`eval` 进阶指标扩展与"可复核真实样例 artifact"
列为后续 P2；前端 inspect 仍按 node/round 启发式定位（够用，未改 by-id）；
QwenNativeClient 真显式 cache 是扩展点已留，实现为独立 P2；Agent 自止搜索语义判断
为独立 P2（当前靠 max_rounds + safety net）。

## 目录

```
core/        框架核心：llm 抽象/装饰器 · agent_loop · tool · trace · schema · config
nodes/       6 个节点（即 6 个 Tool）+ _common
prompts/     分片提示词（system_orchestrator / planner / extractor / ranker / reviewer）
datasources/ SearchProvider 抽象 + ProviderError(区分 0 命中 vs 瞬时失败) +
             ddgs(site:白名单)/wikipedia/github/gitee/huggingface/juejin/arxiv/
             local_mock + 缓存 + signal_score 先验
web/         FastAPI(SSE 流式) + 原生 JS 单页（Claude-app 式单线程对话：token 流式叙述
             + 内联工具卡片 + 右侧报告/轨迹/重放 artifact 面板；树影主题，零前端框架）
tests/       34 用例：框架单测 + 挑战 case1-7（含投毒矩阵）+ test_hardening
             （二次搜索全链路 / 伪 url / 各 provider 5xx+异常 / history 压缩触发 /
             translate_report 引用保留 / DDGS site: 白名单注入 / extractor 按
             signal_score 排序 / reviewer 低信号源 risk）+ test_web（FastAPI smoke）+ eval
examples/    示例输入与对应输出（MOCK 离线产物，文件内已醒目标注）
runs/        每次运行落盘 trace.db + <session>.md/.json（gitignored）
```

测试样例见 `tests/`；示例输入输出见 `examples/`。
