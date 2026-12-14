import base64
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from lotse import app as core
from lotse import llm
from lotse.web import create_app


def mail_id(ctx, subject):
    return ctx.db.one("SELECT id FROM mails WHERE subject=?", (subject,))["id"]


def test_demo_sync_und_vorschlaege(ctx):
    v = core.view(ctx, "mail", mail_id(ctx, "Umlaute im Excel kaputt"))
    assert v["treffer"][0]["titel"] == "Excel-Export zeigt falsche Umlaute"
    assert v["loesung"]["loesung"] == "Export-Einstellung auf UTF-8 umstellen." and v["doku_ausreichend"]
    gap = core.view(ctx, "mail", mail_id(ctx, "Etiketten werden verschoben gedruckt"))
    assert not gap["doku_ausreichend"]
    rep = core.doc_report(ctx)
    assert {g["titel"] for g in rep["luecken"]} >= {"Etiketten werden verschoben gedruckt"}
    assert {p["titel"]: p["fehlt"] for p in rep["seiten"]}["Synchronisation mit dem Lager hängt"] == ["Lösung", "Schritte"]


def test_bewertung_pflicht_und_lernen(ctx):
    with pytest.raises(ValueError):
        core.save_feedback(ctx, "SUP-1040", "ja", "zu kurz", None, "A")
    with pytest.raises(ValueError):
        core.save_feedback(ctx, "SUP-1040", "nein", "Konto im Verzeichnisdienst war abgelaufen.", None, "A")
    before = core.view(ctx, "issue", "SUP-1041")["treffer"]
    assert before[0]["ref"] == "doc:103"
    core.save_feedback(ctx, "SUP-1041", "nein", "Lag an fehlenden Umlauten im Kundennamen, Export auf UTF-8 gestellt.", "doc:104", "Anna")
    after = core.view(ctx, "issue", "SUP-1041")["treffer"]
    s = {h["ref"]: h["score"] for h in after}
    b = {h["ref"]: h["score"] for h in before}
    assert s["doc:104"] > b["doc:104"] and s["doc:103"] < b["doc:103"]
    st = core.stats(ctx)
    assert st["bewertet"] == 1 and st["nein"] == 1 and st["je_quelle"][0]["ref"] == "doc:103"


class FakeProvider(llm.Provider):
    name, label = "fake", "Fake"

    def __init__(self):
        self.calls = []

    def json(self, system, user, schema, schema_name):
        self.calls.append((system, user, schema))
        if schema_name == "ticket_entwurf":
            return {"titel": "T", "zusammenfassung": "Z", "betroffen": "", "fehlercode": "", "fehlende_angaben": [], "kategorie": "Störung"}
        refs = schema["properties"]["quellen"]["items"]["enum"]
        return {"gefunden": True, "loesung": "L", "schritte": ["a"], "quellen": [refs[0], "erfunden"],
                "sicherheit": "hoch", "begruendung": "b", "doku_luecke": ""}


def test_ki_bekommt_nur_maskierte_daten(ctx):
    fake = FakeProvider()
    ctx.providers = {"zusammenfassen": fake, "loesung": fake}
    mid = mail_id(ctx, "VPN fliegt ständig raus")
    assert core.analyse(ctx, "mail", mid) == 2
    sent = " ".join(u for _, u, _ in fake.calls)
    assert "0555" not in sent and "Jana" not in sent and "Brandt" not in sent.split("<quelle")[0]
    v = core.view(ctx, "mail", mid)
    assert v["zusammenfassung"]["titel"] == "T" and v["loesung"]["quellen"] == [v["treffer"][0]["ref"]]


def test_anthropic_aufruf_und_ablehnung():
    seen = {}

    def create(**kw):
        seen.update(kw)
        return SimpleNamespace(stop_reason=seen.get("_stop", "end_turn"), content=[SimpleNamespace(type="text", text='{"a": 1}')])
    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    p = llm.AnthropicProvider(core.config_mod.Config(), client=client)
    assert p.json("s", "u", {"type": "object"}, "x") == {"a": 1}
    assert seen["model"] == "claude-opus-5-5" and seen["fallbacks"] == "default"
    assert seen["output_config"]["format"]["type"] == "json_schema" and "thinking" not in seen

    def refuse(**kw):
        return SimpleNamespace(stop_reason="refusal", content=[])
    p.client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=refuse)))
    with pytest.raises(llm.LLMError):
        p.json("s", "u", {}, "x")


def test_web_api_und_anmeldung(ctx):
    c = TestClient(create_app(ctx, background=False))
    assert c.get("/").status_code == 200
    mails = c.get("/api/mails").json()
    assert len(mails) == 5
    assert c.get("/api/mail", params={"id": mails[0]["id"]}).json()["mail"]["id"] == mails[0]["id"]
    r = c.post("/api/bewertung", json={"issue_key": "SUP-1040", "verdict": "ja", "solution": "kurz"})
    assert r.status_code == 422
    r = c.post("/api/bewertung", json={"issue_key": "SUP-1040", "verdict": "ja", "solution": "Token-Cache geleert, Login geht wieder.", "author": "Ben"})
    assert r.status_code == 200
    assert "SUP-1040" in c.get("/api/bewertungen.csv").text
    assert c.get("/api/status").json()["nur_lesend"] is True
    ctx.cfg.ui_password = "geheim"
    assert c.get("/api/mails").status_code == 401
    tok = base64.b64encode(b"lotse:geheim").decode()
    assert c.get("/api/mails", headers={"Authorization": "Basic " + tok}).status_code == 200
