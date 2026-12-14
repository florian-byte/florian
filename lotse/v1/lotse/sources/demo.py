"""Beispieldaten (fiktiv), damit Lotse ohne Zugangsdaten ausprobiert werden kann: LOTSE_DEMO=1."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from ..text import html_to_text


def _page(pid, title, updated, author, problem, ursache, loesung, schritte, version, owner):
    h = f"<h2>Problem</h2><p>{problem}</p>"
    if ursache:
        h += f"<h2>Ursache</h2><p>{ursache}</p>"
    if loesung:
        h += f"<h2>Lösung</h2><p>{loesung}</p>"
    if schritte:
        h += "<h2>Schritte</h2><ol>" + "".join(f"<li>{s}</li>" for s in schritte) + "</ol>"
    if version:
        h += f"<h2>Gültig für</h2><p>{version}</p>"
    if owner:
        h += f"<h2>Verantwortlich</h2><p>{owner}</p>"
    text, secs, items = html_to_text(h)
    return {"id": pid, "title": title, "url": f"https://wiki.example/pages/{pid}", "space": "SUP",
            "updated": updated, "author": author, "body": text,
            "sections": {"_abschnitte": secs, "_listenpunkte": items}}


PAGES = [
    _page("101", "VPN-Verbindung bricht nach Update ab", "2026-10-02T09:00:00Z", "Team Netz",
          "Nach dem Update auf Client 5.2 trennt sich die VPN-Verbindung nach wenigen Minuten.",
          "Der neue Energiesparmodus schaltet den Netzwerkadapter ab.",
          "Energiesparmodus für den Adapter deaktivieren und Client auf 5.2.1 aktualisieren.",
          ["Geräte-Manager öffnen", "Netzwerkadapter, Energieverwaltung", "Haken „Gerät ausschalten“ entfernen",
           "Client 5.2.1 installieren"], "Client 5.x", "Team Netz"),
    _page("102", "Login schlägt fehl: Fehler 401 nach Passwortwechsel", "2026-08-14T09:00:00Z", "Team Identität",
          "Nach einem Passwortwechsel erhält ein einzelner Benutzer beim Login den Fehler 401.",
          "Das alte Anmelde-Token liegt noch im Browser-Cache.",
          "Token-Cache leeren und neu anmelden; falls Konto gesperrt, im Admin-Bereich entsperren.",
          ["Browser-Cache und Cookies für das Portal löschen", "Neu anmelden", "Bei Sperre: Admin, Benutzer, Entsperren"],
          "Portal 3.x", "Team Identität"),
    _page("103", "Rechnungs-PDF wird nicht erzeugt", "2025-03-10T09:00:00Z", "Team Abrechnung",
          "Beim Erzeugen der Rechnung als PDF lädt der Button endlos.", "",
          "Den PDF-Dienst im Admin-Bereich neu starten.",
          ["Admin, Dienste", "PDF-Dienst neu starten", "Rechnung erneut erzeugen"], "Faktura 2.x", "Team Abrechnung"),
    _page("104", "Excel-Export zeigt falsche Umlaute", "2026-06-21T09:00:00Z", "Team Daten",
          "Im Excel-Export erscheinen Umlaute als kryptische Zeichen.",
          "Der Export ist auf die alte Zeichenkodierung eingestellt.", "Export-Einstellung auf UTF-8 umstellen.",
          [], "alle", ""),
    _page("106", "Synchronisation mit dem Lager hängt", "2026-09-30T09:00:00Z", "Team Logistik",
          "Bestände werden nicht mehr aktualisiert, die Synchronisation steht.",
          "Die Warteschlange des Sync-Dienstes läuft voll.", "", [], "Lager-Modul 4.x", "Team Logistik"),
]


def _iss(key, summary, desc, done, comments, prio="Mittel", reporter="Support"):
    return {"key": key, "summary": summary, "description": desc, "status": "Erledigt" if done else "Offen",
            "done": int(done), "resolution": "Behoben" if done else "", "resolved": "2026-12-10T12:00:00Z" if done else "",
            "created": "2026-12-09T08:00:00Z", "priority": prio, "reporter": reporter,
            "url": f"https://jira.example/browse/{key}", "comments": comments}


ISSUES = [
    _iss("SUP-1031", "VPN trennt nach Update", "Kunde meldet VPN-Abbrüche seit Client 5.2.", True,
         ["Energiesparmodus am Adapter deaktiviert, danach stabil."]),
    _iss("SUP-1035", "Lager-Sync steht", "Bestände werden nicht aktualisiert, Synchronisation hängt.", True,
         ["Warteschlange im Sync-Dienst geleert und Dienst neu gestartet. Stand so nicht in der Doku."]),
    _iss("SUP-1037", "VPN sehr langsam", "VPN-Verbindung sehr langsam beim Kunden.", True,
         ["Lag am Internetanbieter des Kunden, nicht an unserem Client."]),
    _iss("SUP-1040", "Kanzlei Vogel: Anmeldung geht nicht mehr",
         "Nach Passwortwechsel bekommt eine Mitarbeiterin beim Login Fehler 401.", False, [], "Mittel"),
    _iss("SUP-1041", "Müller Bau: Rechnung lässt sich nicht als PDF speichern",
         "Rechnung November lässt sich nicht als PDF erzeugen, Button lädt endlos.", False, [], "Niedrig"),
]

_MAILS = [
    ("m1", "j.brandt@brandt-logistik.example", "VPN fliegt ständig raus", 50,
     "Hallo,\n\nseit dem Update gestern auf Version 5.2 trennt sich bei drei Leuten im Lager das VPN alle paar "
     "Minuten. Wir können so nicht arbeiten, bitte dringend melden.\n\nRückruf gern unter 0555 123456.\n\nGruß Jana Brandt"),
    ("m4", "it@stadtwerke-ost.example", "Lagerbestand wird nicht aktualisiert", 20,
     "Moin,\n\ndie Synchronisation mit dem Lager hängt seit heute früh, Bestände werden nicht aktualisiert. "
     "Fehlercode SYNC-17. Das ist dringend, die Ausgabe steht still.\n\nKarl Weiß\nIT Stadtwerke Ost"),
    ("m5", "einkauf@nordlicht-hotels.example", "Angebot für 20 Lizenzen", 15,
     "Guten Tag,\n\nwir interessieren uns für 20 Lizenzen und bitten um ein Angebot inklusive Preis für Schulung."
     "\n\nMit freundlichen Grüßen\nSara Lind"),
    ("m6", "buchhaltung@mueller-bau.example", "Umlaute im Excel kaputt", 10,
     "Hallo,\n\nim Excel-Export der Kundenliste stehen statt Umlauten seltsame Zeichen, z. B. „MÃ¼ller“."
     "\n\nGruß Petra Müller"),
    ("m7", "j.brandt@brandt-logistik.example", "Etiketten werden verschoben gedruckt", 720,
     "Hallo,\n\nunser Etikettendrucker im Versand druckt die Versandetiketten seit dem Wechsel des Treibers um "
     "ca. 1 cm verschoben. Modell ZT-410.\n\nGruß Jana Brandt"),
]


def mails() -> list[dict]:
    now = datetime.now(timezone.utc)
    return [{"id": i, "sender": s, "subject": sub, "body": b,
             "received": (now - timedelta(minutes=ago)).isoformat(timespec="minutes")}
            for i, s, sub, ago, b in _MAILS]
