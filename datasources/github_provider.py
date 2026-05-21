"""GitHub search — the highest-signal source for developers. Works without a
token (~10 search req/min); a read-only PAT in $GITHUB_TOKEN lifts that to
~30/min + 5000/h.

It is not enough to cite a repo's one-line description: to judge a *real,
hands-on Chinese developer* you need who owns it, their bio/location/blog,
how active the repo is, and what the README actually claims. So besides the
repo/user search we enrich a bounded number of high-signal results with the
owner profile and the top repo's README. Every extra call degrades to {} on
failure, so depth never costs reliability."""

from __future__ import annotations

import base64
import os

import httpx

from core.schema import SOURCE_SIGNAL, SourceDoc
from datasources.base import ProviderError, SearchProvider

_UA = "research-mapping-agent/0.1"


class GithubProvider(SearchProvider):
    name = "github"

    def _headers(self) -> dict[str, str]:
        h = {"User-Agent": _UA, "Accept": "application/vnd.github+json"}
        token = os.environ.get(self.cfg.github_token_env)
        if token:
            h["Authorization"] = f"Bearer {token}"
        return h

    def _get(self, path: str, params: dict | None = None) -> dict:
        """Enrichment GET: failure degrades to {} so depth never costs
        reliability (profile/README are nice-to-have)."""
        try:
            r = httpx.get(f"https://api.github.com{path}", params=params or {},
                          headers=self._headers(), timeout=15.0)
            if r.status_code != 200:
                return {}
            return r.json()
        except Exception:
            return {}

    def _get_main(self, path: str, params: dict | None = None) -> dict:
        """Main-search GET: failure RAISES ProviderError so searcher does not
        cache an empty result (a 503 must not poison the next 24h)."""
        try:
            r = httpx.get(f"https://api.github.com{path}", params=params or {},
                          headers=self._headers(), timeout=15.0)
        except Exception as e:
            raise ProviderError(
                f"github GET {path} failed: {type(e).__name__}: {e}"
            ) from e
        if r.status_code != 200:
            raise ProviderError(f"github GET {path} -> HTTP {r.status_code}")
        try:
            return r.json()
        except Exception as e:
            raise ProviderError(f"github GET {path} parse failed: {e}") from e

    def _user_detail(self, login: str) -> str:
        """bio / company / location / blog / followers / public_repos — the
        signals that actually speak to 'real, locatable developer'."""
        if not login:
            return ""
        u = self._get(f"/users/{login}")
        if not u:
            return ""
        bits = [
            f"name={u.get('name') or login}",
            f"bio={(u.get('bio') or '').strip()}",
            f"company={u.get('company') or ''}",
            f"location={u.get('location') or ''}",
            f"blog={u.get('blog') or ''}",
            f"followers={u.get('followers', 0)}",
            f"public_repos={u.get('public_repos', 0)}",
            f"created={u.get('created_at', '')}",
        ]
        return "github profile: " + " | ".join(b for b in bits if not b.endswith("="))

    def _readme(self, full_name: str) -> str:
        """The top repo's README is the strongest hands-on evidence."""
        if not full_name:
            return ""
        data = self._get(f"/repos/{full_name}/readme")
        content = data.get("content") if isinstance(data, dict) else None
        if not content:
            return ""
        try:
            text = base64.b64decode(content).decode("utf-8", "ignore")
        except Exception:
            return ""
        return text[:2500]

    def search(self, query: str, top_k: int) -> list[SourceDoc]:
        out: list[SourceDoc] = []
        # main search uses the strict GET so transient failures surface and
        # the searcher avoids caching []; enrichment still uses the lenient
        # _get so a flaky owner-profile call doesn't drop the whole result.
        repos = self._get_main("/search/repositories",
                               {"q": query, "sort": "stars", "per_page": top_k})
        items = repos.get("items", [])[:top_k]
        enriched_owners: set[str] = set()
        for idx, it in enumerate(items):
            owner = it.get("owner", {}).get("login", "")
            desc = it.get("description") or ""
            text = (
                f"repo {it.get('full_name')} by {owner} | "
                f"⭐{it.get('stargazers_count', 0)} forks {it.get('forks_count', 0)} "
                f"watchers {it.get('watchers_count', 0)} | "
                f"lang {it.get('language')} | topics {','.join(it.get('topics', []))} | "
                f"pushed {it.get('pushed_at', '')} updated {it.get('updated_at', '')} | "
                f"open_issues {it.get('open_issues_count', 0)} | "
                f"license {(it.get('license') or {}).get('spdx_id', '')} | "
                f"homepage {it.get('homepage') or ''} | {desc}"
            )
            # enrich the 2 top repos with owner profile + README (bounded)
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
                    source_type="github", raw_text=text,
                    signal_score=SOURCE_SIGNAL["github"],
                )
            )
        n_users = max(2, top_k // 2)
        # user search uses the lenient _get — if it fails after the repo
        # search succeeded we still return the repo hits rather than raise
        # (those are the cacheable result)
        users = self._get("/search/users", {"q": query, "per_page": n_users})
        for u in users.get("items", [])[:n_users]:
            login = u.get("login", "")
            detail = self._user_detail(login)
            out.append(
                SourceDoc(
                    id="", url=u.get("html_url", f"https://github.com/{login}"),
                    title=f"github user {login}",
                    snippet=(detail or f"GitHub profile of {login}")[:500],
                    source_type="github",
                    raw_text=f"github user {login} (type {u.get('type')}) "
                             f"{u.get('html_url', '')}\n{detail}",
                    signal_score=SOURCE_SIGNAL["github"],
                )
            )
        return out
