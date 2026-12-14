from datetime import datetime

from lotse.rules import Rules
from lotse.text import adf_to_text, html_to_text, mask, tokens

R = Rules("gibt-es-nicht.yaml")  # nimmt regeln.example.yaml


def test_a_kunde_dringend_wird_kritisch():
    t = R.triage("x@brandt-logistik.example", "VPN", "bitte dringend", datetime(2026, 12, 14, 9, 0))
    assert t["kunde"] == "Brandt Logistik" and t["prioritaet"] == 3 and t["weiterleitung"] == "Support"


def test_subdomain_und_unbekannt_und_vertrieb():
    assert R.customer("a@mail.kanzlei-vogel.example")["name"] == "Kanzlei Vogel"
    t = R.triage("a@neu.example", "Angebot", "Preis für Lizenzen?", datetime(2026, 12, 14, 9, 0))
    assert t["kunde"] is None and t["weiterleitung"] == "Vertrieb"
    assert R.triage("noreply@x.example", "a", "b", datetime(2026, 12, 14, 9))["weiterleitung"] == "Ignorieren"


def test_frist_in_geschaeftsstunden_ueber_wochenende():
    # Freitag 15:00, 4 Stunden SLA -> 2 h am Freitag, 2 h am Montag ab 8 Uhr
    assert R.deadline(datetime(2026, 12, 11, 15, 0), 4) == datetime(2026, 12, 14, 10, 0)
    # Sonntagabend -> Montag 8 + 4 h
    assert R.deadline(datetime(2026, 12, 13, 21, 40), 4) == datetime(2026, 12, 14, 12, 0)


def test_maskieren():
    t = mask("Bitte Frau Keller anrufen: 0555 123456 oder keller@firma.example.\n\nGruß Jana Brandt", ["Tim Roth"])
    assert "Keller" not in t and "0555" not in t and "@" not in t and "Jana" not in t
    assert "Fehler 401" in mask("Fehler 401 seit Version 5.2")


def test_html_abschnitte_und_adf():
    text, secs, items = html_to_text("<h2>Lösung</h2><p>Neu starten</p><h2>Schritte</h2><ol><li>a</li><li>b</li></ol>")
    assert secs["Lösung"] == "Neu starten" and items == 2 and "Neu starten" in text
    adf = {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Hallo"}]}]}
    assert adf_to_text(adf).strip() == "Hallo"
    assert tokens("Die Verbindungen brechen") == ["verbind", "brech"]
