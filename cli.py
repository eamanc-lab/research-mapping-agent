"""CLI entry point + the single place the whole system is wired together.

    python cli.py "找 5 位 AI Agent / RAG 方向的中文开发者"
    python cli.py --serve            # launch the web console
    python cli.py "..." --json       # print structured JSON instead of md
"""

from __future__ import annotations

import argparse
import sys

from core.agent_loop import AgentLoop
from core.config import key_source, load_config, load_env
from core.llm.factory import build_bundle
from core.trace import TraceStore
from nodes import build_registry, render_markdown


def build(config_path: str | None = None):
    """Construct cfg + tracer + llm bundle + agent loop (shared tracer so the
    web SSE stream and the run write to the same store)."""
    cfg = load_config(config_path)
    tracer = TraceStore(cfg.trace_db_abspath)
    bundle = build_bundle(cfg, tracer)
    loop = AgentLoop(cfg, bundle, build_registry(), tracer)
    return cfg, tracer, bundle, loop


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="rma", description="Research Mapping Agent")
    ap.add_argument("query", nargs="?", help="natural-language hiring/research need")
    ap.add_argument("--config", help="path to config.yaml")
    ap.add_argument("--json", action="store_true", help="print structured JSON")
    ap.add_argument("--serve", action="store_true", help="launch the web console")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args(argv)

    # Honest, value-free startup summary of where each secret resolved from.
    load_env()
    print(
        "[keys] " + "  ".join(
            f"{n}={key_source(n)}"
            for n in ("DASHSCOPE_API_KEY", "OPENAI_API_KEY", "GITHUB_TOKEN")
        ),
        file=sys.stderr,
    )

    if a.serve:
        import uvicorn

        from web.server import app

        print(f"→ http://127.0.0.1:{a.port}", file=sys.stderr)
        uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")
        return 0

    if not a.query:
        ap.error("provide a query, or use --serve")

    cfg, tracer, bundle, loop = build(a.config)
    print(
        f"[mock_mode={bundle.mock_mode} reviewer_mock={bundle.reviewer_mock}] running…",
        file=sys.stderr,
    )
    ctx = loop.run(a.query)

    if a.json:
        print(ctx.report.model_dump_json(indent=2) if ctx.report else "{}")
    else:
        print(render_markdown(ctx.report) if ctx.report else "(no report produced)")
    print(
        f"\n[trace] runs/{ctx.session_id}.md · runs/{ctx.session_id}.json"
        f" · session={ctx.session_id}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
