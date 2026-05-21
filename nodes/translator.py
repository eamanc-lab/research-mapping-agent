"""Translator node — keeps the Reporter deterministic.

The Reporter is intentionally LLM-free (zero hallucination surface, fully
reproducible). That choice meant the canonical report is locked to Chinese
templates. Multilingual delivery is therefore a SEPARATE concern with its own
tool: `translate_report` takes the already-rendered zh-CN Markdown and emits
a translated copy into `ctx.report.localized_md[language]`. The Reporter's
no-LLM red line stays intact; translation is just one extra call when (and
only when) a user actually asks for another language.

Hard rules for the translation prompt:
  * `[S#]` markers (e.g. `[S3]`) MUST be carried over verbatim — these are
    the citation anchors that make cross-language reading still verifiable.
  * Markdown structure (`##` headings, tables, lists, blockquotes) must be
    preserved character-for-character; only the human-readable text changes.
  * Do NOT invent, omit or restructure facts — this is translation, not
    editorial rewriting.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from core.llm.utils import llm_json
from core.schema import LLMResponse
from core.tool import tool
from nodes._common import meta
from nodes.reporter import render_markdown


class TranslateInput(BaseModel):
    language: str = Field(
        ...,
        description=(
            "Target language as a short tag, e.g. 'en' (English), 'ja' "
            "(Japanese), 'ko' (Korean). The canonical Chinese report is "
            "always available; this tool produces an additional localized "
            "copy stored on ctx.report.localized_md."
        ),
        min_length=2, max_length=8,
    )


_LANG_NAME = {
    "en": "English", "ja": "Japanese", "ko": "Korean", "fr": "French",
    "de": "German", "es": "Spanish", "pt": "Portuguese", "ru": "Russian",
    "it": "Italian", "ar": "Arabic", "th": "Thai", "vi": "Vietnamese",
    "zh-TW": "Traditional Chinese", "zh-HK": "Traditional Chinese (Hong Kong)",
}


# Single-call output ceiling on gemini-2.5-flash is ~8K tokens, but a Chinese
# source-appendix entry is dense — keep chunks comfortably below that so the
# translated (often longer in Latin languages) output also fits.
_MAX_CHUNK_CHARS = 5000


def _split_into_sections(md: str) -> list[str]:
    """Two-pass split:
      1. Coarse: cut on top-level `## ` so structural sections (推荐候选人 /
         方法论 / 整体风险 / 来源附录) stay together where possible.
      2. Fine: any single section above `_MAX_CHUNK_CHARS` is further
         broken on blank lines (`\\n\\n`) into paragraph-grained chunks.
    The 来源附录 of a real 80-source run is ~25KB and obviously needs the
    second pass; smaller sections pass through coarse only.
    Empty / whitespace lines are preserved verbatim.
    """
    coarse: list[str] = []
    current: list[str] = []
    for line in md.split("\n"):
        if line.startswith("## ") and current:
            coarse.append("\n".join(current))
            current = [line]
        else:
            current.append(line)
    if current:
        coarse.append("\n".join(current))

    fine: list[str] = []
    for sec in coarse:
        if len(sec) <= _MAX_CHUNK_CHARS:
            fine.append(sec)
            continue
        # Paragraph-grain pack: build chunks up to the cap without splitting
        # in the middle of a `- [S1] ...` source line (paragraphs are
        # blank-line separated, and inside an appendix each source is its
        # own paragraph). This keeps `[S#]` markers and URLs intact.
        paras = sec.split("\n\n")
        buf: list[str] = []
        cur_len = 0
        for p in paras:
            plen = len(p) + 2  # +2 for the rejoining "\n\n"
            if buf and cur_len + plen > _MAX_CHUNK_CHARS:
                fine.append("\n\n".join(buf))
                buf = [p]
                cur_len = plen
            else:
                buf.append(p)
                cur_len += plen
        if buf:
            fine.append("\n\n".join(buf))
    return fine or [md]


def _translate_prompt(language: str) -> str:
    lang_name = _LANG_NAME.get(language, language)
    return (
        f"You are a professional technical translator. Translate the GIVEN "
        f"Markdown report from Chinese into {lang_name}.\n\n"
        "STRICT RULES (non-negotiable):\n"
        "1. Preserve every Markdown structure character-for-character: "
        "headings (##/###), tables (| ... |), bullet lists (- ...), "
        "blockquotes (>), bold (**...**), inline code (`...`), URLs.\n"
        "2. Citation markers like `[S1]`, `[S2]`, `[S12]` are anchors — "
        "carry them over VERBATIM, never translate or renumber.\n"
        "3. URLs inside `(http...)` parentheses are untouched.\n"
        "4. Do NOT add, omit or restructure facts; do NOT add a translator's "
        "preface. Translation is literal, not editorial.\n"
        "5. Output ONLY the translated Markdown text, no JSON, no commentary, "
        "no code fences around the whole document.\n"
    )


@tool(
    "translate_report",
    "Translate the existing Chinese report into another language (e.g. "
    "language='ja' for Japanese). Stores the result on the report so the UI "
    "can switch language without re-running the pipeline. Call this only "
    "after a report exists.",
    TranslateInput,
)
def translate_report(ctx, args: TranslateInput) -> dict:
    if ctx.report is None:
        return {
            "summary": "no report yet — call write_report first",
            "model_view": {"error": "no_report"},
        }
    lang = args.language.strip()
    if lang in ("zh", "zh-CN", ""):
        return {
            "summary": "the canonical report is already Chinese — no translation needed",
            "model_view": {"language": "zh-CN", "skipped": True},
        }

    source_md = render_markdown(ctx.report)
    sys = _translate_prompt(lang)
    client = ctx.bundle.reviewer or ctx.bundle.main
    # ── chunked translation ─────────────────────────────────────────────
    # The canonical Chinese report can run to 30-50 KB; gemini-2.5-flash
    # caps single-call OUTPUT at ~8K tokens, so feeding the whole document
    # in one shot truncates the translation halfway and the user sees the
    # remainder in untranslated Chinese (the bug we are here to fix).
    # Split on `## ` section headings, translate one section per LLM call,
    # then concatenate. Each section ≤ ~5KB easily fits a single response.
    sections = _split_into_sections(source_md)
    translated_parts: list[str] = []
    n_ok = n_fail = 0
    for i, sec in enumerate(sections):
        if not sec.strip():
            translated_parts.append(sec)
            continue
        try:
            resp: LLMResponse = client.generate(
                messages=[
                    {"role": "system", "content": sys},
                    {"role": "user", "content": sec},
                ],
                tools=None, temperature=0.1,
                # explicit 8K so we ride right up to gemini-2.5-flash's
                # output ceiling — well above the 1536 default that was
                # truncating mid-report.
                max_tokens=8000,
                meta=meta(ctx, "translator"),
            )
            piece = (resp.text or "").strip()
            if not piece:
                raise ValueError("empty translation chunk")
            # log truncation if the model still hit the ceiling on a chunk
            if (resp.finish_reason or "") == "length":
                ctx.tracer.log_event(
                    ctx.session_id, "translate_chunk_truncated", "translator",
                    {"language": lang, "chunk_index": i,
                     "chunk_chars": len(sec)})
            translated_parts.append(piece)
            n_ok += 1
        except Exception as e:
            # Failure on ONE chunk shouldn't void the whole translation —
            # keep the original Chinese section + a small warning so the
            # surviving translated chunks remain useful.
            ctx.tracer.log_event(
                ctx.session_id, "translate_chunk_failed", "translator",
                {"language": lang, "chunk_index": i,
                 "error": f"{type(e).__name__}: {str(e)[:160]}"})
            translated_parts.append(
                f"\n<!-- translation of this section failed; original kept -->\n{sec}"
            )
            n_fail += 1
    if n_ok == 0:
        ctx.tracer.log_event(
            ctx.session_id, "translate_failed", "translator",
            {"language": lang, "reason": "all chunks failed"})
        return {
            "summary": f"translation to {lang} failed (all chunks); canonical zh-CN report unchanged",
            "model_view": {"language": lang, "error": "all_chunks_failed",
                           "chunks_total": len(sections)},
        }
    translated = "\n\n".join(translated_parts)

    ctx.report.localized_md[lang] = translated
    ctx.tracer.log_event(
        ctx.session_id, "report_translated", "translator",
        {"language": lang, "chars": len(translated)},
    )
    return {
        "summary": f"report translated to {lang} ({len(translated)} chars); "
                   f"original Chinese version retained",
        "model_view": {
            "language": lang,
            "chars": len(translated),
            "available_languages": ["zh-CN", *sorted(ctx.report.localized_md.keys())],
        },
    }
