"""Prüft Confluence-Seiten gegen die Pflichtabschnitte aus regeln.yaml."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from .rules import Rules


def check(doc: dict, rules: Rules) -> dict:
    sec = doc["sections"]
    sec = json.loads(sec) if isinstance(sec, str) else (sec or {})
    heads = {h.lower(): t for h, t in (sec.get("_abschnitte") or {}).items()}
    missing = []
    for name, synonyms in (rules.get("doku_pflicht") or {}).items():
        found = [t for h, t in heads.items() if any(s.lower() in h for s in synonyms)]
        ok = any(len(t.strip()) >= 3 for t in found)
        if not ok and name.lower().startswith("schritt") and sec.get("_listenpunkte", 0) >= 2:
            ok = True
        if not ok:
            missing.append(name)
    old, age = False, None
    try:
        upd = datetime.fromisoformat(doc["updated"].replace("Z", "+00:00"))
        if upd.tzinfo is None:
            upd = upd.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - upd).days
        old = age > int(rules.get("doku_max_alter_tage", 365))
    except (ValueError, AttributeError):
        pass
    total = len(rules.get("doku_pflicht") or {}) + 1
    score = round(100 * (total - len(missing) - (1 if old else 0)) / total)
    return {"id": doc["id"], "titel": doc["title"], "url": doc["url"], "geaendert": doc["updated"],
            "alter_tage": age, "fehlt": missing, "veraltet": old, "vollstaendig": score}
