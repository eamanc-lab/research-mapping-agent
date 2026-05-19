"""Prompts live as standalone files and are composed at call time — the
challenge explicitly rewards *avoiding one giant prompt*. Each node owns its
own shard; this loader just reads them."""

from pathlib import Path

_DIR = Path(__file__).resolve().parent


def load(name: str) -> str:
    return (_DIR / f"{name}.md").read_text(encoding="utf-8")
