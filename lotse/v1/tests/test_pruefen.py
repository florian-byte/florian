import httpx

from lotse.config import Config
from lotse.pruefen import FEHLER, OK, check_atlassian, check_graph

CFG = Config(atlassian_url="https://firma.atlassian.net", atlassian_email="bot@firma.example", atlassian_token="t",
             confluence_spaces=["SUP"], jira_jql_open="project=SUP", jira_jql_done="project=SUP AND x",
             graph_tenant="ten", graph_client_id="cid", graph_client_secret="sec", graph_mailbox="support@firma.example")


def test_atlassian_alles_gut_und_jql_fehler():
    def h(req):
        assert req.method == "GET"
        p = req.url.path
        if p == "/rest/api/3/myself":
            return httpx.Response(200, json={"displayName": "Support Bot"})
        if p == "/rest/api/3/search/jql":
            if "x" in req.url.params["jql"]:
                return httpx.Response(400, json={"errorMessages": ["Feld x unbekannt"]})
            return httpx.Response(200, json={"issues": [{"key": "SUP-1"}]})
        if p == "/wiki/api/v2/spaces":
            return httpx.Response(200, json={"results": [{"id": "9", "name": "Support"}]})
        return httpx.Response(200, json={"results": [{"id": "1"}]})
    res = check_atlassian(CFG, httpx.MockTransport(h))
    assert (OK, "Atlassian", "angemeldet als Support Bot") in res
    assert any(r[0] == FEHLER and "Feld x unbekannt" in r[2] for r in res)
    assert any(r[0] == OK and r[1] == "Confluence SUP" for r in res)


def test_atlassian_falsches_token():
    res = check_atlassian(CFG, httpx.MockTransport(lambda r: httpx.Response(401)))
    assert res[-1][0] == FEHLER and "ATLASSIAN_EMAIL" in res[-1][2]


def test_graph_postfach_und_beschraenkung():
    def h(req):
        if req.url.host == "login.microsoftonline.com":
            return httpx.Response(200, json={"access_token": "tok"})
        assert req.method == "GET"
        if "support@" in req.url.path:
            return httpx.Response(200, json={"totalItemCount": 12})
        return httpx.Response(403, json={"error": {"code": "ErrorAccessDenied"}})
    res = check_graph(CFG, "chef@firma.example", httpx.MockTransport(h))
    assert [r[0] for r in res] == [OK, OK, OK] and "12 Mails" in res[1][2]


def test_graph_zu_viele_rechte_und_falsches_geheimnis():
    def h(req):
        if req.url.host == "login.microsoftonline.com":
            return httpx.Response(200, json={"access_token": "tok"})
        return httpx.Response(200, json={"totalItemCount": 1})
    res = check_graph(CFG, "chef@firma.example", httpx.MockTransport(h))
    assert res[-1][0] == FEHLER and "zu viele Rechte" in res[-1][2]
    bad = httpx.MockTransport(lambda r: httpx.Response(401, json={"error_description": "AADSTS7000215: Invalid client secret"}))
    assert "Client-Geheimnis falsch" in check_graph(CFG, "", bad)[0][2]
