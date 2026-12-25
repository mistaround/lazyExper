"""Exercise two loopback OpenSSH servers with independent repositories."""
from contextlib import contextmanager, ExitStack
import gzip
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest

from adapters.dsh.fleet import Cache
from examples.simulate import call, CLI

FLEET = CLI.parent / "adapters/dsh/fleet.py"


def run(*args, cwd=None):
    subprocess.run(args, cwd=cwd, check=True, capture_output=True)


@contextmanager
def pair(base):
    with ExitStack() as stack:
        client = base / "client"
        run("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", client)
        settings = {"project": "PDM", "hosts": {}, "ssh_config": str(base / "ssh_config")}
        servers = {}
        for host in ("alpha", "beta"):
            home = base / host
            home.mkdir()
            repo = home / "repo demo"
            cli = home / CLI.name
            shutil.copyfile(CLI, cli)
            if host == "alpha":
                run("git", "init", "-q", repo)
                (repo / "cfg.json").write_text('{"lr":0.001,"dataset":"hidden-value"}')
                run("git", "add", "cfg.json", cwd=repo)
                run("git", "-c", "user.name=test", "-c", "user.email=t@example.invalid",
                    "commit", "-qm", "seed", cwd=repo)
            else:
                run("git", "clone", "--no-local", base / "alpha/repo demo", repo)
            call(repo, "init")
            call(repo, "create", "--name", "Baseline "+host, "--config", "cfg.json")
            call(repo, "log", "E1", "do-not-cache")
            settings["hosts"][host] = dict(repo=str(repo), cli=str(cli))
            key = home / "host"
            run("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", key)
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            with (base / "known").open("a") as f:
                f.write(f"[127.0.0.1]:{port} " + key.with_suffix(".pub").read_text())
            with (base / "ssh_config").open("a") as f:
                f.write(f"Host {host}\n HostName 127.0.0.1\n Port {port}\n"
                        f" IdentityFile {client}\n IdentitiesOnly yes\n UserKnownHostsFile {base}/known\n")
            servers[host] = [None, [shutil.which("sshd"), "-D", "-f", "/dev/null",
                 "-p", str(port), "-h", key, "-oListenAddress=127.0.0.1",
                 "-oAuthorizedKeysFile="+str(client)+".pub", "-oStrictModes=no",
                 "-oAuthenticationMethods=publickey", "-oDisableForwarding=yes",
                 "-oPidFile="+str(home / "pid")]]

        def stop(host):
            p = servers[host][0]
            if p and p.poll() is None:
                p.terminate()
                p.wait(timeout=5)

        def start(host):
            proc = subprocess.Popen(servers[host][1])
            servers[host][0] = proc
            stack.callback(stop, host)
            time.sleep(.2)
            assert proc.poll() is None

        for host in servers:
            start(host)
        config = base / "fleet.json"
        config.write_text(json.dumps(settings))

        def fleet(*args, fails=False):
            p = subprocess.run([sys.executable, FLEET, "--config", config, *args],
                               env={**os.environ, "HOME": str(base)}, capture_output=True, text=True)
            assert bool(p.returncode) == fails, p.stderr + p.stdout
            return json.loads(p.stdout)["data"]
        yield fleet, stop, start


class FleetTests(unittest.TestCase):
    def test_quota(self):
        with TemporaryDirectory() as tmp:
            cache = Cache({}, Path(tmp))
            data = dict(project_id=os.urandom(16).hex(), fetched=int(time.time()), nodes=[
                dict(id=f"E{i}", name=f"test {i}", config={"lr":0.001, "augment":False},
                     uuid=os.urandom(16).hex(), parent_id="E1" if i>1 else None,
                     commit=os.urandom(20).hex(), weights=None, origin=None,
                     runs=[{"status":"success","accuracy":0.9}])
                for i in range(1,10001)])
            cache.access("a"*64, data)
            size = cache.access()["bytes"]
            print("10000 synthetic rows, compressed bytes:", size)
            self.assertLess(size, 100000000)
            self.assertEqual(cache.access("a"*64), data)
            cache.limit = size
            cache.access("b"*64, data)
            self.assertIsNone(cache.access("a"*64))
            cache.ttl = 0
            self.assertIsNone(cache.access("b"*64))
            cache.ttl = 60
            cache.limit = 5
            cache.access("c"*64, data)
            self.assertEqual(cache.access()["bytes"], 0)

    @unittest.skipUnless(shutil.which("sshd"), "requires OpenSSH server")
    def test_real_ssh(self):
        with TemporaryDirectory() as tmp, pair(Path(tmp)) as (fleet, stop, start):
            args = ["fork", "alpha/E1", "--to", "beta", "--set", "lr=0.0005",
                    "--request-id", "test"]
            self.assertEqual(len(fleet(*args)["preview"]), 1)
            self.assertEqual(len(fleet("tree")["nodes"]), 2)
            result = fleet(*args, "--apply")
            self.assertEqual(fleet(*args, "--apply"), result)
            tree = fleet("tree")
            self.assertEqual(len(tree["nodes"]), 3)
            self.assertEqual(tree["nodes"][-1]["parent_id"], "alpha/E1")
            self.assertEqual(tree["nodes"][-1]["id"], "beta/E2")
            self.assertNotIn("hidden-value", json.dumps(tree))
            self.assertIn("hidden-value", json.dumps(fleet("show", "beta/E2")))
            self.assertNotIn("do-not-cache", json.dumps(tree))
            for f in Path(tmp).rglob("*.json.gz"):
                self.assertNotIn(b"hidden-value", gzip.decompress(f.read_bytes()))
            alpha = Path(tmp) / "alpha/repo demo"
            run("git", "-c","user.name=test", "-c","user.email=t@example.invalid",
                "commit","--allow-empty","-qm","not on beta",cwd=alpha)
            call(alpha,"create","--name","new","--config","cfg.json")
            fleet("fork","alpha/E2","--to","beta","--set","lr=0.001",
                  "--request-id","missing","--apply",fails=True)
            self.assertEqual(len(call(Path(tmp)/"beta/repo demo","tree")["nodes"]),2)
            detail = fleet("detail", "beta/E2")
            self.assertNotIn("config", detail)
            self.assertEqual(fleet("context", "beta/E2")["path"][0]["origin"]["id"], "E1")
            preview = fleet("fork", "alpha/E1", "--to", "beta", "--name", "试验",
                            "--change", "学习率减半", "--request-id", "logical")
            self.assertEqual(preview["preview"][0]["changes"], ["学习率减半"])
            stop("alpha")
            self.assertEqual(fleet("tree")["hosts"]["alpha"]["state"], "cached")
            fleet(*args, "--apply", fails=True)
            self.assertEqual(fleet("clear")["bytes"], 0)
            partial = fleet("tree")
            self.assertTrue(partial["nodes"][-1]["missing_parent"])
            start("alpha")
            self.assertEqual(fleet("tree")["hosts"]["alpha"]["state"], "online")
