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


class BrowserFixtureServer(ThreadingHTTPServer):
    # Match the loopback workbench when Chrome requests all deferred scripts at once.
    request_queue_size = 64


@unittest.skipUnless(Path(CHROME).is_file(), "需要 Chrome 或 Chromium")
class GuestListsTest(unittest.TestCase):
    def test_filters_pages_and_refresh(self):
        self.check_page("news", FIXTURE)

    def test_score_details_and_sort(self):
        self.check_page("scores", SCORE_PEER_FIXTURE)

    def test_peer_history_and_sources(self):
        self.check_page("competitors", SCORE_PEER_FIXTURE)

    def check_page(self, page, fixture):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            index = (ROOT / "public_web/index.html").read_text()
            index = index.replace('<script defer src="./public.js"></script>',
                                  '<script src="./fixture.js"></script><script defer src="./public.js"></script>')
            (folder / "index.html").write_text(index)
            shutil.copyfile(ROOT / "public_web/public.js", folder / "public.js")
            shutil.copyfile(ROOT / "web/style.css", folder / "style.css")
            (folder / "fixture.js").write_text(fixture)
            def handler(*args, **kwargs):
                return QuietHandler(*args, directory=tmp, **kwargs)
            with BrowserFixtureServer(("127.0.0.1", 0), handler) as server:
                threading.Thread(target=server.serve_forever, daemon=True).start()
                try:
                    result = subprocess.run([CHROME, "--headless", "--disable-gpu", "--disable-background-networking",
                                             "--no-first-run", f"--user-data-dir={tmp}/profile",
                                             "--window-size=400,800", "--virtual-time-budget=3000", "--dump-dom",
                                             f"http://127.0.0.1:{server.server_port}/#{page}"],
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


SCORE_PEER_FIXTURE = """
const score = total_score => ({total_score, computed_at: 123, pool: "observe", confidence_level: "medium",
  ...(total_score === 89.25 ? {confidence: 0.778, gate_reasons: ["缺少已核验的教学证据"], indicators: {
    platform_heat: {value: 0, reason: "平台百分位为零"}, competition: {value: null, reason: "账号样本不足"}}} : {}),
  missing: ["growth"], factors: {growth: {value: null, weight: 20, effective_weight: null,
    reason: "缺少第二次观测"}}, sources: ["https://example.test/news"]});
const history = Array.from({length: 26}, (_, i) => ({at: 10 + i, metrics: {views: i, likes: null}}));
const items = Array.from({length: 26}, (_, i) => ({title: "作品 " + i, external_id: "av" + i,
  url: i === 25 ? "javascript:alert(1)" : "https://www.bilibili.com/video/av" + i,
  published_at: null, history}));
const account = i => ({platform: "bilibili", external_id: String(i), name: "账号 " + i,
  profile_url: "https://space.bilibili.com/" + i, items});
const snapshot = {sources: [], items: [], keywords: [], generated_at: 1,
  hotspots: Array.from({length: 26}, (_, i) => ({title: i === 25 ? "<img>" : "热点 " + i,
    category: "A", value_score: i === 2 ? score(0) : i === 25 ? score(89.25) : i === 20 ? score(null) : null})),
  competitors: Array.from({length: 26}, (_, i) => account(i))};
window.fetch = async () => ({ok: true, json: async () => snapshot});
window.addEventListener("load", () => {
  const view = document.querySelector("#view"), dialog = document.querySelector("#detail");
  const rows = root => [...root.querySelectorAll("tbody tr")];
  const press = (root, text) => [...root.querySelectorAll("button")].find(b => b.textContent === text).click();
  const check = (condition, why) => { if (!condition) throw Error(why); };
  try {
    if (location.hash === "#scores") {
      check(document.querySelector("h1").textContent === "热点价值评分", "评分直达");
      const ordered = rows(view);
      check(ordered.length === 25 && ordered[0].textContent.includes("<img>") && !view.querySelector("img"), "分数排序和文本转义");
      check(ordered[1].textContent.includes("0 分") && ordered[2].textContent.includes("无法评分") &&
        ordered[3].textContent.includes("尚无评分") && !ordered[3].querySelector("button"), "零分和两种缺失状态");
      press(view, "89.25 分");
      check(dialog.open && dialog.innerText.includes("缺少第二次观测") &&
        dialog.querySelector("a").href === "https://example.test/news", "同源评分明细");
      const indicators = dialog.querySelectorAll("table")[1];
      check(rows(indicators).length === 8 && rows(indicators)[0].cells[1].textContent === "0" &&
        rows(indicators)[5].cells[1].textContent === "—" && indicators.innerText.includes("账号样本不足"), "八项指标与原因");
      check(dialog.innerText.includes("中（0.778）") && dialog.innerText.includes("缺少已核验的教学证据"), "置信度与门禁");
      document.querySelector("#close").click(); press(view, "0 分");
      check(dialog.open && dialog.querySelectorAll("table").length === 1 && !dialog.innerText.includes("undefined"), "旧快照");
      document.querySelector("#close").click();
      press(view, "下一页");
      check(rows(view).length === 1, "评分分页");
    } else {
      check(document.querySelector("h1").textContent === "同行监控" && rows(view).length === 25, "账号直达");
      press(view, "下一页"); press(view, "账号 25");
      check(rows(view).length === 25, "作品分页");
      press(view, "作品 0");
      check(dialog.open && rows(dialog).length === 25 && rows(dialog)[0].cells[1].textContent === "25" &&
        rows(dialog)[0].cells[2].textContent === "—", "降序观测及缺失数值");
      check(dialog.querySelector("a").href === "https://www.bilibili.com/video/av0" &&
        dialog.querySelector("a").rel.includes("noopener"), "安全原文");
      press(dialog, "下一页");
      check(rows(dialog).length === 1 && rows(dialog)[0].cells[1].textContent === "0", "历史分页和零播放");
      document.querySelector("#close").click();
      press(view, "下一页"); press(view, "作品 25");
      check(!dialog.querySelector("a"), "拒绝非 HTTPS 原文");
      document.querySelector("#close").click(); press(view, "返回账号列表");
      check(rows(view).length === 1 && view.innerText.includes("账号 25"), "保留账号页码");
    }
    check(document.documentElement.scrollWidth <= innerWidth, "窄屏");
    document.body.dataset.result = "passed";
  } catch (error) { document.body.append(error.message); }
});
"""
