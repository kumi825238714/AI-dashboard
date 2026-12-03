import unittest

from intelligence import china_models


class ModelDirectoryTests(unittest.TestCase):
    def test_deepseek_uses_visible_date_and_article_link(self):
        page = """<a href='/zh-cn/news/news261113/'>新闻</a>
        <a class='menu__link menu__link--active' href='/zh-cn/news/news261113/'>
        DeepSeek 全家桶应用 API 发布 <b>2026/11/13</b></a>"""
        item, = china_models.entries("deepseek_news", page)
        self.assertEqual(item["title"], "DeepSeek 全家桶应用 API 发布")
        self.assertEqual(item["published_date"], "2026-11-13")
        self.assertIsNone(item["published_at"])
        self.assertEqual(item["url"], "https://api-docs.deepseek.com/zh-cn/news/news261113/")

    def test_minimax_captures_card_instead_of_navigation_or_scripts(self):
        page = """<a href='/blog/m4'>menu headline</a>
        <a data-scroll-reveal='card' href='/blog/new-model'><article><h2>MiniMax 新模型</h2>
        <time datetime='2024-10-15T08:20:42.381Z'>2024-10-15</time></article></a>
        <script type='application/json'>{"title": "unlisted"}</script>"""
        row, = china_models.entries("minimax_research", page)
        self.assertEqual(row["published_at"], "2024-10-15T08:20:42.381000+00:00")
        self.assertEqual(row["title"], "MiniMax 新模型")
        self.assertEqual(row["url"], "https://www.minimax.cn/blog/new-model")

    def test_kimi_card_scopes_nested_links_headers_and_date(self):
        html = """<header><h2>nav</h2></header><div class='menu-card group'>
        <a href='/blog/new'></a><div><h2>Kimi K2</h2><p class='card-date'>2025-07-11</p></div></div>
        <div class='menu-card'><a href='/en/blog/next'></a><h2>视觉语言模型</h2></div>"""
        a, b = china_models.entries("kimi_research", html)
        self.assertEqual((a["title"], a["published_date"], a["published_at"]), ("Kimi K2", "2025-07-11", None))
        self.assertEqual(b["url"], "https://www.kimi.com/en/blog/next")
        self.assertIsNone(b["published_date"])

    def test_collection_distinguishes_out_of_scope_and_unreadable_directories(self):
        from intelligence import webintel
        def run(body):
            return webintel.collect({"source": "minimax_research"}, {}, lambda _: body)
        unrelated = "<a data-scroll-reveal='card' href='/blog/meeting'><h2>公司运动会</h2></a>"
        future = """<a data-scroll-reveal='card' href='/blog/release'><h2>MiniMax 模型发布</h2>
        <time datetime='2099-01-01T12:00:00Z'>2099-01-01</time></a>"""
        result = run(unrelated + future)
        self.assertEqual((result["status"], result["items"]), ("success", []))
        self.assertIn("范围外 1 条", result["message"])
        self.assertIn("尚未到发布时间 1 条", result["message"])
        self.assertEqual(run("<h1>访问验证</h1>")["status"], "failed")

    def test_collection_rejects_foreign_or_non_article_links(self):
        from intelligence import webintel
        links = ["/blog/release", "/products/release", "https://elsewhere.test/blog/release"]
        rows = "".join(f"<a data-scroll-reveal='card' href='{link}'><h2>MiniMax 大模型发布</h2></a>" for link in links)
        result = webintel.collect({"source": "minimax_research"}, {}, lambda _: rows)
        self.assertEqual(result["status"], "partial")
        item, = result["items"]
        self.assertEqual(item["url"], "https://www.minimax.cn/blog/release")
        self.assertEqual(item["raw"]["href"], "/blog/release")
        self.assertEqual(item["source_id"], "minimax_research")
        self.assertEqual(item["credibility"], "first_party")
