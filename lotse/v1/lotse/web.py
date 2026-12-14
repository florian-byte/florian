"""Weboberfläche und JSON-Schnittstelle."""
from __future__ import annotations

import csv
import io
import secrets
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel

from . import app as core

STATIC = Path(__file__).parent / "static"
basic = HTTPBasic(auto_error=False)


class FeedbackIn(BaseModel):
    issue_key: str
    verdict: str
    solution: str
    real_ref: str | None = None
    author: str = ""


def create_app(ctx: core.Ctx | None = None, background: bool = True) -> FastAPI:
    ctx = ctx or core.build()
    stop = threading.Event()

    def loop():
        while not stop.is_set():
            try:
                core.sync_once(ctx)
            except Exception as e:  # noqa: BLE001
                ctx.db.meta("sync_fehler", f'["Synchronisation: {core._err(e)}"]')
            stop.wait(max(1, ctx.cfg.sync_minutes) * 60)

    @asynccontextmanager
    async def lifespan(_):
        t = threading.Thread(target=loop, daemon=True) if background else None
        if t:
            t.start()
        yield
        stop.set()

    def auth(cred: HTTPBasicCredentials | None = Depends(basic)):
        if not ctx.cfg.ui_password:
            return
        ok = cred and secrets.compare_digest(cred.username, ctx.cfg.ui_user or "lotse") and \
            secrets.compare_digest(cred.password, ctx.cfg.ui_password)
        if not ok:
            raise HTTPException(401, "Anmeldung nötig", headers={"WWW-Authenticate": "Basic"})

    api = FastAPI(title="Lotse", lifespan=lifespan, dependencies=[Depends(auth)], docs_url=None, redoc_url=None)

    @api.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    @api.get("/api/status")
    def status():
        c = ctx.cfg
        import json
        return {
            "demo": c.demo, "nur_lesend": True,
            "ki": {t: ctx.provider(t).label for t in core.config_mod.TASKS},
            "maskieren": c.mask, "vorab": c.pre_analyse,
            "verbindungen": {
                "confluence": "Demo" if c.demo else (", ".join(c.confluence_spaces) if c.atlassian_ready and c.confluence_spaces else "nicht eingerichtet"),
                "jira": "Demo" if c.demo else (c.atlassian_url if c.atlassian_ready else "nicht eingerichtet"),
                "postfach": "Demo" if c.demo else ({"imap": "IMAP", "graph": "Microsoft 365"}.get(c.mail_mode, "nicht eingerichtet")),
            },
            "letzte_sync": ctx.db.meta("letzte_sync"),
            "fehler": json.loads(ctx.db.meta("sync_fehler") or "[]"),
            "sync_minuten": c.sync_minutes,
        }

    @api.post("/api/sync")
    def sync():
        return core.sync_once(ctx)

    @api.get("/api/mails")
    def mails():
        out = []
        for m in ctx.db.q("SELECT * FROM mails ORDER BY received DESC LIMIT 200"):
            v = core.view(ctx, "mail", m["id"], full=False)
            out.append({"id": m["id"], "sender": m["sender"], "subject": m["subject"], "received": m["received"],
                        "einordnung": v["einordnung"], "ticket": v["ticket"],
                        "doku_ausreichend": v["doku_ausreichend"], "ki": bool(ctx.db.llm_get("mail", m["id"], "loesung"))})
        return out

    @api.get("/api/mail")
    def mail(id: str):
        v = core.view(ctx, "mail", id)
        if not v:
            raise HTTPException(404, "Mail nicht gefunden")
        return v

    @api.post("/api/analyse")
    def analyse(art: str, ref: str):
        if art not in ("mail", "issue"):
            raise HTTPException(400, "art muss mail oder issue sein")
        core.analyse(ctx, art, ref)
        ctx.bump()
        return core.view(ctx, art, ref)

    @api.get("/api/tickets")
    def tickets():
        rows = ctx.db.q("SELECT key,summary,status,done,priority,created,resolved,url FROM issues "
                        "WHERE done=0 OR key NOT IN (SELECT issue_key FROM feedback) ORDER BY done, created DESC LIMIT 300")
        fb = {f["issue_key"]: f["verdict"] for f in ctx.db.q("SELECT issue_key,verdict FROM feedback")}
        for r in rows:
            r["bewertung"] = fb.get(r["key"])
        return rows

    @api.get("/api/ticket")
    def ticket(key: str):
        v = core.view(ctx, "issue", key)
        if not v:
            raise HTTPException(404, "Ticket nicht gefunden")
        return v

    @api.post("/api/bewertung")
    def feedback(f: FeedbackIn):
        try:
            return core.save_feedback(ctx, f.issue_key, f.verdict, f.solution, f.real_ref, f.author)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e

    @api.get("/api/quellen")
    def sources():
        docs = [{"ref": "doc:" + d["id"], "titel": d["title"]} for d in ctx.db.q("SELECT id,title FROM docs ORDER BY title")]
        iss = [{"ref": "issue:" + i["key"], "titel": f"{i['key']} {i['summary']}"}
               for i in ctx.db.q("SELECT key,summary FROM issues WHERE done=1 ORDER BY resolved DESC LIMIT 200")]
        return docs + iss

    @api.get("/api/doku")
    def docs():
        return core.doc_report(ctx)

    @api.get("/api/lernen")
    def learn():
        return core.stats(ctx)

    @api.get("/api/bewertungen.csv")
    def export(_: Request):
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";")
        w.writerow(["Ticket", "Bewertung", "Lösung", "Vorschlag", "Richtige Quelle", "Von", "Datum"])
        for f in ctx.db.q("SELECT * FROM feedback ORDER BY created"):
            w.writerow([f["issue_key"], f["verdict"], f["solution"], f["suggested_ref"], f["real_ref"], f["author"], f["created"]])
        return PlainTextResponse(buf.getvalue(), media_type="text/csv; charset=utf-8",
                                 headers={"Content-Disposition": f'attachment; filename="lotse-bewertungen-{time.strftime("%Y%m%d")}.csv"'})

    return api
