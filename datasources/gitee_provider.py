"""Gitee search — the Chinese-developer main square. GitHub's API doesn't
index Gitee repos, so a real "find 5 Chinese AI Agent developers" answer
needs this provider or it systematically misses the local-only crowd.

Same shape as GithubProvider (repo + owner profile + README enrichment),
just talking to https://gitee.com/api/v5/. Works without a token (~60
req/min); a Gitee PAT in $GITEE_TOKEN lifts limits. Every extra call
degrades to {} on failure, so depth never costs reliability."""

from __future__ import annotations

import base64
import os

import httpx

from core.schema import SOURCE_SIGNAL, SourceDoc
from datasources.base import ProviderError, SearchProvider

_UA = "research-mapping-agent/0.1"


class GiteeProvider(SearchProvider):
    name = "gitee"

    def _headers(self) -> dict[str, str]:
        h = {"User-Agent": _UA, "Accept": "application/json"}
        token = os.environ.get("GITEE_TOKEN", "")
        if token:
            h["Authorization"] = f"token {token}"
        return h

    def _get(self, path: str, params: dict | None = None) -> list | dict:
        """Enrichment GET: failure degrades to {} (nice-to-have profile/README)."""
        try:
            r = httpx.get(f"https://gitee.com/api/v5{path}", params=params or {},
                          headers=self._headers(), timeout=15.0)
            if r.status_code != 200:
                return {}
            return r.json()
        except Exception:
            return {}

    def _get_main(self, path: str, params: dict | None = None) -> list | dict:
        """Main-search GET: failure raises so searcher won't cache []."""
        try:
            r = httpx.get(f"https://gitee.com/api/v5{path}", params=params or {},
                          headers=self._headers(), timeout=15.0)
        except Exception as e:
            raise ProviderError(
                f"gitee GET {path} failed: {type(e).__name__}: {e}"
            ) from e
        if r.status_code != 200:
            raise ProviderError(f"gitee GET {path} -> HTTP {r.status_code}")
        try:
            return r.json()
        except Exception as e:
            raise ProviderError(f"gitee GET {path} parse failed: {e}") from e

    def _user_detail(self, login: str) -> str:
        if not login:
            return ""
        u = self._get(f"/users/{login}")
        if not isinstance(u, dict) or not u:
            return ""
        bits = [
            f"name={u.get('name') or login}",
            f"bio={(u.get('bio') or '').strip()}",
            f"company={u.get('company') or ''}",
            f"blog={u.get('blog') or ''}",
            f"location={u.get('location') or ''}",
            f"followers={u.get('followers', 0)}",
            f"public_repos={u.get('public_repos', 0)}",
            f"created={u.get('created_at', '')}",
        ]
        return "gitee profile: " + " | ".join(b for b in bits if not b.endswith("="))

    def _readme(self, full_name: str) -> str:
        if not full_name:
            return ""
        data = self._get(f"/repos/{full_name}/readme")
        if not isinstance(data, dict):
            return ""
        content = data.get("content")
        if not content:
            return ""
        try:
            text = base64.b64decode(content).decode("utf-8", "ignore")
        except Exception:
            return ""
        return text[:2500]

    def search(self, query: str, top_k: int) -> list[SourceDoc]:
        out: list[SourceDoc] = []
        # main search uses strict GET; enrichment stays lenient (see github)
        repos = self._get_main(
            "/search/repositories",
            {"q": query, "sort": "stars_count", "order": "desc",
             "per_page": top_k},
        )
        items = repos if isinstance(repos, list) else []
        items = items[:top_k]
        enriched_owners: set[str] = set()
        for idx, it in enumerate(items):
            owner = (it.get("owner") or {}).get("login", "")
            desc = it.get("description") or ""
            text = (
                f"gitee repo {it.get('full_name')} by {owner} | "
                f"⭐{it.get('stargazers_count', 0)} forks {it.get('forks_count', 0)} "
                f"watchers {it.get('watchers_count', 0)} | "
                f"lang {it.get('language')} | "
                f"pushed {it.get('pushed_at', '')} updated {it.get('updated_at', '')} | "
                f"license {(it.get('license') or '')} | "
                f"homepage {it.get('homepage') or ''} | {desc}"
            )
            if idx < 2:
                if owner and owner not in enriched_owners:
                    prof = self._user_detail(owner)
                    enriched_owners.add(owner)
                    if prof:
                        text += f"\n[owner] {prof}"
                if idx == 0:
                    readme = self._readme(it.get("full_name", ""))
                    if readme:
                        text += f"\n[README]\n{readme}"
            out.append(
                SourceDoc(
                    id="", url=it.get("html_url", ""),
                    title=it.get("full_name", ""), snippet=desc[:500],
                    source_type="gitee", raw_text=text,
                    signal_score=SOURCE_SIGNAL["gitee"],
                )
            )
        n_users = max(2, top_k // 2)
        users = self._get("/search/users", {"q": query, "per_page": n_users})
        users_list = users if isinstance(users, list) else []
        for u in users_list[:n_users]:
            login = u.get("login", "")
            detail = self._user_detail(login)
            out.append(
                SourceDoc(
                    id="", url=u.get("html_url", f"https://gitee.com/{login}"),
                    title=f"gitee user {login}",
                    snippet=(detail or f"Gitee profile of {login}")[:500],
                    source_type="gitee",
                    raw_text=f"gitee user {login} (type {u.get('type')}) "
                             f"{u.get('html_url', '')}\n{detail}",
                    signal_score=SOURCE_SIGNAL["gitee"],
                )
            )
        return out
