import json

import httpx

from lotse.config import Config
from lotse.sources.atlassian import Atlassian
from lotse.sources.mail import graph_mails, parse_raw


def recorder(routes):
    seen = []

    def handler(req: httpx.Request):
        seen.append((req.method, req.url.path, dict(req.url.params), req.headers.get("authorization", "")))
        for (path, cond), body in routes.items():
            if req.url.path == path and cond(req.url.params):
                return httpx.Response(200, json=body)
        return httpx.Response(404, json={})
    return handler, seen


def test_cloud_confluence_und_jira_nur_get():
    page = lambda i: {"id": i, "title": f"Seite {i}", "version": {"createdAt": "2026-01-01T00:00:00Z", "authorId": "x"},
                      "body": {"storage": {"value": "<h2>Lösung</h2><p>Tun</p>"}}, "_links": {"webui": f"/p/{i}"}}
    routes = {
        ("/wiki/api/v2/spaces", lambda p: p.get("keys") == "SUP"): {"results": [{"id": "77"}]},
        ("/wiki/api/v2/spaces/77/pages", lambda p: "cursor" not in p): {"results": [page("1")], "_links": {"next": "/wiki/api/v2/spaces/77/pages?cursor=abc"}},
        ("/wiki/api/v2/spaces/77/pages", lambda p: p.get("cursor") == "abc"): {"results": [page("2")], "_links": {}},
        ("/rest/api/3/search/jql", lambda p: "nextPageToken" not in p): {"issues": [{"key": "SUP-1", "fields": {
            "summary": "A", "description": {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Beschreibung"}]}]},
            "status": {"name": "Fertig", "statusCategory": {"key": "done"}}, "comment": {"comments": [{"body": {"type": "text", "text": "gelöst"}}]}}}],
            "nextPageToken": "n2", "isLast": False},
        ("/rest/api/3/search/jql", lambda p: p.get("nextPageToken") == "n2"): {"issues": [{"key": "SUP-2", "fields": {"summary": "B", "status": {"name": "Offen", "statusCategory": {"key": "new"}}}}], "isLast": True},
    }
    h, seen = recorder(routes)
    cfg = Config(atlassian_url="https://x.example", atlassian_email="a@x.example", atlassian_token="t", confluence_spaces=["SUP"])
    a = Atlassian(cfg, httpx.MockTransport(h))
    pages = list(a.pages())
    assert [p["id"] for p in pages] == ["1", "2"] and pages[0]["sections"]["_abschnitte"]["Lösung"] == "Tun"
    issues = list(a.issues("project=SUP"))
    assert [i["key"] for i in issues] == ["SUP-1", "SUP-2"]
    assert issues[0]["done"] == 1 and issues[0]["description"] == "Beschreibung" and issues[0]["comments"] == ["gelöst"]
    assert {m for m, *_ in seen} == {"GET"} and all(a.startswith("Basic ") for *_, a in seen)


def test_datacenter_bearer():
    routes = {("/rest/api/content", lambda p: True): {"results": [], "size": 0, "limit": 50},
              ("/rest/api/2/search", lambda p: True): {"issues": [], "total": 0}}
    h, seen = recorder(routes)
    cfg = Config(atlassian_url="https://dc.example", atlassian_deployment="datacenter", atlassian_token="pat", confluence_spaces=["SUP"])
    a = Atlassian(cfg, httpx.MockTransport(h))
    assert list(a.pages()) == [] and list(a.issues("x")) == []
    assert all(a == "Bearer pat" for *_, a in seen)


def test_mail_parse_multipart():
    raw = ("From: =?utf-8?q?J=C3=BCrgen?= <J@Firma.example>\r\nSubject: =?utf-8?q?Gr=C3=BC=C3=9Fe?=\r\n"
           "Date: Mon, 14 Dec 2026 08:12:00 +0100\r\nMessage-ID: <1@x>\r\nMIME-Version: 1.0\r\n"
           "Content-Type: multipart/alternative; boundary=b\r\n\r\n--b\r\nContent-Type: text/html; charset=utf-8\r\n\r\n"
           "<p>Nur HTML</p>\r\n--b--\r\n").encode()
    m = parse_raw(raw)
    assert m["sender"] == "j@firma.example" and m["subject"] == "Grüße" and m["body"] == "Nur HTML"
    assert m["received"].startswith("2026-12-14T07:12")


def test_graph_liest_nur():
    def h(req):
        if "login.microsoftonline.com" in req.url.host:
            return httpx.Response(200, json={"access_token": "tok"})
        assert req.method == "GET" and req.headers["authorization"] == "Bearer tok"
        return httpx.Response(200, json={"value": [{"internetMessageId": "<a@b>", "from": {"emailAddress": {"address": "X@Y.example"}},
                                                     "subject": "S", "body": {"content": "B"}, "receivedDateTime": "2026-12-14T08:00:00Z"}]})
    cfg = Config(graph_tenant="t", graph_client_id="c", graph_client_secret="s", graph_mailbox="support@x.example")
    out = list(graph_mails(cfg, httpx.MockTransport(h)))
    assert out == [{"id": "<a@b>", "sender": "x@y.example", "subject": "S", "body": "B", "received": "2026-12-14T08:00+00:00"}]
