import unittest
from unittest.mock import Mock
from urllib.error import HTTPError

from intelligence import catalog, webintel


def rss(*rows):
    return '<rss version="2.0"><channel>' + "".join(rows) + "</channel></rss>"


def article(url, title="Gemini tutorial", extra=""):
    return f"<item><title>{title}</title><link>{url}</link>{extra}</item>"


def collect(key, data, terms=(), **options):
    fetch = Mock(return_value=data)
    result = webintel.collect({"source": key, "target": "https://example.test/ignored"},
                              {"keywords": list(terms), **options}, fetch)
    fetch.assert_called_once_with(webintel.SOURCES[key]["url"])
    return result


class OfficialFeedTests(unittest.TestCase):
    def test_rss_rules_current_categories_raw_provenance(self):
        custom = catalog.keyword({"term": "大模型课堂", "synonyms": ["Gemini"],
                                  "category": "在用分类", "subcategory": "课堂练习"})
        url = "https://blog.google/innovation-and-ai/gemini/"
        extra = """<description><![CDATA[<p>A classroom exercise.</p><script>hidden()</script>]]></description>
                   <pubDate>Thu, 03 Dec 2026 18:00:00 +0000</pubDate>
                   <author><name>Ada</name><title>Researcher</title></author>
                   <author><name>Lin</name></author><category>AI</category>"""
        payload = rss(article(url, extra=extra), article(url + "?utm_source=test#story"),
                      article("https://blog.google/gemini-intro", "Gemini model training"))
        result = collect("google_ai", payload, [custom])
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["response"], payload)
        self.assertEqual(len(result["items"]), 2)
        item, other = result["items"]
        self.assertEqual((item["title"], item["description"]), ("Gemini tutorial", "A classroom exercise."))
        self.assertEqual((item["url"], item["source_url"]), (url, url))
        self.assertEqual(item["author"], "Ada, Lin")
        self.assertEqual(item["published_at"], "2026-12-03T18:00:00+00:00")
        self.assertEqual(item["metrics"], {})
        self.assertEqual(item["credibility"], "first_party")
        self.assertEqual(item["analysis"]["education_categories"], [
            {"category": "在用分类", "subcategory": "课堂练习", "terms": ["大模型课堂"]}])
        self.assertEqual(item["analysis"]["topic_ideas"][0]["source"], url)
        self.assertEqual(item["analysis"]["teaching_terms"], ["tutorial", "classroom"])
        self.assertEqual(other["analysis"]["teaching_terms"], [])
        self.assertIn("hidden()", item["raw"]["xml"])
        self.assertIsNone(other["published_at"])
        self.assertIsNone(other["author"])
        custom["excludes"] = ["Gemini"]
        updated = collect("google_ai", payload, [custom])["items"][0]
        self.assertEqual(updated["external_id"], item["external_id"])
        self.assertEqual(updated["analysis"]["matched_terms"], [])
        self.assertEqual(updated["analysis"]["topic_ideas"], [])

    def test_atom_alternate_and_missing_publication_timestamp(self):
        atom = """<feed xmlns="http://www.w3.org/2005/Atom"><entry>
          <title>课程计划</title><link rel="self" href="https://openai.com/feed/item.xml"/>
          <link rel="alternate" href="https://openai.com/index/courses"/><author><name>Ana</name></author>
          <updated>2026-12-03T09:30:00Z</updated><content type="html">&lt;b&gt;课文&lt;/b&gt;</content>
          <category term="课程"/></entry></feed>"""
        item = collect("openai", atom)["items"][0]
        self.assertEqual((item["url"], item["title"], item["author"]),
                         ("https://openai.com/index/courses", "课程计划", "Ana"))
        self.assertIsNone(item["published_at"])
        self.assertEqual((item["description"], item["tags"]), ("课文", ["课程"]))
        published = atom.replace("<updated>", "<published>").replace("</updated>", "</published>")
        self.assertEqual(collect("openai", published)["items"][0]["published_at"], "2026-12-03T09:30:00+00:00")

    def test_project_release_ids_and_repository_context(self):
        url = "https://github.com/openai/codex/releases/tag/v1"
        record = {"id": 123, "name": None, "tag_name": "v1", "html_url": url, "published_at": None,
                  "prerelease": True, "body": "Release preview", "author": {"login": "dev"}}
        entries = [record, dict(record, html_url=url + "-renamed"), dict(record, id=456, draft=True)]
        result = collect("github_codex", entries, catalog.seed_terms())
        self.assertEqual((result["status"], len(result["items"])), ("partial", 1))
        item = result["items"][0]
        self.assertEqual((item["title"], item["author"], item["prerelease"]), ("v1", "dev", True))
        self.assertEqual(item["raw"], record)
        self.assertEqual(item["publisher_id"], webintel.SOURCES["openai"]["publisher_id"])
        self.assertEqual(item["analysis"]["matched_terms"], ["Codex"])
        self.assertIsNone(item["published_at"])
        self.assertEqual(collect("github_codex", [dict(record, html_url=url+"-moved")])["items"][0]["external_id"],
                         item["external_id"])
        self.assertEqual(collect("github_qwen_code", entries)["status"], "failed")

    def test_rejects_offsite_links_and_host_confusion_without_fetching_them(self):
        base = "https://openai.com"
        rejected = ["https://other.example.org/article", "http://openai.com/index/1",
                    base + ":8888/index/1", "https://user@openai.com/index/1", base + "/%2E%2E/test",
                    base + "/%5ctest", "https://openai.com.evil.example/path"]
        rows = [article(link) for link in rejected + [base + "/index/good"]]
        result = collect("openai", rss(*rows))
        self.assertEqual((result["status"], len(result["items"])), ("partial", 1))
        for url in rejected:
            self.assertFalse(webintel.valid_article_url("openai", url))
        self.assertFalse(webintel.valid_article_url("github_codex", "https://github.com/openai/other/releases/tag/v1"))
        self.assertTrue(webintel.valid_article_url("github_codex", "https://github.com/openai/codex/releases/tag/v1"))

    def test_bounds_invalid_html_and_network_failures(self):
        rejected = ["<html>Blocked</html>", "<rss><channel>", "<!DOCTYPE rss><rss/>", "x" * (webintel.MAX_BYTES + 1),
                    rss("<group>" * 60 + "</group>" * 60)]
        for payload in rejected:
            with self.subTest(length=len(payload)):
                result = collect("openai", payload)
                self.assertEqual((result["status"], result["items"]), ("failed", []))
        for code, expected in [(403, "blocked"), (429, "blocked"), (503, "failed")]:
            fetch = Mock(side_effect=HTTPError(webintel.SOURCES["openai"]["url"], code, "error", None, None))
            result = webintel.collect({"source": "openai"}, {}, fetch)
            self.assertEqual((result["status"], result["items"]), (expected, []))
            self.assertIn(str(code), result["message"])
        malformed = article("https://openai.com/index/bad", extra="<description><![CDATA[<![bad]>]]></description>")
        verified = collect("openai", rss(malformed, article("https://openai.com/index/good")))
        self.assertEqual((verified["status"], len(verified["items"])), ("partial", 1))
        never_fetch = Mock()
        self.assertEqual(webintel.collect({"source": "https://example.test"}, {}, never_fetch)["status"], "failed")
        never_fetch.assert_not_called()

    def test_feed_limit_applies_to_unique_valid_items(self):
        url = "https://openai.com/index/a"
        result = collect("openai", rss(article("https://example.test/a"), article(url),
                         article(url + "/?gclid=1"), article(url + "-b"), article(url + "-c")), feed_item_limit=2)
        self.assertEqual(result["status"], "partial")
        self.assertEqual([item["url"] for item in result["items"]], [url, url + "-b"])
