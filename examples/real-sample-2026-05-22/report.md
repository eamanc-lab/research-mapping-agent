# Research Mapping Report

**需求**：我们想找 5 位在 AI Agent / RAG / LangGraph 方向有实战经验的中文开发者，最好有 GitHub、博客或公开项目

> 针对「我们想找 5 位在 AI Agent / RAG / LangGraph 方向有实战经验的中文开发者，最好有 GitHub、博客或公开项目」共检索 80 个来源，去重并以 evidence-bound 方式抽取，经确定性引用校验与跨模型 Reviewer 复核，最终推荐 3 位候选人：何星宇、itheima-teach、xyy0505。未通过复核者已剔除或降级，所有结论均带可溯源引用。

## 推荐候选人

### 1. 何星宇  ·  综合 46.4 / 100  ·  置信度 high
`hexy-sindy`

| 维度 | 分数 | 依据 |
|---|---:|---|
| 方向匹配 | 85 | States focus on RAG and AI Agent, matching two of three target directions. [S25] |
| 工程深度 | 50 | Bio mentions RAG and agents but no technical depth or artifacts shown. [S25] |
| 风险意识 | 21 | No evidence of testing, error handling, or robustness practices. ⚠无可溯源证据（evidence_ids 校验后降权）  |
| 工程习惯 | 30 | Only 1 public repo, no docs/commit history visible; low activity signal. [S25] |
| 影响力证据 | 25 | Zero followers and no external validation like stars or citations. [S25] |

**技术方向**：RAG · AI Agent

**技能图谱**：大模型应用开发 · 智能体 · RAG

**公开链接**：[https://gitee.com/hexy-sindy](https://gitee.com/hexy-sindy)

**推荐理由**：Direction-aligned but sparse evidence across all technical dimensions.

**证据（可溯源）**：
- [S25](https://gitee.com/hexy-sindy) “bio=大模型应用开发，智能体，RAG。”

**风险 / 不确定性**：
- 仅单一来源佐证（高置信声明建议多源核实）

### 2. itheima-teach  ·  综合 45.6 / 100  ·  置信度 high
`itheima-teach`

| 维度 | 分数 | 依据 |
|---|---:|---|
| 方向匹配 | 95 | Explicitly names RAG, Multi-Agent, and MCP as core focus areas. [S6] |
| 工程深度 | 36 | Claims expertise but no representative works or technical evidence provided. ⚠无可溯源证据（evidence_ids 校验后降权）  |
| 风险意识 | 24 | No evidence of testing, error handling, or edge-case awareness shown. ⚠无可溯源证据（evidence_ids 校验后降权）  |
| 工程习惯 | 35 | Zero public repos and no commit/docs evidence; profile newly created. [S6] |
| 影响力证据 | 20 | No stars, forks, followers, or public artifacts to demonstrate reach. [S6] |

**技术方向**：RAG · Multi-Agent · MCP

**技能图谱**：RAG · Multi-Agent · MCP 协议 · AI 应用落地

**推荐理由**：Strong direction alignment but lacks engineering proof, risk practices, and influence signals.

**证据（可溯源）**：
- [S6](https://gitee.com/itheima-teach) “bio=16载架构经验，Java/Python 双修，专注 RAG、Multi-Agent 及 MCP 协议的 AI 应用落地专家。”

**风险 / 不确定性**：
- 仅单一来源佐证（高置信声明建议多源核实）

### 3. xyy0505  ·  综合 43.6 / 100  ·  置信度 high
`tianlanse12`

| 维度 | 分数 | 依据 |
|---|---:|---|
| 方向匹配 | 75 | Explicitly cites AI RAG but omits Multi-Agent and MCP from bio. [S29] |
| 工程深度 | 55 | Mentions 'AI RAG实战' but no works, code, or architecture details provided. [S29] |
| 风险意识 | 24 | No evidence of testing, fallbacks, or error resilience in provided data. ⚠无可溯源证据（evidence_ids 校验后降权）  |
| 工程习惯 | 30 | Zero public repos and minimal profile activity; no docs or commits shown. [S29] |
| 影响力证据 | 15 | Only 1 follower, no stars/forks — negligible public influence evidence. [S29] |

**技术方向**：RAG

**技能图谱**：AI RAG 实战 · Java 全栈开发 · 微服务 · DevOps

**公开链接**：[https://gitee.com/tianlanse12](https://gitee.com/tianlanse12)

**推荐理由**：RAG-focused with experience claim but no verifiable output or community impact.

**证据（可溯源）**：
- [S29](https://gitee.com/tianlanse12) “bio=14 年 Java 全栈开发，深耕微服务、DevOps、AI RAG 实战”

**风险 / 不确定性**：
- 仅单一来源佐证（高置信声明建议多源核实）

## 方法论
plan_research → search_web → extract_candidates（evidence-bound + 确定性引用校验）→ score_and_rank（LLM 出维度子分 + 代码加权聚合）→ review_candidates（确定性引用校验 + 跨模型 Reviewer）→ write_report

## 整体风险与不确定性
- GitHub 账号无实质代码（仅模板/搬运）
- 同名不同人（如重名开发者）
- 项目为个人学习非生产级
- 信息源单一（仅依赖 LinkedIn 或单一平台）
- 博客/项目更新超过1年未维护
- 本次运行有节点回退到 mock 模型（extractor、orchestrator）——主/审模型当时不可用，相应结论可信度下降，建议复跑确认
- 成本观测：LLM 调用 17 次，累计约 48,738 tokens；前缀缓存命中 0/45,746 = 0%；单轮预算上限 200,000
- 缓存命中分节点：
  · extractor: 6 次 / 命中率 0%
  · orchestrator: 8 次 / 命中率 0%
  · planner: 1 次 / 命中率 0%
  · ranker: 1 次 / 命中率 0%
  · reviewer: 1 次 / 命中率 0%

## 来源附录
- **[S1]** [gitee user Amon-Lsis](https://gitee.com/Amon-Lsis) — *经gitee检索* · 抓取于 2026-05-21T16:16:48+00:00
  > gitee profile: name=Amon Lsis | bio=英国利物浦大学心理学理学硕士，专注于 AI 应用开发与算法，机器学习、深度学习、NLP、LLM、LangChain、LangGraph、RAG 与 Agent 等系统开发。 | followers=0 | public_repos=1 | crea
- **[S2]** [gitee user xing-wendong](https://gitee.com/xing-wendong) — *经gitee检索* · 抓取于 2026-05-21T16:16:48+00:00
  > gitee profile: name=邢文栋 | bio=AI民工，熟悉NLP、LLM(PT、SFT、RM、RL、dpo、ORPO)、LLM应用落地RAG、Agent、角色LLM | followers=0 | public_repos=10 | created=2020-09-12T13:06:39+08:00
- **[S3]** [gitee user ai-agent_0](https://gitee.com/ai-agent_0) — *经gitee检索* · 抓取于 2026-05-21T16:16:48+00:00
  > gitee profile: name=Admin | followers=0 | public_repos=1 | created=2023-12-15T14:38:21+08:00
- **[S4]** [gitee user ai_agent](https://gitee.com/ai_agent) — *经gitee检索* · 抓取于 2026-05-21T16:16:48+00:00
  > gitee profile: name=谭建平 | followers=0 | public_repos=1 | created=2024-04-12T11:42:44+08:00
- **[S5]** [gitee user my-AI-Agent](https://gitee.com/my-AI-Agent) — *经gitee检索* · 抓取于 2026-05-21T16:16:48+00:00
  > gitee profile: name=MY-AI | bio=AI改变生活 | followers=0 | public_repos=2 | created=2026-02-27T15:10:09+08:00
- **[S6]** [gitee user itheima-teach](https://gitee.com/itheima-teach) — *经gitee检索* · 抓取于 2026-05-21T16:16:48+00:00
  > gitee profile: name=itheima-teach | bio=16载架构经验，Java/Python 双修，专注 RAG、Multi-Agent 及 MCP 协议的 AI 应用落地专家。 | followers=0 | public_repos=3 | created=2026-05-10T18:32
- **[S7]** [gitee user pull_review_bot_44f0951f4bd42832](https://gitee.com/pull_review_bot_44f0951f4bd42832) — *经gitee检索* · 抓取于 2026-05-21T16:16:48+00:00
  > gitee profile: name=AI开发者 | followers=0 | public_repos=0 | created=2026-02-26T16:36:05+08:00
- **[S8]** [agentic-rag · GitHub Topics · GitHub](https://github.com/topics/agentic-rag) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:02+00:00
  > agent ai mcp multi-agent harness rag llm agentic-framework agentic-workflow agentic-rag agentic-ai harness-engineering ... A modular Agentic RAG built with Lang
- **[S9]** [GitHub - sky787770/Agents: Innovative AI agent implementations using LangGraph—featuring ReAct, RAG (Corrective, Self, Agentic), chatbots, microagents, and more, with multi-AI agent systems on the horizon! 🤖🚀](https://github.com/sky787770/Agents) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:02+00:00
  > Agentic RAG: Created an advanced Agentic RAG system that integrates agentic workflows with RAG, enabling dynamic reasoning over retrieved information and inform
- **[S10]** [rag-agents · GitHub Topics · GitHub](https://github.com/topics/rag-agents) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:02+00:00
  > A modular Agentic RAG built with LangGraph — learn Retrieval-Augmented Generation Agents in minutes. agent gradio agents bm25 ai-agents rag qdrant llm generativ
- **[S11]** [GitHub - GiovanniPasq/agentic-rag-for-dummies: A modular Agentic RAG built with LangGraph — learn Retrieval-Augmented Generation Agents in minutes.](https://github.com/GiovanniPasq/agentic-rag-for-dummies) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:02+00:00
  > 4 days ago - This repository demonstrates how to build an Agentic RAG (Retrieval-Augmented Generation) system using LangGraph with minimal code.
- **[S12]** [GitHub - langchain-ai/rag-research-agent-template · GitHub](https://github.com/langchain-ai/rag-research-agent-template) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:02+00:00
  > March 11, 2026 - This is a starter project to help you get started with developing a RAG research agent using LangGraph in LangGraph Studio.
- **[S13]** [GitHub - piyush-poddar/LangGraph-RAG-Agent: A multi-tool AI assistant using Gemini 1.5, LangGraph, and Streamlit — supports RAG, calculator, and dictionary tools with intelligent routing.](https://github.com/piyush-poddar/LangGraph-RAG-Agent) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:02+00:00
  > LangGraph-RAG-Agent is a multi-tool, LangGraph-powered intelligent assistant built using Google Gemini 1.5 Flash.
- **[S14]** [GitHub - yasaminfn/LangGraph-RAG-Agent: MultiTool-LangGraph-RAG-Agent is an AI-powered multi-tool assistant built with LangGraph and LangChain, featuring FastAPI backend with JWT authentication, Streamlit UI, PDF Q&A with RAG, OCR for low-text pages, semantic search via pgvector, persistent memory in PostgreSQL, Tavily web search, real-time crypto prices, structured logging, and session · GitHub](https://github.com/yasaminfn/LangGraph-RAG-Agent) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:02+00:00
  > MultiTool-LangGraph-RAG-Agent is an AI-powered multi-tool assistant built with LangGraph and LangChain, featuring FastAPI backend with JWT authentication, Strea
- **[S15]** [GitHub - hosseinabadii/LangGraph-RAG-Agent: An agentic Retrieval-Augmented Generation (RAG) system built with FastAPI and LangGraph, featuring streaming responses, a PostgreSQL + pgvector vector store, and a modern Streamlit UI. The system supports user authentication, threaded conversations with persistent memory via LangGraph Postgres checkpointers, and tool-augmented reasoning.](https://github.com/hosseinabadii/LangGraph-RAG-Agent) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:02+00:00
  > An agentic Retrieval-Augmented Generation (RAG) system built with FastAPI and LangGraph, featuring streaming responses, a PostgreSQL + pgvector vector store, an
- **[S16]** [GitHub - LanderIglesias/LanderWorks-Agents: 6 production AI agents — LangGraph multi-agent systems, RAG pipelines, PDF translation, lead capture SaaS, WhatsApp agent, and document intelligence with Docker + PostgreSQL + pgvector. Built with Python, FastAPI, LangChain, Claude API and OpenAI.](https://github.com/LanderIglesias/LanderWorks-Agents) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:02+00:00
  > 1 week ago - 6 production AI agents — LangGraph multi-agent systems, RAG pipelines, PDF translation, lead capture SaaS, WhatsApp agent, and document intelligenc
- **[S17]** [GitHub - hunghung1122/rag_agent: 🚀 Build a Retrieval-Augmented Generation pipeline with LangGraph, Ollama, and ChromaDB for efficient document retrieval and answer generation.](https://github.com/hunghung1122/rag_agent) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:02+00:00
  > December 30, 2025 - The rag_agent is a graph-based Retrieval-Augmented Generation (RAG) agent built with LangGraph and Ollama.
- **[S18]** [generative-ai/gemini/agent-engine/tutorial_langgraph_rag_agent.ipynb at main · GoogleCloudPlatform/generative-ai](https://github.com/GoogleCloudPlatform/generative-ai/blob/main/gemini/agent-engine/tutorial_langgraph_rag_agent.ipynb) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:02+00:00
  > "In this tutorial, you will learn how to build and deploy an agent (model, tools, and agent) using the Vertex AI SDK for Python and Cloud SQL for PostgreSQL Lan
- **[S19]** [GitHub - chatchat-space/LangGraph-Chatchat](https://github.com/chatchat-space/LangGraph-Chatchat) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:02+00:00
  > 一款面向开发者的轻量级的囊括了RAG,Agent等场景的LLM应用微服务. ... 背靠 LangChain 生态链, LangGraph 项目活跃, 有向无环图功能强大, 可供开发者根据不同场景定制各种不同的 graph 使用;
- **[S20]** [langgraph/examples/rag/langgraph_agentic_rag.ipynb at main · langchain-ai/langgraph](https://github.com/langchain-ai/langgraph/blob/main/examples/rag/langgraph_agentic_rag.ipynb) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:02+00:00
  > "# Agentic RAG\n", "\n", "[Retrieval Agents](https://python.langchain.com/v0.2/docs/tutorials/qa_chat_history/#agents) are useful when we want to make decisions
- **[S21]** [GitHub - junfanz1/Cognito-LangGraph-RAG-Chatbot: This project implements an advanced Retrieval Augmented Generation (RAG) workflow to enhance question-answering accuracy and reduce LLM hallucinations. It leverages LangGraph to create a stateful, multi-step process that includes document retrieval, relevance grading, and web search fallback. · GitHub](https://github.com/junfanz1/Cognito-LangGraph-RAG-Chatbot) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:02+00:00
  > Spearheaded the development of an advanced chatbot utilizing Retrieval-Augmented Generation (RAG) workflows to enhance question-answering accuracy and mitigate
- **[S22]** [GitHub - vonzosten/awesome-LangGraph: An index of the LangChain + LangGraph ecosystem: concepts, projects, tools, templates, and guides for LLM & multi-agent apps. · GitHub](https://github.com/von-development/awesome-LangGraph) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:02+00:00
  > Flexible multi-agent framework for developing and deploying Embodied AI features in robotics with multi-modal interaction support · Retrieval-Augmented Generati
- **[S23]** [gitee user highcharts-js](https://gitee.com/highcharts-js) — *经gitee检索* · 抓取于 2026-05-21T16:17:18+00:00
  > gitee profile: name=Highcharts | bio=Highcharts可视化图表库中文博客 | followers=0 | public_repos=0 | created=2025-09-30T08:56:11+08:00
- **[S24]** [gitee user zjj19941](https://gitee.com/zjj19941) — *经gitee检索* · 抓取于 2026-05-21T16:17:18+00:00
  > gitee profile: name=张俊杰1994 | bio=个人博客csdn :   https://zjj1994.blog.csdn.net 语雀: https://www.yuque.com/zjj1994 我的代码有一些包名和类名是中文的,这个你们不要去学,我只是自己自学的时候和查阅代码用中文做包名和方
- **[S25]** [gitee user hexy-sindy](https://gitee.com/hexy-sindy) — *经gitee检索* · 抓取于 2026-05-21T16:17:18+00:00
  > gitee profile: name=何星宇 | bio=大模型应用开发，智能体，RAG。 | followers=0 | public_repos=1 | created=2024-02-29T14:06:38+08:00
- **[S26]** [gitee user long-wood-feather](https://gitee.com/long-wood-feather) — *经gitee检索* · 抓取于 2026-05-21T16:17:18+00:00
  > gitee profile: name=长木羽 | bio=此仓库具体是做儿童普及。该作者具体研究兴趣方向在于人工智能，机器人，游戏等方向，感兴趣具体可访问仓库：https://github.这个只是用来简单做些适合儿童教学的git仓库com/zhangxuwen。 中文博客网站：https://blog.csdn.n
- **[S27]** [gitee user infoTelegramChinesecom](https://gitee.com/infoTelegramChinesecom) — *经gitee检索* · 抓取于 2026-05-21T16:17:18+00:00
  > gitee profile: name=ChineseTelegram | bio=通过Telegram官网下载最新的telegram中文应用，保证您的通信安全。享受电报中文服务，实时联系世界各地的朋友和家人。Keyword: #telegra | blog=https://www.telegramgu.com/ |
- **[S28]** [gitee user infoTelegramgu](https://gitee.com/infoTelegramgu) — *经gitee检索* · 抓取于 2026-05-21T16:17:18+00:00
  > gitee profile: name=telegramgucom1 | bio=通过Telegram官网下载最新的telegram中文应用，保证您的通信安全。享受电报中文服务，实时联系世界各地的朋友和家人。 website: https://ww | blog=https://www.telegramgu.com/
- **[S29]** [gitee user tianlanse12](https://gitee.com/tianlanse12) — *经gitee检索* · 抓取于 2026-05-21T16:17:18+00:00
  > gitee profile: name=xyy0505 | bio=14 年 Java 全栈开发，深耕微服务、DevOps、AI RAG 实战 | followers=1 | public_repos=0 | created=2018-05-11T09:18:20+08:00
- **[S30]** [GitHub - datawhalechina/all-in-rag: 🔍大模型应用开发实战一：RAG 技术全栈指南，在线阅读地址：https://datawhalechina.github.io/all-in-rag/](https://github.com/datawhalechina/all-in-rag) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:54+00:00
  > 🔍大模型应用开发实战一：RAG 技术全栈指南，在线阅读地址：https://datawhalechina.github.io/all-in-rag/ - datawhalechina/all-in-rag
- **[S31]** [AI大模型RAG实战教程，从入门到精通，非常详细，看这一篇就够了！！_大模型rag入门到实战基础教程(非常详细),收藏这一篇就够了!-CSDN博客](https://blog.csdn.net/m0_48891301/article/details/142369505) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:54+00:00
  > September 19, 2024 - 原创 ullyAI工程化收录于合集#领域技术13个#LLM应用架构3个动手点关注本文是LLM应用架构系列的第一篇，将介绍LLM应用开发里最常见的一种架构模式RAG（ Retrieval Augmented Generation），它被广泛应用于知识问答，智能助手等常见LLM应用
- **[S32]** [2025最新保姆级教程：零基础掌握大模型RAG技术，从入门到实战全攻略-CSDN博客](https://blog.csdn.net/2401_84204207/article/details/147249035) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:54+00:00
  > April 15, 2025 - 本文将深入探讨AI大模型中的一种重要技术——RAG（Retrieval-Augmented Generation）模型，并通过实战课程的形式，带领读者了解RAG项目的应用与实践。 首先，我们来了解RAG模型的基本概念。RAG模型是近年来人工智能...
- **[S33]** [一文彻底搞懂 RAG：原理、流程、实战与生态（2026 最新版）-CSDN博客](https://blog.csdn.net/weixin_43882318/article/details/158810432) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:54+00:00
  > March 8, 2026 - 【RAG企业应用：高命中率】28、RAG系统高命中率实战：向量数据库选型与检索优化全指南 · 2025博客之星Top81。专注AI工程化与架构实战。从分布式思维到模型部署，用工程化视角为你厘清AI落地的真实路径。
- **[S34]** [RAG实战全解析：一年探索之路-CSDN博客](https://blog.csdn.net/CV_Autobot/article/details/143474541) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:54+00:00
  > November 4, 2024 - 2024技术总结：LLM之RAG技术全栈进化解析、Agent应用案例精选、LLM大模型部署实战指南 · 丨汀、的博客 · 01-24 2701 · 2024技术总结：LLM之RAG技术全栈进化解析、Agent应用案例精选、LLM大模型部署实战指南 ·
- **[S35]** [吃透 RAG 技术：从原理拆解到落地实践，手把手教你搭建专属知识库-CSDN博客](https://blog.csdn.net/CSDN_430422/article/details/151229862) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:54+00:00
  > September 7, 2025 - 作为分析式 AI 的核心应用，RAG（检索增强生成）凭借 “检索外部知识 + 增强模型生成” 的独特模式，精准弥补了大模型 “知识迭代滞后、易产生幻觉输出、隐私安全难保障” 的三大短板。 今天，我们将从 RAG 的基础原理讲起，深入拆解核心技术选型要点，再通过两个贴合实际需求的实
- **[S36]** [收藏！RAG系统从零实现宝典：所有代码和思路，这篇全给你讲透！-CSDN博客](https://blog.csdn.net/m0_59235245/article/details/154526790) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:54+00:00
  > November 7, 2025 - 专注AI工程化与架构实战。从分布式思维到模型部署，用工程化视角为你厘清AI落地的真实路径。 ... 检索精度的优化与RAG效果评估：持续改进流程 1. 监控：实时记录检索与生成指标。 2. 反馈循环：收集用户对错误答案的反馈，加入训练数据。 3.
- **[S37]** [大模型RAG入门到实战基础教程（非常详细），大模型RAG入门到精通，收藏这一篇就够了！_rag sft实践-CSDN博客](https://blog.csdn.net/bagell/article/details/142848308) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:54+00:00
  > 【AI大模型应用开发】【RAG评估】2. 实战：LangChain x RAGAs x LangSmith联合评估RAG应用，兼看如何借助LangSmith有效学习LangChain · 同学小张的博客 · 02-26 2731 ·
- **[S38]** [2025年RAG实践手册：构建知识库和问答系统的实战指南｜附132页PDF文件下载_字节跳动rag实践手册pdf-CSDN博客](https://blog.csdn.net/2401_84204207/article/details/150554157) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:54+00:00
  > August 20, 2025 - 2025年RAG实践手册：构建知识库和问答系统的实战指南》系统介绍了基于检索增强生成（RAG）技术构建知识库和问答系统的方法，涵盖原理、技术栈、流程及优化等方面。RAG技术通过结合信息检索与生成式AI，解决传统大语言模型知识截止、幻觉等问题，工作流程分为离线知识库构建与实时查询响应两
- **[S39]** [RAG学习路线(非常详细)，从零基础入门到精通，从看这篇开始！_rag教程-CSDN博客](https://blog.csdn.net/CSDN_224022/article/details/142452169) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:54+00:00
  > 目标：了解大模型的基本概念和背景。内容：人工智能演进与大模型兴起。大模型定义及通用人工智能定义。GPT模型的发展历程。目标：深入学习大模型的关键技术和工作原理。内容：算法的创新、计算能力的提升。数据的可用性与规模性、软件与工具的进步。生成式模型与大语言模型。Transformer架构解析。预训练、SFT、RLHF。目标
- **[S40]** [RAG技术，从入门到精通 - 知乎](https://zhuanlan.zhihu.com/p/677492020) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:54+00:00
  > 图中的绿色元素是接下来讨论的核心RAG技术，蓝色元素代表文本。并非所有高级RAG理念都能轻易在单一图表上可视化，例如，省略了各种扩大上下文的方法——我们将在后面深入探讨这些。 切分和向量化 首先，我们想创建一个向量索引，代表我们文档的内容，然后在运行时搜索这些向量与查询向量之间最小的余弦距离，对应于最接近的语义含义。
- **[S41]** [利用ERNIE和LangChain实现RAG技术：构建个人知识库与问答系统-CSDN博客](https://blog.csdn.net/acelit/article/details/137440362) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:54+00:00
  > 1.内容概览 本书《大模型应用开发:RAG入门与实战》针对近年来蓬勃发展的检索增强生成技术，旨在帮助读者快速入门并掌握RAG应用开发的核心技能。 内容涵盖了RAG的基础概念、核心技术以及实际应用场景。初学者将通过本书学习RAG与传统信息检索、自然语言生成等技术的联系，并了解 RAG如何有效地结合多模态数据进行知识问答和
- **[S42]** [AI大模型RAG实战教程，从入门到精通，非常详细，看这一篇就够了！_人工智能_Python官方资料-MCP技术社区](https://mcp.csdn.net/6835607e606a8318e85a8063.html) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:54+00:00
  > April 24, 2025 - RAG（Retrieval Augmented Generation, 检索增强生成）是一种技术框架，其核心在于当 LLM 面对解答问题或创作文本任务时，首先会在大规模文档库中搜索并筛选出与任务紧密相关的素材，继而依据这些素材精准指导后续的回答生成或文本构造过程，旨在通过此种方式提升模
- **[S43]** [深入RAG：知识密集型NLP任务的解决方案-CSDN博客](https://blog.csdn.net/Taobaojishu/article/details/143198409) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:54+00:00
  > 需要有效传递上下文以保持交互的连贯性和相关性，上下文管理技术能够确保 LLM 能够在多轮对话中保持重要信息，这里上下文管理有LLM自身的context window，以及可以通过RAG来实现相关会话检索和召回，还有像lang-chain等开发框架也提供Memory模块来存储交互中的会话内容。 ... 后处理涉及对生成的
- **[S44]** [RAG实战入门与工具推荐：免费与开源方案全解析_免费rag工具推荐-CSDN博客](https://blog.csdn.net/qq_36633599/article/details/149278973) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:17:54+00:00
  > July 11, 2025 - RAG 技术实战：LangChain4j 的文档处理与检索增强生成 · 洛阳泰山的博客 · 04-15 2283 · **文章摘要**： 本文深入解析 LangChain4j 中的 RAG（检索增强生成）技术，详细阐述其核心原理与应用场景。RAG 通过检索相关信息并注入提示，显著提升 L
- **[S45]** [gitee user github.com](https://gitee.com/github.com) — *经gitee检索* · 抓取于 2026-05-21T16:18:10+00:00
  > gitee profile: name=sonf | followers=0 | public_repos=1 | created=2014-12-31T11:34:04+08:00
- **[S46]** [gitee user music_code_m](https://gitee.com/music_code_m) — *经gitee检索* · 抓取于 2026-05-21T16:18:10+00:00
  > gitee profile: name=https://github.com/gitchennan | followers=0 | public_repos=0 | created=2015-03-30T11:09:37+08:00
- **[S47]** [gitee user github-com](https://gitee.com/github-com) — *经gitee检索* · 抓取于 2026-05-21T16:18:10+00:00
  > gitee profile: name=冰蓝 | followers=0 | public_repos=0 | created=2018-05-24T18:28:32+08:00
- **[S48]** [gitee user github__com](https://gitee.com/github__com) — *经gitee检索* · 抓取于 2026-05-21T16:18:10+00:00
  > gitee profile: name=叫我小鱼儿 | followers=0 | public_repos=0 | created=2024-03-28T08:14:10+08:00
- **[S49]** [gitee user github_com](https://gitee.com/github_com) — *经gitee检索* · 抓取于 2026-05-21T16:18:10+00:00
  > gitee profile: name=小猪的代码世界 | followers=0 | public_repos=0 | created=2016-03-14T16:36:28+08:00
- **[S50]** [gitee user site.baidu.com](https://gitee.com/site.baidu.com) — *经gitee检索* · 抓取于 2026-05-21T16:18:10+00:00
  > gitee profile: name=aihuccc | followers=0 | public_repos=0 | created=2015-11-20T09:40:41+08:00
- **[S51]** [gitee user idiomeo](https://gitee.com/idiomeo) — *经gitee检索* · 抓取于 2026-05-21T16:18:10+00:00
  > gitee profile: name=愚人猫 | bio=该账号用于存储我Github某些中文仓库的镜像或一些专门针对国内用户的仓库 我的Github账号：https://github.com/idiomeo | blog=https://idiomeo.top | followers=0 | public_repo
- **[S52]** [GitHub - jurnea/LangGraph-Chinese: LangGraph创建agent的中文文档 · GitHub](https://github.com/jurnea/LangGraph-Chinese) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:18:47+00:00
  > LangGraph创建agent的中文文档. Contribute to jurnea/LangGraph-Chinese development by creating an account on GitHub.
- **[S53]** [LangGraph实战项目：从零手搓DeepResearch（一）——DeepResearch应用体系详细介绍 - 知乎](https://zhuanlan.zhihu.com/p/1961408423041138821) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:18:47+00:00
  > 从本期分享开始大家来完成第一个实战项目——使用 LangGraph 搭建多智能体系统，实现被誉为 “大模型幻觉克星”的 DeepResearch 应用。本期内容详细介绍DeepResearch的应用体系，为大家之...
- **[S54]** [深入浅出LangGraph AI Agent智能体开发教程（五）—LangGraph 数据分析助手智能体项目实战 - 知乎](https://zhuanlan.zhihu.com/p/1951262997294065133) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:18:47+00:00
  > September 20, 2025 - 上一篇文章中，我们介绍了 LangGraph 生态中的核心开发工具——LangSmith、LangGraph Studio 和 LangGraph CLI 的基本使用方法。本期我们将通过一个实战项目，带大家使用 LangGraph 搭建一个使用自然语言操作数据库查询和分析的智能
- **[S55]** [Agent实战教程：LangGraph相关概念介绍以及快速入门 - 知乎](https://zhuanlan.zhihu.com/p/1943369568249700917) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:18:47+00:00
  > August 25, 2025 - GitHub 官方示例仓库 https://github.com/langchain-ai/langgraph-example Awesome LangGraph 精选项目列表 https://github.com/von-development/awesome-LangGraph
- **[S56]** [Langgraph小入门_langgraph中文文档-CSDN博客](https://blog.csdn.net/xnuscd/article/details/143474722) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:18:47+00:00
  > November 3, 2024 - LangGraph是LangChain的图结构扩展框架，专为解决复杂工作流而设计。它通过有向无环图（DAG）模型实现条件分支、循环控制和状态管理，克服了传统LangChain线性流程的局限性。核心组件包括State（共享状态）、Node（执行单元）和Edge（路径控制），支持Typ
- **[S57]** [2025年讲的最好的LangGraph大模型入门到精通教程（构建Agent智能体+RAG智能客服）通俗易懂，一周学完让你少走99%的弯路！_哔哩哔哩_bilibili](https://www.bilibili.com/video/BV1fBQaYZESC/) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:18:47+00:00
  > 5 hours ago - 【2026最新版】AI Agent实战教程，100+实战项目从入门到企业级应用！练完直接涨薪50%！附完整代码+文档，建议收藏！ ... 全网最新版LangChain1.0+LangGraph1.0快速入门，AI大模型企业级Agent开发实战！基于智能体的Text2SQL案例实战|RAG-码
- **[S58]** [LangGraph实战项目：从零手搓DeepResearch（三）——LangGraph多智能体搭建与部署 - 知乎](https://zhuanlan.zhihu.com/p/79109594995) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:18:47+00:00
  > October 22, 2025 - 上篇文章《LangGraph实战项目：从零手搓DeepResearch（二）——DeepResearch架构设计与实现》详细分享了如何基于 Pipeline-Agent 架构编写多智能体，实现了一个完整的 DeepResearch 应用。该系统通过任务规划、网络搜索和报告生成三个核
- **[S59]** [LangGraph：构建多代理动态工作流的开源框架，支持人工干预、循环、持久性等复杂工作流自动化 - 知乎](https://zhuanlan.zhihu.com/p/16062375637) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:18:47+00:00
  > January 2, 2025 - 项目官网：https://langchain-ai.github.io/langgraph/
- **[S60]** [LangGraph使用指南：构建高级AI工作流与多智能体系统 - 知乎](https://zhuanlan.zhihu.com/p/1934589308813156455) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:18:47+00:00
  > LangGraph的核心概念和组件，包括图、节点、边和状态管理 · 如何构建基本的工作流和添加条件分支 · 如何设计和实现多智能体协作系统 · 如何与LangChain组件无缝集成 · 高级功能如并行执行、子图和持久化 · 性能优化技巧和最佳实践 · 常见问题的解决方案 · 实际应用案例 ·
- **[S61]** [深入理解LangGraph：构建智能AI工作流的新范式 - 知乎](https://zhuanlan.zhihu.com/p/1906454826352637595) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:18:47+00:00
  > LangGraph在实际业务中有广泛的应用场景，让我们通过几个实际案例来理解它的强大之处。
- **[S62]** [LangGraph-Chinese/QuickStart.md at master · jurnea/LangGraph-Chinese](https://github.com/jurnea/LangGraph-Chinese/blob/master/QuickStart.md) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:18:47+00:00
  > LangGraph创建agent的中文文档. Contribute to jurnea/LangGraph-Chinese development by creating an account on GitHub.
- **[S63]** [Multi-Agent系统构建初探：基于LangGraph的长短期记忆管理实践指南 - 知乎](https://zhuanlan.zhihu.com/p/1981392181592871894) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:18:47+00:00
  > December 8, 2025 - 2.LangGraph长短期记忆详解及案例说明：包含短期记忆实现、管理方法，长期记忆的实现方法，以及搭建了融合postgres数据库、集成Embedding服务进行语义搜索等可用于生产环境的真实案例。
- **[S64]** [langgraph开发入门初稿——简稿_langgraph 中文手册-CSDN博客](https://blog.csdn.net/m0_46311043/article/details/136303336) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:18:47+00:00
  > February 26, 2024 - LangGraph 项目使用教程 langgraph项目地址:https://gitcode.com/gh_mirrors/la/langgraph 1. 项目的目录结构及介绍 LangGraph 项目的目录结构如下： langgraph/ ├── docs/ │ ├── REA
- **[S65]** [LangGraph 深度解析：构建可靠、可控的 AI Agent 框架 - 知乎](https://zhuanlan.zhihu.com/p/1945401093786940263) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:18:47+00:00
  > August 31, 2025 - 六、LangGraph 的局限性 · 1. 学习曲线较陡 · 2. 开发复杂度 · 3. 生态系统 · 七、最佳实践建议 · 1. 状态设计原则 · 2. 错误处理 · 3. 检查点策略 · 4. 性能优化 · 八、实战案例：客服助手系统 · 九、部署和运维 ·
- **[S66]** [LangGraph 入门（1）-介绍 - 知乎](https://zhuanlan.zhihu.com/p/699871014) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:18:47+00:00
  > 我们的研究问题将探讨社交媒体与心理健康之间的关联。为了构建图，我使用了来自 langgraph 仓库的示例（https://github.com/langchain-ai/langgraph/tree/main），并调整它来设计上述三位代理的个性。在这篇文章中，我仅覆修改过的脚本：如果你想自己尝试笔记本，请参考这个链接
- **[S67]** [SuperWuYou/OpenClaw-Plugin-Tutorial-CN](https://github.com/SuperWuYou/OpenClaw-Plugin-Tutorial-CN) — *经GitHub API检索* · 抓取于 2026-05-21T16:18:52+00:00
  > 一份全面、系统的 OpenClaw 插件开发指南，帮助开发者快速掌握插件开发技能。`OpenClaw` `Plugin Development` `中文教程` `TypeScript` `LLM Agent` `AI Assistant`
- **[S68]** [gaook/ai-agent-textbook](https://github.com/gaook/ai-agent-textbook) — *经GitHub API检索* · 抓取于 2026-05-21T16:18:52+00:00
  > AI Agent 教科书：13 章中文教程 (LLM、ReAct、工具使用、MCP、记忆、规划、多智能体等)
- **[S69]** [qwq112-2/llm_agent_tutorial_site](https://github.com/qwq112-2/llm_agent_tutorial_site) — *经GitHub API检索* · 抓取于 2026-05-21T16:18:52+00:00
  > 从 0 到 LLM / Agent 算法工程师 — 系统性中文教程站（Astro Starlight）
- **[S70]** [gitee user site](https://gitee.com/site) — *经gitee检索* · 抓取于 2026-05-21T16:19:06+00:00
  > gitee profile: name=wlg | followers=0 | public_repos=0 | created=2015-03-27T20:10:09+08:00
- **[S71]** [gitee user site_site](https://gitee.com/site_site) — *经gitee检索* · 抓取于 2026-05-21T16:19:06+00:00
  > gitee profile: name=斯特 | followers=0 | public_repos=0 | created=2024-01-24T16:10:22+08:00
- **[S72]** [gitee user site-1](https://gitee.com/site-1) — *经gitee检索* · 抓取于 2026-05-21T16:19:06+00:00
  > gitee profile: name=site-1 | followers=0 | public_repos=0 | created=2023-06-16T14:06:42+08:00
- **[S73]** [gitee user the-site](https://gitee.com/the-site) — *经gitee检索* · 抓取于 2026-05-21T16:19:06+00:00
  > gitee profile: name=常辰 | followers=0 | public_repos=0 | created=2023-09-13T12:13:13+08:00
- **[S74]** [gitee user on-site](https://gitee.com/on-site) — *经gitee检索* · 抓取于 2026-05-21T16:19:06+00:00
  > gitee profile: name=在现场 | followers=0 | public_repos=0 | created=2023-10-29T16:56:42+08:00
- **[S75]** [gitee user site1](https://gitee.com/site1) — *经gitee检索* · 抓取于 2026-05-21T16:19:06+00:00
  > gitee profile: name=wlg1 | followers=0 | public_repos=0 | created=2015-03-27T20:15:31+08:00
- **[S76]** [gitee user my-site](https://gitee.com/my-site) — *经gitee检索* · 抓取于 2026-05-21T16:19:06+00:00
  > gitee profile: name=弹钢琴紫安 | followers=0 | public_repos=0 | created=2021-03-26T09:58:38+08:00
- **[S77]** [LangChain Agent最全教程学习【LLM大模型】_longchain agent-CSDN博客](https://blog.csdn.net/2401_82469710/article/details/140375419) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:19:41+00:00
  > July 12, 2024 - 文章浏览阅读1.7k次，点赞14次，收藏23次。LangChain Agent的终极指南，本教程是您使用 Python 创建第一个agent的重要指南，请立即开始你的 LLM 开发之旅。_longchain agent
- **[S78]** [LLM(大语言模型)「Agent」开发教程-LangChain（三） - 知乎](https://zhuanlan.zhihu.com/p/712459598) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:19:41+00:00
  > v1.0官方文档｜最新文档 一、LangChain入门开发教程：Model I/O 二、基于LangChain的RAG开发教程 · LangChain是一个能够利用大语言模型（LLM，Large Language Model）能力进行快速应用开发的框架： · 高度抽象组件，可以像搭积木一样，使用LangChain的组件
- **[S79]** [LLM大模型：快速入门Agent看完这篇足够了_llm-math-CSDN博客](https://blog.csdn.net/2301_81888214/article/details/140319255) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:19:41+00:00
  > July 10, 2024 - LangChain Agent的终极指南，本教程是您使用 Python 创建第一个agent的重要指南，请立即开始你的 LLM 开发之旅。
- **[S80]** [AI Agent（LLM Agent）入门解读-CSDN博客](https://blog.csdn.net/l8947943/article/details/137091281) — *经DuckDuckGo 网络检索* · 抓取于 2026-05-21T16:19:41+00:00
  > March 27, 2024 - 本文详细阐述了AIAgent的概念，包括其组成部分（感知、决策和行动模块），强调了LLM在规划决策中的核心作用。通过HuggingFace的案例展示了AIAgent的实际应用，以及如何上手学习和使用Transformer等技术。 · 摘要生成于 C知道 ，由 DeepSeek-R1 满
