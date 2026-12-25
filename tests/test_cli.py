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


class HistoryImport(unittest.TestCase):
    def test_import_is_idempotent_and_keeps_manual_nodes(self):
        import json

        with tempfile.TemporaryDirectory() as root:
            repo = Path(root) / "demo"
            repo.mkdir()
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            subprocess.run(["git", "-c", "user.name=Demo", "-c", "user.email=a@example.invalid",
                            "commit", "--allow-empty", "-qm", "base"], cwd=repo, check=True)
            from examples.simulate import call as run
            run(repo, "init")
            manual = run(repo, "create", "--name", "manual")
            payload = {"schema_version": 1, "nodes": [
                {"source_id": "s7", "name": "S7", "config_path": "cfg/s7.yaml", "status": "completed"},
                {"source_id": "mix", "name": "Mixed", "parent_id": "s7", "changes": ["baseline"],
                 "status": "running", "swanlab_url": "http://127.0.0.1:8000/run"},
                {"source_id": "remote", "name": "Remote",
                 "origin": {"uuid": "a" * 32, "project_id": "b" * 32, "id": "E1", "commit": "c" * 40},
                 "commit": "c" * 40, "status": "completed"},
            ]}
            # call() has no stdin; invoke the adapter CLI directly for the payload.
            import subprocess as sp, sys
            adapter_cli = Path(__file__).resolve().parents[1] / "adapters/dsh/lazyexper.py"
            p = sp.run([sys.executable, str(adapter_cli),
                        "import-history", "--json"], cwd=repo, input=json.dumps(payload),
                       text=True, capture_output=True, check=True)
            data = json.loads(p.stdout)["data"]["imported"]
            ids = {row["source_id"]: row["id"] for row in data}
            tree = run(repo, "tree")
            self.assertEqual(len(tree["nodes"]), 4)
            self.assertEqual(tree["nodes"][0]["id"], manual["created"][0]["id"])
            mix = next(n for n in tree["nodes"] if n["name"] == "Mixed")
            self.assertEqual(mix["parent_id"], ids["s7"])
            self.assertEqual(mix["status"], "running")
            p2 = sp.run([sys.executable, str(adapter_cli),
                         "import-history", "--json"], cwd=repo, input=json.dumps(payload),
                        text=True, capture_output=True, check=True)
            self.assertEqual({r["source_id"]: r["id"] for r in json.loads(p2.stdout)["data"]["imported"]}, ids)
