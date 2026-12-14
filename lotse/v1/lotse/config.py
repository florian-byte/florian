"""Einstellungen aus Umgebungsvariablen (bzw. einer .env-Datei)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

TASKS = ("zusammenfassen", "loesung")


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _flag(name: str, default: bool) -> bool:
    v = _env(name)
    return default if not v else v.lower() in ("1", "ja", "true", "yes", "on")


@dataclass
class Config:
    demo: bool = False
    db_path: str = "lotse.db"
    rules_path: str = "regeln.yaml"

    # Atlassian
    atlassian_url: str = ""            # z. B. https://firma.atlassian.net
    atlassian_deployment: str = "cloud"  # cloud | datacenter
    atlassian_email: str = ""          # nur Cloud
    atlassian_token: str = ""          # Cloud: API-Token, Data Center: Personal Access Token
    confluence_spaces: list[str] = field(default_factory=list)
    jira_jql_open: str = ""
    jira_jql_done: str = ""

    # Postfach
    mail_mode: str = ""                # imap | graph | (leer = kein Postfach)
    imap_host: str = ""
    imap_port: int = 993
    imap_user: str = ""
    imap_password: str = ""
    imap_folder: str = "INBOX"
    graph_tenant: str = ""
    graph_client_id: str = ""
    graph_client_secret: str = ""
    graph_mailbox: str = ""
    mail_days: int = 14

    # KI
    providers: dict[str, str] = field(default_factory=dict)  # Aufgabe -> anthropic | openai | lokal | aus
    anthropic_model: str = "claude-opus-5-5"
    anthropic_effort: str = "medium"
    openai_model: str = ""
    local_base_url: str = ""
    local_model: str = ""
    mask: bool = True
    pre_analyse: bool = True
    max_llm_per_sync: int = 20

    # Betrieb
    sync_minutes: int = 5
    ui_user: str = ""
    ui_password: str = ""

    @property
    def atlassian_ready(self) -> bool:
        if not (self.atlassian_url and self.atlassian_token):
            return False
        return self.atlassian_deployment == "datacenter" or bool(self.atlassian_email)


def load(env_file: str | None = ".env") -> Config:
    if env_file and Path(env_file).exists():
        load_dotenv(env_file, override=False)
    for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY"):  # leere Einträge aus .env verdecken sonst andere Anmeldungen
        if k in os.environ and not os.environ[k].strip():
            del os.environ[k]
    default_provider = _env("LOTSE_KI", "aus")
    c = Config(
        demo=_flag("LOTSE_DEMO", False),
        db_path=_env("LOTSE_DB", "lotse.db"),
        rules_path=_env("LOTSE_REGELN", "regeln.yaml"),
        atlassian_url=_env("ATLASSIAN_URL").rstrip("/"),
        atlassian_deployment=_env("ATLASSIAN_DEPLOYMENT", "cloud").lower(),
        atlassian_email=_env("ATLASSIAN_EMAIL"),
        atlassian_token=_env("ATLASSIAN_TOKEN"),
        confluence_spaces=[s.strip() for s in _env("CONFLUENCE_SPACES").split(",") if s.strip()],
        jira_jql_open=_env("JIRA_JQL_OFFEN", "statusCategory != Done ORDER BY created DESC"),
        jira_jql_done=_env("JIRA_JQL_ERLEDIGT", "statusCategory = Done AND resolved >= -90d ORDER BY resolved DESC"),
        mail_mode=_env("MAIL_MODUS").lower(),
        imap_host=_env("IMAP_HOST"),
        imap_port=int(_env("IMAP_PORT", "993")),
        imap_user=_env("IMAP_BENUTZER"),
        imap_password=_env("IMAP_PASSWORT"),
        imap_folder=_env("IMAP_ORDNER", "INBOX"),
        graph_tenant=_env("GRAPH_TENANT_ID"),
        graph_client_id=_env("GRAPH_CLIENT_ID"),
        graph_client_secret=_env("GRAPH_CLIENT_SECRET"),
        graph_mailbox=_env("GRAPH_POSTFACH"),
        mail_days=int(_env("MAIL_TAGE", "14")),
        providers={t: _env(f"LOTSE_KI_{t.upper()}", default_provider).lower() for t in TASKS},
        anthropic_model=_env("ANTHROPIC_MODELL", "claude-opus-5-5"),
        anthropic_effort=_env("ANTHROPIC_EFFORT", "medium"),
        openai_model=_env("OPENAI_MODELL"),
        local_base_url=_env("LOKAL_URL"),
        local_model=_env("LOKAL_MODELL"),
        mask=_flag("LOTSE_MASKIEREN", True),
        pre_analyse=_flag("LOTSE_VORAB", True),
        max_llm_per_sync=int(_env("LOTSE_MAX_KI_PRO_SYNC", "20")),
        sync_minutes=int(_env("LOTSE_SYNC_MINUTEN", "5")),
        ui_user=_env("LOTSE_BENUTZER"),
        ui_password=_env("LOTSE_PASSWORT"),
    )
    return c
