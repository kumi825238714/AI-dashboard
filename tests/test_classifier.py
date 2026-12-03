import unittest

from intelligence.catalog import seed_terms
from intelligence.classifier import ALGORITHM_VERSION, classify, classifier_settings


class ClassificationTests(unittest.TestCase):
    def setUp(self):
        self.terms = list(seed_terms())
        self.url = "https://example.org/source/1"

    def run_case(self, title, description=None, analysis=None, **kwargs):
        body = {"title": title, "description": description, "url": self.url, **kwargs}
        return classify(body, analysis or {}, self.terms)

    def test_five_categories_and_outputs(self):
        examples = [
            ("A", "零基础 ChatGPT 教程", "给教师演示 15 秒提示词练习"),
            ("B", "Introducing a new Gemini model", "The Gemini API is now available."),
            ("C", "大模型推理成本研究", "报告比较了推理成本。"),
            ("D", "城市马拉松开赛", "主办方采用语音识别生成现场字幕。"),
            ("E", "城市马拉松开赛", None),
        ]
        for category, title, description in examples:
            with self.subTest(category=category):
                result = self.run_case(title, description)
                self.assertEqual(category, result["category"])
                self.assertEqual(set(classifier_settings()["weights"]), set(result["dimensions"]))
                self.assertTrue(all(0 <= v <= 100 for v in result["dimensions"].values()))
                self.assertTrue(0 <= result["score"] <= 100)
                self.assertTrue(0 <= result["confidence"] <= 1)
                self.assertEqual(result["algorithm_version"], ALGORITHM_VERSION)
                if category != "E":
                    self.assertTrue(result["reason"] and result["knowledge_points"] and result["teaching_angle"])
                    self.assertEqual(self.url, result["evidence"][0]["source"])
                else:
                    self.assertIsNone(result["teaching_angle"])
        result = self.run_case(*examples[0][1:])
        self.assertIn("教师与培训讲师", result["audience"])
        self.assertTrue(result["auto_eligible"])
        self.assertEqual(0, result["dimensions"]["user_demand"])

    def test_event_requires_reported_concrete_use_and_source(self):
        title = "城市电影节开幕"
        for body in ("欢迎大家报名。", "主办方使用 AI。", "可以用 AI 生成海报。", "主办方并未使用 AI 生成海报。", "网传主办方使用 AI 生成海报。"):
            with self.subTest(body=body):
                self.assertEqual("E", self.run_case(title, body)["category"])
        description = "主办方在演出现场使用语音识别生成字幕。"
        result = self.run_case(title, description)
        self.assertEqual("D", result["category"])
        self.assertIn(result["natural_connection"], description)
        self.assertFalse(result["auto_eligible"])
        self.assertEqual("E", self.run_case(title, description, url=None)["category"])
        self.assertEqual("E", self.run_case(title, description, credibility="待核验")["category"])
        direct = self.run_case("AI 教程：为电影节制作海报", description)
        self.assertEqual("A", direct["category"])

    def test_publisher_and_generated_ideas_do_not_establish_topic(self):
        result = self.run_case("校园运动会报名", "本周三截止", publisher_label="AI 教育研究中心",
                               analysis={"topic_ideas": [{"idea": "用 ChatGPT 撰写活动总结的教程"}],
                                         "matched_terms": ["大语言模型"]})
        self.assertEqual("E", result["category"])
        self.assertEqual([], result["knowledge_points"])
        self.assertFalse(result["auto_eligible"])
        release = self.run_case("1.2.3", "Updated tutorial links",
                                publisher_context="OpenAI Codex", source_type="official_release", content_type="release")
        self.assertEqual("B", release["category"])

    def test_ambiguous_terms_need_ai_context(self):
        for title in ("如何购买 Token 代币", "MCP 认证入门", "职场效率入门", "MCP", "周末活动 Skills 课程",
                      "冬日手工课：工作流演示", "Geminiature 服装教程"):
            with self.subTest(title=title):
                self.assertEqual("E", self.run_case(title)["category"])
        for title in ("LLM Token 分词入门", "MCP 模型上下文协议教程", "AI 工作流教程"):
            with self.subTest(title=title):
                self.assertEqual("A", self.run_case(title)["category"])

    def test_dynamic_synonyms_combinations_exclusions_disable(self):
        term = {"term": "墨舟", "category": "AI 应用技能", "synonyms": ["InkBoat"],
                "combinations": ["墨 舟助手"], "excludes": ["游戏皮肤"], "enabled": True}
        for text in ("InkBoat 入门", "墨舟助手入门"):
            result = classify({"title": text, "url": self.url}, {}, [term])
            self.assertEqual("A", result["category"])
            evidence = next(e for e in result["evidence"] if e["kind"] == "keyword")
            self.assertEqual(("墨舟", "title"), (evidence["term"], evidence["field"]))
            self.assertIn(evidence["quote"], text)
        for text in ("InkBoat 入门 游戏皮肤", "InkBoatify 入门"):
            self.assertEqual("E", classify({"title": text}, {}, [term])["category"])
        named = dict(term, term="ChatGPT", enabled=False)
        self.assertEqual("E", classify({"title": "ChatGPT 教程"}, {}, [named])["category"])
        self.assertEqual("E", classify({"title": "ChatGPT 教程 游戏皮肤"}, {}, [dict(named, enabled=True)])["category"])

    def test_risk_gate_independent_of_high_teaching_score(self):
        samples = [("隐私风险", "泄露个人住址"), ("传闻待核验", "未经证实的传闻"),
                   ("版权或授权风险", "盗版课程"), ("事实待核验", "unverified claims")]
        for risk, body in samples:
            with self.subTest(risk=risk):
                result = self.run_case("ChatGPT 提示词教程", body)
                self.assertEqual("A", result["category"])
                self.assertIn(risk, result["risks"])
                self.assertFalse(result["auto_eligible"])
        for url in (None, "", "javascript:alert(1)", "https://[broken"):
            with self.subTest(url=url):
                self.assertFalse(self.run_case("ChatGPT 提示词教程", url=url)["auto_eligible"])

    def test_demand_requires_evidence_and_does_not_use_favorites(self):
        analysis = {"demand_signals": [{"category": "高收藏教程", "favorites": 13000, "sources": [self.url]}]}
        a = self.run_case("如何使用 AI 绘画", analysis=analysis)
        self.assertEqual(0, a["dimensions"]["user_demand"])
        analysis["demand_signals"].append({"category": "操作障碍", "sources": [
            {"kind": "comment", "text": "这个步骤我一直学不会", "source": self.url + "#comment-1"}]})
        b = self.run_case("如何使用 AI 绘画", analysis=analysis)
        self.assertGreater(b["score"], a["score"])
        ref = next(item for item in b["evidence"] if item["kind"] == "demand")
        self.assertEqual(self.url + "#comment-1", ref["source"])

    def test_chinese_learning_patterns_keep_industry_mentions_separate(self):
        for title in ("新手学 AI 先选哪种工具", "自学人工智能的第一周", "从哪学习AI", "职场必备的 AI 技能",
                      "写作和绘图：AI 技能练习", "四步教你操作语音识别"):
            with self.subTest(title=title):
                row = self.run_case(title)
                self.assertEqual("A", row["category"])
                self.assertTrue(row["knowledge_points"])
        for title in ("招聘观察：市场需要哪些 AI 技能", "大学AI研究院与产业伙伴合作", "机器学习AI算力报告"):
            self.assertNotEqual("A", self.run_case(title)["category"])

    def test_first_party_introduction_names_a_product(self):
        official = {"source_type": "official_news", "credibility": "first_party"}
        result = self.run_case("A new speech interface", "Meet the Forest API, our conversational AI tool.", **official)
        self.assertEqual("B", result["category"])
        self.assertIn("Meet the Forest API", result["reason"])
        self.assertNotEqual("B", self.run_case("Meet the team behind the ChatGPT API", **official)["category"])
        self.assertNotEqual("B", self.run_case("Meet our cake ordering API", **official)["category"])
        self.assertEqual("A", self.run_case("How to configure an AI assistant", "Meet the Forest API.", **official)["category"])

    def test_announced_capability_requires_specific_observation(self):
        official = {"source_type": "official_news", "credibility": "first_party"}
        for title in ("工作台上线多模态输入", "The service now supports image generation",
                      "Newly available text-to-video for teams"):
            with self.subTest(title=title):
                row = self.run_case(title, **official)
                self.assertEqual("B", row["category"])
                self.assertTrue(any(e["kind"] == "capability" for e in row["evidence"]))
        self.assertNotEqual("B", self.run_case("公司发布年报", "另一个团队在研究多模态输入", **official)["category"])
        self.assertNotEqual("B", self.run_case("下一版可能上线多模态输入", **official)["category"])
        self.assertNotEqual("B", self.run_case("Official service now supports dark mode", **official)["category"])
        self.assertEqual("E", self.run_case("地铁开通", "可以采用多模态输入", url=None, **official)["category"])

    def test_referenced_private_demand_cannot_enter_automatic_queue(self):
        analysis = {"demand_signals": [
            {"field": "comment", "question": "如何曝光他的手机号 13800000000？", "source": self.url}]}
        result = self.run_case("ChatGPT 教程", analysis=analysis)
        self.assertIn("隐私风险", result["risks"])
        self.assertFalse(result["auto_eligible"])
        self.assertNotIn("13800000000", str(result["evidence"]))

    def test_school_learning_activity_needs_a_specific_ai_teaching_subject(self):
        for title in (
            "聚焦 AI 通识校本实践，探索低段AI启蒙教育——西山区开展省级人工智能实验区专题系列教研活动",
            "开展省级人工智能实验区专题系列教研活动",
            "高校开展助力老年人跨越数字鸿沟的AI智能体验课活动",
            "云南教师团观摩AI教育应用交流活动",
            "融合·赋能·提质｜AI驱动下的中职教育变革研讨会在昆明举办",
        ):
            with self.subTest(title=title):
                output = self.run_case(title)
                self.assertEqual("A", output["category"])
                cue = next(x["quote"] for x in output["evidence"] if x["kind"] == "category")
                self.assertIn(cue, title)
                self.assertIn(cue, output["knowledge_points"])
        for title in ("青少年人工智能综合实践大赛颁奖仪式顺利举行", "智创未来·AI同行科技作文竞赛评审落幕",
                      "AI产业交流活动", "本市中小学教育变革研讨", "高等院校举行人工智能实验区揭牌仪式",
                      "中小学运动会举办，邀请 AI 企业参观"):
            with self.subTest(title=title):
                self.assertEqual("E", self.run_case(title, publisher_label="教育体育局")["category"])

    def test_exact_named_model_requires_its_own_verified_research_source(self):
        from intelligence.china_models import MODEL_SOURCES
        source = MODEL_SOURCES["kimi_research"]
        attrs = dict(source_type="official_news", credibility="first_party", source_id="kimi_research",
                     publisher_id="moonshot", feed_url=source["url"], url="https://www.kimi.com/blog/kimi-k3-1-pro")
        row = classify({"title": "Kimi K3.1 Pro", **attrs}, {}, [])
        self.assertEqual("B", row["category"])
        self.assertIn("Kimi K3.1 Pro", row["knowledge_points"])
        self.assertNotIn("发布", row["reason"])
        self.assertNotIn("发布", row["teaching_angle"])
        for changes in ({"url": "https://example.org/blog/kimi-k3-1-pro"}, {"url": "https://www.kimi.com/login"},
                        {"source_type": "授权文章导入"}, {"publisher_id": "minimax"}, {"feed_url": None},
                        {"original_url": "https://other.example.org/blog/kimi-k3-1-pro"},
                        {"title": "MiniMax M2.5"}, {"title": "客户试用 Kimi K3.1 Pro"},
                        {"title": "Kimi K3.1 Pro 运动会"}, {"title": "Kimi K3.1 ProMaxWhatever"}):
            with self.subTest(changes=changes):
                rejected = classify({"title": "Kimi K3.1 Pro", **attrs, **changes}, {}, self.terms)
                self.assertEqual("E", rejected["category"])
        risky = self.run_case("Kimi K3.1 Pro", description="网传相关资料", **attrs)
        self.assertFalse(risky["auto_eligible"])
        self.assertIn("传闻待核验", risky["risks"])

    def test_weights_thresholds_and_absent_input(self):
        body = {"title": "ChatGPT 提示词教程", "url": self.url}
        weights = {k: int(k == "user_demand") for k in classifier_settings()["weights"]}
        result = classify(body, {}, self.terms, {"classifier": {"weights": weights, "min_score": 1}})
        self.assertEqual(0, result["score"])
        self.assertFalse(result["auto_eligible"])
        self.assertFalse(classify(body, {}, self.terms, {"classifier": {"min_confidence": 1}})["auto_eligible"])
        for value in ({"weights": {"user_demand": -1}}, {"weights": {"bogus": 1}},
                      {"min_confidence": float("nan")}, {"min_score": True}):
            with self.assertRaises(ValueError):
                classifier_settings(value)
        self.assertEqual("E", classify({}, None, None)["category"])


if __name__ == "__main__":
    unittest.main()
