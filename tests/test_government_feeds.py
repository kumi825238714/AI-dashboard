import unittest

from intelligence.government_feeds import entries


class GovernmentListingTests(unittest.TestCase):
    def test_provincial_article_keeps_date_precision_and_raw_title(self):
        html = """<div class="list-text"><ul><li>
            <a href="./202611/t20261118_123.html">​<b>竞逐AI新赛道</b>！</a>
            <span>2026-11-18</span></li>
            <li><a href="./202611/t20261120_456.html">一般工作简讯</a></li></ul></div>"""
        dated, undated = entries("yunnan_gov", html)
        self.assertEqual(dated["title"], "竞逐AI新赛道！")
        self.assertEqual(dated["url"], "https://kjt.yn.gov.cn/xwdt/gzdt/202611/t20261118_123.html")
        self.assertEqual(dated["published_date"], "2026-11-18")
        self.assertIsNone(dated["published_at"])
        self.assertIsNone(undated["published_date"])
        self.assertIsNone(undated["published_at"])
        self.assertEqual(dated["raw"]["date"], "2026-11-18")

    def test_city_uses_full_title_and_omits_offsite_and_unverified_article_paths(self):
        row = """<dl><dt><a title="人工智能素养培训" href="{}">人工智...</a></dt>
            <dd>2026-11-27&#32;10:12</dd></dl>"""
        path = "/c/2026-11-27/5129409.shtml"
        urls = [path, "//jtj.km.gov.cn.evil.test" + path, "https://mp.weixin.qq.com/s/article",
                path + "?access_token=secret", "/archive/", "https://[bad/path"]
        html = row.format(path) + '<div class="list_txtsbg">' + "".join(row.format(v) for v in urls) + "</div>"
        records = entries("kunming_gov", html)
        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertEqual(record["title"], "人工智能素养培训")
        self.assertEqual(record["published_at"], "2026-11-27T10:12:00+08:00")
        self.assertIsNone(record["description"])
        self.assertIsNone(record["author"])

    def test_unrecognized_response_and_invalid_time(self):
        with self.assertRaisesRegex(ValueError, "未识别"):
            entries("kunming_gov", "<html>服务暂时不可用</html>")
        html = """<div class="list_txtsbg"><dl><dt>
        <a href="/c/2026-11-27/123.shtml">人工智能课程</a></dt><dd>2026-02-30</dd></dl></div>"""
        item, = entries("kunming_gov", html)
        self.assertIsNone(item["published_date"])
        self.assertIsNone(item["published_at"])
