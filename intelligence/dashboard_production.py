"""Evidence-bound, local editorial workflow. No inference, rendering or publication calls."""
import hashlib
import json
import re
from datetime import date
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit

from . import catalog, entities, hotspots, jobs, original_topics, short_script
from .public_export import TOKEN
from .store import config, keywords, log, pack, stamp, uid


SCHEMA = """
CREATE TABLE IF NOT EXISTS dashboard_production_event (
    event_id TEXT PRIMARY KEY NOT NULL, revision INTEGER NOT NULL, body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dashboard_production_action (
    id TEXT PRIMARY KEY NOT NULL, event_id TEXT NOT NULL REFERENCES dashboard_production_event,
    revision INTEGER NOT NULL, request_key TEXT NOT NULL, fingerprint TEXT NOT NULL,
    action TEXT NOT NULL, role TEXT NOT NULL, note TEXT, at REAL NOT NULL,
    UNIQUE(event_id,request_key), UNIQUE(event_id,revision)
);
"""
METHOD = "本地规则生成原创结构草稿，人工核稿；引用采集记录"
DURATIONS = (5, 10, 15, 20, 25, 30)
STAGES = ("topics", "scripts", "storyboards", "prompts", "plans")
FIELDS = {
    "generate_topics": ("count", "directions"), "set_topic": ("topic_id", "decision", "note"),
    "edit_topic": ("topic_id", *original_topics.EDITABLE), "favorite_topic": ("topic_id", "enabled"),
    "generate_script": ("topic_id", "duration_seconds", "target_platform", "target_audience", "script_type", "creative_brief"),
    "edit_script": ("script_id", "text", "shot_index", "patch", "shots"),
    "measure_script": ("script_id", "recordings"), "resize_script": ("script_id", "duration_seconds"),
    "regenerate_script": ("script_id", "shot_index"),
    "submit_script": ("script_id",), "review_script": ("script_id", "approve", "note"),
    "generate_storyboard": ("script_id",), "edit_storyboard": ("storyboard_id", "shots"),
    "generate_prompt": ("storyboard_id", "shot_index"), "edit_prompt": ("prompt_id", "text", "shot_index"),
    "plan": ("prompt_id", "owner", "due_date"),
}


def _text(value, label, limit):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit or TOKEN.search(unquote(value)):
        raise ValueError(f"{label}无效")
    return value.strip()


def _url(value):
    if not isinstance(value, str) or any(ch.isspace() for ch in value):
        return None
    try:
        u = urlsplit(value)
        if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password or TOKEN.search(unquote(u.path)):
            return None
        identity_keys = {"id", "docid", "articleid", "newsid", "itemid", "aid", "bvid", "mid", "idx", "__biz"}
        keep = [(key, val) for key, val in parse_qsl(u.query) if key.lower() in identity_keys
                and re.fullmatch(r"[A-Za-z0-9_+/=-]{1,150}", val) and not TOKEN.search(val)]
        return u._replace(query=urlencode(keep), fragment="").geturl()
    except ValueError:
        return None


def _card(c, event_id):
    event = hotspots._one_event(c, event_id)
    if not event["members"]:
        raise LookupError("热点事件已没有来源")
    card = hotspots._card(c, event, keywords(c), config(c), stamp())
    sources = []
    for ref in card["sources"]:
        link = _url(ref.get("original_url") or ref.get("url"))
        acquisition = _url(ref.get("source_url"))
        verified = c.execute("""SELECT 1 FROM metric_snapshot s JOIN source_evidence e ON e.id=s.evidence
                            JOIN collection_status cs ON cs.evidence=e.id AND cs.task=e.task
                            WHERE s.id=? AND s.content=? AND e.id=? AND e.platform=?
                            AND cs.status IN ('success','partial')""",
                             (ref["snapshot_id"], ref["content_id"], ref["evidence_id"], ref["platform"])).fetchone()
        if link and verified and acquisition:
            sources.append({k: ref[k] for k in ("content_id", "evidence_id", "snapshot_id", "platform",
                                                "title", "observed_at")} | {"url": link, "source_url": acquisition})
    allow = bool(card["allow_script"] and sources and len(sources) == len(card["sources"]))
    return {"event_id": event_id, "title": card["title"], "source_version": card["version"], "sources": sources,
            "allow_script": allow, "gate_reason": None if allow else "；".join(card["risks"]) or
            ("来源与成功快照不匹配" if len(sources) != len(card["sources"]) else card["action"]),
            "knowledge_points": card["knowledge_points"], "audience": card["audience"],
            "real_questions": [{k: q.get(k) for k in ("question", "category", "field", "content_id", "sample_content_id",
                               "evidence_id", "snapshot_id", "observed_at")} | {"url": _url(q.get("url"))}
                               for q in card["real_questions"]]}


def _saved(c, event_id):
    row = c.execute("SELECT revision,body FROM dashboard_production_event WHERE event_id=?", (event_id,)).fetchone()
    if row:
        return json.loads(row["body"]), row["revision"]
    return {k: [] for k in STAGES} | {"inputs": {}}, 0


def _item(state, stage, item_id):
    row = next((r for r in state[stage] if r["id"] == item_id), None)
    if not row:
        raise ValueError("指定记录不属于此热点或尚未创建")
    return row


def _history(item, **values):
    previous = {k: v for k, v in item.items() if k != "history"}
    if previous:
        item.setdefault("history", []).append(previous)
    item.update(values, saved_at=stamp())
    item.setdefault("history", [])


def _current(state, item, stage, source_version):
    if stage == "topics":
        return item["source_version"] == source_version
    parent_stage, ref = {"scripts": ("topics", "topic"), "storyboards": ("scripts", "script"),
                         "prompts": ("storyboards", "storyboard"), "plans": ("prompts", "prompt")}[stage]
    parent = _item(state, parent_stage, item[ref + "_id"])
    return (item[ref + "_version"] == parent["version"] and _current(state, parent, parent_stage, source_version)
            and (parent_stage != "topics" or parent["state"] == "accepted")
            and (parent_stage != "scripts" or parent["state"] == "approved"))


def event_state(c, event_id, *, include_topic_inputs=True):
    state, revision = _saved(c, event_id)
    try:
        card = _card(c, event_id)
        live = True
    except LookupError:
        if not revision:
            raise
        card = dict(state["last_input"], allow_script=False, gate_reason="原热点已合并或移除，历史版本可查")
        live = False
    for stage in STAGES:
        for row in state[stage]:
            row["current"] = bool(card["allow_script"] and _current(state, row, stage, card["source_version"]))
    actions = [dict(r) for r in c.execute("""SELECT id,revision,action,role,note,at FROM dashboard_production_action
                                              WHERE event_id=? ORDER BY revision DESC""", (event_id,))]
    result = dict(state, **card, revision=revision, durations=list(DURATIONS), method=METHOD, actions=actions,
                  script_types=list(short_script.TYPES), directions=list(original_topics.DIRECTIONS), topic_agent_version=original_topics.VERSION)
    if include_topic_inputs:
        inputs = original_topics.evidence(c, card) if live else None
        result.update(input_evidence=inputs, available_directions=original_topics.available(inputs) if inputs else [])
    return result


def queue(c):
    result = {k: [] for k in STAGES}
    for record in c.execute("SELECT event_id FROM dashboard_production_event ORDER BY rowid DESC"):
        state = event_state(c, record["event_id"], include_topic_inputs=False)
        for stage in STAGES:
            for item in state[stage]:
                row = {k: v for k, v in item.items() if k not in ("history", "segments", "source")}
                original = state["inputs"].get(item.get("source_version"), state["last_input"])
                result[stage].append(dict(row, event_id=record["event_id"], event_title=original["title"]))
    result["items"] = result.pop("plans")
    return dict(result, count=len(result["items"]))


def _task(c, kind, card, source, business_id, parents=(), extra=None):
    tid = uid()
    now = stamp()
    data = {"workflow": "dashboard_production", "business_id": business_id, "input_version": card["source_version"],
            "content_id": source["content_id"], "event_id": card["event_id"]}
    if extra:
        data.update(extra)
    c.execute("""INSERT INTO tasks(id,kind,state,input,created,due,started) VALUES(?,?,'draft',?,?,?,?)""",
              (tid, kind, pack(data), now, now, now))
    c.executemany("INSERT INTO deps(task,parent) VALUES(?,?)", [(tid, parent) for parent in parents])
    log(c, tid, "draft", METHOD)
    return tid


def _draft(c, item, source, *, manual=False):
    data = dict(content_id=source["content_id"], source_url=source["url"], text=item["text"],
                duration_seconds=item["duration_seconds"])
    jobs.validate_draft(data, data)
    for key in ("topic_id", "topic_version", "display_title", "topic_brief", "script_id", "script_version",
                "storyboard_id", "storyboard_version", "source_version", "segments"):
        if key in item:
            data[key] = item[key]
    if item.get("format_version") == short_script.VERSION:
        for key in (*short_script.GENESIS, "hotspot_id", "script_id", "shots", "cta", "opening_hook", "asset_ids",
                    "validation", "timings"):
            data[key] = item[key]
    data["evidence_id"] = source["evidence_id"]
    jobs.change(c, item["id"], "draft", "人工修订已保存" if manual else METHOD,
                {"draft": data, "provider": "manual" if manual else "local_rules", "model": None, "version": item["version"]})


def _focus(title, points):
    """Keep the evidenced teaching activity along with its subject when shortening a long headline."""
    if len(title) <= 38:
        return title
    clauses = [part.strip() for part in re.split(r"[！!？?。；;｜|，,]", title) if part.strip()]
    if not clauses:
        return title[:38]
    terms = [p.casefold() for p in points if isinstance(p, str) and p.strip()]
    teaching = re.compile(r"教程|实操|训练|学习|案例|工作流|生成|检索|评估|辨识|编程|部署|练习")
    def relevance(part):
        return (bool(teaching.search(part)), sum(t in part.casefold() for t in terms), min(len(part), 38))
    clause = max(clauses, key=relevance)
    if len(clause) <= 50:
        return clause
    anchor = next((clause.casefold().find(t) for t in terms if t in clause.casefold()), 0)
    start = max(0, min(anchor - 12, len(clause) - 50))
    return clause[start:start + 50]


def _generate_topics(c, state, card, body):
    inputs = original_topics.evidence(c, card)
    directions = original_topics.selection(card, inputs, body.get("count", 4), body.get("directions", []))
    batch_key = original_topics.key(card, inputs, directions)
    if any(t.get("batch_key") == batch_key for t in state["topics"]):
        return False
    source = card["sources"][0]
    parents, score_id = original_topics.dependencies(c, card, inputs)
    task = _task(c, "topics", card, source, card["event_id"], parents,
                 {"topic_agent_version": original_topics.VERSION, "batch_key": batch_key, "count": len(directions),
                  "directions": directions, "score_run_id": score_id})
    label = original_topics.subject(card)
    batch = []
    for direction in directions:
        item = {}
        fields = original_topics.brief(card, label, direction, inputs)
        _history(item, id=uid(), version=1, state="pending", source_version=card["source_version"], source=source,
                 task_id=task, batch_key=batch_key, subject=label, **fields)
        batch.append(item)
    state["topics"].extend(batch)
    jobs.change(c, task, "success", METHOD, {"topic_ids": [t["id"] for t in batch], "method": METHOD})
    return True


def _require(state, stage, item_id, card):
    item = _item(state, stage, item_id)
    if not _current(state, item, stage, card["source_version"]):
        raise ValueError("上游版本或采纳状态已变，请使用当前版本")
    return item


def _approved(state, sid, card):
    script = _require(state, "scripts", sid, card)
    if script["state"] != "approved":
        raise ValueError("须先由管理员审核通过此脚本版本")
    return script


def _segment(shot, i):
    return f"镜头 {i + 1}，{shot['duration_seconds']}秒。{shot['visual']}。旁白：{shot.get('narration') or '无'}。采用原创画面与清晰字幕。"


def _prompt_text(segments):
    return "\n".join(segments)


def _topic_action(c, state, card, action, b, role):
    topic = _require(state, "topics", b.get("topic_id"), card)
    if action == "edit_topic":
        updates = original_topics.edits(topic, b, _text)
        if updates:
            if "title" in updates:
                updates["subject"] = _focus(updates["title"], card["knowledge_points"])
            _history(topic, **updates, version=topic["version"] + 1, state="pending", note=None)
        return
    if action == "set_topic":
        decision = b.get("decision")
        if decision not in ("accepted", "rejected"):
            raise ValueError("选题决策无效")
        _history(topic, state=decision, note=b.get("note"), decision_role=role)
        return
    if topic["state"] != "accepted":
        raise ValueError("须先采纳选题")
    if topic.get("course_ids"):
        active = {r["id"] for r in original_topics.evidence(c, card)["courses"]}
        if set(topic["course_ids"]) - active:
            raise ValueError("原选题关联的课程资料已停用或不再匹配，请更新选题")
    duration = catalog.integer(b.get("duration_seconds"), 5, 30)
    options = short_script.options(topic, b, _text, config(c)["script_timing"])
    generation_key = hashlib.sha256(pack([short_script.VERSION, topic["id"], topic["version"], duration, options]).encode()).hexdigest()
    if any(s.get("generation_key") == generation_key and s["duration_seconds"] == duration for s in state["scripts"]):
        return False
    sid = _task(c, "script", card, topic["source"], topic["id"], [topic["task_id"]], {"generation_key": generation_key})
    values = dict(options, id=sid, script_id=sid, hotspot_id=card["event_id"], topic_id=topic["id"],
                  topic_version=topic["version"], duration_seconds=duration, display_title=topic["title"],
                  version=1, state="draft", generation_key=generation_key, variant=0, source_version=card["source_version"])
    shots = short_script.compose(topic, values, duration)
    script = {}
    _history(script, **values, **short_script.derived(values, shots, []))
    if topic.get("topic_agent_version"):
        script["topic_brief"] = {k: topic[k] for k in (*original_topics.EDITABLE, "source_ids", "direction",
                                                        "topic_agent_version", "batch_key")}
    state["scripts"].append(script)
    _draft(c, script, topic["source"])
    return


def _revise_script(c, script, topic, action, b):
    if script.get("format_version") != short_script.VERSION:
        if action != "edit_script" or "text" not in b:
            raise ValueError("请从已采纳选题生成带时间轴的新版脚本")
        text = _text(b["text"], "脚本", 2000)
        if text == script["text"]:
            return False
        _history(script, text=text, version=script["version"] + 1, state="draft", note=None, reviewer_role=None)
        _draft(c, script, topic["source"], manual=True)
        return
    if action == "measure_script":
        if script["state"] not in ("draft", "rejected"):
            raise ValueError("只可针对未提交的当前草稿试读；修改后可重新试读")
        from . import speech_timing
        readings = speech_timing.measure(script["shots"], b.get("recordings"))
        _history(script, **short_script.derived(script, script["shots"], readings))
        log(c, script["id"], script["state"], "逐镜实际口播时长已保存")
        return
    seconds = script["duration_seconds"]
    variant = script["variant"]
    if action == "edit_script":
        def asset_exists(asset_id):
            from . import seedance_prompts
            return seedance_prompts.asset_exists(c, asset_id)
        shots = short_script.edit(script["shots"], b, _text, asset_exists)
    elif action == "resize_script":
        seconds = catalog.integer(b.get("duration_seconds"), 5, 30)
        if seconds == script["duration_seconds"]:
            return False
        shots = short_script.compose(topic, script, seconds, variant)
    else:
        variant += 1
        new_shots = short_script.compose(topic, script, seconds, variant)
        if "shot_index" in b:
            ix = catalog.integer(b["shot_index"], 0, len(new_shots) - 1)
            shots = list(script["shots"])
            shots[ix] = dict(new_shots[ix], start_ms=shots[ix]["start_ms"], end_ms=shots[ix]["end_ms"])
        else:
            shots = new_shots
    changed = short_script.derived(dict(script, duration_seconds=seconds), shots, script["timings"])
    if changed["shots"] == script["shots"] and seconds == script["duration_seconds"]:
        return False
    _history(script, **changed, duration_seconds=seconds, version=script["version"] + 1, variant=variant,
             state="draft", note=None, reviewer_role=None)
    _draft(c, script, topic["source"], manual=action == "edit_script")


def _script_action(c, state, card, action, b, role):
    script = _require(state, "scripts", b.get("script_id"), card)
    topic = _item(state, "topics", script["topic_id"])
    if action in ("edit_script", "measure_script", "regenerate_script", "resize_script"):
        return _revise_script(c, script, topic, action, b)
    if action == "submit_script":
        if script["state"] != "draft":
            raise ValueError("只可提交当前草稿，驳回后请先修订")
        short_script.require_ready(script)
        _history(script, state="review")
        jobs.change(c, script["id"], "review", "提交脚本版本审核")
        return
    if action == "review_script":
        approve = b.get("approve")
        if type(approve) is not bool or script["state"] != "review":
            raise ValueError("只可审核已提交的脚本版本，审核决定须为布尔值")
        if approve:
            short_script.require_ready(script)
        jobs.review(c, script["id"], approve)
        _history(script, state="approved" if approve else "rejected", note=b.get("note"), reviewer_role=role)
        return
    _approved(state, script["id"], card)
    short_script.require_ready(script)
    if any((board["script_id"], board["script_version"]) == (script["id"], script["version"])
           for board in state["storyboards"]):
        return
    board = entities.record(c, "storyboard", {"script_id": script["id"], "script_version": script["version"],
                            "version": 1, "shots": [short_script.board_shot(shot) for shot in script["shots"]]})
    item = {}
    _history(item, **{k: board[k] for k in ("id", "version", "script_id", "script_version", "shots")},
             state="draft", source_version=script["source_version"])
    state["storyboards"].append(item)
    return


def _board_action(c, state, card, action, b, role):
    board = _require(state, "storyboards", b.get("storyboard_id"), card)
    script = _approved(state, board["script_id"], card)
    if action == "edit_storyboard":
        if b.get("shots") != board["shots"]:
            updated = entities.record(c, "storyboard", {"script_id": script["id"], "script_version": script["version"],
                                      "version": board["version"] + 1, "shots": b.get("shots")})
            _history(board, version=updated["version"], shots=updated["shots"])
        return
    topic = _item(state, "topics", script["topic_id"])
    prompt = next((p for p in state["prompts"] if p["storyboard_id"] == board["id"]), None)
    parts = [_segment(shot, i) for i, shot in enumerate(board["shots"])]
    if "shot_index" in b:
        ix = catalog.integer(b["shot_index"], 0, len(parts) - 1)
        if not prompt or not prompt.get("segments") or len(prompt["segments"]) != len(parts):
            raise ValueError("缺少相同镜头结构的上版提示词，请先完整生成")
        baseline = next((s for s in [board, *board["history"]] if s["version"] == prompt["storyboard_version"]), None)
        if not baseline or any(shot != baseline["shots"][i] for i, shot in enumerate(board["shots"]) if i != ix):
            raise ValueError("其他镜头也已修订，请完整生成")
        parts = [parts[i] if i == ix else old for i, old in enumerate(prompt["segments"])]
    if prompt and prompt["storyboard_version"] == board["version"] and (
            "shot_index" not in b or parts == prompt.get("segments")):
        return
    if not prompt:
        prompt = {}
        pid = _task(c, "seedance_prompt", card, topic["source"], board["id"], [script["id"]])
        state["prompts"].append(prompt)
    else:
        pid = prompt["id"]
    _history(prompt, id=pid, script_id=script["id"], script_version=script["version"],
             storyboard_id=board["id"], storyboard_version=board["version"], version=prompt.get("version", 0) + 1,
             duration_seconds=script["duration_seconds"], segments=parts, text=_prompt_text(parts), state="draft",
             source_version=script["source_version"])
    _draft(c, prompt, topic["source"])
    return


def _prompt_action(c, state, card, action, b, role):
    prompt = _require(state, "prompts", b.get("prompt_id"), card)
    script = _approved(state, prompt["script_id"], card)
    topic = _item(state, "topics", script["topic_id"])
    if action == "edit_prompt":
        text = _text(b.get("text"), "提示词", 16000)
        parts = None
        if "shot_index" in b:
            if not prompt.get("segments"):
                raise ValueError("自由文本版本不能定位单个镜头")
            parts = list(prompt["segments"])
            parts[catalog.integer(b["shot_index"], 0, len(parts) - 1)] = text
            text = _prompt_text(parts)
        if text != prompt["text"]:
            _history(prompt, text=text, segments=parts, version=prompt["version"] + 1)
            _draft(c, prompt, topic["source"], manual=True)
        return
    owner = _text(b.get("owner"), "负责人", 80)
    due = _text(b.get("due_date"), "截止日期", 10)
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", due):
        raise ValueError("截止日期须为 YYYY-MM-DD")
    try:
        date.fromisoformat(due)
    except ValueError as err:
        raise ValueError("截止日期无效") from err
    previous = next((p for p in state["plans"] if (p["prompt_id"], p["prompt_version"]) ==
                     (prompt["id"], prompt["version"])), None)
    if previous:
        if (previous["owner"], previous["due_date"]) != (owner, due):
            _history(previous, owner=owner, due_date=due, version=previous["version"] + 1)
        return
    plan = {}
    _history(plan, id=uid(), version=1, title=topic["title"], prompt_id=prompt["id"], prompt_version=prompt["version"],
             script_id=script["id"], script_version=script["version"], storyboard_id=prompt["storyboard_id"],
             storyboard_version=prompt["storyboard_version"], owner=owner, due_date=due, state="planned",
             source_version=script["source_version"])
    state["plans"].append(plan)


def _dispatch(c, state, card, action, b, role):
    if action == "generate_topics":
        return _generate_topics(c, state, card, b)
    if action in ("set_topic", "edit_topic", "generate_script"):
        return _topic_action(c, state, card, action, b, role)
    if action in ("edit_script", "measure_script", "resize_script", "regenerate_script",
                  "submit_script", "review_script", "generate_storyboard"):
        return _script_action(c, state, card, action, b, role)
    if action in ("edit_storyboard", "generate_prompt"):
        return _board_action(c, state, card, action, b, role)
    return _prompt_action(c, state, card, action, b, role)


def apply(c, event_id, body, role):
    if role not in ("editor", "admin"):
        raise PermissionError("需要编辑权限")
    if not isinstance(body, dict) or not isinstance(body.get("action"), str) or body["action"] not in FIELDS:
        raise ValueError("未知生产操作")
    action = body["action"]
    if action == "review_script" and role != "admin":
        raise PermissionError("仅管理员能审核脚本")
    if body.keys() - {"action", "revision", "request_id", *FIELDS[action]}:
        raise ValueError("生产请求含未知字段")
    revision = catalog.integer(body.get("revision"), 0, 2147483647)
    note = _text(body["note"], "处理意见", 500) if body.get("note") not in (None, "") else None
    payload = {k: v for k, v in body.items() if k != "request_id"}
    fingerprint = hashlib.sha256(json.dumps(payload, ensure_ascii=False, allow_nan=False, sort_keys=True).encode()).hexdigest()
    key = _text(body["request_id"], "请求 ID", 128) if "request_id" in body else fingerprint
    c.execute("SAVEPOINT dashboard_production_apply")
    try:
        old = c.execute("SELECT fingerprint FROM dashboard_production_action WHERE event_id=? AND request_key=?",
                        (event_id, key)).fetchone()
        if old:
            if old["fingerprint"] != fingerprint:
                raise ValueError("同一请求 ID 已用于其他输入")
        else:
            state, saved_revision = _saved(c, event_id)
            if saved_revision != revision:
                raise ValueError("生产记录版本已变化，请刷新后重试")
            if action == "favorite_topic":
                item = _item(state, "topics", body.get("topic_id"))
                if type(body.get("enabled")) is not bool:
                    raise ValueError("收藏状态须为布尔值")
                item["favorite"] = body["enabled"]
            else:
                card = _card(c, event_id)
                if not card["allow_script"]:
                    raise ValueError(card["gate_reason"] or "当前热点尚未通过教培生产准入")
                state["last_input"] = card
                state["inputs"][card["source_version"]] = card
                changed = _dispatch(c, state, card, action, body, role)
                if changed is False:
                    result = event_state(c, event_id)
                    c.execute("RELEASE dashboard_production_apply")
                    return result
            c.execute("""INSERT INTO dashboard_production_event VALUES(?,?,?) ON CONFLICT(event_id) DO UPDATE
                         SET revision=excluded.revision,body=excluded.body""", (event_id, revision + 1, pack(state)))
            c.execute("INSERT INTO dashboard_production_action VALUES(?,?,?,?,?,?,?,?,?)",
                      (uid(), event_id, revision + 1, key, fingerprint, action, role, note, stamp()))
        result = event_state(c, event_id)
        c.execute("RELEASE dashboard_production_apply")
        return result
    except BaseException:
        c.execute("ROLLBACK TO dashboard_production_apply")
        c.execute("RELEASE dashboard_production_apply")
        raise
