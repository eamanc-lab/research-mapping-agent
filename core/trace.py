"""SQLite trace store — the Python port of a prior in-house framework's
`llm_call_log` table + replay console. Satisfies the three requirements verbatim:

  * 可被观察  — every LLM call (request/response/usage/latency/error) and
               every timeline event is a queryable row.
  * 可复写    — the full request (messages + tools + params) is stored, so a
               run can be reconstructed/replayed offline.
  * 可调试    — list/get APIs back a debug console (web/server.py).

SQLite is deliberate: zero install (stdlib), zero daemon, one file. WAL mode
lets the SSE reader and the run writer coexist. In-process pub/sub streams
events to the live UI without polling the DB.
"""

from __future__ import annotations

import json
import queue
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS run (
    session_id TEXT PRIMARY KEY,
    query      TEXT,
    status     TEXT,
    mock_mode  INTEGER DEFAULT 0,
    started_at REAL,
    finished_at REAL,
    report_md  TEXT,
    result_json TEXT,
    conversation_json TEXT
);
CREATE TABLE IF NOT EXISTS llm_call_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT, round_no INTEGER, node TEXT,
    provider TEXT, model TEXT,
    request_json TEXT, response_json TEXT,
    finish_reason TEXT,
    prompt_tokens INTEGER, completion_tokens INTEGER,
    total_tokens INTEGER, cached_tokens INTEGER,
    latency_ms INTEGER, error TEXT, source TEXT,
    created_at REAL
);
CREATE TABLE IF NOT EXISTS event (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT, ts REAL, kind TEXT, node TEXT, payload_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_llm_session ON llm_call_log(session_id);
CREATE INDEX IF NOT EXISTS idx_event_session ON event(session_id);
"""


class TraceStore:
    """One SQLite connection PER THREAD (the web server runs each run/followup
    on its own daemon thread). A single shared connection with unlocked reads
    was a real concurrency hazard; WAL + a per-thread connection lets readers
    run concurrently while a process-wide lock serializes writers (so two
    threads never hit "database is locked")."""

    def __init__(self, db_path: str) -> None:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._db_path = db_path
        self._local = threading.local()
        self._lock = threading.Lock()
        # session_id -> set of live subscriber queues (SSE)
        self._subs: dict[str, set[queue.Queue]] = {}
        self._conn()  # bootstrap: create schema / run migration once

    def _new_conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self._db_path, check_same_thread=False, timeout=30.0)
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA busy_timeout=30000")
        c.executescript(_SCHEMA)
        try:  # safe migration for pre-existing trace.db files
            c.execute("ALTER TABLE run ADD COLUMN conversation_json TEXT")
        except sqlite3.OperationalError:
            pass
        c.commit()
        return c

    def _conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "conn", None)
        if c is None:
            c = self._new_conn()
            self._local.conn = c
        return c

    # -- runs -------------------------------------------------------------- #
    def create_run(self, session_id: str, query: str, mock_mode: bool = False) -> None:
        with self._lock:
            self._conn().execute(
                "INSERT OR REPLACE INTO run(session_id,query,status,mock_mode,started_at)"
                " VALUES(?,?,?,?,?)",
                (session_id, query, "running", int(mock_mode), time.time()),
            )
            self._conn().commit()

    def finish_run(self, session_id: str, status: str, report_md: str, result_json: str) -> None:
        with self._lock:
            self._conn().execute(
                "UPDATE run SET status=?,finished_at=?,report_md=?,result_json=? WHERE session_id=?",
                (status, time.time(), report_md, result_json, session_id),
            )
            self._conn().commit()

    def get_run(self, session_id: str) -> dict[str, Any] | None:
        cur = self._conn().execute("SELECT * FROM run WHERE session_id=?", (session_id,))
        row = cur.fetchone()
        return self._row(cur, row) if row else None

    def list_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        cur = self._conn().execute(
            "SELECT session_id,query,status,mock_mode,started_at,finished_at"
            " FROM run ORDER BY started_at DESC LIMIT ?",
            (limit,),
        )
        return [self._row(cur, r) for r in cur.fetchall()]

    # -- llm call log ------------------------------------------------------ #
    def log_llm_call(
        self,
        session_id: str,
        round_no: int,
        node: str,
        provider: str,
        model: str,
        request: dict[str, Any],
        response: dict[str, Any] | None,
        finish_reason: str,
        usage: dict[str, Any],
        latency_ms: int,
        error: str | None,
        source: str,
    ) -> None:
        with self._lock:
            self._conn().execute(
                "INSERT INTO llm_call_log(session_id,round_no,node,provider,model,"
                "request_json,response_json,finish_reason,prompt_tokens,completion_tokens,"
                "total_tokens,cached_tokens,latency_ms,error,source,created_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    session_id, round_no, node, provider, model,
                    json.dumps(request, ensure_ascii=False, default=str),
                    json.dumps(response, ensure_ascii=False, default=str) if response else None,
                    finish_reason,
                    usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0),
                    usage.get("total_tokens", 0), usage.get("cached_tokens", 0),
                    latency_ms, error, source, time.time(),
                ),
            )
            self._conn().commit()

    def get_llm_calls(self, session_id: str) -> list[dict[str, Any]]:
        cur = self._conn().execute(
            "SELECT * FROM llm_call_log WHERE session_id=? ORDER BY id", (session_id,)
        )
        return [self._row(cur, r) for r in cur.fetchall()]

    def get_llm_call(self, call_id: int) -> dict[str, Any] | None:
        """One call, full untruncated request/response — backs the trace
        detail/replay modal (challenge: 看日志 / 回测)."""
        cur = self._conn().execute("SELECT * FROM llm_call_log WHERE id=?", (call_id,))
        row = cur.fetchone()
        return self._row(cur, row) if row else None

    # -- conversation transcript (session continuity / follow-up) ---------- #
    def save_conversation(self, session_id: str, messages: list[dict[str, Any]]) -> None:
        with self._lock:
            self._conn().execute(
                "UPDATE run SET conversation_json=? WHERE session_id=?",
                (json.dumps(messages, ensure_ascii=False, default=str), session_id),
            )
            self._conn().commit()

    def get_conversation(self, session_id: str) -> list[dict[str, Any]] | None:
        cur = self._conn().execute(
            "SELECT conversation_json FROM run WHERE session_id=?", (session_id,)
        )
        row = cur.fetchone()
        if not row or not row[0]:
            return None
        return json.loads(row[0])

    # -- timeline events + live pub/sub ------------------------------------ #
    def log_event(self, session_id: str, kind: str, node: str, payload: dict[str, Any]) -> None:
        ev = {
            "session_id": session_id, "ts": time.time(),
            "kind": kind, "node": node, "payload": payload,
        }
        with self._lock:
            self._conn().execute(
                "INSERT INTO event(session_id,ts,kind,node,payload_json) VALUES(?,?,?,?,?)",
                (session_id, ev["ts"], kind, node, json.dumps(payload, ensure_ascii=False, default=str)),
            )
            self._conn().commit()
            subs = list(self._subs.get(session_id, set()))
        for q in subs:
            try:
                q.put_nowait(ev)
            except queue.Full:
                pass

    def publish_ephemeral(self, session_id: str, kind: str, node: str,
                          payload: dict[str, Any]) -> None:
        """Fan a transient event out to live SSE subscribers WITHOUT
        persisting it. Used for streamed token deltas: one INSERT+commit per
        token would thrash SQLite and bloat the trace for zero replay value —
        the authoritative full text is still persisted (the `final_answer`
        event + the LoggingDecorator's llm_call_log row), so history/replay
        reconstruction is unaffected. A client that reconnects mid-stream just
        misses the typewriter and sees the final text instead."""
        ev = {"session_id": session_id, "ts": time.time(),
              "kind": kind, "node": node, "payload": payload}
        with self._lock:
            subs = list(self._subs.get(session_id, set()))
        for q in subs:
            try:
                q.put_nowait(ev)
            except queue.Full:
                pass

    def get_events(self, session_id: str) -> list[dict[str, Any]]:
        cur = self._conn().execute(
            "SELECT ts,kind,node,payload_json FROM event WHERE session_id=? ORDER BY id",
            (session_id,),
        )
        out = []
        for ts, kind, node, payload in cur.fetchall():
            out.append({"ts": ts, "kind": kind, "node": node,
                        "payload": json.loads(payload) if payload else {}})
        return out

    def subscribe(self, session_id: str) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=1000)
        with self._lock:
            self._subs.setdefault(session_id, set()).add(q)
        return q

    def unsubscribe(self, session_id: str, q: queue.Queue) -> None:
        with self._lock:
            self._subs.get(session_id, set()).discard(q)

    # -- helpers ----------------------------------------------------------- #
    @staticmethod
    def _row(cur: sqlite3.Cursor, row: tuple) -> dict[str, Any]:
        return {d[0]: row[i] for i, d in enumerate(cur.description)}
