"""Feste Regeln: Kunde erkennen, Priorität, Weiterleitung, Antwortfrist, Doku-Pflichtabschnitte."""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import yaml

PRIO = ["Niedrig", "Mittel", "Hoch", "Kritisch"]
EXAMPLE = Path(__file__).resolve().parent.parent / "regeln.example.yaml"


class Rules:
    def __init__(self, path: str):
        self.path = Path(path) if Path(path).exists() else EXAMPLE
        self._mtime = None
        self.data: dict = {}
        self.reload()

    def reload(self) -> None:
        m = self.path.stat().st_mtime
        if m != self._mtime:
            self.data = yaml.safe_load(self.path.read_text(encoding="utf-8")) or {}
            self._mtime = m

    def get(self, k, default=None):
        self.reload()
        return self.data.get(k, default)

    def customer(self, sender: str) -> dict | None:
        dom = sender.rsplit("@", 1)[-1].lower().strip("> ")
        for c in self.get("kunden", []):
            if any(dom == d.lower() or dom.endswith("." + d.lower()) for d in c.get("domains", [])):
                return c
        return None

    def ignored(self, sender: str) -> bool:
        s = sender.lower()
        return any(p in s for p in self.get("ignorieren_absender", []))

    def in_hours(self, dt: datetime) -> bool:
        g = self.get("geschaeftszeiten", {"tage": [1, 2, 3, 4, 5], "von": 8, "bis": 17})
        return dt.isoweekday() in g["tage"] and g["von"] <= dt.hour < g["bis"]

    def deadline(self, received: datetime, sla_h: int) -> datetime:
        """Frist in Geschäftsstunden."""
        g = self.get("geschaeftszeiten", {"tage": [1, 2, 3, 4, 5], "von": 8, "bis": 17})
        t, left = received.replace(second=0, microsecond=0), sla_h * 60
        for _ in range(400):
            if left <= 0 or not g["tage"]:
                break
            start = t.replace(hour=g["von"], minute=0)
            end = t.replace(hour=g["bis"], minute=0)
            if t.isoweekday() in g["tage"] and t < end:
                t = max(t, start)
                step = min(left, int((end - t).total_seconds() // 60))
                t += timedelta(minutes=step)
                left -= step
                if left <= 0:
                    break
            t = (t + timedelta(days=1)).replace(hour=g["von"], minute=0)
        return t

    def triage(self, sender: str, subject: str, body: str, received: datetime) -> dict:
        c = self.customer(sender)
        text = f"{subject}\n{body}".lower()
        urgent = [w for w in self.get("dringend_woerter", []) if w.lower() in text]
        sales = [w for w in self.get("vertrieb_woerter", []) if w.lower() in text]
        tier = (self.get("stufen", {}) or {}).get(c["stufe"]) if c else None
        base = tier or self.get("unbekannt", {"prioritaet": 1, "sla_stunden": 24})
        p = int(base["prioritaet"])
        reasons = [f"{c['stufe']}-Kunde" if c else "Absender ist kein bekannter Kunde"]
        if urgent:
            p = min(3, p + 1)
            reasons.append("enthält „" + "“, „".join(urgent) + "“")
        sla = int(base["sla_stunden"])
        due = self.deadline(received, sla)
        route = "Ignorieren" if self.ignored(sender) else ("Vertrieb" if sales and not urgent else "Support")
        frist = f"bis {due.strftime('%d.%m. %H:%M')} Uhr"
        reply = (self.get("bestaetigung") or "").replace("{frist}", frist).replace("{kunde}", c["name"] if c else "")
        return {
            "kunde": c["name"] if c else None, "stufe": c["stufe"] if c else None,
            "prioritaet": p, "prioritaet_text": PRIO[p], "gruende": reasons,
            "weiterleitung": route, "sla_stunden": sla, "frist": due.isoformat(timespec="minutes"),
            "ausserhalb_geschaeftszeit": not self.in_hours(received), "bestaetigung_entwurf": reply,
        }
