import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from examples.simulate import call, CLI


class AgentWorkflow(unittest.TestCase):
    def test_record_and_recall(self):
        with TemporaryDirectory() as tmp:
            repo = Path(tmp)

            def cli(*args, **kwargs):
                return call(repo, *args, **kwargs)

            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=t@example.org",
                            "commit", "--allow-empty", "-qm", "base"], cwd=repo, check=True)
            self.assertFalse(cli("summary")["initialized"])
            self.assertFalse((repo / ".git/lazyexper").exists())
            cli("init")
            cli("create", "--name", "基线", "--config-path", "unread.yaml")
            args = ("fork", "E1", "--change", "学习率减半", "--request-id", "abc")
            self.assertEqual(cli(*args), cli(*args))
            cli("update", "E2", "--swanlab-url", "javascript:alert(1)", fails=True)
            cli("update", "E2", "--capture-git", "--status", "running",
                "--training-command", "python train.py", "--swanlab-url", "https://swanlab.cn/test")
            cli("log", "E2", "高光改善")
            cli("attach", "E2", "/mnt/results")
            cli("conclude", "E2", "待复核", "--verdict", "unclear")
            self.assertIn("python train.py", cli("report", "E2")["markdown"])
            r = subprocess.run([sys.executable, CLI, "report", "E2", "--file", "-"],
                               cwd=repo, input="# 复查报告", text=True, capture_output=True, check=True)
            self.assertEqual(json.loads(r.stdout)["data"]["version"], 2)
            ctx = cli("context", "E2")
            self.assertEqual(ctx["latest_report"], "# 复查报告")
            self.assertEqual([n["id"] for n in ctx["path"]], ["E1", "E2"])
            self.assertEqual(ctx["references"], ["/mnt/results"])
            self.assertEqual(cli("search", "高光")[0]["status"], "running")
            self.assertNotIn("复查报告", str(cli("summary")))
            self.assertNotIn("config", cli("detail", "E2"))
            cli("archive", "E2")
            self.assertEqual(cli("search", "复查"), [])
            self.assertEqual(len(cli("search", "复查", "--all")), 1)
            cli("archive", "E2", "--restore")
            self.assertEqual(len(cli("search", "复查")), 1)
