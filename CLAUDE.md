# CLAUDE.md — Research Mapping Agent

面试工程（ColaOS AI Agent 工程师挑战题）。自研精简 Agent 框架，**不用 LangChain/LangGraph**，
思路移植自「粉象 AI Brain」。将作为开源仓库提交。

## 不可破坏的设计约束

- **节点即工具，非死管线**：Planner/Searcher/Extractor/Ranker/Reviewer/Reporter 都是 Tool，
  Orchestrator 在 Agent Loop 里自行编排。不要把它改回固定 if-else 流水线。
- **模型可插拔**：任何模型相关逻辑必须经 `core/llm/base.LLMClient` 抽象 + `factory` 注册，
  禁止在节点里硬编码 provider。OpenAI Chat Completions 是统一线协议。
- **结构化校验贯穿**：LLM 的每个结构化输出都过 Pydantic（`core/schema.py`），失败走
  `llm_json` 的喂回自修 + 兜底，不要绕过。
- **反幻觉三层不可削**：evidence-bound 提示 → 确定性引用校验（代码）→ 跨模型 Reviewer。
- **Trace 不可静默**：新增关键步骤要 `tracer.log_event`，保持可观测/可复写/可调试。
- 配置走 `config.yaml` / 环境变量，**零硬编码**。无 key 必须能 mock 跑通。

## 验证

```bash
python -m pytest -q          # 必须全绿
python -m tests.eval         # 必须 PASS（schema/引用/反幻觉/二次搜索）
python cli.py --serve        # 手测 UI
```

改动后务必跑上面三条再交付。中文输出。
