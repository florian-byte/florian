"""Suche über Confluence-Seiten und gelöste Jira-Tickets (BM25), verstärkt durch Bewertungen."""
from __future__ import annotations

import json
import math
from collections import Counter

from .db import DB
from .text import tokens


def _jac(a: set, b: set) -> float:
    return len(a & b) / (len(a | b) or 1)


class Index:
    K1, B = 1.4, 0.75

    def __init__(self, db: DB):
        self.items: list[dict] = []
        for d in db.q("SELECT id,title,url,body,updated FROM docs"):
            self.items.append({"ref": "doc:" + d["id"], "art": "Confluence", "titel": d["title"], "url": d["url"],
                               "text": d["body"], "_t": (d["title"] + " ") * 2 + d["body"]})
        fb = {f["issue_key"]: f for f in db.q("SELECT * FROM feedback")}
        for i in db.q("SELECT * FROM issues WHERE done=1"):
            comments = json.loads(i["comments"] or "[]")
            sol = fb.get(i["key"], {}).get("solution") or (comments[-1] if comments else "")
            text = f"{i['description']}\nLösung: {sol}"
            self.items.append({"ref": "issue:" + i["key"], "art": "Gelöstes Ticket", "titel": f"{i['key']} {i['summary']}",
                               "url": i["url"], "text": text, "loesung": sol,
                               "_t": (i["summary"] + " ") * 2 + text})
        self.toks = [tokens(it["_t"]) for it in self.items]
        self.tf = [Counter(t) for t in self.toks]
        n = len(self.items) or 1
        self.avg = sum(len(t) for t in self.toks) / n
        df = Counter(w for t in self.toks for w in set(t))
        self.idf = {w: math.log(1 + (n - c + 0.5) / (c + 0.5)) for w, c in df.items()}

        # Gelerntes aus Bewertungen: Wörter des Tickets -> Quelle mit Gewicht
        self.learned: list[tuple[set, str, float, str]] = []
        issues = {i["key"]: i for i in db.q("SELECT key,summary,description FROM issues")}
        for f in fb.values():
            i = issues.get(f["issue_key"])
            if not i:
                continue
            words = set(tokens(i["summary"] + " " + i["description"]))
            w_sug = {"ja": 1.0, "teil": 0.5, "nein": -0.6}.get(f["verdict"], 0)
            if f["suggested_ref"] and w_sug:
                self.learned.append((words, f["suggested_ref"], w_sug, f["issue_key"]))
            if f["verdict"] == "nein" and f["real_ref"] and f["real_ref"] != "neu":
                self.learned.append((words, f["real_ref"], 1.2, f["issue_key"]))

    def search(self, text: str, k: int = 5, exclude: str | None = None) -> list[dict]:
        q = tokens(text)
        qs = set(q)
        out = []
        for idx, it in enumerate(self.items):
            if it["ref"] == exclude:
                continue
            tf, dl, s = self.tf[idx], len(self.toks[idx]), 0.0
            for w in qs:
                if w in tf:
                    f = tf[w]
                    s += self.idf[w] * f * (self.K1 + 1) / (f + self.K1 * (1 - self.B + self.B * dl / (self.avg or 1)))
            boost, why = 0.0, []
            for words, ref, w, key in self.learned:
                if ref == it["ref"]:
                    j = _jac(qs, words)
                    if j > 0.05:
                        boost += j * w * 12
                        why.append(key)
            s = max(0.0, s + boost)
            if s > 0:
                out.append({"ref": it["ref"], "art": it["art"], "titel": it["titel"], "url": it["url"],
                            "score": round(s, 2), "treffer": round(100 * s / (s + 8)),
                            "gelernt": why, "auszug": it["text"][:2500], "loesung": it.get("loesung", "")})
        return sorted(out, key=lambda r: -r["score"])[:k]
