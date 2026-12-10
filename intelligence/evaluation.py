"""Frozen blind samples and separate human and assisted label histories. Writes share the caller's transaction."""
import hashlib
import json

from .store import config, keywords, pack, stamp

CLASSES = ("A", "B", "C", "D", "E")
ORIGINS = ("human", "codex")
LABEL_FIELDS = ("version", "category", "relevance", "annotator", "labeled_at", "reason")
SCHEMA = """
CREATE TABLE IF NOT EXISTS education_eval_sample (
    id TEXT PRIMARY KEY NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('content','scenario')),
    source TEXT NOT NULL, source_url TEXT, content_id TEXT, evidence_id TEXT, observed_at REAL,
    body TEXT NOT NULL, analysis TEXT NOT NULL, input_version TEXT NOT NULL, created_at REAL NOT NULL,
    CHECK((kind='scenario' AND content_id IS NULL AND evidence_id IS NULL AND source_url IS NULL)
       OR (kind='content' AND content_id IS NOT NULL AND evidence_id IS NOT NULL
           AND source_url IS NOT NULL AND observed_at IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS education_eval_content ON education_eval_sample(content_id);
CREATE TABLE IF NOT EXISTS education_eval_label (
    sample_id TEXT NOT NULL REFERENCES education_eval_sample(id), version INTEGER NOT NULL CHECK(version>0),
    category TEXT NOT NULL CHECK(category IN ('A','B','C','D','E')),
    relevance REAL NOT NULL CHECK(relevance BETWEEN 0 AND 100), annotator TEXT NOT NULL,
    origin TEXT NOT NULL CHECK(origin IN ('human','codex')), reason TEXT,
    labeled_at REAL NOT NULL, PRIMARY KEY(sample_id, origin, version), CHECK(origin='human' OR reason IS NOT NULL)
);
"""

# Prior predictions and production-side manual overrides are never returned by the blind-sample endpoint.
_LABEL_COLUMNS = ", ".join(f"{origin}.{field} AS {origin}_{field}" for origin in ORIGINS for field in LABEL_FIELDS)
_ROWS = "SELECT s.*, " + _LABEL_COLUMNS + " FROM education_eval_sample s " + " ".join(
    f"""LEFT JOIN education_eval_label {origin} ON {origin}.sample_id=s.id AND {origin}.origin='{origin}'
        AND {origin}.version=(SELECT MAX(v.version) FROM education_eval_label v
                              WHERE v.sample_id=s.id AND v.origin='{origin}')""" for origin in ORIGINS
)


def _hash(data):
    encoded = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def _string(value, name, maximum, *, optional=False):
    if not isinstance(value, str) or len(value.strip()) > maximum or (not optional and not value.strip()):
        raise ValueError(f"{name}须为{'最多' if optional else '1 至'} {maximum} 字的文本")
    return value.strip()


def _readable_text(body, analysis):
    parts = []
    for key in ("description", "summary", "body", "text", "tags", "topics", "publisher_label", "publisher_context"):
        value = body.get(key)
        for item in value if isinstance(value, list) else [value]:
            if isinstance(item, str) and item.strip():
                parts.append(item.strip())
    for segment in analysis.get("segments") or []:
        if isinstance(segment, dict) and isinstance(segment.get("evidence_text"), str):
            parts.append(segment["evidence_text"])
    for group in analysis.get("demand_signals") or []:
        if isinstance(group, dict):
            for item in [group, *(group.get("sources") or [])]:
                if isinstance(item, dict):
                    excerpt = item.get("question") or item.get("text")
                    if isinstance(excerpt, str):
                        parts.append(excerpt)
    title = body.get("title")
    return "\n".join(s for s in dict.fromkeys(parts) if s != title)


def _latest(row, origin):
    if row[f"{origin}_version"] is None:
        return None
    return dict({field: row[f"{origin}_{field}"] for field in LABEL_FIELDS}, origin=origin)


def _view(row, include_assisted=False):
    body, analysis = json.loads(row["body"]), json.loads(row["analysis"])
    result = {key: row[key] for key in ("id", "kind", "source", "source_url", "content_id", "evidence_id",
                                        "observed_at", "input_version", "created_at")}
    result.update(title=body.get("title"), text=_readable_text(body, analysis), label=_latest(row, "human"))
    if include_assisted:
        result["assisted_label"] = _latest(row, "codex")
    return result


def _find(c, sid):
    row = c.execute(_ROWS + " WHERE s.id=?", (sid,)).fetchone()
    if row is None:
        raise ValueError("盲标样本不存在")
    return row


def listing(c, include_assisted=False):
    return [_view(row, include_assisted) for row in c.execute(_ROWS + " ORDER BY s.created_at,s.id")]


def sample(c, data):
    if not isinstance(data, dict):
        raise ValueError("盲标样本须为对象")
    kind = data.get("kind")
    content_id = evidence_id = source_url = observed_at = None
    if kind == "content":
        from . import hotspots
        from .jobs import url

        if set(data) != {"kind", "content_id"}:
            raise ValueError("真实样本只接受已有内容 ID")
        content_id = _string(data["content_id"], "内容 ID", 256)
        try:
            body, analysis, row = hotspots.classifier_inputs(c, content_id)
        except LookupError as exc:
            raise ValueError("找不到原始内容") from exc
        if not row["evidence_id"] or row["observed_at"] is None or not row["source_url"]:
            raise ValueError("找不到带有来源证据的内容快照")
        url(row["source_url"])
        if not body.get("title") and not _readable_text(body, analysis):
            raise ValueError("内容没有可供标注的文本")
        source, evidence_id, observed_at = row["platform"], row["evidence_id"], row["observed_at"]
        source_url = url(body.get("original_url") or body.get("url"))
    elif kind == "scenario":
        if set(data) - {"kind", "title", "text", "source"}:
            raise ValueError("测试场景仅接受题目、正文和题单来源")
        source = _string(data.get("source"), "题单来源", 256)
        title = _string(data.get("title"), "题目", 4000)
        body = {"title": title, "text": _string(data.get("text", ""), "正文", 32000, optional=True)}
        analysis = {}
    else:
        raise ValueError("样本类型须为 content 或 scenario")

    input_version = _hash([body, analysis])
    sid = _hash([kind, source, source_url, content_id, evidence_id, observed_at, input_version])
    c.execute("""INSERT INTO education_eval_sample
                 (id,kind,source,source_url,content_id,evidence_id,observed_at,body,analysis,input_version,created_at)
                 VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING""",
              (sid, kind, source, source_url, content_id, evidence_id, observed_at,
               pack(body), pack(analysis), input_version, stamp()))
    return _view(_find(c, sid))


def seed(c):
    """Fill up to five distinct evidence-backed content items per platform, independent of predictions."""
    from . import operation_progress as progress
    progress.declare('evaluation_seed', '提取标注样本', ['读取已有来源', '按平台筛选可追溯样本', '保存抽样结果'])
    progress.advance(0, 20)
    added = []
    platforms = c.execute("SELECT DISTINCT platform FROM raw_content ORDER BY platform").fetchall()
    for index, (platform,) in enumerate(platforms):
        progress.advance(1, 30+60*index/max(1,len(platforms)), detail='核对 '+platform+' 来源证据', unit_current=index, unit_total=len(platforms), unit_label='个平台')
        count = c.execute("""SELECT COUNT(DISTINCT content_id) FROM education_eval_sample
                             WHERE kind='content' AND source=?""", (platform,)).fetchone()[0]
        if count >= 5:
            continue
        candidates = c.execute("""SELECT r.id FROM raw_content r JOIN metric_snapshot s ON s.id=(
                                      SELECT v.id FROM metric_snapshot v WHERE v.content=r.id
                                      ORDER BY v.at DESC,v.id DESC LIMIT 1)
                                  JOIN source_evidence e ON e.id=s.evidence AND e.platform=r.platform
                                  WHERE r.platform=? AND COALESCE(json_extract(r.body,'$.content_type'),'')!='comment'
                                  AND NOT EXISTS (SELECT 1 FROM education_eval_sample x WHERE x.content_id=r.id)
                                  ORDER BY r.external_id,r.id""", (platform,))
        for row in candidates:
            try:
                result = sample(c, {"kind": "content", "content_id": row["id"]})
            except ValueError:
                # Legacy observations can lack a usable source URL or human-readable text.
                continue
            added.append(result["id"])
            count += 1
            if count == 5:
                break
    progress.advance(2, 100, unit_current=len(platforms), unit_total=len(platforms), unit_label='个平台')
    return {"added": len(added), "sample_ids": added}


def label(c, sample_id, data):
    if not isinstance(data, dict) or set(data) - {"category", "relevance", "annotator", "expected_version", "origin", "reason"}:
        raise ValueError("标注请求字段无效")
    category, relevance = data.get("category"), data.get("relevance")
    if category not in CLASSES or type(relevance) not in (int, float) or not 0 <= relevance <= 100:
        raise ValueError("人工类别须为 A 至 E，相关度须为 0 至 100 的数值")
    annotator = _string(data.get("annotator"), "标注人", 120)
    origin = data.get("origin", "human")
    if origin not in ORIGINS:
        raise ValueError("标注来源须为 human 或 codex")
    if origin == "human" and annotator.casefold() == "codex":
        raise ValueError("Codex 辅助标注须指定 origin=codex 和理由")
    reason = data.get("reason")
    if reason is not None or origin == "codex":
        reason = _string(reason, "标注理由", 2000, optional=origin == "human") or None
    expected = data.get("expected_version", 0)
    if type(expected) is not int or expected < 0:
        raise ValueError("标注版本须为非负整数")
    row = _find(c, sample_id)
    previous = _latest(row, origin)
    version = previous["version"] if previous else 0
    if previous and expected in (version - 1, version) and (category, relevance, annotator, reason) == (
            previous["category"], previous["relevance"], previous["annotator"], previous["reason"]):
        return _view(row, include_assisted=origin == "codex")
    if version != expected:
        raise ValueError("标注版本已变更，请刷新后重试")
    c.execute("""INSERT INTO education_eval_label(sample_id,origin,version,category,relevance,annotator,reason,labeled_at)
                 VALUES(?,?,?,?,?,?,?,?)""", (sample_id, origin, version + 1, category, relevance, annotator, reason, stamp()))
    return _view(_find(c, sample_id), include_assisted=origin == "codex")


def _metrics(pairs, total):
    matrix = {actual: dict.fromkeys(CLASSES, 0) for actual in CLASSES}
    errors = {actual: [] for actual in CLASSES}
    for actual, predicted, error in pairs:
        matrix[actual][predicted] += 1
        errors[actual].append(error)
    by_class = {}
    for actual, values in errors.items():
        count = len(values)
        by_class[actual] = {"labeled": count, "correct": matrix[actual][actual],
                            "accuracy": matrix[actual][actual] / count if count else None,
                            "relevance_mae": sum(values) / count if count else None}
    missing = [key for key in CLASSES if not errors[key]]
    labeled = len(pairs)
    correct = sum(matrix[key][key] for key in CLASSES)
    return {"status": "no_labels" if not labeled else "partial_coverage" if missing else "covered",
            "total": total, "labeled": labeled, "unlabeled": total - labeled, "correct": correct,
            "accuracy": correct / labeled if labeled else None,
            "relevance_mae": sum(error for _, _, error in pairs) / labeled if labeled else None,
            "confusion_matrix": matrix, "by_class": by_class, "missing_classes": missing}


def evaluate(c, sample_ids=None):
    """Classify each frozen input once. Human and assisted judgments have independent denominators."""
    from . import classifier

    cfg, terms = config(c), keywords(c)
    groups = {origin: {"content": [], "scenario": []} for origin in ORIGINS}
    totals = {"content": 0, "scenario": 0}
    cases = {origin: [] for origin in ORIGINS}
    selected = " WHERE s.id IN (SELECT value FROM json_each(?))" if sample_ids is not None else ""
    params = (json.dumps(sorted(set(sample_ids))),) if sample_ids is not None else ()
    for row in c.execute(_ROWS + selected + " ORDER BY s.id", params):
        kind = row["kind"]
        totals[kind] += 1
        if all(row[f"{origin}_version"] is None for origin in ORIGINS):
            continue
        prediction = classifier.classify(json.loads(row["body"]), json.loads(row["analysis"]), terms, cfg)
        category, score = prediction["category"], prediction["score"]
        for origin in ORIGINS:
            reference = _latest(row, origin)
            if reference is None:
                continue
            error = abs(score - reference["relevance"])
            groups[origin][kind].append((reference["category"], category, error))
            cases[origin].append({"sample_id": row["id"], "kind": kind, "input_version": row["input_version"],
                                  "label_version": reference["version"], "category": reference["category"],
                                  "relevance": reference["relevance"], "predicted_category": category,
                                  "predicted_relevance": score, "absolute_error": error})
    reports = {}
    for origin, by_kind in groups.items():
        reports[origin] = dict(_metrics(by_kind["content"] + by_kind["scenario"], sum(totals.values())),
                               by_kind={k: _metrics(pairs, totals[k]) for k, pairs in by_kind.items()},
                               cases=cases[origin])
    return dict(reports["human"], by_origin=reports, algorithm_version=classifier.ALGORITHM_VERSION,
                parameters_hash=_hash([classifier.classifier_settings(cfg.get("classifier")), terms]))
