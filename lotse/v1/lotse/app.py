"""Ablauf: lesen, einordnen, suchen, KI-Vorschlag, Bewertungen auswerten."""
from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import config as config_mod
from . import llm as llm_mod
from .db import DB, now
from .doccheck import check
from .rules import PRIO, Rules
from .search import Index
from .sources import demo
from .text import mask

LOW = 35  # unter dieser Trefferstärke gilt die Doku als nicht ausreichend


@dataclass
class Ctx:
    cfg: config_mod.Config
    db: DB
    rules: Rules
    providers: dict = field(default_factory=dict)
    sync_lock: threading.Lock = field(default_factory=threading.Lock)
    _index: Index | None = None
    _index_ver: str | None = None

    def index(self) -> Index:
        v = self.db.meta("data_version") or "0"
        if self._index is None or v != self._index_ver:
            self._index, self._index_ver = Index(self.db), v
        return self._index

    def bump(self) -> None:
        self.db.meta("data_version", str(int(self.db.meta("data_version") or 0) + 1))

    def provider(self, task: str) -> llm_mod.Provider:
        if task not in self.providers:
            try:
                self.providers[task] = llm_mod.make(self.cfg.providers.get(task, "aus"), self.cfg)
            except llm_mod.LLMError as e:
                p = llm_mod.Provider()
                p.label = f"Keine KI ({e})"
                self.providers[task] = p
        return self.providers[task]


def build(cfg: config_mod.Config | None = None) -> Ctx:
    cfg = cfg or config_mod.load()
    return Ctx(cfg=cfg, db=DB(cfg.db_path), rules=Rules(cfg.rules_path))


# ---------- Synchronisation (nur lesen) ----------

def sync_once(ctx: Ctx) -> dict:
    if not ctx.sync_lock.acquire(blocking=False):
        return {"laeuft_bereits": True}
    try:
        return _sync(ctx)
    finally:
        ctx.sync_lock.release()


def _sync(ctx: Ctx) -> dict:
    cfg, db = ctx.cfg, ctx.db
    res = {"seiten": 0, "tickets": 0, "mails_neu": 0, "ki_analysen": 0, "fehler": []}
    new_mails, open_issues = [], []

    def pages():
        if cfg.demo:
            return demo.PAGES
        from .sources.atlassian import Atlassian
        return list(Atlassian(cfg).pages())

    def issues():
        if cfg.demo:
            return demo.ISSUES
        from .sources.atlassian import Atlassian
        a = Atlassian(cfg)
        return list(a.issues(cfg.jira_jql_open)) + list(a.issues(cfg.jira_jql_done))

    def mails():
        if cfg.demo:
            return demo.mails() if not db.one("SELECT 1 FROM mails") else []
        from .sources.mail import mails as m
        return list(m(cfg))

    if cfg.demo or cfg.atlassian_ready:
        try:
            ps = pages()
            for p in ps:
                db.upsert("docs", p)
            if ps or cfg.demo:
                ids = [p["id"] for p in ps]
                db.run(f"DELETE FROM docs WHERE id NOT IN ({','.join('?' * len(ids))})", tuple(ids))
            res["seiten"] = len(ps)
        except Exception as e:  # noqa: BLE001 - Fehler anzeigen, Rest weiterlaufen lassen
            res["fehler"].append(f"Confluence: {_err(e)}")
        try:
            for i in issues():
                db.upsert("issues", i)
                res["tickets"] += 1
                if not i["done"]:
                    open_issues.append(i["key"])
        except Exception as e:  # noqa: BLE001
            res["fehler"].append(f"Jira: {_err(e)}")
    if cfg.demo or cfg.mail_mode:
        try:
            for m in mails():
                if db.upsert("mails", m):
                    res["mails_neu"] += 1
                    new_mails.append(m["id"])
        except Exception as e:  # noqa: BLE001
            res["fehler"].append(f"Postfach: {_err(e)}")
    ctx.bump()

    if cfg.pre_analyse:
        budget = cfg.max_llm_per_sync
        todo = [("mail", m) for m in new_mails] + [("issue", k) for k in open_issues]
        for kind, ref in todo:
            if budget <= 0:
                break
            if kind == "mail":
                m = db.one("SELECT * FROM mails WHERE id=?", (ref,))
                if _triage(ctx, m)["weiterleitung"] != "Support":
                    continue
            if db.llm_get(kind, ref, "loesung"):
                continue
            n = analyse(ctx, kind, ref)
            res["ki_analysen"] += n
            budget -= 1 if n else 0
    db.meta("letzte_sync", now())
    db.meta("sync_fehler", json.dumps(res["fehler"], ensure_ascii=False))
    return res


def _err(e: Exception) -> str:
    s = str(e)
    return re.sub(r"(token|password|secret|key)=[^&\s]+", r"\1=***", s, flags=re.I)[:200]


# ---------- Einordnen, Suchen, KI ----------

def _dt(s: str) -> datetime:
    d = datetime.fromisoformat((s or now()).replace("Z", "+00:00"))
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone()


def _triage(ctx: Ctx, m: dict) -> dict:
    return ctx.rules.triage(m["sender"], m["subject"], m["body"], _dt(m["received"]).replace(tzinfo=None))


def _text(kind: str, row: dict) -> str:
    if kind == "mail":
        return f"Betreff: {row['subject']}\n\n{row['body']}"
    return f"Titel: {row['summary']}\n\n{row['description']}"


def _names(kind: str, row: dict) -> list[str]:
    if kind == "issue":
        return [row.get("reporter") or ""]
    local = row["sender"].split("@")[0]
    parts = [p.capitalize() for p in re.split(r"[._-]", local) if len(p) > 2]
    return [" ".join(parts)] if len(parts) >= 2 else []


def _row(ctx: Ctx, kind: str, ref: str) -> dict | None:
    if kind == "mail":
        return ctx.db.one("SELECT * FROM mails WHERE id=?", (ref,))
    return ctx.db.one("SELECT * FROM issues WHERE key=?", (ref,))


def _prep(ctx: Ctx, kind: str, row: dict, text: str) -> str:
    return mask(text, _names(kind, row)) if ctx.cfg.mask else text


def analyse(ctx: Ctx, kind: str, ref: str) -> int:
    """Führt beide KI-Aufgaben für eine Mail oder ein Ticket aus und speichert das Ergebnis. Gibt Anzahl Aufrufe zurück."""
    row = _row(ctx, kind, ref)
    if not row:
        return 0
    calls = 0
    text = _text(kind, row)
    exclude = "issue:" + ref if kind == "issue" else None
    hits = ctx.index().search(text, 5, exclude)

    p = ctx.provider("zusammenfassen")
    if p.name != "aus":
        calls += 1
        try:
            d = p.json(llm_mod.SYS_SUMMARY, f"<anfrage>\n{_prep(ctx, kind, row, text)}\n</anfrage>",
                       llm_mod.SUMMARY_SCHEMA, "ticket_entwurf")
            ctx.db.llm_put(kind, ref, "zusammenfassen", p.label, d, None)
        except llm_mod.LLMError as e:
            ctx.db.llm_put(kind, ref, "zusammenfassen", p.label, None, str(e))

    p = ctx.provider("loesung")
    if p.name != "aus" and hits:
        calls += 1
        refs = [h["ref"] for h in hits]
        quellen = "\n\n".join(
            f'<quelle id="{h["ref"]}" art="{h["art"]}" titel="{h["titel"]}">\n'
            f'{mask(h["auszug"]) if ctx.cfg.mask else h["auszug"]}\n</quelle>' for h in hits)
        user = f"<anfrage>\n{_prep(ctx, kind, row, text)}\n</anfrage>\n\n{quellen}"
        try:
            d = p.json(llm_mod.SYS_SOLUTION, user, llm_mod.solution_schema(refs), "loesungsvorschlag")
            d["quellen"] = [q for q in d.get("quellen", []) if q in refs]
            ctx.db.llm_put(kind, ref, "loesung", p.label, d, None)
        except llm_mod.LLMError as e:
            ctx.db.llm_put(kind, ref, "loesung", p.label, None, str(e))
    elif p.name != "aus":
        ctx.db.llm_put(kind, ref, "loesung", p.label,
                       {"gefunden": False, "loesung": "", "schritte": [], "quellen": [], "sicherheit": "niedrig",
                        "begruendung": "Keine passende Quelle gefunden.",
                        "doku_luecke": "Zu diesem Thema gibt es weder eine Seite noch ein gelöstes Ticket."}, None)
    return calls


def _heuristic(kind: str, row: dict, hits: list[dict], db: DB) -> tuple[dict, dict]:
    """Vorschlag ohne KI: erster Satz als Zusammenfassung, Lösung aus dem besten Treffer."""
    body = row["body"] if kind == "mail" else row["description"]
    body = re.sub(r"^\s*(hallo|guten tag|moin|sehr geehrte[^\n]*)[^\n]*\n+", "", body or "", flags=re.I)
    first = re.split(r"(?<=[a-zäöüß0-9)“\"]{3}[.!?])\s+(?=[A-ZÄÖÜ„\"])", body.strip())[0] if body.strip() else ""
    ver = re.search(r"version\s*([\d.]*\d)", body, re.I)
    code = re.search(r"\b([A-Z]{2,}-\d+|Fehler(?:code)?\s*\d{3})\b", body)
    s = {"titel": row["subject"] if kind == "mail" else row["summary"], "zusammenfassung": first,
         "betroffen": ver.group(0) if ver else "", "fehlercode": code.group(1) if code else "",
         "fehlende_angaben": [x for x, ok in (("Version", ver), ("Fehlermeldung", code)) if not ok],
         "kategorie": "", "_quelle": "Regeln (ohne KI)"}
    top = hits[0] if hits else None
    sol = {"gefunden": bool(top and top["treffer"] >= LOW), "loesung": "", "schritte": [],
           "quellen": [top["ref"]] if top else [], "sicherheit": "", "begruendung": "", "doku_luecke": "",
           "_quelle": "Suche (ohne KI)"}
    if top and top["ref"].startswith("doc:"):
        d = db.one("SELECT sections FROM docs WHERE id=?", (top["ref"][4:],))
        secs = json.loads(d["sections"]).get("_abschnitte", {}) if d else {}
        for h, t in secs.items():
            hl = h.lower()
            if any(k in hl for k in ("lösung", "loesung", "workaround")):
                sol["loesung"] = t
            if any(k in hl for k in ("schritte", "vorgehen", "anleitung")):
                sol["schritte"] = [x.strip("- ").strip() for x in t.split("\n") if x.strip("- ").strip()]
    elif top:
        sol["loesung"] = top["loesung"]
    return s, sol


def view(ctx: Ctx, kind: str, ref: str, full: bool = True) -> dict | None:
    row = _row(ctx, kind, ref)
    if not row:
        return None
    text = _text(kind, row)
    hits = ctx.index().search(text, 5, "issue:" + ref if kind == "issue" else None)
    out: dict = {"art": kind}
    if kind == "mail":
        out["mail"] = row
        out["einordnung"] = _triage(ctx, row)
        subj = re.sub(r"^(re|aw|fw|wg):\s*", "", row["subject"], flags=re.I).lower()
        link = ctx.db.one("SELECT key,url FROM issues WHERE lower(summary) LIKE ?", (f"%{subj}%",)) if len(subj) > 6 else None
        out["ticket"] = link
    else:
        row["comments"] = json.loads(row["comments"] or "[]")
        out["ticket"] = row
        out["bewertung"] = ctx.db.one("SELECT * FROM feedback WHERE issue_key=?", (ref,))
    s_llm, l_llm = ctx.db.llm_get(kind, ref, "zusammenfassen"), ctx.db.llm_get(kind, ref, "loesung")
    hs, hl = _heuristic(kind, row, hits, ctx.db)
    out["zusammenfassung"] = dict(s_llm["data"], _quelle=s_llm["provider"]) if s_llm and s_llm["data"] else hs
    out["loesung"] = dict(l_llm["data"], _quelle=l_llm["provider"]) if l_llm and l_llm["data"] else hl
    out["ki_fehler"] = [r["error"] for r in (s_llm, l_llm) if r and r["error"]]
    out["treffer"] = [{k: v for k, v in h.items() if k != "auszug"} for h in hits]
    top = hits[0]["treffer"] if hits else 0
    out["doku_ausreichend"] = bool(out["loesung"].get("gefunden")) and top >= LOW
    if full:
        out["an_ki_gesendet"] = _prep(ctx, kind, row, text)
    return out


# ---------- Bewertungen, Doku, Statistik ----------

def suggested_ref(ctx: Ctx, key: str) -> str | None:
    v = view(ctx, "issue", key, full=False)
    if not v:
        return None
    q = v["loesung"].get("quellen") or []
    return q[0] if q else (v["treffer"][0]["ref"] if v["treffer"] else None)


def save_feedback(ctx: Ctx, key: str, verdict: str, solution: str, real_ref: str | None, author: str) -> dict:
    if verdict not in ("ja", "teil", "nein"):
        raise ValueError("Bewertung muss ja, teil oder nein sein")
    if len((solution or "").strip()) < 20:
        raise ValueError("Bitte die tatsächliche Lösung beschreiben (mindestens 20 Zeichen)")
    if not ctx.db.one("SELECT 1 FROM issues WHERE key=?", (key,)):
        raise ValueError("Ticket unbekannt")
    if verdict == "nein" and not real_ref:
        raise ValueError("Bei „Nein“ bitte die richtige Quelle oder „neu“ angeben")
    sug = suggested_ref(ctx, key)
    ctx.db.run("INSERT OR REPLACE INTO feedback VALUES(?,?,?,?,?,?,?)",
               (key, verdict, solution.strip(), real_ref if verdict == "nein" else None, sug, author.strip()[:80], now()))
    ctx.bump()
    return ctx.db.one("SELECT * FROM feedback WHERE issue_key=?", (key,))


def doc_report(ctx: Ctx) -> dict:
    pages = [check(d, ctx.rules) for d in ctx.db.q("SELECT * FROM docs ORDER BY title")]
    gaps = []
    for m in ctx.db.q("SELECT * FROM mails ORDER BY received DESC LIMIT 200"):
        if _triage(ctx, m)["weiterleitung"] != "Support":
            continue
        v = view(ctx, "mail", m["id"], full=False)
        if not v["doku_ausreichend"]:
            gaps.append({"art": "mail", "ref": m["id"], "titel": m["subject"],
                         "luecke": v["loesung"].get("doku_luecke") or "", "treffer": v["treffer"][0]["treffer"] if v["treffer"] else 0})
    for i in ctx.db.q("SELECT key FROM issues WHERE done=0"):
        v = view(ctx, "issue", i["key"], full=False)
        if not v["doku_ausreichend"]:
            gaps.append({"art": "issue", "ref": i["key"], "titel": v["ticket"]["summary"],
                         "luecke": v["loesung"].get("doku_luecke") or "", "treffer": v["treffer"][0]["treffer"] if v["treffer"] else 0})
    from_fb = ctx.db.q("SELECT f.*, i.summary FROM feedback f JOIN issues i ON i.key=f.issue_key "
                       "WHERE f.verdict!='ja' ORDER BY f.created DESC LIMIT 30")
    return {"seiten": pages, "luecken": gaps, "aus_bewertungen": from_fb}


def stats(ctx: Ctx) -> dict:
    fb = ctx.db.q("SELECT * FROM feedback")
    titles = {"doc:" + d["id"]: d["title"] for d in ctx.db.q("SELECT id,title FROM docs")}
    per: dict = {}
    for f in fb:
        r = f["suggested_ref"] or "ohne Vorschlag"
        e = per.setdefault(r, {"ref": r, "titel": titles.get(r, r), "gesamt": 0, "ja": 0})
        e["gesamt"] += 1
        e["ja"] += f["verdict"] == "ja"
    count = {v: sum(f["verdict"] == v for f in fb) for v in ("ja", "teil", "nein")}
    missing = ctx.db.q("SELECT key,summary,resolved,url FROM issues WHERE done=1 AND key NOT IN "
                       "(SELECT issue_key FROM feedback) ORDER BY resolved DESC LIMIT 50")
    return {"bewertet": len(fb), **count, "quote": round(100 * count["ja"] / len(fb)) if fb else None,
            "je_quelle": sorted(per.values(), key=lambda e: -e["gesamt"]),
            "letzte": ctx.db.q("SELECT f.*, i.summary FROM feedback f LEFT JOIN issues i ON i.key=f.issue_key "
                               "ORDER BY f.created DESC LIMIT 20"),
            "bewertung_fehlt": missing}


__all__ = ["Ctx", "build", "sync_once", "analyse", "view", "save_feedback", "doc_report", "stats", "PRIO"]
