"""`python -m lotse pruefen`: testet jede Verbindung einzeln und erklärt Fehler verständlich.

Sendet nur Leseanfragen. Zum Postfach wird nur die Anzahl Mails im Posteingang abgefragt, keine Inhalte.
"""
from __future__ import annotations

import httpx

from .config import Config
from .sources.atlassian import ReadOnlyClient
from .sources.mail import GRAPH, graph_token

OK, FEHLER, HINWEIS = "OK", "FEHLER", "HINWEIS"

AADSTS = {
    "7000215": "Client-Geheimnis falsch. Den Wert (nicht die Geheimnis-ID) aus Entra ID kopieren.",
    "7000222": "Client-Geheimnis ist abgelaufen. In Entra ID ein neues anlegen.",
    "700016": "App nicht gefunden. GRAPH_CLIENT_ID und GRAPH_TENANT_ID prüfen.",
    "90002": "Mandant nicht gefunden. GRAPH_TENANT_ID prüfen.",
    "900023": "GRAPH_TENANT_ID hat ein ungültiges Format.",
}


def _status_text(code: int, what: str) -> str:
    return {
        401: f"{what}: Anmeldung abgelehnt. Zugangsdaten falsch oder Token abgelaufen.",
        403: f"{what}: angemeldet, aber keine Berechtigung.",
        404: f"{what}: nicht gefunden.",
        429: f"{what}: zu viele Anfragen, später erneut prüfen.",
    }.get(code, f"{what}: Fehler {code}.")


def check_atlassian(cfg: Config, transport: httpx.BaseTransport | None = None) -> list[tuple[str, str, str]]:
    out = []
    if not cfg.atlassian_ready:
        return [(FEHLER, "Atlassian", "ATLASSIAN_URL, ATLASSIAN_EMAIL und ATLASSIAN_TOKEN in .env setzen.")]
    if cfg.atlassian_deployment == "cloud" and not cfg.atlassian_url.endswith(".atlassian.net"):
        out.append((HINWEIS, "Atlassian", "ATLASSIAN_URL endet nicht auf .atlassian.net. Bei Cloud ist das meist ein Tippfehler."))
    c = ReadOnlyClient(cfg, transport)
    try:
        me = c.get("/rest/api/3/myself")
        out.append((OK, "Atlassian", f"angemeldet als {me.get('displayName', '?')}"))
    except httpx.HTTPStatusError as e:
        msg = _status_text(e.response.status_code, "Atlassian")
        if e.response.status_code == 401:
            msg += " ATLASSIAN_EMAIL muss die Adresse des Kontos sein, zu dem das Token gehört."
        if e.response.status_code == 404:
            msg += " ATLASSIAN_URL prüfen (z. B. https://firma.atlassian.net)."
        return out + [(FEHLER, "Atlassian", msg)]
    except httpx.HTTPError as e:
        return out + [(FEHLER, "Atlassian", f"keine Verbindung zu {cfg.atlassian_url} ({type(e).__name__})")]

    for label, jql in (("Jira offen", cfg.jira_jql_open), ("Jira erledigt", cfg.jira_jql_done)):
        try:
            d = c.get("/rest/api/3/search/jql", jql=jql, maxResults=1, fields="summary")
            n = len(d.get("issues", []))
            out.append((OK if n else HINWEIS, label,
                        "Abfrage funktioniert, Tickets gefunden" if n else
                        "Abfrage funktioniert, aber 0 Tickets. Projektschlüssel und Leserechte prüfen."))
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 400:
                try:
                    detail = "; ".join(e.response.json().get("errorMessages", []))
                except ValueError:
                    detail = ""
                out.append((FEHLER, label, f"JQL ungültig: {detail or jql}"))
            else:
                out.append((FEHLER, label, _status_text(e.response.status_code, "Jira")))

    if not cfg.confluence_spaces:
        out.append((FEHLER, "Confluence", "CONFLUENCE_SPACES setzen, z. B. SUP"))
    for key in cfg.confluence_spaces:
        try:
            spaces = c.get("/wiki/api/v2/spaces", keys=key).get("results", [])
            if not spaces:
                out.append((FEHLER, f"Confluence {key}", "Bereich nicht gefunden oder das Konto darf ihn nicht lesen."))
                continue
            pages = c.get(f"/wiki/api/v2/spaces/{spaces[0]['id']}/pages", limit=1).get("results", [])
            out.append((OK if pages else HINWEIS, f"Confluence {key}",
                        f"„{spaces[0].get('name', key)}“ lesbar" + ("" if pages else ", aber keine Seiten gefunden")))
        except httpx.HTTPStatusError as e:
            out.append((FEHLER, f"Confluence {key}", _status_text(e.response.status_code, "Confluence")))
    return out


def check_graph(cfg: Config, control_mailbox: str = "", transport: httpx.BaseTransport | None = None) -> list[tuple[str, str, str]]:
    need = [k for k, v in (("GRAPH_TENANT_ID", cfg.graph_tenant), ("GRAPH_CLIENT_ID", cfg.graph_client_id),
                           ("GRAPH_CLIENT_SECRET", cfg.graph_client_secret), ("GRAPH_POSTFACH", cfg.graph_mailbox)) if not v]
    if need:
        return [(FEHLER, "Microsoft 365", "In .env fehlt: " + ", ".join(need))]
    out = []
    with httpx.Client(timeout=30, transport=transport) as http:
        try:
            tok = graph_token(http, cfg)
            out.append((OK, "Microsoft 365", "App-Anmeldung beim Mandanten erfolgreich"))
        except httpx.HTTPStatusError as e:
            try:
                desc = e.response.json().get("error_description", "")
            except ValueError:
                desc = ""
            code = next((c for c in AADSTS if f"AADSTS{c}" in desc), None)
            return [(FEHLER, "Microsoft 365", AADSTS[code] if code else _status_text(e.response.status_code, "Anmeldung"))]
        except httpx.HTTPError as e:
            return [(FEHLER, "Microsoft 365", f"keine Verbindung zu login.microsoftonline.com ({type(e).__name__})")]
        h = {"Authorization": f"Bearer {tok}"}

        def inbox(mb: str) -> httpx.Response:
            return http.get(f"{GRAPH}/users/{mb}/mailFolders/inbox", params={"$select": "totalItemCount"}, headers=h)

        r = inbox(cfg.graph_mailbox)
        if r.status_code == 200:
            out.append((OK, "Postfach", f"{cfg.graph_mailbox} lesbar, {r.json().get('totalItemCount', '?')} Mails im Posteingang"))
        elif r.status_code == 403:
            out.append((FEHLER, "Postfach", "Die App darf dieses Postfach nicht lesen. Rolle „Application Mail.Read“ "
                        "für das Postfach zuweisen (Anleitung Schritt 2). Neue Zuweisungen können bis zu 2 Stunden brauchen."))
        elif r.status_code == 404:
            out.append((FEHLER, "Postfach", f"{cfg.graph_mailbox} nicht gefunden. Adresse prüfen; bei einem Alias die "
                        "Hauptadresse des Postfachs verwenden."))
        else:
            out.append((FEHLER, "Postfach", _status_text(r.status_code, "Postfach")))

        if control_mailbox:
            r = inbox(control_mailbox)
            if r.status_code in (403, 404):
                out.append((OK, "Beschränkung", f"{control_mailbox} ist für die App gesperrt, wie es sein soll"))
            elif r.status_code == 200:
                out.append((FEHLER, "Beschränkung", f"Die App kann auch {control_mailbox} lesen. Sie hat zu viele Rechte: "
                            "die mandantenweite Berechtigung Mail.Read in Entra ID entfernen (Anleitung Schritt 2)."))
        else:
            out.append((HINWEIS, "Beschränkung", "Nicht geprüft. Mit --kontrolle andere@firma.de testen, dass "
                        "die App fremde Postfächer nicht lesen kann."))
    return out


def check_ai(cfg: Config) -> list[tuple[str, str, str]]:
    out = []
    for prov in sorted(set(cfg.providers.values())):
        tasks = ", ".join(t for t, p in cfg.providers.items() if p == prov)
        if prov == "aus":
            out.append((HINWEIS, "KI", f"{tasks}: keine KI eingestellt, nur Regeln und Suche"))
        elif prov == "anthropic":
            import anthropic
            try:
                anthropic.Anthropic().models.retrieve(cfg.anthropic_model)
                out.append((OK, "Claude", f"Zugang ok, Modell {cfg.anthropic_model} verfügbar ({tasks})"))
            except anthropic.AuthenticationError:
                out.append((FEHLER, "Claude", "API-Schlüssel fehlt oder ist ungültig (ANTHROPIC_API_KEY)"))
            except anthropic.NotFoundError:
                out.append((FEHLER, "Claude", f"Modell {cfg.anthropic_model} für dieses Konto nicht verfügbar"))
            except anthropic.APIError as e:
                out.append((FEHLER, "Claude", type(e).__name__))
        elif prov in ("openai", "chatgpt", "lokal"):
            import openai
            local = prov == "lokal"
            model = cfg.local_model if local else cfg.openai_model
            if not model:
                out.append((FEHLER, "KI", "LOKAL_MODELL setzen" if local else "OPENAI_MODELL setzen"))
                continue
            try:
                cl = openai.OpenAI(base_url=cfg.local_base_url, api_key="lokal") if local else openai.OpenAI()
                cl.models.retrieve(model)
                out.append((OK, "Lokal" if local else "ChatGPT", f"Zugang ok, Modell {model} verfügbar ({tasks})"))
            except openai.OpenAIError as e:
                out.append((FEHLER, "Lokal" if local else "ChatGPT", type(e).__name__))
        else:
            out.append((FEHLER, "KI", f"Unbekannter Anbieter „{prov}“. Erlaubt: anthropic, openai, lokal, aus"))
    return out


def run(cfg: Config, control_mailbox: str = "") -> int:
    res = []
    if cfg.demo:
        res.append((HINWEIS, "Modus", "LOTSE_DEMO=1: es werden Beispieldaten statt echter Verbindungen genutzt"))
    res += check_atlassian(cfg)
    if cfg.mail_mode == "graph":
        res += check_graph(cfg, control_mailbox)
    elif cfg.mail_mode:
        res.append((HINWEIS, "Postfach", f"MAIL_MODUS={cfg.mail_mode}, die Prüfung gibt es hier nur für graph"))
    else:
        res.append((FEHLER, "Postfach", "MAIL_MODUS=graph setzen"))
    res += check_ai(cfg)
    w = max(len(r[1]) for r in res)
    for status, what, msg in res:
        print(f"{status:8} {what:<{w}}  {msg}")
    bad = sum(r[0] == FEHLER for r in res)
    print("\nAlles bereit." if not bad else f"\n{bad} Problem(e) zu beheben.")
    return 1 if bad else 0
