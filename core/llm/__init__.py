"""Pluggable LLM layer. The wire contract is OpenAI Chat Completions, so any
OpenAI-compatible endpoint (OpenAI, 通义千问/DashScope compatible-mode, 豆包,
DeepSeek, …) is a drop-in. Add a provider by subclassing
core.llm.base.LLMClient and registering it in core.llm.factory."""
