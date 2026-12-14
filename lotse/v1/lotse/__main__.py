import argparse

from .app import build, sync_once


def main():
    p = argparse.ArgumentParser(prog="lotse")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("sync", help="Einmal Confluence, Jira und Postfach lesen und analysieren")
    pr = sub.add_parser("pruefen", help="Alle Verbindungen testen, ohne Daten zu verändern")
    pr.add_argument("--kontrolle", default="", help="Ein anderes Postfach, das die App NICHT lesen dürfen soll")
    w = sub.add_parser("web", help="Weboberfläche starten (synchronisiert regelmäßig im Hintergrund)")
    w.add_argument("--host", default="127.0.0.1")
    w.add_argument("--port", type=int, default=8000)
    a = p.parse_args()
    if a.cmd == "pruefen":
        from . import config
        from .pruefen import run
        raise SystemExit(run(config.load(), a.kontrolle))
    if a.cmd == "sync":
        ctx = build()
        print(sync_once(ctx))
    else:
        import uvicorn
        from .web import create_app
        uvicorn.run(create_app(), host=a.host, port=a.port)


if __name__ == "__main__":
    main()
