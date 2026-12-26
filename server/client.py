"""Small client for agents. Reads research input from stdin instead of argv."""

import json
import sys
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, build_opener

from .connection import KINDS, NoRedirect, connection


def register(sub):
    sub.add_parser("projects")
    review = sub.add_parser("review")
    review.add_argument("--project", required=True)
    review.add_argument("--draft", required=True, type=int)
    review.add_argument("--experiment", required=True)
    review.add_argument("decision", choices=["accept", "reject", "reset"])
    for name in ("inbox", "archive", "research", "threads"):
        inbox = sub.add_parser(name)
        inbox.add_argument("--project", required=name == "research")
        if name == "threads":
            inbox.add_argument("--thread")
        else:
            inbox.add_argument("--session")
        inbox.add_argument("--before", type=int)
        if name == "research":
            inbox.add_argument("--retry", action="store_true")
        if name == "archive":
            inbox.add_argument("--id", type=int)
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
    base, key_token = connection()
    data = None
    route = args.command
    if route == "stats":
        route = "storage"
    elif route == "review":
        route = "threads/review"
        data = json.dumps(
            {
                key: getattr(args, key)
                for key in ("project", "draft", "experiment", "decision")
            }
        ).encode()
    elif route == "projects":
        pass
    elif route == "archive" and args.id is not None:
        route += f"/{args.id}"
    elif route in ("inbox", "archive", "research", "threads"):
        if route == "research" and args.retry:
            route += "/retry"
            data = b"{}"
        route += "?" + urlencode(
            {
                k: v
                for k, v in vars(args).items()
                if k in ("project", "session", "before", "thread") and v is not None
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
    if key_token:
        req.add_header("Authorization", "Bearer " + key_token)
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
            "error": "Authentication failed. Check login."
            if err.code == 401
            else detail
            if isinstance(detail, str)
            else "Invalid request",
        }
