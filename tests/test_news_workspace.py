"""News contracts use temporary SQLite, real HTTP routes, and explicit network fixtures."""
import json
import secrets
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from intelligence import articles, government_feeds, jobs, news_safety, news_workspace, service, webintel
from intelligence.store import Store, digest, pack


def rss(url="https://example.org/news/1", title="AI 教育培训新趋势", source="真实媒体"):
    return f'''<rss xmlns:News="https://www.bing.com/news/"><channel><item><title>{title}</title>
        <link>{url.replace('&', '&amp;')}</link><pubDate>Wed, 09 Dec 2026 03:00:00 GMT</pubDate>
        <description><![CDATA[<p>教师 AI 素养课堂</p>]]></description><source>{source}</source></item></channel></rss>'''


class NewsParsingTests(unittest.TestCase):
    def test_all_new_official_portal_paths_relative_http_and_dates(self):
        cases = {
            "yunnan_gov_news":"./202612/t20261209_123.html", "yunnan_hrss":"/NewsView.aspx?NewsID=123",
            "yunnan_drc":"/html/2026/1209/12345.html", "kunming_city":"/c/2026-12-09/123.shtml",
            "gov_cn_policy":"/zhengce/content/202612/content_12345.htm", "moe_cn_news":"./s5987/202612/t20261209_123.html",
        }
        # The human resources portal's current static article links are .html.
        cases["yunnan_hrss"] = "/html/2026/12/12345.html"
        for key, path in cases.items():
            with self.subTest(key=key):
                host = webintel.SOURCES[key]["host"]
                second = "/zhengce/456.html" if key == "gov_cn_policy" else "/news/456.html"
                html = f'<ul><li><a href="{path}"><b>关于职业技能培训补贴的通知</b></a><span>2026年12月09日</span></li><li><a href="http://{host}{second}" title="一般工作动态标题">简讯</a><time>2026/12/08</time></li><li><a href="https://evil.example/1.html">外站文章不予导入</a></li></ul>'
                records = government_feeds.entries(key, html)
                self.assertEqual(len(records), 2)
                self.assertTrue(all(r["url"].startswith("https://"+host) for r in records))
                self.assertEqual(records[0]["published_date"], "2026-12-09")
                self.assertTrue(records[0]["relevant"])
                self.assertIsNone(records[0]["description"])

    def test_portal_invalid_dates_and_no_article_fail_honestly(self):
        row = government_feeds.entries("yunnan_gov_news", '<li><a href="./123.html">政府一般工作动态</a><span>2026-02-30</span></li>')[0]
        self.assertIsNone(row["published_date"])
        for html in ("服务暂时不可用", '<a href="/index.html">返回网站首页</a>'):
            with self.assertRaises(ValueError):
                government_feeds.entries("yunnan_gov_news", html)

    def test_government_live_layout_json_and_drc_relevance_priority(self):
        # Layout and field names verified against the live official responses on 2026-12-10.
        html='<div class="thc"><dl class="thlist"><dt><a href="./202612/t20261208_4397280.html">省政府常务会议 研究明年稳增长抓招商谋项目工作</a></dt><dd>2026-12-08</dd></dl></div>'
        self.assertEqual(government_feeds.entries("yunnan_gov_news",html)[0]["published_date"],"2026-12-08")
        policy=json.dumps([dict(TITLE="基础教育高质量发展意见",URL="https://www.gov.cn/zhengce/202612/content_7087837.htm",DOCRELPUBTIME="2026-12-02")])
        fetch=Mock(side_effect=['<script>url: "./ZUIXINZHENGCE.json"</script>',policy])
        result=webintel.collect(dict(source="gov_cn_policy"),{},fetch)
        self.assertEqual(result["status"],"success")
        self.assertEqual(result["response"]["data"],policy)
        self.assertEqual(result["items"][0]["published_date"],"2026-12-02")
        self.assertEqual(fetch.call_count,2)
        with self.assertRaises(ValueError):
            government_feeds.entries("gov_cn_policy",'<a href="/home/2023-03/29/content_5748953.htm">国务院部门网站</a>')
        listing='<li><a href="/tt/202612/111.html">一般政务工作标题</a></li><li><a href="/xwdt/fgxw/202612/222.html">云南人工智能典型案例</a><span>2026-12-09</span></li>'
        self.assertIn("人工智能",government_feeds.entries("yunnan_drc",listing)[0]["title"])

    def test_new_sources_do_not_expand_public_export_contract(self):
        self.assertEqual({k for k,v in webintel.SOURCES.items() if v.get("public_ai")},
                         {"deepseek_news", "minimax_research", "kimi_research", "yunnan_gov", "kunming_gov"})
        self.assertEqual(webintel.SOURCES["yunnan_gov"]["url"], "https://kjt.yn.gov.cn/xwdt/gzdt/")
        self.assertEqual(webintel.SOURCES["kunming_gov"]["publisher_id"], "kunming_education_department")

    def test_six_scenarios_and_specific_teaching_ideas(self):
        cases = ["云南职业技能补贴通知", "学校中小学课堂教师素养", "职场办公提效技能培训", "企业数字化园区转型", "DeepSeek Codex 版本发布", "行业白皮书融资趋势报告"]
        for title, label in zip(cases, news_workspace.SCENARIOS):
            with self.subTest(title=title):
                result = news_workspace.enrich(dict(title=title,url="https://example.org/a"))
                self.assertIn(label, result["scenario_tags"])
                self.assertTrue(1 <= len(result["scenario_tags"]) <= 2)
                self.assertIn(title, result["teaching_idea"])
        result = news_workspace.enrich(dict(source_id="kunming_gov",title="开展有关工作交流",url="https://jtj.km.gov.cn/c/2026-12-09/1.shtml"))
        self.assertIn("K12与高校AI教育", result["scenario_tags"])
        self.assertIn("本地官方背书口播", result["teaching_idea"])

    def test_google_bing_rss_media_date_query_and_original_link(self):
        for engine in ("google_news", "bing_news"):
            fetch = Mock(return_value=rss())
            r = webintel.collect(dict(source=engine, query="云南 人工智能"), {}, fetch)
            self.assertEqual(r["status"], "success")
            self.assertEqual(r["items"][0]["publisher_label"], "真实媒体")
            self.assertEqual(r["items"][0]["search_query"], "云南 人工智能")
            self.assertEqual(r["items"][0]["channel_group"], "news_search")
            self.assertEqual(r["items"][0]["published_at"], "2026-12-09T03:00:00+00:00")
            fetch.assert_called_once()
        payload = rss("https://www.bing.com/news/apiclick.aspx?url=https%3A%2F%2Fexample.org%2Fnews%2F1%3Futm_source%3Dbing").replace("<source>", "<News:Source>").replace("</source>", "</News:Source>")
        item = webintel.collect(dict(source="bing_news",query="教育"),{},lambda _:payload)["items"][0]
        self.assertEqual(item["url"], "https://example.org/news/1")
        self.assertEqual(item["publisher_label"], "真实媒体")

    def test_challenges_and_http_gates_stop_after_one_request(self):
        for source in ("google_news", "bing_news", "import_url", "yunnan_gov_news", "openai"):
            for response in ("安全验证码", "<script src='https://wappass.baidu.com/x'></script>", "verify you are human", "CAPTCHA"):
                fetch = Mock(return_value=response)
                r = webintel.collect(dict(source=source,query="AI",url="https://example.org/news/1"),{},fetch)
                self.assertEqual((r["status"], r["items"]), ("blocked", []))
                fetch.assert_called_once()
            for code in (403,429):
                fetch = Mock(side_effect=HTTPError("https://example.org",code,"gate",{},None))
                r = webintel.collect(dict(source=source,query="AI",url="https://example.org/news/1"),{},fetch)
                self.assertEqual(r["status"], "blocked")
                fetch.assert_called_once()

    def test_text_extraction_bounded_and_scripts_navigation_excluded(self):
        title, text = news_workspace.article_text('<html><head><title>AI 教育方案</title></head><body><nav>噪声</nav><article><p>'+"正文"*400+'</p><script>恶意脚本</script></article><footer>页脚</footer></body></html>')
        self.assertEqual(title, "AI 教育方案")
        self.assertEqual(text, "正文"*300)

    def test_private_url_and_dns_rebinding_protection(self):
        for url in ("http://example.org/a","https://localhost/a","https://127.0.0.1/a","https://169.254.169.254/a","https://example.org:8443/a","https://u:p@example.org/a","https://host.local/a"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                news_safety.public_url(url)
        with patch.object(socket,"getaddrinfo",return_value=[(socket.AF_INET,socket.SOCK_STREAM,6,"",("10.0.0.1",443))]), patch.object(news_safety.http.client,"HTTPSConnection") as connect:
            with self.assertRaisesRegex(ValueError,"非公开"):
                news_safety.fetch_public("https://example.org/a")
            connect.assert_not_called()
        with self.assertRaises(news_safety.Blocked):
            news_safety.public_url("https://wappass.baidu.com/verify")


class NewsHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="news-unit-", dir="/tmp")
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name)/"test.sqlite")
        self.keys = {k:secrets.token_hex() for k in service.ROLES}
        self.server = service.LocalServer(("127.0.0.1",0),self.store,self.keys)
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_port}/api/"

    def call(self,path,data=None,role="editor"):
        request=Request(self.base+path,data=pack(data).encode() if data is not None else None,
            headers={"Authorization":"Bearer "+self.keys[role],"Content-Type":"application/json"})
        with urlopen(request,timeout=15) as response:
            return json.load(response)

    def search(self, payload=None):
        with patch("intelligence.jobs.network",return_value=Mock(return_value=payload or rss())):
            return self.call("web-intelligence/search",dict(query="AI 教育培训"))

    def test_search_evidence_and_canonical_dedup(self):
        result = self.search()
        self.assertEqual(result["count"], 2)
        self.assertEqual(result["added"], 1)
        with self.store.connect() as c:
            rows = c.execute("SELECT * FROM source_evidence").fetchall()
            self.assertEqual(len(rows), 2)
            for row in rows:
                self.assertEqual(json.loads(row["response"]), rss())
                self.assertEqual(row["sha256"], digest(rss()))
            self.assertEqual(c.execute("SELECT count(*) FROM metric_snapshot").fetchone()[0],2)
            self.assertEqual(c.execute("SELECT count(*) FROM raw_content").fetchone()[0],1)
        desk = self.call("web-intelligence")
        self.assertIn("sources",desk)
        self.assertEqual(len(desk["groups"]),5)
        self.assertEqual(len(desk["categories_summary"]),6)

    def test_sync_collect_without_worker_and_article_save_to_both_shelves(self):
        html='<li><a href="./202612/t20261209_123.html">云南人工智能教育技能培训</a><span>2026-12-09</span></li>'
        with patch("intelligence.jobs.network",return_value=Mock(return_value=html)):
            r=self.call("web-intelligence/collect",dict(source="yunnan_gov_news"))
        self.assertEqual(r["results"][0]["state"],"success")
        self.assertEqual(r["added"],1)
        item=self.call("web-intelligence")["items"][0]
        saved=self.call("references/manual",dict(content_id=item["content_id"],manual=True,boxes=["hotspot"]))
        self.assertTrue(saved["manual"])
        self.assertEqual(saved["items"]["hotspot"]["original_url"],item["original_url"])
        self.assertTrue(self.call("web-intelligence")["items"][0]["in_manual_library"])
        self.assertEqual(len(self.call("references/boxes")["hotspot"]),1)
        self.assertEqual(len(self.call("references/manual")["items"]),1)
        app=(Path(__file__).resolve().parents[1]/"web/app.js").read_text()
        branch=app.split('if(a==="collectfeed")')[1].split("\n")[0]
        self.assertNotIn('S.page="tasks"',branch)

    def test_import_page_and_lazy_excerpt_cache_and_provenance(self):
        html='<html><head><title>云南数字教育实施方案</title></head><article><p>公开正文内容。</p></article></html>'
        with patch("intelligence.jobs.network",return_value=Mock(return_value=html)):
            r=self.call("web-intelligence/import-url",dict(url="https://www.yn.gov.cn/news/123.html?utm_source=test"))
        self.assertEqual(r["added"],1)
        item=self.call("web-intelligence")["items"][0]
        self.assertEqual(item["channel_group"],"yunnan_policy")
        fetch=Mock(return_value=html)
        with patch("intelligence.jobs.network",return_value=fetch):
            a=self.call("web-intelligence/excerpt",dict(content_id=item["content_id"]))
            b=self.call("web-intelligence/excerpt",dict(content_id=item["content_id"]))
        fetch.assert_called_once_with(item["original_url"])
        self.assertEqual(a["text"],"公开正文内容。")
        self.assertTrue(b["cached"])
        with self.store.connect() as c:
            evidence=c.execute("SELECT * FROM source_evidence WHERE id=?",(a["evidence"],)).fetchone()
            self.assertEqual(evidence["sha256"],digest(html))
        with self.assertRaises(HTTPError) as error:
            self.call("web-intelligence/excerpt",dict(content_id=item["content_id"],url="https://evil.example/a"))
        self.assertEqual(error.exception.code,400)

    def test_blocked_search_import_and_excerpt_never_create_fake_items(self):
        with patch("intelligence.jobs.network",return_value=Mock(return_value="安全验证码")):
            r=self.call("web-intelligence/import-url",dict(url="https://example.org/news/1"))
            self.assertEqual(r["results"][0]["state"],"blocked")
            self.assertEqual(self.call("web-intelligence")["items"],[])
        self.search()
        item=self.call("web-intelligence")["items"][0]
        fetch=Mock(side_effect=news_safety.Blocked("人机验证，停止读取", "CAPTCHA"))
        with patch("intelligence.jobs.network",return_value=fetch):
            self.assertEqual(self.call("web-intelligence/excerpt",dict(content_id=item["content_id"]))["status"],"blocked")
            self.assertTrue(self.call("web-intelligence/excerpt",dict(content_id=item["content_id"]))["cached"])
        fetch.assert_called_once()

    def test_historical_rows_are_enriched_without_rewriting_raw_evidence(self):
        self.search()
        with self.store.tx() as c:
            c.execute("UPDATE raw_content SET body=json_set(body,'$.source_id','kunming_gov','$.publisher_label',NULL,'$.title','工作交流')")
            before=c.execute("SELECT response FROM source_evidence ORDER BY id").fetchall()
            item=articles.desk(c)[0]
            self.assertIn("K12与高校AI教育",item["scenario_tags"])
            self.assertTrue(item["teaching_idea"])
            self.assertEqual([r[0] for r in before],[r[0] for r in c.execute("SELECT response FROM source_evidence ORDER BY id")])

    def test_route_auth_validation_and_group_batch(self):
        for path, data in (("collect",{"source":"openai"}),("search",{"query":"AI"}),("import-url",{"url":"https://example.org/news/1"}),("excerpt",{"content_id":"missing"})):
            with self.assertRaises(HTTPError) as error:
                self.call("web-intelligence/"+path,data,role="viewer")
            self.assertEqual(error.exception.code,403)
        for data in (dict(query=""),dict(query="AI",engines=["baidu"]),dict(query="AI",engines="google_news")):
            with self.assertRaises(HTTPError) as error:
                self.call("web-intelligence/search",data)
            self.assertEqual(error.exception.code,400)
        with patch("intelligence.jobs.network",return_value=Mock(return_value="安全验证码")) as network:
            r=self.call("web-intelligence/collect",dict(group="national_policy"))
        self.assertEqual(len(r["results"]),2)
        self.assertTrue(all(v["state"]=="blocked" for v in r["results"]))
        self.assertEqual(network.call_count,2)
