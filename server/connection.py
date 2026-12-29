"""Shared CLI/DSH connection file. Never pass credentials via command arguments."""

import argparse
import getpass
import hashlib
import ipaddress
import json
import os
import re
import secrets
import ssl
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import (
    HTTPRedirectHandler,
    HTTPSHandler,
    ProxyHandler,
    Request,
    build_opener,
)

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


def lan_address(value):
    host = ipaddress.IPv4Address(value)
    if not any(
        host in ipaddress.IPv4Network(net)
        for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    ):
        raise ValueError("LAN mode requires a private IPv4 address")
    return str(host)


def fingerprint(cert):
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert)).hexdigest()


def unpack(code):
    if not re.fullmatch(
        r"lx1:[0-9.]{7,15}:[0-9]{1,5}:[0-9a-f]{64}:[A-Za-z0-9_-]{32,128}", code
    ):
        raise ValueError("Invalid pairing code")
    _, host, port, expected, key = code.split(":")
    url = endpoint(f"https://{lan_address(host)}:{port}")
    # No credentials in this handshake. Trust only the out-of-band fingerprint,
    # then use normal hostname, expiry and chain checks for every HTTP request.
    cert = ssl.get_server_certificate((host, int(port)), timeout=8)
    if not secrets.compare_digest(fingerprint(cert), expected):
        raise ValueError("Certificate mismatch. Obtain a fresh code from the server.")
    return url, key, cert


def transport(cert=None, local=False):
    handlers = [NoRedirect()]
    if cert or local:
        handlers.append(ProxyHandler({}))
    if cert:
        handlers.append(HTTPSHandler(context=ssl.create_default_context(cadata=cert)))
    return build_opener(*handlers)


def credentials():
    raw = os.getenv("LAZYEXPER_SERVER")
    if PROFILE.exists() and not raw:
        if PROFILE.stat().st_mode & 0o077:
            raise ValueError("Protect connection.json with chmod 600")
        profile = json.loads(PROFILE.read_text())
        return endpoint(profile["url"]), valid_key(profile["key"]), profile.get("cert")
    url = endpoint(raw or "http://127.0.0.1:7380")
    token = os.getenv("LAZYEXPER_TOKEN") if raw else None
    if url.startswith("https:") and not token:
        raise ValueError("Use login, or set both LAZYEXPER_SERVER and LAZYEXPER_TOKEN")
    return (
        url,
        valid_key(token) if token else None,
        os.getenv("LAZYEXPER_LAN_CERT") if raw else None,
    )


def connection():
    return credentials()[:2]


def probe(url, key, cert=None):
    req = Request(
        url + "/api/storage", headers={"Authorization": "Bearer " + key} if key else {}
    )
    with transport(cert).open(req, timeout=8) as res:
        if "memories" not in json.load(res):
            raise ValueError("Invalid lazyExper response")


def manage(argv):
    cmd = argv[0]
    parser = argparse.ArgumentParser(prog="lazyexper " + cmd)
    if cmd == "login":
        parser.add_argument("url", nargs="?", help="Omit to enter a LAN pairing code")
    elif cmd in ("init", "rotate-key"):
        parser.add_argument("--data-dir", type=Path, required=True)
    args = parser.parse_args(argv[1:])
    if cmd == "logout":
        PROFILE.unlink(missing_ok=True)
        print("Removed saved connection")
    elif cmd == "login":
        url = endpoint(args.url) if args.url else None
        prompt = "API key: " if url else "LAN pairing code: "
        value = (
            getpass.getpass(prompt) if sys.stdin.isatty() else sys.stdin.readline()
        ).strip()
        cert = None
        if url:
            token = valid_key(value)
        else:
            url, token, cert = unpack(value)
        probe(url, token, cert)
        profile = {"url": url, "key": token}
        if cert:
            profile["cert"] = cert
        write_private(PROFILE, json.dumps(profile))
        print("Connected to " + url)
        if os.getenv("LAZYEXPER_SERVER"):
            print("Unset LAZYEXPER_SERVER to use the saved profile.", file=sys.stderr)
    else:
        file = args.data_dir.resolve() / "api.key"
        file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if cmd == "init":
            with os.fdopen(
                os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w"
            ) as f:
                f.write(secrets.token_urlsafe(32) + "\n")
        else:
            key_at(file)
            write_private(file, secrets.token_urlsafe(32) + "\n")
        print(f"API key saved in {file}")


def certificate(directory, host):
    path = directory / ("lan-" + lan_address(host) + ".pem")
    end = "-----END CERTIFICATE-----"
    cert, sep, _ = path.read_text().partition(end)
    if not sep or not cert.startswith("-----BEGIN CERTIFICATE-----"):
        raise ValueError("Invalid LAN certificate")
    return cert + end + "\n"
