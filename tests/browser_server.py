"""Integration: run PYTHONPATH=.:tests python tests/browser_server.py after npm run build."""

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from playwright.sync_api import sync_playwright
from test_fleet import call, pair


def exercise(page, url, stop, start, repo):
    page.goto(url)
    page.locator(".lx-node").nth(2).wait_for()
    page.locator(".lx-node").filter(has_text="降低学习率").click()
    panel = page.locator(".lx aside")
    panel.get_by_text("检查高光边缘", exact=True).wait_for()
    assert "alpha/E1 → beta/E2" in panel.inner_text()
    call(repo, "log", "E2", "第六轮复核通过")
    call(
        repo,
        "conclude",
        "E2",
        "高光边缘改善，等待更多样本复核",
        "--verdict",
        "positive",
    )
    call(repo, "report", "E2")
    panel.get_by_text("高光边缘改善，等待更多样本复核", exact=True).wait_for()
    page.get_by_label("全文检索").fill("第六轮复核")
    page.locator(".hits button").first.click()
    page.get_by_label("全文检索").fill("")
    page.get_by_label("全文检索").blur()
    page.locator(".hits button").wait_for(state="detached")

    def cli(*args, text=""):
        result = subprocess.run(
            [sys.executable, "-m", "server", *args],
            input=text,
            capture_output=True,
            text=True,
            env={**os.environ, "LAZYEXPER_SERVER": url},
            check=True,
        )
        return json.loads(result.stdout)["data"]

    for kind, text in [
        ("evaluation", "高光区域的纹理更自然，部分样本仍然偏灰。"),
        ("hypothesis", "边缘发灰可能与感知损失的权重有关，目前没有单变量对照。"),
        ("next_step", "固定学习率，对 LPIPS 权重做三组消融。"),
    ]:
        job = cli(
            "remember",
            "--project",
            "PDM",
            "--experiment",
            "beta/E2",
            "--kind",
            kind,
            "--request-id",
            kind,
            "--async",
            text=text,
        )
        for _ in range(20):
            done = cli("job", job["job"])
            if done["state"] == "done":
                break
            time.sleep(0.1)
        assert done["state"] == "done"
    assert (
        cli("recall", "--project", "PDM", text="单变量对照")["evidence"][0][
            "experiment"
        ]
        == "beta/E2"
    )
    page.locator("footer").get_by_text("3 条记忆", exact=False).wait_for()
    page.locator(".lx header button").click()
    panel.get_by_role("button", name="记忆", exact=True).click()
    panel.get_by_text("待验证假设", exact=True).wait_for()
    if os.getenv("LX_SCREENSHOT"):
        page.screenshot(path=os.environ["LX_SCREENSHOT"])
    stop("beta")
    page.locator('[data-state="saved"]').filter(has_text="beta").wait_for()
    with urlopen(url + "/api/context?experiment=beta/E2") as response:
        context = json.load(response)
        assert [n["id"] for n in context["path"]] == ["alpha/E1", "beta/E2"]
        assert len(context["memories"]) == 3
        assert "高光边缘改善" in context["latest_report"]
    page.reload()
    page.locator(".lx-node").filter(has_text="降低学习率").click()
    panel.get_by_role("button", name="报告", exact=True).click()
    panel.get_by_text("报告 v1").wait_for()
    assert "高光边缘改善" in panel.inner_text()
    start("beta")
    page.locator('[data-state="online"]').filter(has_text="beta").wait_for()


if __name__ == "__main__":
    with TemporaryDirectory() as tmp, pair(Path(tmp)) as (fleet, stop, start):
        fleet(
            "fork",
            "alpha/E1",
            "--to",
            "beta",
            "--name",
            "降低学习率",
            "--change",
            "学习率减半",
            "--request-id",
            "trial",
            "--apply",
        )
        repo = Path(tmp) / "beta/repo demo"
        call(
            repo,
            "update",
            "E2",
            "--motivation",
            "检查高光边缘",
            "--status",
            "completed",
            "--training-command",
            "python train.py",
            "--tracking-url",
            "http://localhost:6006/",
        )
        call(
            repo,
            "fork",
            "E2",
            "--change",
            "LPIPS 权重 0.1",
            "--name",
            "感知损失",
            "--status",
            "running",
        )
        call(
            repo,
            "fork",
            "E2",
            "--change",
            "关闭随机裁剪",
            "--name",
            "数据增强",
            "--status",
            "queued",
        )
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = str(sock.getsockname()[1])
        url = "http://127.0.0.1:" + port
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "server",
                "--db",
                tmp + "/db",
                "serve",
                "--config",
                tmp + "/fleet.json",
                "--port",
                port,
                "--interval",
                "2",
            ]
        )
        try:
            for _ in range(80):
                try:
                    with urlopen(url, timeout=2):
                        break
                except OSError:
                    time.sleep(0.1)
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                page.set_default_timeout(12000)
                page.on("pageerror", lambda exc: print(str(exc)[:200]))
                exercise(page, url, stop, start, repo)
                browser.close()
                print("Server browser checks passed")
        finally:
            proc.terminate()
            proc.wait(20)
