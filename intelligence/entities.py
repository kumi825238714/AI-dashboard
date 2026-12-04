"""Unified read models and local, versioned production records."""
import json
import re
from urllib.parse import urlsplit

from . import catalog


SCHEMA = """
CREATE VIEW IF NOT EXISTS content_item AS
SELECT r.id, r.platform, r.external_id, json_extract(r.body, '$.content_type') AS content_type,
       json_extract(r.body, '$.title') AS title, json_extract(r.body, '$.url') AS url,
       CASE WHEN json_type(r.body, '$.original_url') IS NOT NULL THEN json_extract(r.body, '$.original_url')
            WHEN coalesce(json_extract(r.body, '$.url_kind'),'') NOT IN ('parent_note','topic_search','canonical_from_id')
                 AND json_extract(r.body, '$.content_type') IS NOT 'hot_topic' THEN json_extract(r.body, '$.url')
       END AS original_url,
       json_extract(r.body, '$.author') AS author, json_extract(r.body, '$.published_at') AS published_at,
       coalesce(json_extract(r.body, '$.summary'), json_extract(r.body, '$.description')) AS summary,
       json_extract(r.body, '$.tags') AS platform_tags,
       r.first_seen, r.last_seen, s.id AS snapshot_id, s.at AS observed_at, s.metrics,
       CASE WHEN json_type(s.analysis, '$.keyword_matches')='array' THEN (
           SELECT json_group_array(json_extract(m.value, '$.term'))
           FROM json_each(s.analysis, '$.keyword_matches') m
       ) END AS keyword_tags,
       coalesce(json_extract(s.analysis, '$.education_categories'),
                CASE WHEN json_type(s.analysis, '$.keyword_matches')='array' THEN (
                    SELECT json_group_array(json_object('category', category, 'subcategory', subcategory))
                    FROM (SELECT DISTINCT json_extract(k.body, '$.category') AS category,
                                json_extract(k.body, '$.subcategory') AS subcategory
                          FROM json_each(s.analysis, '$.keyword_matches') m
                          JOIN keywords k ON k.id=json_extract(m.value, '$.id')
                          ORDER BY category, subcategory)
                ) END) AS industry_categories,
       s.evidence AS evidence_id, e.task AS collection_task_id, e.collected_at,
       e.source_url, json_extract(r.body, '$.source_type') AS source_type,
       cs.status AS data_quality_status
FROM raw_content r
LEFT JOIN metric_snapshot s ON s.id=(SELECT id FROM metric_snapshot
                                     WHERE content=r.id ORDER BY at DESC, id DESC LIMIT 1)
LEFT JOIN source_evidence e ON e.id=s.evidence
LEFT JOIN collection_status cs ON cs.task=e.task;

CREATE VIEW IF NOT EXISTS production_task AS
SELECT t.id, t.kind, t.state, json_extract(t.input, '$.business_id') AS business_id,
       json_extract(t.input, '$.input_version') AS input_version,
       json_extract(t.input, '$.content_id') AS content_id,
       (SELECT json_group_array(parent) FROM deps WHERE task=t.id) AS dependencies,
       t.created, t.started, t.ended
FROM tasks t WHERE t.kind IN ('topics','script','seedance_prompt');

CREATE VIEW IF NOT EXISTS topic AS
SELECT 'topic:' || t.id || ':' || json_extract(j.value, '$.content_id') AS id,
       t.id AS task_id, 1 AS version, json_extract(t.output, '$.keyword_version') AS input_version,
       json_extract(j.value, '$.idea') AS idea, json_extract(j.value, '$.content_id') AS content_id,
       json_extract(j.value, '$.url') AS source_url, json_extract(j.value, '$.evidence') AS evidence_id,
       json_extract(j.value, '$.terms') AS keyword_tags, json_extract(j.value, '$.score') AS score,
       t.ended AS saved_at
FROM tasks t, json_each(t.output, '$.candidates') j
WHERE t.kind='topics' AND t.state='success' AND json_type(j.value, '$.idea')='text';

CREATE TABLE IF NOT EXISTS production_draft_version (
    task_id TEXT NOT NULL REFERENCES tasks(id), version INTEGER NOT NULL CHECK(version>=1),
    saved_at REAL, provider TEXT, model TEXT, draft TEXT NOT NULL,
    PRIMARY KEY(task_id, version)
);
CREATE TABLE IF NOT EXISTS script_reading_evidence (
    measurement_id TEXT PRIMARY KEY, script_id TEXT NOT NULL, script_version INTEGER NOT NULL,
    measured_at REAL NOT NULL, origin TEXT NOT NULL, timings TEXT NOT NULL, validation TEXT NOT NULL,
    FOREIGN KEY(script_id,script_version) REFERENCES production_draft_version(task_id,version)
);
CREATE INDEX IF NOT EXISTS script_reading_version ON script_reading_evidence(script_id,script_version,measured_at);
CREATE TRIGGER IF NOT EXISTS save_production_draft AFTER UPDATE OF output ON tasks
WHEN NEW.kind IN ('script','seedance_prompt') AND NEW.output IS NOT OLD.output
     AND json_type(NEW.output, '$.draft')='object' AND json_type(NEW.output, '$.version')='integer'
BEGIN
    INSERT INTO production_draft_version(task_id,version,saved_at,provider,model,draft)
    VALUES(NEW.id,json_extract(NEW.output,'$.version'),NEW.ended,json_extract(NEW.output,'$.provider'),
           json_extract(NEW.output,'$.model'),json_extract(NEW.output,'$.draft'));
END;
-- Older task rows retained just their most recent draft. Only recover that saved version.
INSERT INTO production_draft_version(task_id,version,saved_at,provider,model,draft)
SELECT t.id, json_extract(t.output,'$.version'),
       (SELECT l.at FROM logs l WHERE l.task=t.id AND l.state='review' ORDER BY l.seq DESC LIMIT 1),
       json_extract(t.output,'$.provider'), json_extract(t.output,'$.model'), json_extract(t.output,'$.draft')
FROM tasks t WHERE t.kind IN ('script','seedance_prompt') AND json_type(t.output,'$.draft')='object'
     AND json_type(t.output,'$.version')='integer' AND json_extract(t.output,'$.version')>=1
ON CONFLICT(task_id,version) DO NOTHING;

CREATE VIEW IF NOT EXISTS script AS
SELECT d.task_id AS id, d.version, t.business_id, t.input_version, t.content_id, t.dependencies,
       json_extract(d.draft,'$.source_url') AS source_url, json_extract(d.draft,'$.text') AS text,
       json_extract(d.draft,'$.duration_seconds') AS duration_seconds, d.provider, d.model, d.saved_at
FROM production_task t JOIN production_draft_version d ON d.task_id=t.id WHERE t.kind='script';

CREATE VIEW IF NOT EXISTS prompt AS
SELECT d.task_id AS id, d.version, t.business_id, t.input_version, t.content_id, t.dependencies,
       json_extract(d.draft,'$.source_url') AS source_url, json_extract(d.draft,'$.text') AS text,
       json_extract(d.draft,'$.duration_seconds') AS duration_seconds, d.provider, d.model, d.saved_at
FROM production_task t JOIN production_draft_version d ON d.task_id=t.id WHERE t.kind='seedance_prompt';

CREATE TABLE IF NOT EXISTS storyboard (
    id TEXT NOT NULL, version INTEGER NOT NULL CHECK(version>=1),
    script_id TEXT NOT NULL, script_version INTEGER NOT NULL, shots TEXT NOT NULL,
    saved_at REAL NOT NULL, PRIMARY KEY(id,version), UNIQUE(script_id,script_version,version),
    FOREIGN KEY(script_id,script_version) REFERENCES production_draft_version(task_id,version)
);
CREATE TABLE IF NOT EXISTS publish_metric (
    id TEXT PRIMARY KEY NOT NULL, script_id TEXT NOT NULL, script_version INTEGER NOT NULL,
    platform TEXT NOT NULL, external_id TEXT NOT NULL, published_url TEXT NOT NULL, published_at REAL,
    observed_at REAL NOT NULL, source_url TEXT NOT NULL, provenance TEXT NOT NULL,
    metrics TEXT NOT NULL, saved_at REAL NOT NULL, UNIQUE(platform,external_id,observed_at),
    FOREIGN KEY(script_id,script_version) REFERENCES production_draft_version(task_id,version)
);
"""

READ_KINDS = ("content_item", "metric_snapshot", "production_task", "topic", "script", "prompt",
              "storyboard", "publish_metric", "script_reading_evidence")
WRITE_KINDS = ("storyboard", "publish_metric")
_JSON_COLUMNS = {"metrics", "platform_tags", "keyword_tags", "industry_categories", "shots", "dependencies", "timings", "validation"}
_ORDER = {"content_item": "last_seen DESC, id", "metric_snapshot": "s.at DESC, s.id",
          "production_task": "created DESC, id", "topic": "saved_at DESC, id",
          "script": "saved_at DESC, id, version DESC", "prompt": "saved_at DESC, id, version DESC",
          "script_reading_evidence": "measured_at DESC, measurement_id",
          "storyboard": "s.saved_at DESC, s.id, s.version DESC", "publish_metric": "observed_at DESC, id"}
_STORYBOARD = """SELECT s.*, d.content_id, d.source_url FROM storyboard s
                 JOIN script d ON d.id=s.script_id AND d.version=s.script_version"""
_SNAPSHOT = """SELECT s.id, s.content AS content_id, s.at AS observed_at, s.metrics,
                      s.evidence AS evidence_id, e.source_url, e.collected_at, cs.status AS data_quality_status
               FROM metric_snapshot s LEFT JOIN source_evidence e ON e.id=s.evidence
               LEFT JOIN collection_status cs ON cs.task=e.task"""
_METRICS = ("views", "likes", "comments", "favorites", "shares")
_PLATFORM_HOSTS = {"douyin": ("douyin.com", "iesdouyin.com"),
                   "xiaohongshu": ("xiaohongshu.com", "xhslink.com", "rednote.com"),
                   "bilibili": ("bilibili.com", "b23.tv")}


def _row(row):
    return {key: json.loads(value) if key in _JSON_COLUMNS and value is not None else value
            for key, value in dict(row).items()}


def list_records(c, kind):
    if kind not in READ_KINDS:
        raise ValueError("未知的实体类型")
    query = {"storyboard": _STORYBOARD, "metric_snapshot": _SNAPSHOT}.get(kind, "SELECT * FROM " + kind)
    return [_row(row) for row in c.execute(query + " ORDER BY " + _ORDER[kind])]


def _text(value, label, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"{label}须为 1 至 {limit} 字符的文本")
    return value.strip()


def _fields(data, allowed):
    if not isinstance(data, dict) or data.keys() - allowed:
        raise ValueError("记录包含不支持的字段或格式不正确")


def _script(c, data):
    script_id = _text(data.get("script_id"), "脚本 ID", 128)
    version = catalog.integer(data.get("script_version"), 1, 2147483647)
    row = c.execute("SELECT * FROM script WHERE id=? AND version=?", (script_id, version)).fetchone()
    if row is None:
        raise ValueError("引用的脚本版本不存在")
    return row


def _storyboard(c, data):
    from .store import pack, stamp

    _fields(data, {"script_id", "script_version", "version", "shots"})
    script = _script(c, data)
    version = catalog.integer(data.get("version"), 1, 2147483647)
    shots = data.get("shots")
    if not isinstance(shots, list) or not 1 <= len(shots) <= 600:
        raise ValueError("分镜至少需要一个镜头，最多 600 个")
    saved = json.loads(c.execute("SELECT draft FROM production_draft_version WHERE task_id=? AND version=?",
                                  (script["id"], script["version"])).fetchone()[0])
    if saved.get("format_version") == "short-script-v1":
        from . import short_script
        normalized = short_script.validate_board(c, saved, shots, _text)
    else:
        normalized = []
        for shot in shots:
            _fields(shot, {"visual", "duration_seconds", "narration"})
            narration = shot.get("narration")
            normalized.append({"visual": _text(shot.get("visual"), "镜头画面", 2000),
                               "duration_seconds": catalog.integer(shot.get("duration_seconds"), 1, 600),
                               "narration": None if narration is None else _text(narration, "旁白", 2000)})
        if sum(s["duration_seconds"] for s in normalized) != script["duration_seconds"]:
            raise ValueError("分镜总时长须与引用脚本一致")
    board_id = f"storyboard:{script['id']}:{script['version']}"
    where = " WHERE s.id=? AND s.version=?"
    key = (board_id, version)
    existing = c.execute(_STORYBOARD + where, key).fetchone()
    if existing:
        if json.loads(existing["shots"]) != normalized:
            raise ValueError("该分镜版本已有不同内容")
        return _row(existing)
    previous = c.execute("SELECT max(version) FROM storyboard WHERE id=?", (board_id,)).fetchone()[0]
    if version != (previous or 0) + 1:
        raise ValueError("分镜版本须从 1 开始连续递增")
    c.execute("INSERT INTO storyboard(id,version,script_id,script_version,shots,saved_at) VALUES(?,?,?,?,?,?)",
              (board_id, version, script["id"], script["version"], pack(normalized), stamp()))
    return _row(c.execute(_STORYBOARD + where, key).fetchone())


def _url(value, label):
    from .jobs import url

    value = _text(value, label, 4096)
    if any(char.isspace() or ord(char) < 32 for char in value):
        raise ValueError(f"{label}无效")
    url(value)
    urlsplit(value).port  # Validate explicit ports as well as the hostname.
    return value


def _post_identity(platform, external_id, published_url):
    parsed = urlsplit(published_url)
    if not any(parsed.hostname == suffix or parsed.hostname.endswith("." + suffix) for suffix in _PLATFORM_HOSTS[platform]):
        raise ValueError("作品链接与发布平台不匹配")
    paths = {"bilibili": r"/video/([^/]+)/?", "douyin": r"/(?:share/)?(?:video|note)/([^/]+)/?",
             "xiaohongshu": r"/(?:explore|discovery/item)/([^/]+)/?"}
    match = re.fullmatch(paths[platform], parsed.path)
    if not parsed.path.strip("/"):
        raise ValueError("请输入具体作品的链接")
    if platform == "xiaohongshu":
        external_id = external_id.lower()
    if match and (match[1].lower() if platform == "xiaohongshu" else match[1]) != external_id:
        raise ValueError("作品链接中的内容 ID 与平台作品 ID 不一致")
    return external_id


def _publish_metric(c, data):
    from .jobs import observed
    from .store import pack, stamp, uid

    _fields(data, {"script_id", "script_version", "platform", "external_id", "published_url", "published_at",
                   "observed_at", "source_url", "provenance", "metrics"})
    script = _script(c, data)
    platform = data.get("platform")
    if platform not in catalog.PLATFORMS:
        raise ValueError("发布平台无效")
    external_id = _text(data.get("external_id"), "平台作品 ID", 256)
    published_url = _url(data.get("published_url"), "作品链接")
    external_id = _post_identity(platform, external_id, published_url)
    observed_at = observed(data.get("observed_at"))
    published_at = observed(data["published_at"]) if data.get("published_at") is not None else None
    if published_at is not None and observed_at < published_at:
        raise ValueError("观测时间不能早于发布时间")
    metrics = data.get("metrics")
    _fields(metrics, set(_METRICS))
    if not any(v is not None for v in metrics.values()):
        raise ValueError("至少需要一项已观测的发布指标")
    counts = {k: None if metrics.get(k) is None else catalog.integer(metrics[k], 0, 2**63-1) for k in _METRICS}
    values = {"script_id": script["id"], "script_version": script["version"], "platform": platform,
              "external_id": external_id, "published_url": published_url, "published_at": published_at,
              "observed_at": observed_at, "source_url": _url(data.get("source_url"), "数据来源"),
              "provenance": _text(data.get("provenance"), "出处说明", 2000), "metrics": counts}
    existing = c.execute("SELECT * FROM publish_metric WHERE platform=? AND external_id=? AND observed_at=?",
                         (platform, external_id, observed_at)).fetchone()
    if existing:
        saved = _row(existing)
        if any(saved[k] != v for k, v in values.items()):
            raise ValueError("该作品在同一观测时间已有不同记录")
        return saved
    if c.execute("""SELECT 1 FROM publish_metric WHERE platform=? AND external_id=?
                    AND (script_id!=? OR script_version!=?) LIMIT 1""",
                 (platform, external_id, script["id"], script["version"])).fetchone():
        raise ValueError("该作品已关联到其他脚本版本")
    result = dict(values, id=uid(), saved_at=stamp())
    c.execute("""INSERT INTO publish_metric(id,script_id,script_version,platform,external_id,published_url,
                 published_at,observed_at,source_url,provenance,metrics,saved_at)
                 VALUES(:id,:script_id,:script_version,:platform,:external_id,:published_url,
                        :published_at,:observed_at,:source_url,:provenance,:metrics,:saved_at)""",
              dict(result, metrics=pack(counts)))
    return result


def record(c, kind, data):
    """Save in the caller's transaction. A metric documents an existing external observation."""
    if kind == "storyboard":
        return _storyboard(c, data)
    if kind == "publish_metric":
        return _publish_metric(c, data)
    raise ValueError("此实体通过原有采集、分析或草稿流程保存")
