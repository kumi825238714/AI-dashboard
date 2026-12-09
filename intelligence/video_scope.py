"""Subject of one local video, independent of the event score and public-release policy."""
import re
import unicodedata

from .ai_scope import CODEX, MODEL_NAMES, WEB_LINK
from .classifier import AI, CAPABILITY, SCHOOL_AI, TEACH, rule

SCOPES = ("all", "ai_all", "education")


def matches(view, scope):
    """The three views are nested from all industries to AI to AI education."""
    return view in SCOPES and scope in SCOPES and SCOPES.index(view) <= SCOPES.index(scope)


# Only the work's own title and prose establish the subject. A query, publisher,
# suggested teaching angle, hashtag or collection bucket cannot qualify a video.
SOCIAL = re.compile(r"[@#][^\s，。！？、#]+#?")
CLAUSES = re.compile(r"[\n。！？!?；;|,，]+")
PROMO_BLOCK = rule(r"社群提供|粉丝福利|推广链接|关注我的(?:公众号|频道)|以下为广告|赞助商:")
PROMOTION = rule(r"加(?:入)?(?:群|社群|微信)|粉丝福利|关注我|私信(?:我|领取)|资料领取|扫码领取|"
                 r"知识星球|社群提供|更多.{0,8}(?:资讯|课程|教程)|(?:推广|赞助|广告):|"
                 r"(?:课|培训|训练营)(?:程|班)?\s*(?:售价|限时优惠|扫码购买|购买链接|报名链接)")
CREDIT = rule(r"(?:(?:声明:|视频|作品|内容|部分|画面|配音|字幕|封面|文案|素材|剪辑|音乐|图片|片尾|特效|教程)"
              r"\s*(?:均|全部|部分|系)?\s*(?:由|使用|采用|借助|通过|利用|含有|含|为|用)?|由|含有)\s*"
              r"(?:AI|人工智能|AIGC)\s*(?:辅助|配音|翻译|生成|合成|重置|制作|创作)|"
              r"(?:AI|人工智能)\s*辅助(?:制作|生成|创作)|"
              r"\b(?:made|created|generated|voiced) (?:with|by|using) AI\b")
# Device branding and production credits alone don't make the work about AI.
DEVICE = rule(r"笔记本|游戏本|处理器|显卡|相机|耳机|电视|智慧屏|手机|电脑|显示器|摄像头|音箱|冰箱|空调")
DEVICE_PITCH = rule(r"开箱|发售|促销|新品|评测|测评|发布|体验|推荐|上新|选购|补贴|优惠|值得买|加持")
DEVICE_LABEL = rule(r"\bAI\b\s*(?:全景|智能)?(?:笔记本|游戏本|相机|耳机|电视|手机|电脑|音箱|冰箱|空调|PC\b)")
CHARACTER_NAME = rule(r"\bAI\b(?:娘|酱|君|桑|姬)")
GENERIC_AI = rule(r"\bAI\b|人工智能")
PRODUCT = rule(r"\b(?:GPT[- ]?\d+(?:\.\d+)?[a-z]|ChatGPT[- ]?\d+(?:\.\d+)?|"
               r"Anthropic|Midjourney|Stable Diffusion|ComfyUI|NotebookLM|WorkBuddy|Vibe Coding|prompt engineering|RAG)\b|"
               r"提示词工程|提示词(?:教程|技巧|写法)|豆包(?:插件|工作|智能体)|(?:使用|上手|玩转|学习)豆包")
SUBJECT = rule("|".join(p.pattern for p in (AI, CAPABILITY, CODEX, MODEL_NAMES, PRODUCT)))
LESSON = rule(r"教培|从零(?:开始)?(?:学|上手|用)|(?:快速|新手|入门|带你|到)上手|实操|实训|实战|"
              r"(?:使用|操作|绘画|剪辑|编程|提问|提示词)技巧|"
              r"掌握|讲透|弄懂|搞懂|带你(?:做|用|学)|(?:0|零)基础|什么是|"
              r"(?:如何|怎么)(?:使用|用|让|学习|学会|搭建|部署|安装|配置|将|把)|"
              r"(?:AI\b|人工智能)\s*(?:课|通识课|教育|学习路线|学习方法|自学|研修|公开课)|"
              r"\b(?:learn|bootcamp|masterclass|hands.on training)\b")
FOLLOW_UP = rule(r"^(?:(?:本期|这期|本视频|视频中|本节|带你|[一二三四五六七八九十0-9]+分钟).{0,12})?"
                 r"(?:手把手|教你|教会你|讲透|弄懂|搞懂|演示如何|附(?:完整|详细|操作|图文|视频|[a-z0-9. -]){0,16}教程|"
                 r"(?:一个|一套|一份)(?:完整|详细)?教程)")
REFERENCE = rule(r"(?:如何|怎么)(?:实现|做到|操作|配置)|具体(?:步骤|操作)|这个方法")
NEWS = rule(r"新闻|融资|行业(?:报告|动态|研报)|政策解读|市场(?:规模|前景|分析)|(?:模型|AI)\s*学会了")


def _clauses(value):
    if not isinstance(value, str):
        return
    text = SOCIAL.sub(" ", WEB_LINK.sub(" ", unicodedata.normalize("NFKC", value)))
    text = PROMO_BLOCK.split(text, maxsplit=1)[0]
    for raw in CLAUSES.split(text):
        clause = raw.strip()
        if not clause or PROMOTION.search(clause) or re.fullmatch(r"(?:AI|人工智能|AIGC)", clause, re.I):
            continue
        yield CHARACTER_NAME.sub(" ", CREDIT.sub(" ", clause))


def classify_video(body):
    """Return the narrowest matching scope. AI全网 includes both AI scopes."""
    if not isinstance(body, dict) or body.get("content_type", "video") != "video":
        return "all"
    fields = [list(_clauses(body.get(key))) for key in ("title", "description", "body", "text")]
    # Device names and the individual features of a review often occur in
    # separate sentences. Specific model names and AI capabilities still count.
    device_pitch = DEVICE_PITCH.search(" ".join(fields[0])) and any(
        DEVICE.search(clause) for field in fields for clause in field
    )
    scope = "all"
    related = False
    for clauses in fields:
        field_has_ai = False
        for clause in clauses:
            # A short instructional phrase can refer back to the preceding
            # topic. Across intervening sentences require a direct reference.
            if FOLLOW_UP.search(clause) and (related or (field_has_ai and REFERENCE.search(clause))):
                return "education"
            text = DEVICE_LABEL.sub(" ", clause)
            if device_pitch:
                text = GENERIC_AI.sub(" ", text)
            subject = SUBJECT.search(text)
            if not subject:
                related = related and bool(re.fullmatch(r"从.{1,8}到.{1,8}", text))
                continue
            scope = "ai_all"
            related = not NEWS.search(text)
            if not related:
                continue
            field_has_ai = True
            if (SCHOOL_AI.search(text) or TEACH.search(text) or LESSON.search(text)
                    or re.search(r"(学会|学习)\s*$", text[:subject.start()])):
                return "education"
    return scope
