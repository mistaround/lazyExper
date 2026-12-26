"""Shared CLI/DSH connection file. Never pass credentials via command arguments."""

import argparse
import getpass
import json
import os
import re
import secrets
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

PROFILE = Path.home() / ".config/lazyexper/connection.json"
KINDS = ("observation", "evaluation", "hypothesis", "next_step")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def endpoint(raw, remote=False):
    parsed = urlsplit(raw)
    if (
        not raw.isascii()
        or re.search(r"[\s\\?#@]", raw)
        or not parsed.hostname
        or parsed.path not in ("", "/")
        or parsed.port == 0
        or parsed.username is not None
        or not re.fullmatch(r"[a-zA-Z0-9.-]+(?::[0-9]+)?", parsed.netloc)
        or not (
            parsed.scheme == "https"
            or (
                not remote
                and parsed.scheme == "http"
                and parsed.hostname in ("localhost", "127.0.0.1")
            )
        )
    ):
        raise ValueError("Use an HTTPS origin or local loopback HTTP")
    return raw.rstrip("/")


def valid_key(key):
    if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", key):
        raise ValueError("Invalid lazyExper API key")
    return key


def write_private(path, content):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
        f.write(content)
    os.replace(f.name, path)


def key_at(file):
    if file.stat().st_mode & 0o077:
        raise ValueError("Key file must be private (chmod 600)")
    return valid_key(file.read_text().strip())


def connection():
    raw = os.getenv("LAZYEXPER_SERVER")
    if PROFILE.exists() and not raw:
        if PROFILE.stat().st_mode & 0o077:
            raise ValueError("Protect connection.json with chmod 600")
        profile = json.loads(PROFILE.read_text())
        return endpoint(profile["url"]), valid_key(profile["key"])
    url = endpoint(raw or "http://127.0.0.1:7380")
    token = os.getenv("LAZYEXPER_TOKEN") if raw else None
    if url.startswith("https:") and not token:
        raise ValueError("Use login, or set both LAZYEXPER_SERVER and LAZYEXPER_TOKEN")
    return url, valid_key(token) if token else None


def probe(url, key):
    req = Request(
        url + "/api/storage", headers={"Authorization": "Bearer " + key} if key else {}
    )
    with build_opener(NoRedirect()).open(req, timeout=8) as res:
        if "memories" not in json.load(res):
            raise ValueError("Invalid lazyExper response")


def manage(argv):
    cmd = argv[0]
    parser = argparse.ArgumentParser(prog="lazyexper " + cmd)
    if cmd == "login":
        parser.add_argument("url")
    elif cmd in ("init", "rotate-key"):
        parser.add_argument("--data-dir", type=Path, required=True)
    args = parser.parse_args(argv[1:])
    if cmd == "logout":
        PROFILE.unlink(missing_ok=True)
        print("Removed saved connection")
    elif cmd == "login":
        url = endpoint(args.url)
        token = valid_key(
            (
                getpass.getpass("API key: ")
                if sys.stdin.isatty()
                else sys.stdin.readline()
            ).strip()
        )
        probe(url, token)
        write_private(PROFILE, json.dumps({"url": url, "key": token}))
        print("Connected to " + url)
        if os.getenv("LAZYEXPER_SERVER"):
            print("Unset LAZYEXPER_SERVER to use the saved profile.", file=sys.stderr)
    else:
        file = args.data_dir.resolve() / "api.key"
        file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if cmd == "init":
            with file.open("x") as f:
                f.write(secrets.token_urlsafe(32) + "\n")
        else:
            key_at(file)
            write_private(file, secrets.token_urlsafe(32) + "\n")
        print(f"API key saved in {file}")
