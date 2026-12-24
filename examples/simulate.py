"""Build portable demo data by exercising the real CLI in a disposable repo."""
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

CLI = Path(__file__).resolve().parents[1] / "lazyexper.py"


def call(cwd, *args, fails=False):
    p = subprocess.run([sys.executable, CLI, *args, "--json"], cwd=cwd,
                       text=True, capture_output=True)
    if bool(p.returncode) != fails:
        raise RuntimeError(p.stdout + p.stderr)
    response = json.loads(p.stdout)
    assert response["ok"] != fails
    return response["data"]


def scenario(repo):
    def cli(*args, **kwargs):
        return call(repo, *args, **kwargs)

    def git(*args):
        subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)

    git("init", "-q")
    (repo / "train.json").write_text('{"lr":0.001,"augment":false}')
    git("add", "train.json")
    git("-c", "user.name=Demo", "-c", "user.email=demo@example.invalid",
        "commit", "-qm", "baseline")
    cli("init")
    cli("create", "--name", "Baseline", "--config", "train.json")
    cli("fork", "E1", "--set", "lr=0.0005", "--name", "降低学习率")
    cli("fork", "E1", "--set", "lr=0.002", "--name", "提高学习率")
    cli("fork", "E2", "--set", "augment=true", "--name", "数据增强", "--weights", "E3")
    for key in ("E1", "E2", "E3", "E4"):
        if key == "E4":
            cli("run", key, "--fail", fails=True)
            cli("log", key, "检查输入数据后重试")
        cli("run", key)
    cli("attach", "E4", "https://swanlab.example.invalid/demo/E4")
    cli("conclude", "E4", "模拟准确率比 E2 高 1.5 个百分点，真实收益待验证。")
    cli("report", "E4")
    return cli("tree")


if __name__ == "__main__":
    with TemporaryDirectory() as name:
        data = scenario(Path(name))
        data["project_id"] = "demo"
        for node in data["nodes"]:
            for run in node["runs"]:
                run["artifact"] = Path(run["artifact"]).name if "artifact" in run else None
        print(json.dumps(dict(schema_version=1, ok=True, data=data, error=None),
                         ensure_ascii=False, indent=2))
