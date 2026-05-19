# Research Mapping Agent

从一句模糊的招聘 / 调研需求出发，自动完成 **检索 → 抽取 → 打分排序 → 反幻觉复核 → 报告**，
产出**每个结论都可溯源**的 Markdown 报告与结构化 JSON。

不是用 LangChain / LangGraph，而是**自研一套精简 Agent 框架**（Agent Loop + Tool Use +
可插拔模型 + Trace），思路移植自我此前在 Java 工程「粉象 AI Brain」里写的 Agent 框架——
这道题的核心不是工具质量（数据可 mock），而是**用工程手段把模型输出管稳**。

```
                    ┌─────────── Agent Loop (ReAct) ───────────┐
  需求 ──▶ Orchestrator ──▶ 选择下一个 Tool ──▶ 执行 ──▶ 结果回填 ─┘ (循环, 硬轮数上限)
                    │
   节点即工具(非死管线): plan_research · search_web · extract_candidates
                       · score_and_rank · review_candidates · write_report
                    │
   可插拔模型: 主循环=通义千问  Reviewer=OpenAI(跨模型反幻觉)  无 key=确定性 mock
                    │
   全程 Trace 落 SQLite: 可观测 / 可复写 / 可调试 (Web 控制台 + 回放)
```

---

## 安装与运行

```bash
# Python ≥ 3.10
pip install -r <(python - <<'P'
import tomllib;print("\n".join(tomllib.load(open("pyproject.toml","rb"))["project"]["dependencies"]))
P
)
# 或直接： pip install openai pydantic pyyaml httpx ddgs fastapi "uvicorn[standard]" pytest

# 1) CLI（无任何 key 也能跑：自动进入确定性 mock 离线模式）
python cli.py "我们想找 5 位在 AI Agent / RAG / LangGraph 方向有实战经验的中文开发者"
python cli.py "..." --json          # 输出结构化 JSON

# 2) Web 控制台（树影 UI：执行过程 + 原始 trace + 报告）
python cli.py --serve               # → http://127.0.0.1:8000

# 3) 测试 & 评估
python -m pytest -q                 # 11 个用例（全 hermetic，不联网/不依赖 .env）
python -m tests.eval                # 质量评估（schema 合规 / 引用悬空率 / 反幻觉拦截 / 二次搜索）
```

### 配置 API Key（环境变量优先，开源安全）

**一个都不配也能跑**（自动 mock 模式）。需要真实模型时，**推荐用环境变量**——
`export` 一次即可，启动命令无需任何改动：

```bash
export DASHSCOPE_API_KEY=sk-xxx        # 主循环（通义千问 / 百炼，OpenAI 兼容）
export OPENAI_API_KEY=sk-xxx           # 可选：Reviewer 跨模型反幻觉
export GITHUB_TOKEN=ghp_xxx            # 可选：解除 GitHub 检索限流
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
  `[keys] DASHSCOPE_API_KEY=environment  OPENAI_API_KEY=missing  GITHUB_TOKEN=missing`
  （取值 `environment` / `dotenv` / `missing`）。
- 安全铁律：永不 `git add -f .env`；若不慎泄漏立即在平台轮换该 key。

| 变量 | 用途 | 缺失后果 |
|---|---|---|
| `DASHSCOPE_API_KEY` | 主循环（通义千问，OpenAI 兼容模式） | 该 provider 降级为 mock |
| `OPENAI_API_KEY` | Reviewer（跨模型反幻觉） | Reviewer 降级为 mock |
| `GITHUB_TOKEN` | GitHub 检索（只读 PAT 即可） | 限流 ~10 次/分（仍可用） |

模型 / 轮数 / 评分权重 / 数据源全部在 `config.yaml`，**代码零硬编码**。
扩展豆包/DeepSeek 等：实现 `core/llm/base.LLMClient` 并在 `core/llm/factory._BUILDERS`
注册一行即可，其余不动。

---

## 架构与关键取舍

| 层 | 文件 | 设计 |
|---|---|---|
| 模型抽象 | `core/llm/` | 单接口 `LLMClient.generate`；OpenAI Chat Completions 为统一线协议；千问走 DashScope `/compatible-mode/v1`。装饰器三明治 `Fallback(Logging(Retry(raw)))`——移植自 AI Brain 最高 ROI 的模式 |
| Agent Loop | `core/agent_loop.py` | ReAct；硬轮数上限；**tool_call/tool_result 强制配对回填（空也回填）**；连续同名调用→死循环阀强制出文本；无 tool_call 即终止；report 安全网 |
| Tool 抽象 | `core/tool.py` | `@tool` + Pydantic 入参 → 自动生成 function-calling schema（Pydantic 优雅替代 AI Brain 的 Java 反射）；dispatch 时校验，非法参数抛可恢复错误 |
| 结构化校验 | `core/schema.py` + `core/llm/utils.py` | 每个工具 I/O、最终报告都是 Pydantic 模型；LLM 输出 `model_validate`，失败把错误**喂回让模型自修一次**再兜底 |
| Trace | `core/trace.py` | SQLite 仿 AI Brain `llm_call_log`：每次 LLM 请求/响应/usage/延迟/错误 + 时间线事件全入库；进程内 pub/sub 推 SSE。**可观测·可复写·可调试** |
| 节点 | `nodes/` | 6 个节点各是一个 Tool；提示词分片在 `prompts/`（非单条巨型 prompt） |
| 数据源 | `datasources/` | `SearchProvider` 抽象 + DDGS/Wikipedia/GitHub/local_mock；SQLite 按 (provider,query) 缓存 |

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
2. **确定性引用校验（代码层，零 token，最高 ROI）**：抽取结果里每个
   `evidence.source_id` 必须真实存在于检索到的来源集合；悬空引用被机械剥离，
   无有效证据的候选人直接丢弃（`nodes/extractor.py`）。**这一招直接干掉编造链接**，
   并落 `citation_drop` / `citation_strip` trace 事件。
3. **跨模型 Reviewer（节点层）**：主循环用千问、Reviewer 用 OpenAI——
   模型不给自己的幻觉打分；逐候选裁决 `pass/hallucination/insufficient_evidence/over_match`。
4. **置信度门控（排序层）**：单源/低置信候选总分乘惩罚因子，且在报告中显式标注。

测试 `test_case3` + `tests/eval.py` 证明：投毒的悬空引用候选 100% 被拦截并从报告剔除。

### 3. 搜索结果矛盾 / 证据不足怎么办？

- **证据不足**：Reviewer 判 `insufficient_evidence` 并 `needs_research=true`，
  在工具结果里回传 `needs_second_search`，Orchestrator 据此**触发二次搜索**
  （用 Reviewer 给的 `suggested_query`），再抽取→排序→复核（`test_case2` 覆盖）。
- **来源矛盾 / 单一来源**：抽取要求 `confidence` 按独立来源数判定，单源强制 `low`；
  排序对 low 置信施加确定性门控降权；报告里每条结论都列出 `[S#]` 引用与原文 quote，
  把“依据强弱”透明地交给读者判断，而不是替它下结论。
- **彻底无证据**：宁可少推荐/明说“证据不足”，也不补全——提示词与代码双重保证。

### 4. 如果要支持 10 万条候选人数据，检索/缓存/排序怎么改造？

当前 MVP 是**实时关键词检索**（题目只要求关键词或向量二选一，且无静态语料），
不引入向量库属有意为之（避免过度设计）。规模化到 10 万时：

- **检索**：从“实时搜索”转为“离线索引 + 在线召回”。`SearchProvider` 抽象已为此预留——
  新增 `VectorSearchProvider`（pgvector / FAISS / Qdrant）即插即用。采用
  **混合召回**：BM25/FTS5 关键词 + dense 向量，**两段式**（粗召回 Top-1k → 精排 Top-50）。
- **缓存**：现有 SQLite 查询缓存升级为多级——嵌入向量缓存（避免重复 embedding 成本）、
  召回结果缓存、LLM 评分缓存（按 candidate 内容哈希）；热数据放 Redis，TTL + LRU。
- **排序**：绝不对 10 万条逐个调 LLM。**确定性特征打分**（stars/活跃度/方向 TF-IDF）
  先粗筛到几十条，**只对精排候选调 LLM** 出维度子分，代码加权聚合——
  成本与延迟可控，且复现可审计的设计不变。
- **数据本身**：SQLite 单文件即可装 10 万行（加索引/FTS5），换库的真实动因是
  **向量检索与并发写**，不是体积。

> 关于成本控制：system prompt + 工具 schema 固定置顶吃前缀缓存（OpenAI 自动 / 千问隐式，
> trace 里 `cached_tokens` 可观测）；轮数 ≤8、单工具结果截断、重试 ≤3 指数退避——均在 `config.yaml`。

---

### 实战加固（真实模型联调发现并修复）

用真实通义千问 key 联调时，真实数据量/内容暴露了三个 mock 永远测不到的问题，已修并补了回归测试：

1. **`mock_mode` 语义过粗**：Reviewer 无 OpenAI key 降级 mock，曾把整个系统（含真实联网检索）拖成离线。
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

真实联调结果：真 qwen-plus 驱动 + 真实 DDGS 检索，evidence-bound 抽出真实 GitHub 开发者
（如 `jurnea/LangGraph-Chinese`、`luochang212/dive-into-langgraph`），引用可溯源、零编造。

## 目录

```
core/        框架核心：llm 抽象/装饰器 · agent_loop · tool · trace · schema · config
nodes/       6 个节点（即 6 个 Tool）+ _common
prompts/     分片提示词（system_orchestrator / planner / extractor / ranker / reviewer）
datasources/ SearchProvider 抽象 + ddgs/wikipedia/github/local_mock + 缓存
web/         FastAPI(SSE) + 树影原生 JS 单页（执行过程 + 原始 trace + 报告）
tests/       11 用例（框架单测 + 3 挑战 case + 会话续作 + 评估）+ mock 语料
examples/    一份示例输入与对应输出报告
runs/        每次运行落盘 trace.db + <session>.md/.json（gitignored）
```

测试样例见 `tests/`；示例输入输出见 `examples/`。
