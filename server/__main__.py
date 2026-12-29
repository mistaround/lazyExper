"""Run from the repository root with python -m server."""

import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

from . import client
from .store import Store, copy_database

ROOT = Path(__file__).resolve().parents[1]


def main(argv=None, prog="python -m server"):
    os.umask(0o077)
    root = argparse.ArgumentParser(prog=prog)
    root.add_argument(
        "--db", type=Path, default=Path.home() / ".local/share/lazyexper/server.sqlite"
    )
    sub = root.add_subparsers(dest="command", required=True)
    legacy = (ROOT / "server/sync.py").exists()
    for cmd in ("serve", "sync") if legacy else ("serve",):
        p = sub.add_parser(cmd)
        p.set_defaults(config=[], repo=[])
        if legacy:
            p.add_argument("--config", action="append", type=Path, default=[])
            p.add_argument("--repo", action="append", type=Path, default=[])
        if cmd == "serve":
            p.add_argument("--public-url")
            p.add_argument("--lan")
            p.add_argument("--archive", action="store_true")
            p.add_argument("--archive-max-mib", type=int, default=0)
            p.add_argument("--port", type=int, default=7380)
            p.add_argument("--interval", type=int, default=30)
    sub.add_parser("stats")
    for cmd in ("backup", "restore"):
        sub.add_parser(cmd).add_argument("file", type=Path)
    client.register(sub)
    args = root.parse_args(argv)
    if args.command in (
        "inbox",
        "archive",
        "research",
        "threads",
        "review",
        "projects",
        "create",
        "update",
        "report",
        "log",
        "show",
        "remember",
        "recall",
        "job",
        "usage",
    ):
        try:
            result = client.call(args)
        except (OSError, ValueError):
            result = {
                "ok": False,
                "error": "Check the local server and LAZYEXPER_SERVER",
            }
        print(json.dumps(result, ensure_ascii=False))
        return int(not result["ok"])
    if args.command == "backup":
        return copy_database(args.db, args.file)
    if args.command == "restore":
        return copy_database(args.file, args.db)
    store = Store(args.db)
    if args.command == "stats":
        print(json.dumps(store.stats()))
        return
    files = args.config
    projects = []
    for f in files:
        raw = f.read_bytes()
        settings = json.loads(raw)
        settings["binding"] = hashlib.sha256(raw).hexdigest()
        projects.append(settings)
    if any("local_repo" in p for p in projects):
        root.error("use --repo for local projects")
    for path in args.repo:
        path = path.resolve()
        projects.append(
            {"project": path.name, "local_repo": str(path), "hosts": {"local": {}}}
        )
    if (args.command == "sync" and not projects) or any(
        not p.get("project") or not p.get("hosts") for p in projects
    ):
        root.error("specify --config or --repo with non-empty project and hosts")
    if len({p["project"] for p in projects}) != len(projects):
        root.error("project names must be unique")
    if args.command == "sync":
        from .sync import pull, source_ids

        failed = False
        for project in projects:
            for host, source in source_ids(project).items():
                try:
                    state, changed = pull(store, source, project, host)
                except (
                    ValueError,
                    KeyError,
                    TypeError,
                    OSError,
                    sqlite3.Error,
                    subprocess.SubprocessError,
                ) as error:
                    state, changed = type(error).__name__, False
                print(
                    json.dumps(
                        {
                            "project": project["project"],
                            "host": host,
                            "state": state,
                            "changed": changed,
                        }
                    )
                )
                failed |= state != "online"
        return int(failed)
    if args.interval < 2:
        root.error("minimum interval is 2 seconds")
    if not (ROOT / "dist/server/app.js").exists():
        root.error("run npm ci && npm run build first")
    import uvicorn

    from .app import create_app

    bind = "0.0.0.0" if os.getenv("LAZYEXPER_CONTAINER") == "1" else "127.0.0.1"
    tls = {}
    if args.lan:
        from .lan import prepare

        if args.public_url or not 1 <= args.port <= 65535:
            root.error("Use a valid LAN port without --public-url")
        bundle = prepare(store.path.parent, args.lan)
        bind = args.lan
        args.public_url = f"https://{bind}:{args.port}"
        tls = {"ssl_certfile": str(bundle), "proxy_headers": False}
    uvicorn.run(
        create_app(
            store,
            projects or None,
            args.interval,
            args.public_url,
            args.archive,
            args.archive_max_mib,
        ),
        host=bind,
        port=args.port,
        access_log=False,
        **tls,
    )


if __name__ == "__main__":
    sys.exit(main())
