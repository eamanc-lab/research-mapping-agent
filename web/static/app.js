/* Research Mapping Agent — Claude-app-style single-thread console.
   One conversation; the agent's narrative + follow-up answers stream token
   by token over SSE; tool executions appear as inline collapsible cards;
   the final report is an artifact card that opens in the right panel, which
   also hosts the full execution trace + single-call inspect/replay.
   No framework, no build. */
"use strict";

const $ = (id) => document.getElementById(id);
const TOOL_LABEL = {
  plan_research: "Planner · 解析需求",
  search_web: "Searcher · 多源检索",
  extract_candidates: "Extractor · 证据抽取",
  score_and_rank: "Ranker · 打分排序",
  review_candidates: "Reviewer · 跨模型复核",
  write_report: "Reporter · 生成报告",
  translate_report: "Translator · 多语言版本",
  compose_outreach: "Outreach · 起草联系话术（HITL）",
};
// tool name -> the llm_call_log `node` it maps to (deterministic tools absent)
const NODE_OF = {
  plan_research: "planner", extract_candidates: "extractor",
  score_and_rank: "ranker", review_candidates: "reviewer",
  translate_report: "translator", compose_outreach: "outreach",
};
// tool name -> which LLM bundle leg it uses ("main" | "reviewer" | null=det).
// mock_mode flags the two legs independently, so the per-step provider tag
// on a step-card is decided by THIS table × the live modeStatus, not by a
// single global "is this a mock run" bit.
const TOOL_LEG = {
  plan_research: "main",
  search_web: null,                  // deterministic — no LLM at all
  extract_candidates: "main",
  score_and_rank: "main",
  review_candidates: "reviewer",     // intentionally a different provider
  write_report: null,                // deterministic templating, no LLM
  translate_report: "reviewer",      // cheaper / cross-model leg
  compose_outreach: "reviewer",      // outreach drafting goes through reviewer leg
};

let es = null, currentSid = null;
let seenTs = new Set(), lastEventTs = 0;
let followMode = false, followAnswered = false, busy = false;
let turn = null;            // current assistant turn: {el, lastText, round}
let steps = {};             // tool name -> step-card element (current run)
let mockInfo = {};
let modeStatus = null;      // {mock_mode, reviewer_mock, reviewer_env_name, ...}
let lastReport = null;      // {sid, md, json, count, status}
let panelMode = null;       // 'report' | 'trace' | 'detail'

/* ---------- thread primitives ---------- */
function el(tag, cls, txt) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (txt != null) e.textContent = txt;
  return e;
}
function scrollThread() {
  const t = $("thread");
  t.scrollTop = t.scrollHeight;
}
function addUser(text) {
  const m = el("div", "msg user");
  m.appendChild(el("div", "bubble", text));
  $("thread").appendChild(m);
  scrollThread();
}
function ensureTurn() {
  if (turn) return turn;
  const m = el("div", "msg assistant");
  const box = el("div", "turn");
  m.appendChild(box);
  $("thread").appendChild(m);
  turn = { el: box, lastText: null, round: 0, thinking: null };
  return turn;
}
// "..." thinking pill: shown the instant the user hits send, removed the
// instant any real signal (token / step-card / final answer) arrives.
// Without this, the seconds between submit and the first LLM token feel
// like a stall — even though the agent is busy planning + searching.
function showThinking() {
  const t = ensureTurn();
  if (t.thinking) return t.thinking;
  const wrap = el("div", "seg-thinking");
  wrap.appendChild(el("span", "thinking-dot"));
  wrap.appendChild(el("span", "thinking-dot"));
  wrap.appendChild(el("span", "thinking-dot"));
  wrap.appendChild(el("span", "thinking-label", "agent 正在规划与检索…"));
  t.el.appendChild(wrap);
  t.thinking = wrap;
  scrollThread();
  return wrap;
}
function dropThinking() {
  if (turn && turn.thinking) {
    turn.thinking.remove();
    turn.thinking = null;
  }
}
function stopCaret() {
  if (turn && turn.lastText) turn.lastText.classList.remove("streaming");
}
function appendDelta(round, delta) {
  const t = ensureTurn();
  dropThinking();          // first real token → thinking pill is no longer needed
  t.round = round || t.round;
  if (!t.lastText) {
    t.lastText = el("div", "seg-text streaming");
    t.el.appendChild(t.lastText);
  }
  t.lastText.textContent += delta;
  scrollThread();
}
function noteLine(text) {
  const t = ensureTurn();
  stopCaret();
  t.el.appendChild(el("div", "meta-line", text));
  t.lastText = null;            // next tokens open a fresh segment
  scrollThread();
}
function finalizeTurnText(text) {
  if (!text) { stopCaret(); return; }
  const t = ensureTurn();
  dropThinking();          // final answer arriving without any prior tokens
  // streamed raw for the typewriter feel; on finalize swap the authoritative
  // full text in as rendered Markdown (tables / bold / links / lists).
  const md = el("div", "seg-md report");
  md.innerHTML = mdToHtml(text);
  if (t.lastText) t.lastText.replaceWith(md);   // also drops the caret seg
  else t.el.appendChild(md);                     // mock / no-token path
  t.lastText = md;
  scrollThread();
}
function endTurn() { stopCaret(); turn = null; steps = {}; }

/* ---------- step cards ---------- */
function shortArgs(o) {
  try {
    const s = JSON.stringify(o);
    return s.length > 90 ? s.slice(0, 90) + "…" : s;
  } catch (_) { return ""; }
}
function addStepCard(tool) {
  const t = ensureTurn();
  dropThinking();          // first tool card → drop the thinking pill
  stopCaret();
  t.lastText = null;
  const card = el("div", "step-card running");
  const top = el("div", "step-top");
  top.appendChild(el("span", "step-dot"));
  top.appendChild(el("span", "step-name", TOOL_LABEL[tool] || tool));
  const sub = el("span", "step-sub", "执行中…");
  top.appendChild(sub);
  // per-step provider tag — tells the user exactly whether THIS particular
  // step ran on a real model or fell back to mock. Decided by TOOL_LEG (which
  // bundle leg the tool uses) × modeStatus (which legs are mock right now).
  const leg = TOOL_LEG[tool];   // "main" | "reviewer" | null=deterministic
  if (leg && modeStatus) {
    const isMock = (leg === "main") ? modeStatus.mock_mode : modeStatus.reviewer_mock;
    const realName = (leg === "main")
      ? `${modeStatus.main_provider}/${modeStatus.main_model}`
      : `${modeStatus.reviewer_provider}/${modeStatus.reviewer_model}`;
    const tag = el("span", `step-prov ${isMock ? "mock" : "real"}`,
                   isMock ? "🍃 mock" : realName);
    tag.title = isMock
      ? `该节点未配置 key，回退至确定性 mock 输出（${leg} leg）`
      : `该节点真实调用 ${realName}（${leg} leg）`;
    top.appendChild(tag);
  }
  top.appendChild(el("span", "step-chev", "▶"));
  const detail = el("div", "step-detail");
  card.appendChild(top);
  card.appendChild(detail);
  top.addEventListener("click", () => card.classList.toggle("open"));
  card._sub = sub;
  card._detail = detail;
  card._tool = tool;
  card._round = t.round;
  t.el.appendChild(card);
  steps[tool] = card;
  scrollThread();
  return card;
}
function updateStep(tool, status, subText, detailObj) {
  const card = steps[tool];
  if (!card) return;
  card.classList.remove("running");
  card.classList.add(status);          // 'done' | 'error'
  if (subText != null) card._sub.textContent = subText;
  card._detail.innerHTML = "";
  if (detailObj != null) {
    const pre = el("pre");
    pre.textContent = typeof detailObj === "string"
      ? detailObj : JSON.stringify(detailObj, null, 2);
    card._detail.appendChild(pre);
  }
  if (NODE_OF[tool]) {
    const b = el("button", "step-inspect", "查看完整 LLM 出入参 / 重放 ▶");
    b.addEventListener("click", (e) => {
      e.stopPropagation();
      showCallDetail({ kind: "tool_result", node: tool,
                       ts: 0, payload: { round: card._round } });
    });
    card._detail.appendChild(b);
  } else {
    card._detail.appendChild(
      el("div", "kv", "确定性步骤（无模型调用）—— 该步无幻觉风险，故不交给 LLM。"));
  }
}

/* ---------- localized doc card (translate_report companion) ---------- */
// English/Japanese/... flag names for the card title — keeps it readable
// without depending on browser locale data.
const _LANG_NAME = {
  ja: "日本語版", en: "English", ko: "한국어",
  fr: "Français", de: "Deutsch", es: "Español", pt: "Português",
  ru: "Русский", "zh-TW": "繁體中文",
};
const _LANG_FLAG = {
  ja: "🇯🇵", en: "🇬🇧", ko: "🇰🇷", fr: "🇫🇷", de: "🇩🇪",
  es: "🇪🇸", pt: "🇵🇹", ru: "🇷🇺", "zh-TW": "🇹🇼",
};
// After translate_report mutates ctx.report.localized_md, the run's
// result_json is only persisted on finish_run(); until then the in-memory
// version is the only source of truth. We fetch /api/run/{sid} a moment
// later — it succeeds as soon as the follow-up's finish_run lands.
async function addLocalizedDocCard(lang) {
  if (!currentSid) return;
  // The original Chinese card stays as it was; the new card is purely a
  // pointer to localized_md[lang].
  const c = el("div", "doc-card localized");
  c.appendChild(el("span", "doc-ico", _LANG_FLAG[lang] || "🌐"));
  const meta = el("div", "doc-meta");
  meta.appendChild(el("div", "doc-title",
    `${_LANG_NAME[lang] || lang.toUpperCase()} 报告`));
  const desc = el("div", "doc-desc",
    `已由 translate_report 工具翻译生成 · 保留 [S#] 引用 · 点击在右侧打开 ${lang} 版`);
  meta.appendChild(desc);
  c.appendChild(meta);
  c.appendChild(el("span", "doc-open", "打开 ▶"));
  c.addEventListener("click", () => showReport(lang));
  $("thread").appendChild(c);
  scrollThread();
  // Refresh lastReport.json so _reportMdFor can find the new translation.
  // A small delay keeps us out of a race with finish_run() on the server.
  setTimeout(async () => {
    try {
      const run = await (await fetch(`/api/run/${currentSid}`)).json();
      if (run && run.result_json && lastReport) {
        lastReport.json = run.result_json;
      }
    } catch (_) {}
  }, 800);
}

/* ---------- HITL outreach card — the "user confirmation before sending"
   gate for the spec's HITL bonus item. The compose_outreach tool only
   produces a draft (approved=False); only an explicit click here flips
   it to True via /api/outreach/approve, after which the next render of
   the report includes the draft in the "联系话术（人工已确认）" section. */
async function addOutreachCard(detail) {
  if (!currentSid) return;
  const cid = detail.candidate_id;
  const card = el("div", "outreach-card pending");
  const head = el("div", "outreach-head");
  head.appendChild(el("span", "outreach-ico", "📧"));
  const meta = el("div", "outreach-meta");
  meta.appendChild(el("div", "outreach-title",
    `联系话术草稿 → ${detail.candidate_name || cid}`));
  meta.appendChild(el("div", "outreach-sub",
    `channel=${detail.channel} · ${detail.chars} 字 · ` +
    `引用 ${(detail.citation_ids || []).join(" ") || "无"} · ` +
    `<b style="color:var(--warn,#a07d28)">⚠ 待用户审阅确认</b>`));
  meta.querySelector(".outreach-sub").innerHTML = meta.querySelector(".outreach-sub").innerHTML;  // allow b tag
  head.appendChild(meta);
  card.appendChild(head);

  // body: loading state until we fetch the actual draft_md from result_json
  const body = el("div", "outreach-body");
  body.appendChild(el("div", "kv", "加载草稿正文…"));
  card.appendChild(body);
  $("thread").appendChild(card);
  scrollThread();

  // FAST PATH: the compose_outreach tool now embeds the full draft body in
  // its model_view (detail), so we can render the approval card with zero
  // round-trips. Without that, we'd have to wait until finish_run persists
  // result_json — which only happens after the orchestrator's closing
  // assistant turn, often 5-10 s later, and meanwhile the user sees an
  // empty card with no approve button.
  // FALLBACK: replays of OLD historical runs whose tool_result didn't yet
  // carry draft_md will still work — fetch result_json and look there.
  let draft = null;
  if (detail.draft_md) {
    draft = {
      draft_md: detail.draft_md,
      citation_ids: detail.citation_ids || [],
    };
  } else {
    for (let i = 0; i < 10 && !draft; i++) {
      try {
        const run = await (await fetch(`/api/run/${currentSid}`)).json();
        const parsed = JSON.parse(run.result_json || "{}");
        const d = (parsed.outreach || {})[cid];
        if (d && d.draft_md) { draft = d; break; }
      } catch (_) {}
      await new Promise((r) => setTimeout(r, 800));
    }
  }
  body.innerHTML = "";
  if (!draft) {
    body.appendChild(el("div", "kv",
      "未能拉取到草稿正文（请稍候再试，或在右上角'执行轨迹'里看 outreach 节点详情）"));
    return;
  }
  // editable preview — the user can tune wording before approving
  const ta = el("textarea", "outreach-edit");
  ta.value = draft.draft_md;
  ta.rows = Math.min(12, Math.max(4, draft.draft_md.split("\n").length + 1));
  body.appendChild(el("div", "sec", "草稿（可直接编辑后再确认）"));
  body.appendChild(ta);

  const out = el("div", "kv");
  body.appendChild(out);

  // buttons
  const btnRow = el("div", "outreach-btns");
  const approve = el("button", "btn", "✅ 确认草稿 · 写入最终报告");
  const cancel = el("button", "ghost", "暂不确认");
  btnRow.appendChild(approve);
  btnRow.appendChild(cancel);
  body.appendChild(btnRow);

  cancel.addEventListener("click", () => {
    card.classList.add("dismissed");
    out.textContent = "已暂存为未确认草稿，未写入最终报告。";
  });
  approve.addEventListener("click", async () => {
    if (approve.classList.contains("done")) return;   // idempotent guard
    approve.disabled = true;
    out.textContent = "提交确认中…";
    try {
      const r = await (await fetch("/api/outreach/approve", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          sid: currentSid, candidate_id: cid,
          edited_md: ta.value !== draft.draft_md ? ta.value : "",
        }),
      })).json();
      if (!r.ok) throw new Error(r.error || "approve failed");
      card.classList.remove("pending");
      card.classList.add("approved");
      // After-confirm UX:
      //   - approve button: stay PERMANENTLY locked, swap text to "✅ 已确认 · 已写入最终报告",
      //     drop the .btn class so the disabled-spinner CSS no longer spins
      //     forever on accidental re-clicks (the bug you just saw).
      //   - cancel button: hide — there's nothing to "cancel" anymore.
      //   - textarea: read-only — the body is already persisted; further
      //     edits would be silently discarded.
      approve.classList.add("done");
      approve.classList.remove("btn");
      approve.textContent = "✅ 已确认 · 已写入最终报告";
      approve.disabled = true;
      cancel.style.display = "none";
      ta.readOnly = true;
      meta.querySelector(".outreach-sub").innerHTML =
        `channel=${detail.channel} · ${(ta.value || "").length} 字 · ` +
        `<b style="color:var(--accent)">✅ 已确认 · 已写入最终报告</b>` +
        (r.approved_at ? ` · ${r.approved_at}` : "");
      out.textContent = "已写入最终报告「联系话术（人工已确认）」节 + " +
                        "result.json.outreach[" + cid + "].edited_md。" +
                        "点击中文 doc-card 看更新后的报告（含此话术节）；" +
                        "如需重新起草，对模型说「重新起草 " + (detail.candidate_name || cid) + " 的联系话术」即可。";
      // refresh report so the doc-card now reveals the approved section
      refreshReport();
    } catch (e) {
      approve.disabled = false;
      out.textContent = "确认失败：" + (e.message || e);
    }
  });
}

/* ---------- doc (report) card ---------- */
function addDocCard(count, status) {
  const c = el("div", "doc-card");
  // Visual cues for the three meaningful states:
  //   completed + N>0  → normal warm paper card with the 📄 icon
  //   completed + N=0  → "honest" amber state ("evidence-bound: no candidates")
  //   failed / incomplete → muted danger tint
  const zero = (count === 0);
  const ok = (status === "completed");
  if (zero && ok) c.classList.add("zero");
  else if (!ok)   c.classList.add("warn");
  c.appendChild(el("span", "doc-ico", zero && ok ? "🍃" : !ok ? "⚠" : "📄"));
  const meta = el("div", "doc-meta");
  meta.appendChild(el("div", "doc-title",
    zero && ok ? "调研报告 · 未推荐候选人"
               : !ok ? "调研未完成"
                     : "候选人推荐报告"));
  let desc;
  if (zero && ok) {
    desc = "evidence-bound：本轮证据不足以推荐任何候选，已诚实标注 · 点击看完整溯源";
  } else if (!ok) {
    desc = `status=${status} · 报告已生成兜底版 · 点击查看`;
  } else {
    desc = `${count != null ? count + " 位候选人 · " : ""}` +
           `证据可溯源 · 跨模型 Reviewer 已复核 · 点击查看`;
  }
  // explicit mock posture suffix — the user must never be able to mistake
  // a deterministic offline fixture for a real-LLM result
  if (mockInfo && mockInfo.mock_mode) {
    desc += " · 🍃 MOCK 离线数据";
    c.classList.add("mock");
  } else if (mockInfo && mockInfo.reviewer_mock) {
    desc += " · Reviewer 单模型自检";
  }
  meta.appendChild(el("div", "doc-desc", desc));
  c.appendChild(meta);
  c.appendChild(el("span", "doc-open", "打开 ▶"));
  c.addEventListener("click", () => showReport());
  c._desc = meta.lastChild;
  $("thread").appendChild(c);
  lastReport && (lastReport.card = c);
  // explicit HITL launcher — without this the user has to guess they
  // need to type "起草联系话术" into the follow-up box, and may never
  // discover compose_outreach exists.
  if (count && count > 0 && ok) addOutreachLauncher();
  scrollThread();
}

/* ---------- HITL outreach launcher (the explicit entry point) ----------
   Sits right under the doc-card. Lists each candidate with a "起草" button
   that fires a follow-up — orchestrator then calls `compose_outreach`,
   and the resulting draft appears as the pending amber card with the
   approve button. This way HITL is one click, not a hidden incantation. */
function addOutreachLauncher() {
  if (!lastReport || !lastReport.json) return;
  let ranked = [];
  try {
    ranked = (JSON.parse(lastReport.json).ranked_candidates) || [];
  } catch (_) {}
  if (!ranked.length) return;

  const launcher = el("div", "outreach-launcher");
  const head = el("div", "ol-head");
  head.innerHTML =
    '<span class="ol-ico">📧</span>' +
    '<span class="ol-title">联系话术（HITL）</span>' +
    '<span class="ol-sub">为某位候选起草发送前的草稿 · 草稿默认 <b>未确认</b>，' +
    '需你审阅后点击「确认草稿」才会写进报告</span>';
  launcher.appendChild(head);

  const list = el("div", "ol-list");
  for (const rc of ranked) {
    const cand = rc.candidate || {};
    const row = el("div", "ol-row");
    const name = el("div", "ol-name",
      `${cand.name || cand.id || "?"} · 综合 ${(rc.weighted_total || 0).toFixed(1)} / 100`);
    const actions = el("div", "ol-actions");
    for (const ch of ["email", "github", "linkedin"]) {
      const b = el("button", "ghost", ch);
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        if (busy) return;
        const text = `为候选 ${cand.id} 起草 ${ch} 联系话术（HITL：仅起草草稿，待我审阅确认后再说"已发送"）`;
        if (currentSid) followUp(text);
      });
      actions.appendChild(b);
    }
    row.appendChild(name);
    row.appendChild(actions);
    list.appendChild(row);
  }
  launcher.appendChild(list);

  const hint = el("div", "ol-hint",
    "ℹ 本工程不真实发送邮件 — 「确认草稿」只是把它写进最终报告 + " +
    "result.json.outreach[id]（approved=true），" +
    "你可以从中复制内容用现成邮箱客户端发，或自行接 SMTP/API。");
  launcher.appendChild(hint);

  $("thread").appendChild(launcher);
}

/* ---------- right artifact / detail panel ---------- */
function openPanel() { $("artifact").classList.remove("hidden"); }
function closePanel() { $("artifact").classList.add("hidden"); }
function renderTabs() {
  const tabs = $("artTabs");
  tabs.innerHTML = "";
  if (panelMode === "detail") {
    const b = el("button", "back-link", "← 返回执行轨迹");
    b.style.padding = "6px 0";
    b.addEventListener("click", showTraceList);
    tabs.appendChild(b);
    return;
  }
  if (lastReport) {
    const r = el("button", "art-tab" + (panelMode === "report" ? " active" : ""), "报告");
    r.addEventListener("click", showReport);
    tabs.appendChild(r);
  }
  const tr = el("button", "art-tab" + (panelMode === "trace" ? " active" : ""), "执行轨迹");
  tr.addEventListener("click", showTraceList);
  tabs.appendChild(tr);
}
// Resolve the markdown body to show: the canonical zh-CN unless an explicit
// `lang` is supplied AND we have a translation for it in result_json.
function _reportMdFor(lang) {
  if (!lang || lang === "zh-CN") return lastReport && lastReport.md;
  try {
    const parsed = JSON.parse(lastReport && lastReport.json || "{}");
    const localized = parsed.localized_md || {};
    return localized[lang] || lastReport.md;
  } catch (_) { return lastReport && lastReport.md; }
}
async function showReport(lang) {
  if (!lastReport) return;
  panelMode = "report";
  openPanel(); renderTabs();
  const body = $("artBody");
  // If the user opens a localized version BEFORE finishFollow's refresh
  // has landed, lastReport.json may still be the pre-translation snapshot.
  // Pull once on-demand so the panel never opens empty.
  if (lang && lang !== "zh-CN") {
    try {
      const parsed = JSON.parse(lastReport.json || "{}");
      if (!((parsed.localized_md || {})[lang])) {
        body.innerHTML = '<div class="kv">加载 ' + lang + ' 版报告…</div>';
        await refreshReport();
      }
    } catch (_) {}
  }
  body.innerHTML = "";
  const bar = el("div", "art-toolbar");
  const j = el("button", "step-inspect", "查看结构化 JSON");
  const dlm = el("a", "step-inspect", "下载 .md");
  const dlj = el("a", "step-inspect", "下载 .json");
  const md = _reportMdFor(lang);
  const suffix = lang && lang !== "zh-CN" ? `-${lang}` : "";
  dlm.href = "data:text/markdown;charset=utf-8," + encodeURIComponent(md);
  dlm.download = `report-${lastReport.sid}${suffix}.md`;
  dlj.href = "data:application/json;charset=utf-8," +
    encodeURIComponent(lastReport.json || "{}");
  dlj.download = `result-${lastReport.sid}.json`;
  bar.append(j, dlm, dlj);
  if (lang && lang !== "zh-CN") {
    const note = el("span", "lang-note", `🌐 当前显示：${lang} 译版（中文版仍可点击中文 doc-card 查看）`);
    bar.appendChild(note);
  }
  body.appendChild(bar);
  const art = el("article", "report");
  art.id = "report";
  art.innerHTML = mdToHtml(md);
  body.appendChild(art);
  collapseAppendix(art);
  let jsonOpen = false;
  j.addEventListener("click", () => {
    jsonOpen = !jsonOpen;
    j.textContent = jsonOpen ? "隐藏结构化 JSON" : "查看结构化 JSON";
    let pre = body.querySelector(".json-dump");
    if (jsonOpen) {
      pre = el("pre", "json-dump");
      pre.textContent = pretty(lastReport.json || "{}");
      bar.after(pre);
    } else if (pre) pre.remove();
  });
}
function fmtTime(ts) {
  return ts ? new Date(ts * 1000).toTimeString().slice(0, 8) : "—";
}
function detailOf(ev) {
  const p = ev.payload || {};
  switch (ev.kind) {
    case "run_start":   return `query: ${p.query}` + (p.mock_mode ? "  [mock]" : "");
    case "round_start": return `round ${p.round}`;
    case "llm_round":   return `round ${p.round} · ${p.finish_reason} · ` +
      `${p.has_tool_call ? "→ tool" : "→ text"} · tok ${(p.usage && p.usage.total_tokens) || 0}`;
    case "tool_call":   return JSON.stringify(p.arguments || {});
    case "tool_result": return p.summary || JSON.stringify(p.detail || {});
    case "search_provider": return `${p.provider} "${p.query}" → ${p.hits} hits` +
      (p.cached ? " (cached)" : "");
    case "tool_error":  return `[${p.kind}] ${p.detail}`;
    case "citation_strip": return `${p.candidate}: removed ${p.removed} dangling cite(s)`;
    case "citation_drop":  return `${p.candidate}: ${p.reason}`;
    case "report_drop":    return `${p.candidate}: ${p.reason}`;
    case "dead_loop":   return `tool ${p.tool} repeated ×${p.streak} — forcing answer`;
    case "extract_batch_failed": return `batch ${p.batch} skipped: ${p.reason}`;
    case "extract_all_batches_failed": return `ALL ${p.batches} extract batches failed`;
    case "safety_net":  return `reporter safety-net: ${p.reason}`;
    case "safety_net_failed": return `safety-net failed: ${p.error}`;
    case "followup_start": return `followup: ${p.message}`;
    case "max_rounds":  return `hit max_rounds=${p.max_rounds}`;
    case "final_answer": return (p.text || "").slice(0, 200);
    case "run_end":     return `status ${p.status}` +
      (p.followup ? " · followup" : ` · ${p.candidates} candidates`);
    case "run_error":   return p.error || "";
    default:            return JSON.stringify(p).slice(0, 200);
  }
}
async function showTraceList() {
  if (!currentSid) return;
  panelMode = "trace";
  openPanel(); renderTabs();
  const body = $("artBody");
  body.innerHTML = "";
  const head = el("div", "trace-grid-head");
  ["时间", "节点", "事件", "详情"].forEach((h) => head.appendChild(el("span", null, h)));
  body.appendChild(head);
  let tr;
  try { tr = await (await fetch(`/api/trace/${currentSid}`)).json(); }
  catch (e) { body.appendChild(el("div", "kv", "拉取 trace 失败：" + e)); return; }
  (tr.events || []).forEach((ev) => {
    const row = el("div", `trace-row k-${ev.kind}`);
    row.appendChild(el("span", "t", fmtTime(ev.ts)));
    row.appendChild(el("span", "n", ev.node || "—"));
    row.appendChild(el("span", "k", ev.kind));
    row.appendChild(el("span", "d", detailOf(ev)));
    row.addEventListener("click", () => showCallDetail(ev));
    body.appendChild(row);
  });
  if (!(tr.events || []).length) body.appendChild(el("div", "kv", "（暂无事件）"));
}
async function showCallDetail(ev) {
  panelMode = "detail";
  openPanel(); renderTabs();
  const body = $("artBody");
  body.innerHTML = "";
  const head = el("div", "kv");
  head.innerHTML = `事件 <b>${ev.kind}</b> · 节点 <b>${ev.node || "—"}</b>` +
    (ev.ts ? " · " + new Date(ev.ts * 1000).toLocaleString() : "");
  body.appendChild(head);
  if (ev.payload && Object.keys(ev.payload).length) {
    body.appendChild(el("div", "sec", "事件 payload"));
    body.appendChild(Object.assign(el("pre"),
      { textContent: JSON.stringify(ev.payload, null, 2) }));
  }
  let data;
  try { data = await (await fetch(`/api/trace/${currentSid}`)).json(); }
  catch (_) { return; }
  const want = ev.kind === "llm_round" ? "orchestrator" : NODE_OF[ev.node];
  const calls = (data.llm_calls || []).filter((c) =>
    ev.kind === "llm_round"
      ? c.node === "orchestrator" && c.round_no === (ev.payload || {}).round
      : want && c.node === want);
  if (!calls.length) {
    body.appendChild(el("div", "kv",
      "（该步无关联 LLM 调用：search_web / write_report 是确定性步骤，" +
      "刻意不交给模型以杜绝幻觉）"));
    return;
  }
  calls.forEach((c) => {
    body.appendChild(el("div", "sec", `LLM 调用 #${c.id} — ${c.provider}:${c.model}`));
    const kv = el("div", "kv");
    kv.innerHTML = `finish=<b>${c.finish_reason}</b> · tokens <b>${c.total_tokens}</b>` +
      ` (cached ${c.cached_tokens || 0}) · 延迟 <b>${c.latency_ms}ms</b>` +
      (c.error ? ` · <b style="color:var(--danger)">ERROR</b>` : "");
    body.appendChild(kv);
    if (c.error) body.appendChild(Object.assign(el("pre"), { textContent: c.error }));
    body.appendChild(el("div", "sec", "请求（可编辑后重试）"));
    const ta = el("textarea");
    ta.name = "llm-request-" + c.id;
    ta.value = pretty(c.request_json || "{}");
    body.appendChild(ta);
    const btn = el("button", "btn", "重试这条调用");
    btn.style.marginTop = "8px";
    const out = el("div", "replay-out");
    out.classList.add("hidden");
    btn.addEventListener("click", async () => {
      let req;
      try { req = JSON.parse(ta.value); }
      catch (e) { out.classList.remove("hidden"); out.textContent = "请求 JSON 解析失败：" + e; return; }
      btn.disabled = true; out.classList.remove("hidden"); out.textContent = "重试中…";
      try {
        const r = await (await fetch("/api/replay_call", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            messages: req.messages, tools: req.tools || null,
            temperature: req.temperature, max_tokens: req.max_tokens,
          }),
        })).json();
        out.textContent = r.ok
          ? `provider=${r.provider}:${r.model} · finish=${r.finish_reason} · ` +
            `tokens=${(r.usage || {}).total_tokens}\n\n${r.text || "(无 text)"}` +
            (r.tool_calls && r.tool_calls.length
              ? "\n\ntool_calls:\n" + JSON.stringify(r.tool_calls, null, 2) : "")
          : "重试失败：" + r.error;
      } catch (e) { out.textContent = "重试请求失败：" + e; }
      btn.disabled = false;
    });
    body.appendChild(btn);
    body.appendChild(out);
    body.appendChild(el("div", "sec", "原始响应"));
    body.appendChild(Object.assign(el("pre"),
      { textContent: pretty(c.response_json || "(无)") }));
  });
}

/* ---------- event dispatch ---------- */
function handle(ev) {
  const p = ev.payload || {};
  if (ev.kind === "token") {                 // ephemeral, never deduped/replayed
    appendDelta(p.round, p.delta || "");
    if (ev.ts) lastEventTs = Math.max(lastEventTs, ev.ts);
    return;
  }
  if (ev.ts && seenTs.has(ev.ts) && ev.kind !== "done") return;
  if (ev.ts) { seenTs.add(ev.ts); lastEventTs = Math.max(lastEventTs, ev.ts); }

  switch (ev.kind) {
    case "tool_call":
      addStepCard(ev.node); break;
    case "tool_result":
      updateStep(ev.node, "done", p.summary || "完成", p.detail);
      // translate_report finished → surface a sibling doc-card for the new
      // language, otherwise the user has no way to actually open the file
      // we just produced (the tool only mutated ctx.report.localized_md).
      if (ev.node === "translate_report" && p.detail && p.detail.language &&
          p.detail.language !== "zh-CN") {
        addLocalizedDocCard(p.detail.language);
      }
      // compose_outreach finished → render the HITL approval card so the
      // user can review the draft and explicitly confirm before it lands
      // in the report. This is the heart of the HITL bonus item.
      if (ev.node === "compose_outreach" && p.detail && p.detail.candidate_id &&
          p.detail.needs_user_confirm) {
        addOutreachCard(p.detail);
      }
      break;
    case "tool_error":
      updateStep(ev.node, "error", `[${p.kind}] ${p.detail}`, p.detail); break;
    case "search_provider":
      noteLine(`🔎 ${p.provider} “${p.query}” → ${p.hits} 命中` +
        (p.cached ? "（缓存）" : "")); break;
    case "citation_strip":
      noteLine(`🛡 反幻觉：${p.candidate} 剥离 ${p.removed} 处悬空引用`); break;
    case "citation_drop":
      noteLine(`🛡 反幻觉：剔除 ${p.candidate}（${p.reason}）`); break;
    case "report_drop":
      noteLine(`🛡 复核：报告中移除 ${p.candidate}（${p.reason}）`); break;
    case "dead_loop":
      noteLine(`⚠ 死循环阀门：${p.tool} 连续 ×${p.streak}，强制收敛`); break;
    case "extract_batch_failed":
      noteLine(`⚠ 抽取批次 ${p.batch} 跳过（${p.reason}），其余批次继续`); break;
    case "extract_all_batches_failed":
      noteLine(`⚠ 全部 ${p.batches} 个抽取批次失败`); break;
    case "safety_net":
      noteLine(`🧯 兜底：模型未调用 write_report，确定性补出报告`); break;
    case "final_answer":
      finalizeTurnText(p.text || "");
      if (followMode) followAnswered = true;
      break;
    case "run_end":
    case "run_error":
    case "done":
      if (followMode) {
        // a run_end WITHOUT followup:true is the original run's terminal
        // being replayed into the follow-up stream — ignore, wait for ours
        if (ev.kind === "run_end" && !p.followup) return;
        if (followAnswered) return finishFollow();
        if (p.answer) { finalizeTurnText(p.answer); followAnswered = true; return finishFollow(); }
        resolveFollowAnswer(currentSid);
      } else {
        if (ev.kind === "run_error") noteLine("运行出错（已生成可诊断 trace）");
        finalizeRun(currentSid);
      }
      break;
  }
}

/* ---------- run lifecycle ---------- */
function setBusy(b) {
  busy = b;
  $("send").disabled = b; $("send2").disabled = b;
}
async function finalizeRun(sid) {
  if (!sid || finalizeRun._done === sid) return;
  finalizeRun._done = sid;
  if (es) { es.close(); es = null; }
  try {
    const run = await (await fetch(`/api/run/${sid}`)).json();
    let count = null, status = run && run.status;
    if (run && run.report_md) {
      try { count = (JSON.parse(run.result_json || "{}").ranked_candidates || []).length; }
      catch (_) {}
      lastReport = { sid, md: run.report_md, json: run.result_json, count, status };
      addDocCard(count, status);
    }
    const tr = await (await fetch(`/api/trace/${sid}`)).json();
    if (tr && tr.llm_calls) {
      const calls = tr.llm_calls.length;
      const tok = tr.llm_calls.reduce((a, c) => a + (c.total_tokens || 0), 0);
      const cached = tr.llm_calls.reduce((a, c) => a + (c.cached_tokens || 0), 0);
      const rounds = (tr.events || []).filter((e) => e.kind === "round_start").length;
      const line = el("div", "meta-line");
      line.innerHTML = `轮次 <b>${rounds}</b> · LLM 调用 <b>${calls}</b> · ` +
        `tokens <b>${tok.toLocaleString()}</b>` +
        (cached ? ` <span class="cached">(cached ${cached})</span>` : "") +
        ` · 点此看完整执行轨迹`;
      line.style.cursor = "pointer";
      line.addEventListener("click", showTraceList);
      if (turn) turn.el.appendChild(line);
    }
  } catch (e) { noteLine("（拉取报告失败：" + e + "）"); }
  endTurn();
  setBusy(false);
  $("traceBtn").classList.remove("hidden");
  if (lastReport) showReport();      // Claude-app: artifact auto-opens once
  loadHistory();
}
function finishFollow() {
  followMode = false;
  endTurn();
  setBusy(false);
  if (es) { es.close(); es = null; }
  // a follow-up may have refined the report — refresh silently
  refreshReport();
  loadHistory();
}
async function refreshReport() {
  if (!currentSid || !lastReport) return;
  try {
    const run = await (await fetch(`/api/run/${currentSid}`)).json();
    if (!run) return;
    // Always pull in the freshest result_json — a follow-up may have left
    // report_md untouched but mutated localized_md (translate_report does
    // exactly that). Without this refresh, the new Français / 日本語版
    // doc-card would click through to an empty pane.
    if (run.result_json) lastReport.json = run.result_json;
    if (run.report_md && run.report_md !== lastReport.md) {
      let count = null;
      try { count = (JSON.parse(run.result_json || "{}").ranked_candidates || []).length; }
      catch (_) {}
      const previousCard = lastReport.card;
      lastReport = { sid: currentSid, md: run.report_md,
                     json: run.result_json, count, status: run.status, card: previousCard };
      if (previousCard) previousCard._desc.textContent =
        `${count != null ? count + " 位候选人 · " : ""}status=${run.status} · 已更新 · 点击查看`;
      if (panelMode === "report") showReport();
      // The original doc-card lives high in the thread (above several rounds
      // of follow-up tool cards) and is usually scrolled out of view by the
      // time the user gets the "report updated" signal. Drop a fresh doc-card
      // at the BOTTOM of the thread too, so the new report is reachable in
      // one click from where the user is actually looking. It opens the same
      // updated `lastReport`; the .revised flair tells them it's a follow-up
      // revision, not a duplicate.
      addRevisedDocCard(count, run.status);
    }
  } catch (_) {}
}

function addRevisedDocCard(count, status) {
  const c = el("div", "doc-card revised");
  c.appendChild(el("span", "doc-ico", "📝"));
  const meta = el("div", "doc-meta");
  meta.appendChild(el("div", "doc-title", "报告 · 已根据反馈更新"));
  meta.appendChild(el("div", "doc-desc",
    `${count != null ? count + " 位候选人 · " : ""}` +
    `status=${status} · 反映本轮追问的修订结果 · 点击在右侧查看修订版`));
  c.appendChild(meta);
  c.appendChild(el("span", "doc-open", "打开 ▶"));
  c.addEventListener("click", () => showReport());
  $("thread").appendChild(c);
  scrollThread();
}

async function resolveFollowAnswer(sid) {
  let txt = null;
  // Did this follow-up actually write a new report? If so, the "no text"
  // fallback should celebrate the report rather than imply nothing happened.
  let hadWriteReport = false;
  let hadTranslate = false;
  let hadOutreach = false;
  try {
    const tr = await (await fetch(`/api/trace/${sid}`)).json();
    const evs = tr.events || [];
    let fu = -1;
    for (let i = 0; i < evs.length; i++) if (evs[i].kind === "followup_start") fu = i;
    for (let i = evs.length - 1; i > fu; i--) {
      const e = evs[i], pl = e.payload || {};
      if (e.kind === "final_answer" && pl.text) { txt = pl.text; break; }
      if (e.kind === "run_end" && pl.answer) { txt = pl.answer; break; }
    }
    // scan once more for what tools actually ran this turn (above the
    // followup_start marker is the previous turn — skip those)
    for (let i = fu + 1; i < evs.length; i++) {
      const e = evs[i];
      if (e.kind !== "tool_call") continue;
      const n = e.node;
      if (n === "write_report") hadWriteReport = true;
      if (n === "translate_report") hadTranslate = true;
      if (n === "compose_outreach") hadOutreach = true;
    }
  } catch (_) {}
  if (!followAnswered) {
    let fallback;
    if (txt) fallback = txt;
    else if (hadOutreach)
      fallback = "✅ 已为你起草联系话术草稿。请在上方琥珀色 outreach 卡片中审阅，点「确认草稿」才会写进最终报告（HITL）。";
    else if (hadTranslate)
      fallback = "✅ 已生成多语言译版。点击上方对应语言的 doc-card 在右侧查看。";
    else if (hadWriteReport)
      fallback = "✅ 已根据你的反馈重新生成报告。点击下方「📝 报告 · 已根据反馈更新」卡片查看修订版。";
    else
      fallback = "（本轮模型未给出文本回答，详见右侧执行轨迹）";
    finalizeTurnText(fallback);
    followAnswered = true;
  }
  finishFollow();
}

function startStream(url) {
  es = new EventSource(url);
  es.onmessage = (e) => { try { handle(JSON.parse(e.data)); } catch (_) {} };
  es.onerror = () => {
    if (followMode) { if (!followAnswered) resolveFollowAnswer(currentSid); }
    else finalizeRun(currentSid);
  };
}
async function startRun(q) {
  $("hero").classList.add("hidden");
  $("dockComposer").classList.remove("hidden");
  $("newBtn").classList.remove("hidden");
  addUser(q);
  // thinking pill: the second the user hits send. Removed by appendDelta /
  // addStepCard / finalize the moment any real signal arrives. Without it
  // the multi-second gap before the first LLM token feels like a stall.
  showThinking();
  setBusy(true);
  seenTs = new Set(); lastEventTs = 0; turn = null; steps = {};
  finalizeRun._done = null;
  let data;
  try {
    data = await (await fetch("/api/run", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query: q }),
    })).json();
  } catch (e) { noteLine("无法连接服务端：" + e); setBusy(false); return; }
  currentSid = data.session_id;
  mockInfo = data;
  const badge = $("mockBadge");
  // reviewer-side env name is dynamic — we default to Gemini today, but a
  // user can flip config.yaml to openai. /api/status surfaces the right one.
  const revEnv = (modeStatus && modeStatus.reviewer_env_name) || "GEMINI_API_KEY";
  if (data.mock_mode) {
    badge.textContent = "MOCK 模式 · 无 API key 离线运行";
    badge.classList.remove("hidden");
  } else if (data.reviewer_mock) {
    badge.textContent = `真实模型 · Reviewer 单模型（未配 ${revEnv}）`;
    badge.classList.remove("hidden");
  } else badge.classList.add("hidden");
  startStream(`/api/stream/${currentSid}`);
}
async function followUp(q) {
  addUser(q);
  showThinking();          // mirror startRun: no visual stall before first signal
  setBusy(true);
  followMode = true; followAnswered = false;
  try {
    await fetch("/api/followup", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: currentSid, message: q }),
    });
  } catch (e) { noteLine("无法连接服务端：" + e); finishFollow(); return; }
  startStream(`/api/stream/${currentSid}?since=${lastEventTs}`);
}
function submit(box) {
  const q = box.value.trim();
  if (!q || busy) return;
  box.value = ""; box.style.height = "";
  if (!currentSid) startRun(q);
  else followUp(q);
}

/* ---------- history / replay (observability) ---------- */
async function loadHistory() {
  try {
    const runs = await (await fetch("/api/runs")).json();
    const sel = $("history");
    sel.innerHTML = '<option value="">历史运行…</option>' +
      runs.map((r) => `<option value="${r.session_id}">` +
        `${new Date(r.started_at * 1000).toLocaleString()} · ${r.status} · ` +
        `${(r.query || "").slice(0, 24)}</option>`).join("");
    sel.value = currentSid || "";
  } catch (_) {}
}
async function replay(sid) {
  if (!sid) return;
  newSession(true);
  currentSid = sid;
  $("hero").classList.add("hidden");
  $("dockComposer").classList.remove("hidden");
  $("newBtn").classList.remove("hidden");
  $("traceBtn").classList.remove("hidden");
  let tr, run;
  try {
    tr = await (await fetch(`/api/trace/${sid}`)).json();
    run = await (await fetch(`/api/run/${sid}`)).json();
  } catch (e) { addUser("（回放失败：" + e + "）"); return; }
  addUser(run && run.query || "(历史运行)");
  let count = null;
  try { count = (JSON.parse((run && run.result_json) || "{}").ranked_candidates || []).length; }
  catch (_) {}
  // The report card belongs where it was actually produced — right when the
  // ORIGINAL run finished (its run_end / just before the first follow-up),
  // NOT after later follow-up answers. placeDoc() is idempotent so whichever
  // anchor fires first wins; the post-loop call covers a single run with no
  // follow-up.
  let docPlaced = false;
  function placeDoc() {
    if (docPlaced || !(run && run.report_md)) return;
    docPlaced = true;
    endTurn();
    lastReport = { sid, md: run.report_md, json: run.result_json, count, status: run.status };
    addDocCard(count, run.status);
  }
  // tokens are ephemeral (not persisted) → assistant text comes from
  // final_answer events; the transcript is still fully coherent
  (tr.events || []).forEach((ev) => {
    if (ev.ts) lastEventTs = Math.max(lastEventTs, ev.ts);
    const p = ev.payload || {};
    if (ev.kind === "followup_start") { placeDoc(); endTurn(); addUser(p.message || ""); return; }
    if (ev.kind === "tool_call") addStepCard(ev.node);
    else if (ev.kind === "tool_result") {
      updateStep(ev.node, "done", p.summary || "完成", p.detail);
      // Mirror the live-dispatch logic so historical replays surface the
      // same companion doc-cards (localized) and outreach cards the user
      // saw during the live run. Without this, picking a translated run
      // from the history dropdown shows no localized doc-card at all.
      if (ev.node === "translate_report" && p.detail && p.detail.language &&
          p.detail.language !== "zh-CN") {
        addLocalizedDocCard(p.detail.language);
      }
      if (ev.node === "compose_outreach" && p.detail && p.detail.candidate_id &&
          p.detail.needs_user_confirm) {
        addOutreachCard(p.detail);
      }
    }
    else if (ev.kind === "tool_error") updateStep(ev.node, "error", `[${p.kind}] ${p.detail}`, p.detail);
    else if (ev.kind === "final_answer") finalizeTurnText(p.text || "");
    else if (ev.kind === "run_end" && !p.followup) placeDoc();   // original run done
  });
  endTurn();
  placeDoc();                 // fallback: single run, no follow-up
  if (lastReport) showReport();
  loadHistory();
}
function newSession(silent) {
  if (es) { es.close(); es = null; }
  currentSid = null; lastReport = null; turn = null; steps = {};
  seenTs = new Set(); lastEventTs = 0;
  followMode = false; followAnswered = false; setBusy(false);
  finalizeRun._done = null;
  $("thread").innerHTML = "";
  closePanel(); panelMode = null;
  $("traceBtn").classList.add("hidden");
  $("mockBadge").classList.add("hidden");
  if (!silent) {
    $("hero").classList.remove("hidden");
    $("dockComposer").classList.add("hidden");
    $("newBtn").classList.add("hidden");
    $("history").value = "";
    $("q").focus();
  }
}

/* ---------- minimal markdown -> html (covers the reporter's output) ---- */
function esc(s) {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}
/* Report/answer content comes from web search + the model — untrusted.
   Only http/https/mailto (or scheme-less relative) urls become links;
   javascript:/data:/vbscript:/file: etc. are rendered as plain text. */
function safeUrl(u) {
  const s = String(u == null ? "" : u).trim();
  if (/^(https?:|mailto:)/i.test(s)) return s;          // explicit safe scheme
  if (!/^[a-z][a-z0-9+.\-]*:/i.test(s)) return s;        // no scheme = relative
  return "";                                             // any other scheme: reject
}
function inlineMd(s) {
  return s
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_m, label, url) => {
      const safe = safeUrl(url);
      // Render an `[S#](url)` citation as a coloured chip — much easier to
      // spot among prose than a bare link, and it visually echoes the
      // source-appendix anchor at the bottom of the report.
      if (/^S\d+$/.test(label)) {
        return safe
          ? `<a class="cite-chip" href="${safe}" target="_blank" rel="noopener">${label}</a>`
          : `<span class="cite-chip">${label}</span>`;
      }
      return safe
        ? `<a href="${safe}" target="_blank" rel="noopener">${label}</a>`
        : label;   // unsafe scheme → keep the text, drop the link
    })
    // Bare `[S1]` (no inline URL) also becomes a chip — the appendix at the
    // bottom of the report still resolves the actual link.
    .replace(/\[(S\d+)\](?!\()/g, '<span class="cite-chip">$1</span>');
}
function mdToHtml(md) {
  const lines = esc(md).split("\n");
  const out = [];
  let i = 0;
  while (i < lines.length) {
    const ln = lines[i];
    if (/^\|.*\|\s*$/.test(ln) && i + 1 < lines.length &&
        /^\|[\s:|-]+\|\s*$/.test(lines[i + 1])) {
      const head = ln.split("|").slice(1, -1).map((c) => c.trim());
      i += 2;
      const rows = [];
      while (i < lines.length && /^\|.*\|\s*$/.test(lines[i])) {
        rows.push(lines[i].split("|").slice(1, -1).map((c) => c.trim()));
        i++;
      }
      out.push("<table><thead><tr>" +
        head.map((h) => `<th>${inlineMd(h)}</th>`).join("") +
        "</tr></thead><tbody>" +
        rows.map((r) => "<tr>" + r.map((c) => `<td>${inlineMd(c)}</td>`).join("") +
          "</tr>").join("") + "</tbody></table>");
      continue;
    }
    if (/^### /.test(ln)) { out.push(`<h3>${inlineMd(ln.slice(4))}</h3>`); i++; continue; }
    if (/^## /.test(ln))  { out.push(`<h2>${inlineMd(ln.slice(3))}</h2>`); i++; continue; }
    if (/^# /.test(ln))   { out.push(`<h1>${inlineMd(ln.slice(2))}</h1>`); i++; continue; }
    // esc() already ran, so a quote marker is "&gt; " not "> " — match both
    const bq = ln.match(/^(&gt;|>) /);
    if (bq) { out.push(`<blockquote>${inlineMd(ln.slice(bq[0].length))}</blockquote>`); i++; continue; }
    if (/^- /.test(ln)) {
      const items = [];
      while (i < lines.length && /^- /.test(lines[i])) {
        items.push(`<li>${inlineMd(lines[i].slice(2))}</li>`); i++;
      }
      out.push(`<ul>${items.join("")}</ul>`); continue;
    }
    if (/^(-{3,}|\*{3,}|_{3,})$/.test(ln.trim())) { out.push("<hr>"); i++; continue; }
    if (ln.trim() === "") { i++; continue; }
    out.push(`<p>${inlineMd(ln)}</p>`); i++;
  }
  return out.join("\n");
}
/* Fold the (often 20-40 item) 来源附录 into a <details> so the artifact
   stays readable. */
function collapseAppendix(root) {
  const h = [...root.querySelectorAll("h2")].find(
    (x) => x.textContent.includes("来源附录"));
  if (!h) return;
  const ul = h.nextElementSibling;
  if (!ul || ul.tagName !== "UL") return;
  const det = document.createElement("details");
  const sum = document.createElement("summary");
  sum.textContent = `来源附录（${ul.children.length} 条 · 点击展开）`;
  det.appendChild(sum);
  h.replaceWith(det);
  det.appendChild(ul);
}
function pretty(s) { try { return JSON.stringify(JSON.parse(s), null, 2); } catch (_) { return s; } }

/* ---------- wire up ---------- */
function keySend(box) {
  return (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(box); }
  };
}
function autoGrow(box) {
  box.style.height = "auto";
  box.style.height = Math.min(box.scrollHeight, 180) + "px";
}
// Tab-to-fill: only when empty (a typed-in value still tabs out normally);
// the suggestion text comes from the placeholder itself — single source,
// no hardcoded duplicate to drift.
function tabFill(box) {
  return (e) => {
    if (e.key !== "Tab" || e.shiftKey || box.value.trim()) return;
    const ex = box.placeholder.replace(/^例如(（[^）]*）)?：\s*/, "").trim();
    if (!ex) return;
    e.preventDefault();
    box.value = ex;
    box.setSelectionRange(ex.length, ex.length);
  };
}
$("send").addEventListener("click", () => submit($("q")));
$("send2").addEventListener("click", () => submit($("q2")));
$("q").addEventListener("keydown", tabFill($("q")));
$("q").addEventListener("keydown", keySend($("q")));
$("q2").addEventListener("keydown", keySend($("q2")));
$("q2").addEventListener("input", () => autoGrow($("q2")));
$("newBtn").addEventListener("click", () => newSession(false));
$("traceBtn").addEventListener("click", showTraceList);
$("artClose").addEventListener("click", closePanel);
$("history").addEventListener("change", (e) => { if (e.target.value) replay(e.target.value); });
loadHistory();
$("q").focus();

// Mode banner — fetch /api/status on first paint so the user knows
// immediately which parts of the pipeline are real vs mock. The two flags
// are INDEPENDENT (main can be mock while reviewer is real, and vice
// versa), so the banner enumerates the 4 combinations explicitly — telling
// the user "Reviewer is mock" while leaving them to guess about the rest
// would be exactly the ambiguity this banner exists to dispel.
(async () => {
  try {
    modeStatus = await (await fetch("/api/status")).json();
  } catch (_) { return; }
  const b = document.getElementById("modeBanner");
  if (!b || !modeStatus) return;
  const m = modeStatus.mock_mode, r = modeStatus.reviewer_mock;
  const mainTag = `${modeStatus.main_provider}/${modeStatus.main_model}`;
  const revTag = `${modeStatus.reviewer_provider}/${modeStatus.reviewer_model}`;
  if (m && r) {
    // both legs are mock — fully offline / determinstic
    b.className = "mode-banner full";
    b.innerHTML =
      '<span class="badge-ico">🍃</span>' +
      '当前 <b>全 MOCK 离线</b>：未配 <b>DASHSCOPE_API_KEY</b> 与 <b>GEMINI_API_KEY</b>，' +
      '抽取与复核均为<b>确定性占位数据</b>。在 <b>.env</b> 填入真实 key 后自动切换。';
  } else if (m && !r) {
    // main mock but reviewer real — uncommon but possible (qwen down, gemini up)
    b.className = "mode-banner full";
    b.innerHTML =
      '<span class="badge-ico">🍃</span>' +
      '主链路为 <b>MOCK 离线</b>（未配 <b>DASHSCOPE_API_KEY</b>），' +
      `仅 Reviewer 走真实 <b>${revTag}</b>。抽取/排序均为占位数据，跨模型复核仍生效。`;
  } else if (!m && r) {
    // main real, reviewer mock — the most common partial-mock case
    b.className = "mode-banner partial";
    b.innerHTML =
      '<span class="badge-ico">🍃</span>' +
      `主链路真实 <b>${mainTag}</b> · Reviewer 走 <b>单模型自检</b>` +
      `（未配 <b>${modeStatus.reviewer_env_name}</b>），跨模型反幻觉强度略降。`;
  } else {
    // everything real → no banner needed
    b.classList.add("hidden");
  }
})();

// ─── dappled-light ambience wiring ───────────────────────────────────────
// `--mx` / `--my` are read by .leaf-cursor (a fixed mix-blend:screen layer).
// Updating them on every pointer event is wasteful; coalesce via rAF so we
// touch CSSOM once per frame instead.
(() => {
  let mx = 50, my = 50, queued = false;
  const root = document.documentElement;
  function flush() {
    queued = false;
    root.style.setProperty("--mx", mx + "%");
    root.style.setProperty("--my", my + "%");
  }
  window.addEventListener("pointermove", (e) => {
    mx = (e.clientX / window.innerWidth) * 100;
    my = (e.clientY / window.innerHeight) * 100;
    if (!queued) { queued = true; requestAnimationFrame(flush); }
  }, { passive: true });
})();

// ─── sun-flare ripple — bright warm bloom on .btn click (mix-blend: screen).
// Pure decoration; the real click handlers have already scheduled the
// action by the time this fires.
document.addEventListener("click", (e) => {
  const btn = e.target.closest && e.target.closest(".btn");
  if (!btn || btn.disabled) return;
  const rect = btn.getBoundingClientRect();
  const size = Math.max(rect.width, rect.height) * 1.4;
  const f = document.createElement("span");
  f.className = "flare";
  f.style.left   = (e.clientX - rect.left - size / 2) + "px";
  f.style.top    = (e.clientY - rect.top  - size / 2) + "px";
  f.style.width  = size + "px";
  f.style.height = size + "px";
  btn.appendChild(f);
  setTimeout(() => f.remove(), 750);
});

// ─── noon ⇄ dusk theme toggle (persisted) ────────────────────────────────
// dusk palette already lives at :root[data-theme="dusk"] in app.css.
(() => {
  const root = document.documentElement;
  const btn = document.getElementById("themeToggle");
  if (!btn) return;
  const label = btn.querySelector(".theme-label");
  const saved = (() => {
    try { return localStorage.getItem("dappled-theme"); } catch { return null; }
  })();
  function apply(theme) {
    root.setAttribute("data-theme", theme);
    if (label) label.textContent = theme.toUpperCase();
    try { localStorage.setItem("dappled-theme", theme); } catch {}
  }
  apply(saved === "dusk" ? "dusk" : "noon");
  btn.addEventListener("click", () => {
    apply(root.getAttribute("data-theme") === "dusk" ? "noon" : "dusk");
  });
})();
