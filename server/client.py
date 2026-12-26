"""Small client for agents. Reads research input from stdin instead of argv."""

import json
import os
import sys
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener

from .memory import KINDS, NoRedirect


def register(sub):
    for cmd in ("remember", "recall"):
        p = sub.add_parser(cmd)
        p.add_argument("--project", required=True)
        p.add_argument("--model", action="store_true")
        if cmd == "remember":
            p.add_argument("--experiment", required=True)
            p.add_argument("--request-id", required=True)
            p.add_argument("--kind", choices=KINDS, default="observation")
            p.add_argument("--async", action="store_true", dest="background")
        else:
            p.add_argument("--limit", type=int, default=6)
    sub.add_parser("job").add_argument("id")
    sub.add_parser("usage")


def call(args):
    base = os.getenv("LAZYEXPER_SERVER", "http://127.0.0.1:7380").rstrip("/")
    target = urlsplit(base)
    if (
        target.scheme != "http"
        or target.hostname not in ("localhost", "127.0.0.1")
        or target.username is not None
    ):
        raise ValueError("Expected a local server")
    data = None
    route = args.command
    if route == "job":
        if not args.id.isalnum():
            raise ValueError("Invalid job")
        route = "jobs/" + args.id
    elif route == "usage":
        route = "memory/usage"
    else:
        text = sys.stdin.read(16002)
        if len(text) > 16001:
            raise ValueError("Input too long")
        text = text.strip()
        body = {"project": args.project, "use_model": args.model}
        if route == "remember":
            body.update(
                experiment=args.experiment,
                request_id=args.request_id,
                kind=args.kind,
                background=args.background,
                text=text,
            )
        else:
            body.update(query=text, limit=args.limit)
        data = json.dumps(body).encode()
    req = Request(
        base + "/api/" + route,
        data=data,
        headers={"Content-Type": "application/json", "X-LazyExper": "1"},
    )
    try:
        with build_opener(NoRedirect()).open(req, timeout=90) as res:
            result = json.load(res)
        return {"ok": result.get("state") != "failed", "data": result}
    except HTTPError as err:
        try:
            detail = json.load(err).get("detail")
        except (ValueError, AttributeError):
            detail = None
        return {
            "ok": False,
            "status": err.code,
            "error": detail if isinstance(detail, str) else "Invalid request",
        }
