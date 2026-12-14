"""Confluence und Jira lesen. Dieses Modul sendet ausschließlich GET-Anfragen."""
from __future__ import annotations

from typing import Iterator

import httpx

from ..config import Config
from ..text import adf_to_text, html_to_text

JIRA_FIELDS = "summary,description,status,resolution,resolutiondate,created,priority,reporter,comment"


class ReadOnlyClient:
    """httpx-Client, der alles außer GET verweigert, damit V1 garantiert nichts verändert."""

    def __init__(self, cfg: Config, transport: httpx.BaseTransport | None = None):
        headers = {"Accept": "application/json"}
        auth = None
        if cfg.atlassian_deployment == "datacenter":
            headers["Authorization"] = f"Bearer {cfg.atlassian_token}"
        else:
            auth = (cfg.atlassian_email, cfg.atlassian_token)
        self.http = httpx.Client(base_url=cfg.atlassian_url, headers=headers, auth=auth,
                                 timeout=30, transport=transport, follow_redirects=True)

    def get(self, path: str, **params) -> dict:
        r = self.http.get(path, params={k: v for k, v in params.items() if v is not None})
        r.raise_for_status()
        return r.json()

    def request(self, *a, **k):  # pragma: no cover - Schutz
        raise PermissionError("Lotse V1 ist nur lesend")


class Atlassian:
    def __init__(self, cfg: Config, transport: httpx.BaseTransport | None = None):
        self.cfg = cfg
        self.c = ReadOnlyClient(cfg, transport)
        self.cloud = cfg.atlassian_deployment != "datacenter"
        self.base = cfg.atlassian_url

    # ---------- Confluence ----------
    def pages(self) -> Iterator[dict]:
        for space in self.cfg.confluence_spaces:
            yield from (self._pages_cloud(space) if self.cloud else self._pages_dc(space))

    def _page(self, pid, title, storage, updated, author, link, space) -> dict:
        text, sections, items = html_to_text(storage)
        return {"id": str(pid), "title": title, "url": link, "space": space, "updated": updated,
                "author": author or "", "body": text, "sections": {"_abschnitte": sections, "_listenpunkte": items}}

    def _pages_cloud(self, key: str) -> Iterator[dict]:
        spaces = self.c.get("/wiki/api/v2/spaces", keys=key).get("results", [])
        if not spaces:
            raise ValueError(f"Confluence-Bereich {key} nicht gefunden oder keine Leserechte")
        path, params = f"/wiki/api/v2/spaces/{spaces[0]['id']}/pages", {"body-format": "storage", "limit": 100}
        while path:
            d = self.c.get(path, **params)
            for p in d.get("results", []):
                v = p.get("version") or {}
                yield self._page(p["id"], p["title"], (p.get("body") or {}).get("storage", {}).get("value", ""),
                                 v.get("createdAt", ""), v.get("authorId", ""),
                                 self.base + "/wiki" + (p.get("_links") or {}).get("webui", ""), key)
            nxt = (d.get("_links") or {}).get("next")
            if not nxt:
                break
            u = httpx.URL(nxt)
            path, params = u.path, dict(u.params)
            if not path.startswith("/wiki"):
                path = "/wiki" + path

    def _pages_dc(self, key: str) -> Iterator[dict]:
        start = 0
        while True:
            d = self.c.get("/rest/api/content", spaceKey=key, type="page", start=start, limit=50,
                           expand="body.storage,version")
            for p in d.get("results", []):
                v = p.get("version") or {}
                yield self._page(p["id"], p["title"], p["body"]["storage"]["value"], v.get("when", ""),
                                 (v.get("by") or {}).get("displayName", ""),
                                 self.base + (p.get("_links") or {}).get("webui", ""), key)
            if d.get("size", 0) < d.get("limit", 50):
                break
            start += d.get("limit", 50)

    # ---------- Jira ----------
    def issues(self, jql: str, limit: int = 500) -> Iterator[dict]:
        n = 0
        if self.cloud:
            token = None
            while n < limit:
                d = self.c.get("/rest/api/3/search/jql", jql=jql, fields=JIRA_FIELDS,
                               maxResults=100, nextPageToken=token)
                for i in d.get("issues", []):
                    n += 1
                    yield self._issue(i)
                token = d.get("nextPageToken")
                if not token or d.get("isLast", True):
                    break
        else:
            start = 0
            while n < limit:
                d = self.c.get("/rest/api/2/search", jql=jql, fields=JIRA_FIELDS, startAt=start, maxResults=100)
                items = d.get("issues", [])
                for i in items:
                    n += 1
                    yield self._issue(i)
                start += len(items)
                if not items or start >= d.get("total", 0):
                    break

    def _issue(self, i: dict) -> dict:
        f = i.get("fields", {})
        txt = adf_to_text if self.cloud else (lambda x: x or "")
        comments = [txt(c.get("body")).strip() for c in (f.get("comment") or {}).get("comments", [])]
        st = f.get("status") or {}
        return {
            "key": i["key"], "summary": f.get("summary") or "", "description": txt(f.get("description")).strip(),
            "status": st.get("name", ""), "done": int((st.get("statusCategory") or {}).get("key") == "done"),
            "resolution": (f.get("resolution") or {}).get("name", ""), "resolved": f.get("resolutiondate") or "",
            "created": f.get("created") or "", "priority": (f.get("priority") or {}).get("name", ""),
            "reporter": (f.get("reporter") or {}).get("displayName", ""),
            "url": f"{self.base}/browse/{i['key']}", "comments": comments[-5:],
        }
