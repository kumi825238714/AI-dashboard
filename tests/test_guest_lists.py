"""Exercise the published JS in a real browser, with a local disposable snapshot."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]
CHROME = (os.getenv("CHROME_BIN") or shutil.which("chromium") or shutil.which("google-chrome")
          or "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@unittest.skipUnless(Path(CHROME).is_file(), "需要 Chrome 或 Chromium")
class GuestListsTest(unittest.TestCase):
    def test_filters_pages_and_refresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            index = (ROOT / "public_web/index.html").read_text()
            index = index.replace('<script defer src="./public.js"></script>',
                                  '<script src="./fixture.js"></script><script defer src="./public.js"></script>')
            (folder / "index.html").write_text(index)
            shutil.copyfile(ROOT / "public_web/public.js", folder / "public.js")
            shutil.copyfile(ROOT / "web/style.css", folder / "style.css")
            (folder / "fixture.js").write_text(FIXTURE)
            def handler(*args, **kwargs):
                return QuietHandler(*args, directory=tmp, **kwargs)
            with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
                threading.Thread(target=server.serve_forever, daemon=True).start()
                try:
                    result = subprocess.run([CHROME, "--headless", "--disable-gpu", "--disable-background-networking",
                                             "--no-first-run", f"--user-data-dir={tmp}/profile",
                                             "--window-size=400,800", "--virtual-time-budget=3000", "--dump-dom",
                                             f"http://127.0.0.1:{server.server_port}/#news"],
                                            capture_output=True, text=True, timeout=30, check=True)
                finally:
                    server.shutdown()
            self.assertIn('data-result="passed"', result.stdout, result.stdout[-3000:])


FIXTURE = """
const record = (i, type, topic) => ({
  title: "记录 " + i, url: "https://example.test/" + i, source_type: type,
  categories: topic ? [{category: topic}] : [], matched_terms: [], category: i === 0 ? "A" : "B"
});
const snapshot = {
  sources: [], items: [], keywords: [], generated_at: 1,
  news: Array.from({length: 51}, (_, i) =>
    record(i, i < 26 ? "official_news" : i === 50 ? "government_news" : "social_content",
      i === 50 ? "" : "应用技能")),
  hotspots: Array.from({length: 26}, (_, i) => record(i))
};
window.fetch = async () => ({ok: true, json: async () => snapshot});
window.addEventListener("load", async () => {
  const view = document.querySelector("#view");
  const rows = () => [...view.querySelectorAll("tbody tr")];
  const button = name => [...view.querySelectorAll("button")].find(node => node.textContent === name);
  const check = (condition, label) => { if (!condition) throw Error(label); };
  try {
    check(rows().length === 25 && button("上一页").disabled, "第一页");
    button("下一页").click();
    check(rows().length === 25 && rows()[0].innerText.includes("记录 25"), "第二页");
    button("下一页").click();
    check(rows().length === 1 && button("下一页").disabled, "最后一页");
    button("模型官方动态").click();
    check(rows().length === 25 && button("上一页").disabled, "类型重置页码");
    button("下一页").click();
    check(rows().length === 1 && rows()[0].innerText.includes("记录 25"), "过滤后的最后一页");
    snapshot.news.splice(0, 20);
    snapshot.generated_at += 1;
    window.fetch = async () => ({ok: true, json: async () => ({...snapshot, generated_at: 3})});
    await refresh();
    check(rows().length === 6 && button("上一页").disabled && button("下一页").disabled, "刷新后页码收缩");
    button("政府资讯").click();
    check(rows().length === 1, "政府筛选");
    const topic = view.querySelector("select");
    topic.value = "应用技能";
    topic.dispatchEvent(new Event("change"));
    check(rows().length === 0 && view.querySelector(".listing-pager").hidden, "筛选交集为空");
    location.hash = "#hotspots";
    window.dispatchEvent(new Event("hashchange"));
    check(rows().length === 25, "热点第一页");
    button("下一页").click();
    check(rows().length === 1, "热点第二页");
    button("A · 直接教培").click();
    check(rows().length === 1 && rows()[0].innerText.includes("记录 0"), "教培热点类别");
    button("B · 模型与工具").click();
    check(rows().length === 25 && button("下一页").disabled, "正好 25 条");
    location.hash = "#news";
    window.dispatchEvent(new Event("hashchange"));
    check(rows().length === 0 && button("政府资讯").getAttribute("aria-pressed") === "true", "保留栏目筛选");
    check(document.documentElement.scrollWidth <= innerWidth, "窄屏分页控件布局");
    document.body.dataset.result = "passed";
  } catch (error) {
    document.body.append(error.message);
  }
});
"""
