import tempfile
import unittest
import subprocess
from pathlib import Path
from examples.simulate import scenario, call


class Lifecycle(unittest.TestCase):
    def test_lifecycle(self):
        with tempfile.TemporaryDirectory() as root:
            repo = Path(root) / "demo"
            repo.mkdir()
            data = scenario(repo)
            self.assertEqual(len(data["nodes"]), 4)
            e4 = data["nodes"][-1]
            self.assertEqual([run["exit_code"] for run in e4["runs"]], [1, 0])
            self.assertTrue(Path(e4["runs"][1]["artifact"]).exists())
            self.assertIn("E4-R2", e4["reports"][0])
            self.assertEqual(call(repo, "diff", "E2", "E4")["changes"], {"augment": [False, True]})
            self.assertEqual(call(repo, "compare", "E2", "E4")["latest"][0]["accuracy"], 0.9)
            self.assertEqual(call(repo, "report", "E4")["version"], 2)
            call(repo, "fork", "E99", "--set", "lr=1", fails=True)
            call(repo, "fork", "E1", "--set", "lr=-1", fails=True)
            (repo / "train.json").write_text("{}")
            call(repo, "create", "--name", "dirty", "--config", "train.json", fails=True)
            subprocess.run(["git", "-c", "user.name=Demo", "-c", "user.email=a@example.invalid",
                            "commit", "-qam", "advance"], cwd=repo, check=True)
            output = Path(root) / "trees"
            args = ["fork", "E1", "--set", "lr=0.0001", "--set", "lr=0.00005",
                    "--set", "lr=0.00001", "--worktree", str(output)]
            self.assertEqual(len(call(repo, *args, "--dry-run")["preview"]), 3)
            self.assertFalse(output.exists())
            (output / "E6").mkdir(parents=True)
            call(repo, *args, fails=True)
            self.assertFalse((output / "E5").exists())
            (output / "E6").rmdir()
            args += ["--request-id", "trial"]
            batch = call(repo, *args)
            self.assertEqual(batch, call(repo, *args))
            call(repo, *args, "--name", "other", fails=True)
            for node in batch["created"]:
                worktree = Path(node["worktree"])
                self.assertIn("0.001", (worktree / "train.json").read_text())
                self.assertEqual(call(worktree, "tree")["project_id"], data["project_id"])
                self.assertEqual(node["runs"], [])
            self.assertEqual(len(call(repo, "tree")["nodes"]), 7)
