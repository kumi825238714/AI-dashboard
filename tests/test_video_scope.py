import unittest

from intelligence.video_scope import SCOPES, classify_video, matches


class VideoScopeTests(unittest.TestCase):
    def test_views_are_nested(self):
        self.assertEqual(SCOPES, ("all", "ai_all", "education"))
        self.assertEqual([s for s in SCOPES if matches("all", s)], list(SCOPES))
        self.assertEqual([s for s in SCOPES if matches("ai_all", s)], ["ai_all", "education"])
        self.assertEqual([s for s in SCOPES if matches("education", s)], ["education"])
        self.assertFalse(matches("unknown", "all"))
        self.assertFalse(matches("all", None))

    def test_no_inference_from_metadata_or_generic_tags(self):
        for title in ("篮球联赛精彩集锦", "英语学习入门课", "像高手一样做自己的 Skill【小白教程】", None):
            with self.subTest(title=title):
                self.assertEqual(classify_video({
                    "title": title, "description": "#AI #AI教程 @人工智能 https://example.com/AI",
                    "author": "ChatGPT", "tags": ["AI"], "topics": ["AI教培"],
                    "keyword": "AI 教程", "category": "A", "content_type": "video",
                }), "all")
        self.assertEqual(classify_video({"content_type": "article", "title": "AI教程"}), "all")

    def test_incidental_mentions_are_not_the_subject(self):
        for title, description in (
            ("把视频中的人物替换教程", "粉丝福利：注册赠积分\n社群提供：AI资讯及课程"),
            ("烘焙教学", "本视频使用 AI 辅助制作"),
            ("雪山日出", "部分画面由人工智能生成"),
            ("AI 全景相机限时发售", ""),
            ("新品发布", "全球首款AI驱动的转译耳机"),
            ("笔记本电脑开箱", "轻薄 AI 电脑，AI 芯片加持"),
        ):
            with self.subTest(title=title):
                self.assertEqual(classify_video({"title": title, "description": description}), "all")

    def test_ai_news_and_use_cases_are_not_lessons(self):
        for title in ("OpenAI 发布新模型", "DeepSeek 最新进展", "GPT4o 用嘴P图成为现实",
                      "Codex 明早重置", "笔记本实测运行 236B 大模型", "机器学习研究新突破",
                      "AI生成视频的未来", "AI行业融资新闻。英语口语教程"):
            with self.subTest(title=title):
                self.assertEqual(classify_video({"title": title}), "ai_all")
        self.assertEqual(classify_video({"title": "智能工厂改造", "description": "采用人工智能预测设备故障"}), "ai_all")

    def test_ai_training_requires_a_related_instructional_cue(self):
        for title in ("ＡＩ 教培", "人工智能通识教育", "如何用ChatGPT整理资料",
                      "AI 剪辑，手把手教你做转场", "Codex手机号验证，从注册到使用，一分钟教会你",
                      "教你用AI生成插画", "AI 工具实战课", "DeepSeek 新手入门",
                      "How to use Codex", "机器学习零基础课程"):
            with self.subTest(title=title):
                self.assertEqual(classify_video({"title": title}), "education")
        self.assertEqual(classify_video({"title": "平板能用Codex了？", "description": "这期视频手把手教你怎么实现"}), "education")
