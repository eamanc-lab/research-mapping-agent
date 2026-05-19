/* Research Mapping Agent — vanilla JS console.
   Streams the agent's trace over SSE; coarse stepper + dense raw trace +
   dappled report viewer. No framework, no build. */
"use strict";

const STEPS = [
  { key: "plan_research",      label: "Planner" },
  { key: "search_web",         label: "Searcher" },
  { key: "extract_candidates", label: "Extractor" },
  { key: "score_and_rank",     label: "Ranker" },
  { key: "review_candidates",  label: "Reviewer" },
  { key: "write_report",       label: "Reporter" },
];

const $ = (id) => document.getElementById(id);
let es = null, finalized = false, seenTs = new Set();
let lastEventTs = 0, followMode = false, followAnswered = false;
let metrics = { rounds: 0, tokens: 0, cached: 0, calls: 0 };

/* ---------- stepper ---------- */
function buildStepper() {
  $("stepper").innerHTML = STEPS.map(
    (s) => `<li class="step" data-key="${s.key}"><span class="dot"></span>${s.label}</li>`
  ).join("");
}
function setStep(key, state) {
  const el = document.querySelector(`.step[data-key="${key}"]`);
  if (!el) return;
  if (state === "active") el.className = "step active";
  else if (state === "done" && !el.classList.contains("error")) el.className = "step done";
  else if (state === "error") el.className = "step error";
}
function resetUI() {
  finalized = false; seenTs = new Set();
  lastEventTs = 0; followMode = false; followAnswered = false;
  metrics = { rounds: 0, tokens: 0, cached: 0, calls: 0 };
  buildStepper();
  $("traceRows").innerHTML = ""; $("traceCount").textContent = "0";
  $("reportPane").classList.add("hidden");
  $("finalText").classList.add("hidden"); $("finalText").textContent = "";
  $("jsonView").classList.add("hidden");
  $("chatPane").classList.add("hidden"); $("chatThread").innerHTML = "";
  renderMetrics();
}
function renderMetrics() {
  $("mRounds").textContent = metrics.rounds;
  $("mTokens").textContent = metrics.tokens.toLocaleString();
  $("mCalls").textContent = metrics.calls;
  $("mCached").textContent = metrics.cached ? `(cached ${metrics.cached})` : "";
}

/* ---------- trace ---------- */
function fmtTime(ts) {
  const d = new Date(ts * 1000);
  return d.toTimeString().slice(0, 8);
}
function detailOf(ev) {
  const p = ev.payload || {};
  switch (ev.kind) {
    case "run_start":      return `query: ${p.query}` + (p.mock_mode ? "  [mock]" : "");
    case "round_start":    return `round ${p.round}`;
    case "llm_round":      return `round ${p.round} · ${p.finish_reason} · ` +
      `${p.has_tool_call ? "→ tool" : "→ text"} · tok ${(p.usage && p.usage.total_tokens) || 0}`;
    case "tool_call":      return JSON.stringify(p.arguments || {});
    case "tool_result":    return p.summary || JSON.stringify(p.detail || {});
    case "search_provider":return `${p.provider} "${p.query}" → ${p.hits} hits` +
      (p.cached ? " (cached)" : "");
    case "tool_error":     return `[${p.kind}] ${p.detail}`;
    case "citation_strip": return `${p.candidate}: removed ${p.removed} dangling cite(s)`;
    case "citation_drop":  return `${p.candidate}: ${p.reason}`;
    case "report_drop":    return `${p.candidate}: ${p.reason}`;
    case "dead_loop":      return `tool ${p.tool} repeated ×${p.streak} — forcing answer`;
    case "extract_batch_failed":     return `batch ${p.batch} skipped: ${p.reason}`;
    case "extract_all_batches_failed": return `ALL ${p.batches} extract batches failed`;
    case "safety_net":     return `reporter safety-net: ${p.reason}`;
    case "safety_net_failed": return `safety-net failed: ${p.error}`;
    case "followup_start": return `followup: ${p.message}`;
    case "max_rounds":     return `hit max_rounds=${p.max_rounds}`;
    case "final_answer":   return (p.text || "").slice(0, 200);
    case "run_end":        return `status ${p.status}` +
      (p.followup ? " · followup" : ` · ${p.candidates} candidates`);
    case "run_error":      return p.error || "";
    default:               return JSON.stringify(p).slice(0, 200);
  }
}
function addTrace(ev) {
  const row = document.createElement("div");
  row.className = `trace-row k-${ev.kind}`;
  row.innerHTML =
    `<span class="t">${fmtTime(ev.ts)}</span>` +
    `<span class="n">${ev.node || "—"}</span>` +
    `<span class="k">${ev.kind}</span>` +
    `<span class="d"></span>`;
  row.querySelector(".d").textContent = detailOf(ev);
  row.addEventListener("click", () => openTraceDetail(ev));
  const box = $("traceRows");
  box.appendChild(row);
  $("traceCount").textContent = box.children.length;
  const body = $("traceBody");
  if (!body.classList.contains("collapsed")) body.scrollTop = body.scrollHeight;
}

/* ---------- event dispatch ---------- */
function handle(ev) {
  if (ev.ts && seenTs.has(ev.ts) && ev.kind !== "done") return;
  if (ev.ts) { seenTs.add(ev.ts); lastEventTs = Math.max(lastEventTs, ev.ts); }
  addTrace(ev);
  const p = ev.payload || {};
  if (ev.kind === "round_start") { metrics.rounds = p.round; renderMetrics(); }
  if (ev.kind === "llm_round") {
    metrics.calls += 1;
    if (p.usage) { metrics.tokens += p.usage.total_tokens || 0;
                   metrics.cached += p.usage.cached_tokens || 0; }
    renderMetrics();
  }
  if (ev.kind === "tool_call") setStep(ev.node, "active");
  if (ev.kind === "tool_result") setStep(ev.node, "done");
  if (ev.kind === "tool_error") setStep(ev.node, "error");
  if (ev.kind === "final_answer") {
    if (followMode) { followAnswered = true; setThinking(false); addChat("agent", p.text || ""); }
    else { const f = $("finalText"); f.textContent = p.text || ""; f.classList.remove("hidden"); }
  }
  if (ev.kind === "run_end" || ev.kind === "run_error" || ev.kind === "done") {
    if (followMode) {
      // A run_end WITHOUT followup:true is the original run's terminal being
      // replayed into the follow-up stream — ignore it, wait for ours.
      if (ev.kind === "run_end" && !p.followup) return;
      if (followAnswered) { endFollow(); return; }
      if (p.answer) {                       // the follow-up's own run_end
        setThinking(false); addChat("agent", p.answer);
        followAnswered = true; endFollow();
      } else {
        // race/edge: resolve the answer authoritatively from the trace
        resolveFollowAnswer(currentSid);
      }
    } else {
      if (ev.kind === "run_error") $("status").textContent = "运行出错（已生成可诊断 trace）";
      finalize(currentSid);
    }
  }
}

/* ---------- finalize: load report + final metrics ---------- */
let currentSid = null;
async function finalize(sid) {
  if (finalized || !sid) return;
  finalized = true;
  if (es) { es.close(); es = null; }
  try {
    const run = await (await fetch(`/api/run/${sid}`)).json();
    if (run && run.report_md) {
      $("report").innerHTML = mdToHtml(run.report_md);
      collapseAppendix();   // fold the long 来源附录 so 追问 isn't buried
      $("jsonView").textContent = run.result_json || "";
      $("dlMd").href = "data:text/markdown;charset=utf-8," +
        encodeURIComponent(run.report_md);
      $("dlMd").setAttribute("download", `report-${sid}.md`);
      $("dlJson").href = "data:application/json;charset=utf-8," +
        encodeURIComponent(run.result_json || "{}");
      $("dlJson").setAttribute("download", `result-${sid}.json`);
      $("reportPane").classList.remove("hidden");
      $("status").textContent = `完成 · status=${run.status}`;
    } else {
      $("status").textContent = `结束 · status=${run && run.status}`;
    }
    const tr = await (await fetch(`/api/trace/${sid}`)).json();
    if (tr && tr.llm_calls) {
      metrics.calls = tr.llm_calls.length;
      metrics.tokens = tr.llm_calls.reduce((a, c) => a + (c.total_tokens || 0), 0);
      metrics.cached = tr.llm_calls.reduce((a, c) => a + (c.cached_tokens || 0), 0);
      renderMetrics();
    }
  } catch (e) {
    $("status").textContent = "完成（拉取报告失败：" + e + "）";
  }
  $("run").disabled = false;
  STEPS.forEach((s) => {
    const el = document.querySelector(`.step[data-key="${s.key}"]`);
    if (el && !el.classList.contains("error") && !el.classList.contains("done"))
      el.classList.add("done");
  });
  if (currentSid) {
    $("chatPane").classList.remove("hidden");
    $("chatThread").innerHTML = "";
    $("chatSend").disabled = false;
    followMode = false; followAnswered = false;
  }
  loadHistory();
}

/* ---------- run ---------- */
async function startRun() {
  const q = $("q").value.trim();
  if (!q) { $("q").focus(); return; }
  $("run").disabled = true;
  $("status").textContent = "启动中…";
  resetUI();
  let data;
  try {
    data = await (await fetch("/api/run", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query: q }),
    })).json();
  } catch (e) {
    $("status").textContent = "无法连接服务端：" + e; $("run").disabled = false; return;
  }
  currentSid = data.session_id;
  const badge = $("mockBadge");
  if (data.mock_mode) {
    badge.textContent = "MOCK 模式 · 无 API key 离线运行";
    badge.classList.remove("hidden");
  } else if (data.reviewer_mock) {
    badge.textContent = "真实模型 · Reviewer 单模型（未配 OPENAI_API_KEY）";
    badge.classList.remove("hidden");
  } else {
    badge.classList.add("hidden");
  }
  $("status").textContent = `运行中 · session=${currentSid}`;
  es = new EventSource(`/api/stream/${currentSid}`);
  es.onmessage = (e) => { try { handle(JSON.parse(e.data)); } catch (_) {} };
  es.onerror = () => {
    // stream closed (often = run finished); pull final state once
    if (!finalized) finalize(currentSid);
  };
}

/* ---------- history (observability / replay) ---------- */
async function loadHistory() {
  try {
    const runs = await (await fetch("/api/runs")).json();
    const sel = $("history");
    sel.innerHTML = '<option value="">历史运行…</option>' +
      runs.map((r) => `<option value="${r.session_id}">` +
        `${new Date(r.started_at * 1000).toLocaleString()} · ${r.status} · ` +
        `${(r.query || "").slice(0, 28)}</option>`).join("");
    // keep the currently-viewed run selected (rebuild used to reset it)
    sel.value = currentSid || "";
  } catch (_) {}
}
async function replay(sid) {
  if (!sid) return;
  resetUI(); currentSid = sid; finalized = false;
  $("status").textContent = `回放 session=${sid}`;
  const tr = await (await fetch(`/api/trace/${sid}`)).json();
  (tr.events || []).forEach((ev) => {
    seenTs.add(ev.ts);
    if (ev.ts) lastEventTs = Math.max(lastEventTs, ev.ts);  // so a later
    // follow-up streams with the correct ?since and the server does NOT
    // replay this whole run (incl. its answer-less run_end) into it
    addTrace(ev);
    if (ev.kind === "tool_call") setStep(ev.node, "active");
    if (ev.kind === "tool_result") setStep(ev.node, "done");
    if (ev.kind === "tool_error") setStep(ev.node, "error");
  });
  finalized = false; await finalize(sid);
}

/* ---------- minimal markdown -> html (covers the reporter's output) ---- */
function esc(s) {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}
function inlineMd(s) {
  return s
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g,
      '<a href="$2" target="_blank" rel="noopener">$1</a>');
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
    if (/^> /.test(ln))   { out.push(`<blockquote>${inlineMd(ln.slice(2))}</blockquote>`); i++; continue; }
    if (/^- /.test(ln)) {
      const items = [];
      while (i < lines.length && /^- /.test(lines[i])) {
        items.push(`<li>${inlineMd(lines[i].slice(2))}</li>`); i++;
      }
      out.push(`<ul>${items.join("")}</ul>`); continue;
    }
    if (ln.trim() === "") { i++; continue; }
    out.push(`<p>${inlineMd(ln)}</p>`); i++;
  }
  return out.join("\n");
}

/* Fold the (often 20-40 item) 来源附录 into a <details> so the report stays
   short and the follow-up box right after it is reachable without a long
   scroll. */
function collapseAppendix() {
  const rep = $("report");
  const h = [...rep.querySelectorAll("h2")].find(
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

/* ---------- follow-up chat (session context · progressive disclosure) -- */
function addChat(role, text) {
  const d = document.createElement("div");
  d.className = "chat-msg " + role;
  d.textContent = text;
  const t = $("chatThread");
  t.appendChild(d);
  t.scrollTop = t.scrollHeight;
  return d;
}
let thinkingEl = null;
function setThinking(on) {
  if (on && !thinkingEl) thinkingEl = addChat("agent thinking", "正在基于本次完整上下文思考…");
  else if (!on && thinkingEl) { thinkingEl.remove(); thinkingEl = null; }
}
function endFollow() {
  if (!followMode) return;
  followMode = false;
  setThinking(false);
  $("chatSend").disabled = false;
  if (es) { es.close(); es = null; }
}
// Race-proof fallback: when the stream ends without us having caught the
// answer, read it authoritatively from the trace (the last final_answer
// AFTER the last followup_start = THIS turn's answer).
async function resolveFollowAnswer(sid) {
  let txt = null;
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
  } catch (_) { /* fall through to generic message */ }
  if (!followAnswered) {
    setThinking(false);
    addChat("agent", txt || "（本轮无文本回答，详见 Trace）");
    followAnswered = true;
  }
  endFollow();
}
async function startFollow() {
  const q = $("chatInput").value.trim();
  if (!q || !currentSid || followMode) return;
  addChat("user", q);
  $("chatInput").value = "";
  $("chatSend").disabled = true;
  followMode = true; followAnswered = false;
  setThinking(true);
  try {
    await fetch("/api/followup", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: currentSid, message: q }),
    });
  } catch (e) {
    setThinking(false); addChat("agent", "无法连接服务端：" + e); endFollow(); return;
  }
  es = new EventSource(`/api/stream/${currentSid}?since=${lastEventTs}`);
  es.onmessage = (e) => { try { handle(JSON.parse(e.data)); } catch (_) {} };
  es.onerror = () => {
    if (followMode) {
      if (!followAnswered) { setThinking(false); addChat("agent", "（连接结束，详见 Trace）"); }
      endFollow();
    }
  };
}

/* ---------- reusable modal ---------- */
function openModal(title, bodyNode) {
  $("modalTitle").textContent = title;
  const b = $("modalBody"); b.innerHTML = ""; b.appendChild(bodyNode);
  $("modal").classList.remove("hidden");
}
function closeModal() { $("modal").classList.add("hidden"); }
function elPre(text) { const p = document.createElement("pre"); p.textContent = text; return p; }
function elDiv(cls) { const d = document.createElement("div"); if (cls) d.className = cls; return d; }
function pretty(s) { try { return JSON.stringify(JSON.parse(s), null, 2); } catch (_) { return s; } }

function showJsonModal() {
  openModal("结构化 JSON（FinalReport）", elPre(pretty($("jsonView").textContent || "{}")));
}

/* ---------- trace detail + single-call inspect / replay --------------- */
const NODE_OF = {
  plan_research: "planner", extract_candidates: "extractor",
  score_and_rank: "ranker", review_candidates: "reviewer",
};
async function openTraceDetail(ev) {
  const wrap = elDiv();
  const m = elDiv("modal-kv");
  m.innerHTML = `事件 <b>${ev.kind}</b> · 节点 <b>${ev.node || "—"}</b> · ` +
    new Date(ev.ts * 1000).toLocaleString();
  wrap.appendChild(m);
  const s1 = elDiv("modal-sec"); s1.textContent = "事件 payload"; wrap.appendChild(s1);
  wrap.appendChild(elPre(JSON.stringify(ev.payload || {}, null, 2)));
  openModal("Trace 详情 · 完整 LLM 出入参 / 重试", wrap);

  let data;
  try { data = await (await fetch(`/api/trace/${currentSid}`)).json(); }
  catch (_) { return; }
  const want = ev.kind === "llm_round" ? "orchestrator" : NODE_OF[ev.node];
  const calls = (data.llm_calls || []).filter((c) =>
    ev.kind === "llm_round"
      ? c.node === "orchestrator" && c.round_no === (ev.payload || {}).round
      : want && c.node === want);
  if (!calls.length) {
    const n = elDiv("modal-kv");
    n.textContent = "（该事件无直接关联的 LLM 调用；确定性步骤如 search_web / write_report 无模型调用）";
    wrap.appendChild(n); return;
  }
  calls.forEach((c) => {
    const sec = elDiv("modal-sec");
    sec.textContent = `LLM 调用 #${c.id} — ${c.provider}:${c.model}`;
    wrap.appendChild(sec);
    const kv = elDiv("modal-kv");
    kv.innerHTML =
      `finish=<b>${c.finish_reason}</b> · tokens <b>${c.total_tokens}</b>` +
      ` (cached ${c.cached_tokens || 0}) · 延迟 <b>${c.latency_ms}ms</b>` +
      (c.error ? ` · <b style="color:var(--danger)">ERROR</b>` : "");
    wrap.appendChild(kv);
    if (c.error) wrap.appendChild(elPre(c.error));

    const rl = elDiv("modal-sec"); rl.textContent = "请求（可编辑后重试）";
    wrap.appendChild(rl);
    const ta = document.createElement("textarea");
    ta.name = "llm-request-" + c.id;
    ta.value = pretty(c.request_json || "{}");
    wrap.appendChild(ta);
    const btn = document.createElement("button");
    btn.className = "btn"; btn.textContent = "重试这条调用";
    btn.style.marginTop = "8px";
    const out = elDiv("replay-out"); out.classList.add("hidden");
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
    wrap.appendChild(btn);
    wrap.appendChild(out);

    const pl = elDiv("modal-sec"); pl.textContent = "原始响应"; wrap.appendChild(pl);
    wrap.appendChild(elPre(pretty(c.response_json || "(无)")));
  });
}

/* ---------- wire up ---------- */
$("run").addEventListener("click", startRun);
$("q").addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key === "Enter") startRun();
});
$("traceToggle").addEventListener("click", () => {
  const b = $("traceBody"), t = $("traceToggle");
  const collapsed = b.classList.toggle("collapsed");
  t.setAttribute("aria-expanded", String(!collapsed));
  if (!collapsed) b.scrollTop = b.scrollHeight;
});
$("toggleJson").addEventListener("click", showJsonModal);
$("history").addEventListener("change", (e) => replay(e.target.value));
$("chatSend").addEventListener("click", startFollow);
$("chatInput").addEventListener("keydown", (e) => { if (e.key === "Enter") startFollow(); });
$("modalClose").addEventListener("click", closeModal);
$("modal").addEventListener("click", (e) => { if (e.target.id === "modal") closeModal(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeModal(); });
buildStepper();
loadHistory();
