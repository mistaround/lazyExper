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
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
HOME = Path.home()
DATA = HOME / ".local/share/lazyexper"
STATE = DATA / "service.json"
LOG = DATA / "service.log"
VERSION = "0.5.0-alpha.1"
HELP = """lazyExper · 本地研究记忆

  lazyexper deploy [--port 7380] [-d]     启动工作台，-d 后台运行
  lazyexper status | stop                  查看或停止服务
  lazyexper capture | inbox                采集队列状态与最近会话片段
  lazyexper projects                       列出工程
  lazyexper create --project P --name X    登记实验，可用 --parent E1
  lazyexper update --project P E1          更新元数据或结论
  lazyexper log | report                   从标准输入保存进展或 Markdown 报告
  lazyexper show --project P E1            查看实验、父链和笔记
  lazyexper remember | recall | job | usage 研究笔记和检索
  lazyexper backup FILE | restore FILE | stats  本机数据管理

无须 Git、SSH 或登录。仅记录提交的信息，不执行训练命令。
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
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", args.port))
    params = ["serve", "--port", str(args.port)]
    python = runtime()
    token = os.urandom(16).hex()
    url = f"http://127.0.0.1:{args.port}"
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
        opener = build_opener(ProxyHandler({}))
        for _ in range(200):
            if proc.poll() is not None:
                raise ValueError(
                    f"Startup failed. Check {LOG}" if args.detach else "Startup failed"
                )
            try:
                with opener.open(url + "/api/storage", timeout=0.5) as response:
                    if "memories" in json.load(response):
                        break
            except OSError:
                pass
            time.sleep(0.1)
        else:
            raise ValueError("Startup timeout")
        save(STATE, {"pid": proc.pid, "url": url, "instance": token})
        print(f"lazyExper  {url}\nDSH: export LAZYEXPER_SERVER={url}", flush=True)
    except BaseException:
        proc.terminate()
        proc.wait()
        raise
    return proc


def main(argv):
    os.umask(0o077)
    cmd = argv[0] if argv else "--help"
    if cmd in ("--help", "-h", "help"):
        print(HELP)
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
    if cmd in (
        "inbox",
        "projects",
        "create",
        "update",
        "report",
        "log",
        "show",
        "remember",
        "recall",
        "usage",
        "job",
        "backup",
        "restore",
        "stats",
        "_serve",
    ):
        from server.__main__ import main as server

        if cmd == "_serve":
            return server(argv[2:])
        state = running()
        if state:
            os.environ.setdefault("LAZYEXPER_SERVER", state["url"])
        return server(argv, "lazyexper")
    if cmd not in ("deploy", "status", "stop"):
        raise ValueError("Unknown command. See lazyexper --help")
    parser = argparse.ArgumentParser(prog="lazyexper " + cmd)
    if cmd == "deploy":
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
