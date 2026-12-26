"""Small client for agents. Reads research input from stdin instead of argv."""

import json
import os
import sys
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener

from .memory import KINDS, NoRedirect


def register(sub):
    sub.add_parser("projects")
    inbox = sub.add_parser("inbox")
    inbox.add_argument("--project")
    inbox.add_argument("--session")
    inbox.add_argument("--before", type=int)
    for cmd in ("create", "update", "report", "log", "show"):
        p = sub.add_parser(cmd)
        p.add_argument("--project", required=True)
        if cmd != "create":
            p.add_argument("experiment")
        if cmd != "show":
            p.add_argument("--request-id")
        if cmd == "create":
            p.add_argument("--parent")
        if cmd in ("create", "update"):
            p.add_argument("--name", required=cmd == "create")
            for field in (
                "commit",
                "status",
                "verdict",
                "training-command",
                "tracking-url",
                "job-id",
                "output-dir",
                "checkpoint",
                "motivation",
                "hypothesis",
                "conclusion",
            ):
                p.add_argument("--" + field)
            p.add_argument("--change", action="append", dest="changes")
            p.add_argument("--tag", action="append", dest="tags")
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
    if route == "projects":
        pass
    elif route == "inbox":
        route += "?" + urlencode(
            {
                k: v
                for k, v in vars(args).items()
                if k in ("project", "session", "before") and v is not None
            }
        )
    elif route == "show":
        route += "?" + urlencode(
            {
                "project": args.project,
                "experiment": args.experiment.removeprefix("local/"),
            }
        )
    elif route in ("create", "update", "log", "report"):
        body = {
            k: v
            for k, v in vars(args).items()
            if v is not None and k not in ("command", "db")
        }
        for key in ("parent", "experiment"):
            if key in body:
                body[key] = body[key].removeprefix("local/")
        if route in ("log", "report"):
            body["text"] = sys.stdin.read(100001)
        body["action"] = route
        data = json.dumps(body).encode()
        route = "record"
    elif route == "job":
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
