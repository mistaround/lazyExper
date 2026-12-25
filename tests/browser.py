"""Run after npm run build. Only synthetic demo data is used."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
import json

from playwright.sync_api import sync_playwright


def exercise(page):
    nodes = page.locator(".lx-node")
    nodes.first.wait_for()
    assert nodes.count() == 4
    page.get_by_role("button", name="缩小").click()
    assert page.get_by_role("button", name="重置缩放").inner_text() == "80%"
    page.get_by_role("button", name="重置缩放").click()
    # Drag a node without selecting it, then re-center even on a small graph.
    box = nodes.nth(2).bounding_box()
    x, y = box["x"] + 20, box["y"] + 20
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 67, y + 45, steps=5)
    page.mouse.up()
    moved = nodes.nth(2).bounding_box()
    assert abs(moved["x"] - box["x"] - 67) < 2
    assert abs(moved["y"] - box["y"] - 45) < 2
    assert nodes.nth(3).get_attribute("aria-pressed") == "true"
    page.locator(".lx-center").click()
    assert abs(nodes.nth(2).bounding_box()["x"] - box["x"]) < 2
    canvas = page.locator(".lx-scroll").bounding_box()
    page.mouse.move(canvas["x"] + 20, canvas["y"] + 20)
    page.mouse.down()
    page.mouse.move(canvas["x"] + 100, canvas["y"] + 50, steps=5)
    page.mouse.up()
    assert abs(nodes.nth(2).bounding_box()["x"] - box["x"] - 80) < 2
    page.locator(".lx-center").click()
    assert page.locator(".lx-stage svg path").count() == 3
    nodes.nth(2).click()
    details = page.locator(".lx aside")
    assert "E1 → E3" in details.inner_text()
    nodes.nth(3).click()
    page.locator(".lx input").check()
    assert page.locator(".lx-stage svg path").count() == 4
    for text in ["E1 → E2 → E4", "augment", "false → true", "权重来源 · E3"]:
        assert text in details.inner_text()
    assert "lr" not in details.inner_text()
    page.locator(".lx input").uncheck()
    assert "E1 → E2 → E4" in details.inner_text()

    endpoint = "**/lazyexper/tree.json"
    refresh = page.locator(".lx header button")
    data = json.loads(Path("examples/tree.json").read_text())
    data["data"]["nodes"][1]["name"] = "<b>updated</b>"
    page.route(endpoint, lambda route: route.fulfill(json=data))
    refresh.click()
    page.get_by_text("<b>updated</b>", exact=True).wait_for()
    page.unroute(endpoint)
    page.route(endpoint, lambda route: route.fulfill(body="{"))
    refresh.click()
    page.locator(".lx [role=alert]").wait_for()
    page.unroute(endpoint)
    refresh.click()
    nodes.first.wait_for()
    assert nodes.count() == 4


def workflow(page):
    panel = page.locator(".lx")
    def click(label):
        panel.get_by_role("button", name=label, exact=True).click()

    panel.locator(".lx-node").nth(3).click()
    panel.locator("select").select_option("E1")
    assert "0.001 → 0.0005" in panel.locator("aside").inner_text()
    click("运行")
    assert "E4-R1" in panel.inner_text() and "E4-R2" in panel.inner_text()
    click("消融")
    field = panel.locator("input[type=text]")
    field.fill("0.001,0.001")
    panel.get_by_role("alert").wait_for()
    field.fill("0.0001, 0.00005, 0.00001")
    click("创建 3 个实验")
    assert panel.locator(".lx-node").count() == 7
    assert "E1 → E2 → E4 → E5" in panel.inner_text()
    click("运行")
    click("模拟失败")
    click("模拟重试")
    assert "E5-R1" in panel.inner_text() and "E5-R2" in panel.inner_text()
    click("报告")
    panel.locator("textarea").fill("复测完成，待验证")
    click("生成报告")
    assert "复测完成" in panel.locator("pre").inner_text()
    with page.expect_download() as download:
        panel.get_by_text("下载 Markdown").click()
    assert "E5-R2" in download.value.path().read_text()


if __name__ == "__main__":
    handler = partial(SimpleHTTPRequestHandler, directory="dist")
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as http, sync_playwright() as pw:
        Thread(target=http.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
        page = browser.new_page()
        page.goto(f"http://127.0.0.1:{http.server_port}")
        exercise(page)
        workflow(page)
        browser.close()
        http.shutdown()
        print("Browser checks passed")
