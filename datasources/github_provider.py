"""GitHub search — the highest-signal source for developers. Works without a
token (~10 search req/min); a read-only PAT in $GITHUB_TOKEN lifts that to
~30/min + 5000/h. Searches both repositories and users."""

from __future__ import annotations

import os

import httpx

from core.schema import SourceDoc
from datasources.base import SearchProvider

_UA = "research-mapping-agent/0.1"


class GithubProvider(SearchProvider):
    name = "github"

    def _headers(self) -> dict[str, str]:
        h = {"User-Agent": _UA, "Accept": "application/vnd.github+json"}
        token = os.environ.get(self.cfg.github_token_env)
        if token:
            h["Authorization"] = f"Bearer {token}"
        return h

    def _get(self, path: str, params: dict) -> dict:
        try:
            r = httpx.get(f"https://api.github.com{path}", params=params,
                          headers=self._headers(), timeout=15.0)
            if r.status_code != 200:
                return {}
            return r.json()
        except Exception:
            return {}

    def search(self, query: str, top_k: int) -> list[SourceDoc]:
        out: list[SourceDoc] = []
        repos = self._get("/search/repositories",
                          {"q": query, "sort": "stars", "per_page": top_k})
        for it in repos.get("items", [])[:top_k]:
            owner = it.get("owner", {}).get("login", "")
            desc = it.get("description") or ""
            text = (
                f"repo {it.get('full_name')} by {owner} | "
                f"⭐{it.get('stargazers_count', 0)} forks {it.get('forks_count', 0)} | "
                f"lang {it.get('language')} | topics {','.join(it.get('topics', []))} | "
                f"{desc}"
            )
            out.append(
                SourceDoc(
                    id="", url=it.get("html_url", ""),
                    title=it.get("full_name", ""), snippet=desc[:500],
                    source_type="github", raw_text=text,
                )
            )
        users = self._get("/search/users", {"q": query, "per_page": max(2, top_k // 2)})
        for u in users.get("items", [])[: max(2, top_k // 2)]:
            login = u.get("login", "")
            out.append(
                SourceDoc(
                    id="", url=u.get("html_url", f"https://github.com/{login}"),
                    title=f"github user {login}",
                    snippet=f"GitHub profile of {login} (type {u.get('type')})",
                    source_type="github",
                    raw_text=f"github user {login} profile {u.get('html_url', '')}",
                )
            )
        return out
