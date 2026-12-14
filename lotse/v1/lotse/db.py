"""SQLite-Speicher. Das ist der einzige Ort, an den Lotse V1 schreibt."""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS docs(
  id TEXT PRIMARY KEY, title TEXT, url TEXT, space TEXT, updated TEXT,
  author TEXT, body TEXT, sections TEXT);
CREATE TABLE IF NOT EXISTS issues(
  key TEXT PRIMARY KEY, summary TEXT, description TEXT, status TEXT, done INTEGER,
  resolution TEXT, resolved TEXT, created TEXT, priority TEXT, reporter TEXT,
  url TEXT, comments TEXT);
CREATE TABLE IF NOT EXISTS mails(
  id TEXT PRIMARY KEY, sender TEXT, subject TEXT, body TEXT, received TEXT);
CREATE TABLE IF NOT EXISTS llm(
  kind TEXT, ref TEXT, task TEXT, created TEXT, provider TEXT, data TEXT, error TEXT,
  PRIMARY KEY(kind, ref, task));
CREATE TABLE IF NOT EXISTS feedback(
  issue_key TEXT PRIMARY KEY, verdict TEXT, solution TEXT, real_ref TEXT,
  suggested_ref TEXT, author TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class DB:
    def __init__(self, path: str):
        self.con = sqlite3.connect(path, check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.con.executescript(SCHEMA)

    def q(self, sql: str, args: tuple = ()) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.con.execute(sql, args).fetchall()]

    def one(self, sql: str, args: tuple = ()) -> dict | None:
        r = self.q(sql, args)
        return r[0] if r else None

    def run(self, sql: str, args: tuple = ()) -> None:
        with self.lock:
            self.con.execute(sql, args)
            self.con.commit()

    def upsert(self, table: str, row: dict) -> bool:
        """Fügt ein oder ersetzt. Gibt True zurück, wenn der Datensatz neu war."""
        pk = {"docs": "id", "issues": "key", "mails": "id"}[table]
        with self.lock:
            existed = self.con.execute(f"SELECT 1 FROM {table} WHERE {pk}=?", (row[pk],)).fetchone()
            cols = ",".join(row)
            self.con.execute(
                f"INSERT OR REPLACE INTO {table}({cols}) VALUES({','.join('?' * len(row))})",
                tuple(json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for v in row.values()),
            )
            self.con.commit()
        return not existed

    def meta(self, k: str, v: str | None = None) -> str | None:
        if v is not None:
            self.run("INSERT OR REPLACE INTO meta VALUES(?,?)", (k, v))
            return v
        r = self.one("SELECT v FROM meta WHERE k=?", (k,))
        return r["v"] if r else None

    def llm_get(self, kind: str, ref: str, task: str) -> dict | None:
        r = self.one("SELECT * FROM llm WHERE kind=? AND ref=? AND task=?", (kind, ref, task))
        if r and r["data"]:
            r["data"] = json.loads(r["data"])
        return r

    def llm_put(self, kind: str, ref: str, task: str, provider: str, data: dict | None, error: str | None) -> None:
        self.run(
            "INSERT OR REPLACE INTO llm VALUES(?,?,?,?,?,?,?)",
            (kind, ref, task, now(), provider, json.dumps(data, ensure_ascii=False) if data else None, error),
        )
