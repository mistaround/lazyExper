"""Single entry point for the packaged WSL/Linux application."""

import argparse
import fcntl
import hashlib
import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
HOME = Path.home()
DATA = HOME / ".local/share/lazyexper"
STATE = DATA / "service.json"
LOG = DATA / "service.log"
VERSION = "0.6.4-alpha.1"
HELP = """lazyExper · 本地研究记忆

  lazyexper pair                          显示当前内网服务的登录配对码
  lazyexper login [URL] | logout             保存或移除远程凭据
  lazyexper init --data-dir DIR            在独立服务器创建访问密钥
  lazyexper rotate-key --data-dir DIR      轮换密钥
  lazyexper deploy [--port 7380] [-d]     启动工作台，-d 后台运行
  lazyexper status                         检查连接或本机服务
  lazyexper stop                           停止本机服务
  lazyexper capture | inbox                采集队列状态与最近会话片段
  lazyexper review --project P --draft N --experiment E1 accept|reject|reset
  lazyexper threads --project P [--thread E1] 跨会话实验脉络
  lazyexper research --project P           研究草稿、引文与积压情况
  lazyexper archive [--id N]               查看归档列表或消息全文
  lazyexper projects                       列出工程
  lazyexper create --project P --name X    登记实验，可用 --parent E1
  lazyexper update --project P E1          更新元数据或结论
  lazyexper log | report                   从标准输入保存进展或 Markdown 报告
  lazyexper show --project P E1            查看实验、父链和笔记
  lazyexper remember | recall | job | usage 研究笔记和检索
  lazyexper stats                          查看存储情况
  lazyexper backup FILE | restore FILE     本机数据管理

本机模式无须登录，远程使用 HTTPS。仅记录提交的信息，不执行训练命令。
"""


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    tmp.replace(path)


def runtime():
    req = ROOT / "requirements-server.txt"
    key = hashlib.sha256(req.read_bytes() + sys.version.encode()).hexdigest()[:12]
    env = DATA / ("python-" + key)
    python = env / "bin/python"
    marker = env / ".ready"
    if not marker.exists() or not python.exists():
        print("Preparing lazyExper runtime…", file=sys.stderr)
        if subprocess.call([sys.executable, "-I", "-m", "venv", env]):
            raise ValueError("Install python3-venv and retry")
        if subprocess.call(
            [
                python,
                "-I",
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "-q",
                "-r",
                req,
            ]
        ):
            raise ValueError(
                "Cannot install server dependencies. Check pip connectivity and retry."
            )
        marker.touch()
    return python


def running():
    if not STATE.exists():
        return None
    state = json.loads(STATE.read_text())
    try:
        # Match the random per-launch marker before ever signalling a process.
        cmd = Path(f"/proc/{state['pid']}/cmdline").read_bytes().split(b"\0")
    except (FileNotFoundError, ProcessLookupError, PermissionError):
        return None
    return state if cmd[3:5] == [b"_serve", state["instance"].encode()] else None


def deploy(args):
    if not 1 <= args.port <= 65535:
        raise ValueError("Use port 1..65535")
    if running():
        raise ValueError(
            "Already running. Use lazyexper status or lazyexper stop first."
        )
    if args.lan:
        from server.connection import lan_address

        lan_address(args.lan)
        if args.public_url:
            raise ValueError("--lan and --public-url are mutually exclusive")
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((args.lan or "127.0.0.1", args.port))
    directory = args.data_dir.resolve()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    params = [
        "--db",
        str(directory / "server.sqlite"),
        "serve",
        "--port",
        str(args.port),
    ]
    from server.connection import endpoint, key_at

    if args.archive_max_mib < 0 or (args.archive_max_mib and not args.archive):
        raise ValueError("Use --archive with a non-negative quota")
    if args.archive:
        params.extend(["--archive", "--archive-max-mib", str(args.archive_max_mib)])
    if args.public_url:
        params.extend(["--public-url", endpoint(args.public_url, remote=True)])
    cert = None
    if args.lan:
        from server.connection import certificate
        from server.lan import prepare

        prepare(directory, args.lan)
        cert = certificate(directory, args.lan)
        params.extend(["--lan", args.lan])
    auth = directory / "api.key"
    key = key_at(auth) if args.public_url or auth.exists() else None
    python = runtime()
    token = os.urandom(16).hex()
    url = (
        f"https://{args.lan}:{args.port}"
        if args.lan
        else f"http://127.0.0.1:{args.port}"
    )
    cmd = [python, "-I", ROOT / "app_cli.py", "_serve", token, *params]
    env = {**os.environ, "LAZYEXPER_CONTAINER": "0"}
    with LOG.open("wb") as out:
        proc = subprocess.Popen(
            cmd,
            env=env,
            start_new_session=args.detach,
            stdin=subprocess.DEVNULL,
            stdout=out if args.detach else None,
            stderr=subprocess.STDOUT if args.detach else None,
        )
    try:
        from urllib.request import Request

        from server.connection import transport

        opener = transport(cert, local=True)
        health = Request(
            url + "/api/storage",
            headers={"Authorization": "Bearer " + key} if key else {},
        )
        for _ in range(200):
            if proc.poll() is not None:
                raise ValueError(
                    f"Startup failed. Check {LOG}" if args.detach else "Startup failed"
                )
            try:
                with opener.open(health, timeout=0.5) as response:
                    if "memories" in json.load(response):
                        break
            except OSError:
                pass
            time.sleep(0.1)
        else:
            raise ValueError("Startup timeout")
        save(
            STATE,
            {
                "pid": proc.pid,
                "url": url,
                "instance": token,
                "data_dir": str(directory),
                "public_url": args.public_url,
                "lan": args.lan,
                "auth": bool(key),
            },
        )
        print(f"lazyExper  {args.public_url or url}", flush=True)
    except BaseException:
        proc.terminate()
        proc.wait()
        raise
    return proc


def main(argv):
    os.umask(0o077)
    cmd = argv[0] if argv else "--help"
    client_only = not (ROOT / "server/app.py").exists()
    if cmd in ("--help", "-h", "help"):
        for line in HELP.splitlines():
            if client_only and line.startswith(
                tuple(
                    "  lazyexper " + name + " "
                    for name in (
                        "init",
                        "pair",
                        "rotate-key",
                        "deploy",
                        "stop",
                        "backup",
                    )
                )
            ):
                continue
            print(line)
        return
    if client_only and cmd in (
        "init",
        "rotate-key",
        "pair",
        "deploy",
        "stop",
        "backup",
        "restore",
    ):
        raise ValueError("Use the standalone server kit for administration.")
    if cmd in ("login", "logout", "init", "rotate-key"):
        from server.connection import manage

        return manage(argv)
    if cmd == "pair":
        from server.connection import certificate, fingerprint, key_at

        state = running()
        if not state or not state.get("lan"):
            raise ValueError("Start this server with deploy --lan IP first")
        directory = Path(state["data_dir"])
        host = state["lan"]
        port = state["url"].rsplit(":", 1)[1]
        digest = fingerprint(certificate(directory, host))
        key = key_at(directory / "api.key")
        print(f"lx1:{host}:{port}:{digest}:{key}")
        return
    if cmd == "capture":
        import sqlite3
        from contextlib import closing

        path = DATA / "outbox.sqlite"
        result = {"pending": 0, "bytes": 0, "dropped": 0}
        if path.is_file():
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
                db.row_factory = sqlite3.Row
                result = dict(
                    db.execute(
                        "SELECT bytes,dropped,(SELECT count(*) FROM pending) AS pending FROM counters"
                    ).fetchone()
                )
        print(json.dumps(result))
        return
    if cmd in ("--version", "-V"):
        print(VERSION)
        return
    from server.connection import PROFILE, credentials, probe

    state = running()
    configured = bool(os.getenv("LAZYEXPER_SERVER") or PROFILE.exists())
    if state and not configured:
        os.environ["LAZYEXPER_SERVER"] = state["url"]
        if state.get("lan"):
            from server.connection import certificate

            os.environ["LAZYEXPER_LAN_CERT"] = certificate(
                Path(state["data_dir"]), state["lan"]
            )
        if state.get("auth"):
            from server.connection import key_at

            os.environ["LAZYEXPER_TOKEN"] = key_at(Path(state["data_dir"]) / "api.key")
    if cmd == "status" and (configured or client_only):
        base, key, cert = credentials()
        probe(base, key, cert)
        print(json.dumps({"running": True, "url": base, "mode": "client"}))
        return
    if cmd in (
        "projects",
        "show",
        "create",
        "update",
        "log",
        "report",
        "inbox",
        "archive",
        "research",
        "threads",
        "review",
        "remember",
        "recall",
        "job",
        "usage",
    ) or (cmd == "stats" and (configured or state or client_only)):
        from server import client

        parser = argparse.ArgumentParser(prog="lazyexper")
        sub = parser.add_subparsers(dest="command", required=True)
        client.register(sub)
        sub.add_parser("stats")
        args = parser.parse_args(argv)
        try:
            result = client.call(args)
        except (OSError, ValueError):
            result = {"ok": False, "error": "Check the server, TLS and login"}
        print(json.dumps(result, ensure_ascii=False))
        return int(not result["ok"])
    if not (ROOT / "server/app.py").exists():
        raise ValueError("Server administration requires the standalone server kit")
    if cmd in ("backup", "restore", "stats", "_serve"):
        from server.__main__ import main as server

        if cmd == "_serve":
            return server(argv[2:])
        if configured and "--data-dir" not in argv:
            raise ValueError(
                "Backup and restore are server-local. Specify --data-dir DIR there."
            )
        parser = argparse.ArgumentParser(prog="lazyexper " + cmd, add_help=False)
        parser.add_argument(
            "--data-dir",
            type=Path,
            default=Path(state["data_dir"]) if state and "data_dir" in state else DATA,
        )
        opts, remaining = parser.parse_known_args(argv[1:])
        return server(
            ["--db", str(opts.data_dir / "server.sqlite"), cmd, *remaining], "lazyexper"
        )
    if cmd not in ("deploy", "status", "stop"):
        raise ValueError("Unknown command. See lazyexper --help")
    parser = argparse.ArgumentParser(prog="lazyexper " + cmd)
    if cmd == "deploy":
        parser.add_argument("--data-dir", type=Path, default=DATA)
        parser.add_argument(
            "--public-url", help="External HTTPS origin served by a local reverse proxy"
        )
        parser.add_argument(
            "--lan", help="Serve authenticated HTTPS directly on a private IPv4 address"
        )
        parser.add_argument("--archive", action="store_true")
        parser.add_argument("--archive-max-mib", type=int, default=0)
        parser.add_argument("--port", type=int, default=7380)
        parser.add_argument("-d", "--detach", action="store_true")
    args = parser.parse_args(argv[1:])
    DATA.mkdir(parents=True, exist_ok=True)
    with (DATA / "service.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if cmd == "status":
            state = running()
            print(
                json.dumps(
                    {
                        "running": bool(state),
                        "url": state and state["url"],
                        "pid": state and state["pid"],
                    }
                )
            )
            return
        if cmd == "stop":
            state = running()
            if state:
                fd = os.pidfd_open(state["pid"])
                try:
                    if running() == state:
                        signal.pidfd_send_signal(fd, signal.SIGTERM)
                finally:
                    os.close(fd)
                for _ in range(150):
                    if not running():
                        break
                    time.sleep(0.1)
                else:
                    raise ValueError(
                        "Service is shutting down. Check lazyexper status."
                    )
            STATE.unlink(missing_ok=True)
            print("Stopped")
            return
        proc = deploy(args)
    if not args.detach:
        try:
            return proc.wait()
        except KeyboardInterrupt:
            return proc.wait()


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(f"lazyexper: {exc}")
