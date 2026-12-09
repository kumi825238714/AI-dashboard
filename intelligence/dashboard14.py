"""Read-only operator dashboard over current education cards and evidenced platform observations."""
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import json
import math

from . import catalog, hotspot_video, hotspots, quality, value_scoring, value_signals, video_scope, video_ranking
from .store import config, keywords, stamp


SHANGHAI = timezone(timedelta(hours=8))
WINDOWS = ("today", "1d", "7d", "30d", "all")
QUALITIES = ("fresh", "partial", "stale", "failed")
SORTS = {"score":"total_score", "growth":"growth_percentile", "relevance":"relevance",
         "demand":"demand", "newest":"last_seen", "confidence":"confidence"}
LIFECYCLES = ("首次观测","持续观测","待更新","暂无可核验观测")
PLATFORMS = ("douyin","xiaohongshu","bilibili","webintel","weibo")
VIEWS = {"overview","all","ai_all","education","models","tools","rising","potential","low_followers","cross","demand","courses"}
GROWTH_VERSION = "native-velocity-midrank-v1"
PAGE_SIZE = 25


def _start(window, now):
    if window == "all":
        return 0
    if window == "today":
        return datetime.fromtimestamp(now, SHANGHAI).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    if window not in WINDOWS:
        raise ValueError("时间范围无效")
    return now - int(window[:-1]) * 86400


def _history(c, now):
    rows = c.execute("""
        SELECT r.id content_id,r.platform,json_extract(r.body,'$.content_type') kind,s.id snapshot_id,
               s.at,s.metrics,s.analysis,e.id evidence_id,e.source_url
        FROM metric_snapshot s JOIN raw_content r ON r.id=s.content
        JOIN source_evidence e ON e.id=s.evidence AND e.platform=r.platform
        JOIN collection_status cs ON cs.task=e.task AND cs.evidence=e.id AND cs.platform=r.platform
        WHERE cs.status IN ('success','partial') AND e.source_url IS NOT NULL AND s.at<=? AND e.collected_at<=?
        ORDER BY s.content,s.at,s.id
    """, (now,now))
    history = defaultdict(list)
    for row in rows:
        history[row["content_id"]].append(dict(row, metrics=json.loads(row["metrics"]),
                                              analysis=json.loads(row["analysis"] or "{}")))
    return history


def _number(value):
    return type(value) in (int,float) and value >= 0 and math.isfinite(value)


def _velocity(points, since, tolerance):
    end = points[-1]
    if end["at"] < since or not end["kind"]:
        return None
    keys = value_signals.NATIVE.get(end["platform"], ())
    for name, seconds in reversed(quality.WINDOWS.items()):
        target = end["at"] - seconds
        eligible = [p for p in points[:-1] if p["at"] >= since and abs(p["at"]-target) <= seconds*tolerance]
        if not eligible:
            continue
        start = min(eligible, key=lambda p:(abs(p["at"]-target), p["at"]))
        elapsed = end["at"]-start["at"]
        if elapsed <= 0:
            continue
        for metric in keys:
            before, after = start["metrics"].get(metric), end["metrics"].get(metric)
            if not _number(before) or not _number(after):
                continue
            delta = after-before
            if delta < 0 and metric not in ("hot_level","heat"):
                continue
            return {"version":GROWTH_VERSION, "platform":end["platform"], "content_type":end["kind"],
                    "content_id":end["content_id"], "metric":metric, "window":name, "seconds":elapsed,
                    "start_at":start["at"], "end_at":end["at"], "start_snapshot_id":start["snapshot_id"],
                    "end_snapshot_id":end["snapshot_id"], "start_evidence_id":start["evidence_id"],
                    "end_evidence_id":end["evidence_id"], "start_value":before, "end_value":after,
                    "change":delta, "per_hour":delta*3600/elapsed}
    return None


def _growth(history, since, tolerance):
    """Rank one actual rate per work within like platform/type/metric/observation window."""
    cohorts = defaultdict(list)
    result = {}
    for cid, points in history.items():
        rate = _velocity(points, since, tolerance)
        if rate:
            key = tuple(rate[k] for k in ("platform","content_type","metric","window"))
            cohorts[key].append(rate)
            result[cid] = rate
    for cohort in cohorts.values():
        values = sorted(r["per_hour"] for r in cohort)
        for rate in cohort:
            lo, hi = bisect_left(values,rate["per_hour"]), bisect_right(values,rate["per_hour"])
            rate["sample_size"] = len(values)
            rate["percentile"] = round(100*(lo+hi-1)/(2*(len(values)-1)),2) if len(values)>1 else None
    return result


def _scores(c, cards, policy_id, now):
    versions = {card["id"]:card["version"] for card in cards}
    rows = c.execute("""
        WITH matching AS (
            SELECT i.event_id,i.result,r.id,
                   row_number() OVER (PARTITION BY i.event_id ORDER BY r.computed_at DESC,r.rowid DESC) n
            FROM value_score_item i JOIN value_score_run r ON r.id=i.run_id
            JOIN json_each(?) wanted ON wanted.key=i.event_id AND wanted.value=json_extract(i.result,'$.card_version')
            WHERE r.policy_id=? AND r.computed_at<=?
        )
        SELECT event_id,result,id FROM matching WHERE n=1
    """, (json.dumps(versions),policy_id,now))
    return {entry["event_id"]:dict(json.loads(entry["result"]), run_id=entry["id"], mode="recorded") for entry in rows}


def _score(c, card, saved, policy, now):
    if saved:
        return saved
    # Cold start: reuse the production formula with current evidence, without persisting a run.
    frozen = dict(value_signals.freeze(c, card, now), event_id=card["id"], title=card["title"], card_version=card["version"])
    result = value_scoring._explain(frozen, policy)
    return dict(result, computed_at=now, policy_id=policy["id"], algorithm_version=value_scoring.ALGORITHM,
                mode="preview", run_id=None)


def _metadata(c):
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='dashboard_event_meta'").fetchone():
        return {}
    return {r["event_id"]:dict(r) for r in c.execute("SELECT * FROM dashboard_event_meta")}


def _item(card, score, history, rates, terms, meta, bodies):
    sources = card["sources"]
    members = [r["content_id"] for r in sources]
    tags, groups = set(), set()
    low_follower = False
    last_success = []
    videos = []
    for ref in sources:
        cid = ref["content_id"]
        body = bodies[cid]
        points = history.get(cid)
        if body.get("content_type") == "video":
            last = points[-1] if points else {}
            video = hotspot_video.card(cid, ref["platform"], ref["external_id"], body, last.get("metrics", {}))
            scope = video_scope.classify_video(body)
            videos.append(dict(video, external_id=ref["external_id"], scope=scope, is_ai=scope!="all", first_seen=ref["first_seen"],
                               ranking_position=last.get("analysis",{}).get("ranking_position"),
                               observed_at=last.get("at"), snapshot_id=last.get("snapshot_id"),
                               evidence_id=last.get("evidence_id")))
        if not points:
            continue
        last = points[-1]
        last_success.append(last["at"])
        analysis = last["analysis"]
        low_follower |= analysis.get("low_follower_high_engagement") is True
        for match in analysis.get("keyword_matches", []):
            if match.get("term"):
                tags.add(match["term"])
            if match.get("id") in terms:
                groups.add(terms[match["id"]]["category"])
        groups.update(g["category"] for g in analysis.get("education_categories", []) if g.get("category"))
    candidates = [rates[cid] for cid in members if cid in rates and rates[cid]["percentile"] is not None]
    rising = [r for r in candidates if r["change"] > 0]
    best = max(rising or candidates, key=lambda r:(r["percentile"],r["end_at"],r["content_id"]), default=None)
    worst = max((r.get("quality") for r in sources if r.get("quality") in QUALITIES),
                key=QUALITIES.index, default=None)
    factors = score["factors"]
    questions = card.get("real_questions", [])
    item = {k:card[k] for k in ("id","version","title","platforms","first_seen","category","lifecycle","risks","action")}
    stored = meta.get(card["id"], {})
    item.update(last_seen=max((r["observed_at"] for r in sources if r.get("observed_at") is not None),default=None),
                last_success_at=min(last_success) if len(last_success)==len(sources) and last_success else None,
                quality=worst, total_score=score["total_score"], score_mode=score["mode"], pool=score["pool"],
                relevance=factors["relevance"]["value"], demand=factors["demand"]["value"],
                acquisition=factors["acquisition"]["value"], question_count=len(questions), confidence=score["confidence"],
                growth_percentile=best["percentile"] if best else None, growth=best, owner=None, production_state=None,
                keywords=sorted(tags), industry_categories=sorted(groups), low_follower_high_engagement=low_follower,
                videos=videos,
                favorite=bool(stored.get("favorite")), note=stored.get("note") or "")
    for key in ("verified_at","verified_content_id","verified_snapshot_id","verified_evidence_id"):
        item[key] = stored.get(key)
    item["verified_current"] = item["verified_at"] is not None and any(
        (r["content_id"],r["snapshot_id"],r["evidence_id"]) == (item["verified_content_id"],item["verified_snapshot_id"],
                                                                item["verified_evidence_id"]) for r in sources)
    return item


def _dataset(c, window, event_id=None):
    now = stamp()
    since = _start(window,now)
    history = _history(c,now)
    cfg, vocabulary = config(c), keywords(c)
    rates = _growth(history,since,cfg["governance"]["window_tolerance_ratio"])
    terms = {r["id"]:r for r in vocabulary}
    meta = _metadata(c)
    if event_id is None:
        cards = hotspots.cards(c,at=now)
    else:
        cards = [hotspots._card(c, hotspots._one_event(c,event_id), vocabulary,cfg,now)]
    policy = value_scoring.get_policy(c)
    scores = _scores(c,cards,policy["id"],now)
    # Keep presentation metadata local to this dashboard, outside public exports and frozen scores.
    ids = [source["content_id"] for card in cards for source in card["sources"]]
    bodies = {r["id"]:json.loads(r["body"]) for r in c.execute(
        "SELECT id,body FROM raw_content WHERE id IN (SELECT value FROM json_each(?))", (json.dumps(ids),))}
    rows = []
    manual={r[0] for r in c.execute('SELECT content_id FROM manual_reference_library')}
    batches={}
    for membership in c.execute('SELECT DISTINCT content_id,route FROM video_search_membership ORDER BY route'):
        batches.setdefault(membership['content_id'],[]).append(membership['route'])
    for card in cards:
        saved = scores.get(card["id"])
        score = _score(c,card,saved,policy,now)
        row = _item(card,score,history,rates,terms,meta,bodies)
        for video in row['videos']:
            video.update(search_batches=batches.get(video['content_id'],[]),in_manual_library=video['content_id'] in manual)
        rows.append((row,card,score))
    return now, since, history, rates, rows


def _potential(row):
    return (row["pool"] == "observe" and row["category"] in ("A","B","C")
            and not row["risks"] and row["quality"] in ("fresh","partial")
            and bool(row["growth"] and row["growth"]["change"] > 0))


def _select_videos(row, view, platform, since=None, video_id=None):
    # A manually merged event may contain unrelated works and even articles.
    # Apply the same boundary to the list, its counts, exports and the drawer.
    selected = [v for v in row["videos"] if video_scope.matches(view, v["scope"])
                and platform in (None, "", "all", v["platform"])
                and (not video_id or video_id==v["content_id"])
                and (since is None or (v["observed_at"] is not None and v["observed_at"] >= since))]
    if not selected:
        return False
    row.update(videos=selected, title=selected[0]["title"], platforms=sorted({v["platform"] for v in selected}),
               first_seen=min(v["first_seen"] for v in selected),
               last_seen=max((v["observed_at"] for v in selected if v["observed_at"] is not None), default=None))
    return True


def _view(row, view):
    if view == "overview" or view in video_scope.SCOPES:
        return True
    if view == "models":
        return "AI 模型与产品" in row["industry_categories"] or (
            row["category"] == "B" and "模型" in (row["title"] or ""))
    if view == "tools":
        return "AI 应用技能" in row["industry_categories"] or (
            row["category"] == "B" and "工具" in (row["title"] or ""))
    if view == "rising":
        return bool(row["growth"] and row["growth"]["change"] > 0)
    if view == "potential":
        return _potential(row)
    if view == "low_followers":
        return row["low_follower_high_engagement"]
    if view == "cross":
        return len(row["platforms"]) > 1
    if view == "demand":
        return row["demand"] is not None and row["question_count"] > 0
    if view == "courses":
        return bool(row["category"] != "E" and row["acquisition"] is not None and row["acquisition"] > 0)
    raise ValueError("未知热点视图")


def _positive_page(value):
    try:
        number = int(value)
    except (TypeError,ValueError,OverflowError) as err:
        raise ValueError("页码须为正整数") from err
    if number < 1 or type(value) is bool or str(number) != str(value):
        raise ValueError("页码须为正整数")
    return number


def _platform_boards(rows, history, since, platform, sort, q):
    """Rank videos after filters, before pagination. Each platform has its own quota."""
    platforms = catalog.PLATFORMS if platform in (None, "", "all") else (platform,)
    groups = {p:[] for p in platforms}
    counts = Counter()
    for row in rows:
        for video in row["videos"]:
            p, cid = video["platform"], video["content_id"]
            if p not in groups:
                continue
            if q and q not in " ".join([video["title"] or "", video["author"] or "", *row["keywords"],
                                         *row["industry_categories"]]).casefold():
                continue
            counts[p] += 1
            points = history.get(cid, [])
            previous = points[-2] if len(points)>1 and points[-2]["at"]>=since else None
            measure = video_ranking.measure(sort,video["metrics"],video["observed_at"],previous)
            if not measure or not video["original_url"]:
                continue
            key = video_ranking.order(measure,video["observed_at"],video["ranking_position"],video["external_id"])
            groups[p].append((key, row, video, measure))
    selected, boards = [], []
    for p, candidates in groups.items():
        top = sorted(candidates, key=lambda v:v[0])[:video_ranking.LIMIT]
        boards.append(dict(platform=p, candidates=counts[p], eligible=len(candidates), count=len(top),
                           limit=video_ranking.LIMIT))
        for rank, (_, row, video, measure) in enumerate(top,1):
            selected.append(dict(row, videos=[video], video_id=video["content_id"], title=video["title"],
                                 first_seen=video["first_seen"], last_seen=video["observed_at"], platforms=[p],
                                 ranking=dict(measure,sort=sort,rank=rank,platform=p)))
    return selected, boards


def list_view(c, filters, *, export=False):
    filters = dict(filters)
    view, window = filters.get("view") or "overview", filters.get("window") or "all"
    videos_only = view in video_scope.SCOPES
    from . import douyin_three_way
    batch=filters.get('search_batch')
    if batch not in (None,'','all',*douyin_three_way.ROUTES):
        raise ValueError('未知检索来源')
    selected_members=douyin_three_way.latest_members(c,batch) if batch in douyin_three_way.ROUTES else None
    sorts = video_ranking.SORTS if videos_only else SORTS
    sort = filters.get("sort") or ("heat" if videos_only else "growth" if view=="rising" else "score")
    if videos_only and sort in SORTS and sort not in sorts:
        sort = "heat"  # Filters saved before video boards used event scores.
    if view not in VIEWS or sort not in sorts or window not in WINDOWS:
        raise ValueError("未知视图、排序或时间范围")
    for field, choices in (("category", tuple("ABCDE")), ("quality",QUALITIES), ("lifecycle",LIFECYCLES),
                           ("platform",PLATFORMS), ("content_type",("video",))):
        if filters.get(field) not in (None,"","all",*choices):
            raise ValueError("未知筛选条件：" + field)
    page = _positive_page(filters.get("page", 1))
    minimum = filters.get("min_score")
    if minimum not in (None,""):
        try:
            minimum = float(minimum)
        except (ValueError,TypeError) as err:
            raise ValueError("最低分须为 0 至 100") from err
        if not 0 <= minimum <= 100:
            raise ValueError("最低分须为 0 至 100")
    else:
        minimum = None
    now, since, history, _, dataset = _dataset(c,window)
    all_rows = [row for row, _, _ in dataset]
    options = {"platforms":sorted({p for row in all_rows for p in row["platforms"]}),
               "categories":list("ABCDE"), "lifecycles":sorted({r["lifecycle"] for r in all_rows}),
               "qualities":list(QUALITIES), "windows":list(WINDOWS), "sorts":list(sorts)}
    if videos_only:
        options["platforms"] = list(catalog.PLATFORMS)
    q = str(filters.get("q") or "").strip().casefold()
    rows = []
    platform = filters.get("platform")
    for row in all_rows:
        if selected_members is not None:
            row['videos']=[v for v in row['videos'] if v['content_id'] in selected_members]
        if view in video_scope.SCOPES and not _select_videos(row,'all' if selected_members is not None else view,platform,since if window!="all" else None):
            continue
        if not _view(row,view) or (window != "all" and (row["last_seen"] is None or row["last_seen"] < since)):
            continue
        if platform not in (None,"","all",*row["platforms"]):
            continue
        if view not in video_scope.SCOPES:
            row["videos"] = [v for v in row["videos"] if platform in (None, "", "all", v["platform"])]
        if filters.get("content_type") == "video" and not row["videos"]:
            continue
        if any(filters.get(k) not in (None,"","all",row[k]) for k in ("category","lifecycle","quality")):
            continue
        if minimum is not None and (row["total_score"] is None or row["total_score"] < minimum):
            continue
        if not videos_only and q and q not in " ".join([row["title"] or "", *row["keywords"], *row["industry_categories"],
                                    *(v["title"] or "" for v in row["videos"])]).casefold():
            continue
        rows.append(row)
    boards = []
    if videos_only:
        rows, boards = _platform_boards(rows,history,since,platform,sort,q)
    else:
        key = SORTS[sort]
        rows.sort(key=lambda r:(r[key] is None,-(r[key] or 0),-(r["last_seen"] or 0),r["id"]))
    today = _start("today",now)
    kpis = {"total":len(rows), "today":sum(r["first_seen"] >= today for r in rows),
            "today_education":sum(r["category"]=="A" and r["first_seen"] >= today for r in rows),
            "high_value":sum(r["pool"]=="priority" for r in rows),
            "demand":sum(_view(r,"demand") for r in rows), "potential":sum(_potential(r) for r in rows)}
    distribution = {}
    for key in ("platform","category","quality","lifecycle"):
        counts = Counter(v for r in rows for v in (r["platforms"] if key=="platform" else [r[key]]) if v is not None)
        distribution[key] = [{"label":v,"count":n} for v,n in sorted(counts.items(), key=lambda t:(-t[1],t[0]))]
    days = Counter(datetime.fromtimestamp(r["first_seen"],SHANGHAI).date().isoformat() for r in rows if r["first_seen"] >= since)
    page_size = video_ranking.LIMIT * len(boards) if videos_only else PAGE_SIZE
    pages = max(1, (len(rows)+page_size-1)//page_size)
    page = min(page,pages)
    return {"items":rows if export else rows[(page-1)*page_size:page*page_size], "total":len(rows),"page":page,
            "video_total":sum(len(row["videos"]) for row in rows),
            "boards":boards, "sort":sort, "pages":pages, "page_size":page_size, "kpis":kpis, "distribution":distribution,
            "trend":[{"date":d,"count":v} for d,v in sorted(days.items())], "options":options,
            "growth_version":GROWTH_VERSION}


def detail(c,event_id,window="7d",*,view="overview",platform=None,listing_window="all",video_id=None):
    if view not in VIEWS or platform not in (None,"","all",*PLATFORMS) or listing_window not in WINDOWS:
        raise ValueError("未知视图、平台或时间范围")
    now, since, history, rates, dataset = _dataset(c,window,event_id)
    row, card, score = dataset[0]
    selected = None
    if view in video_scope.SCOPES:
        cutoff = _start(listing_window, now) if listing_window != "all" else None
        if not _select_videos(row, view, platform, cutoff, video_id):
            raise LookupError()
        selected = {v["content_id"] for v in row["videos"]}
    sources, trend = [], []
    for ref in card["sources"]:
        cid = ref["content_id"]
        if selected is not None and cid not in selected:
            continue
        observed = history.get(cid,[])
        ranks = quality.percentiles(c,cid,as_of=now)
        rate = rates.get(cid)
        sources.append(dict(ref,last_success_at=observed[-1]["at"] if observed else None,
                            native_percentiles=ranks, growth=rate))
        for metric, info in ranks["metrics"].items():
            points = [{"at":p["at"], "value":p["metrics"].get(metric) if _number(p["metrics"].get(metric)) else None, "snapshot_id":p["snapshot_id"],
                       "evidence_id":p["evidence_id"]} for p in observed if p["at"] >= since]
            if not any(_number(p["value"]) for p in points):
                continue
            item_rate = rate if rate and rate["metric"]==metric else None
            trend.append({"platform":ref["platform"],"content_id":cid,"url":ref["url"],"metric":metric,
                          "points":points, "native_percentile":info["percentile"], "native_sample_size":info["sample_size"],
                          "growth_percentile":item_rate["percentile"] if item_rate else None,
                          "sample_size":item_rate["sample_size"] if item_rate else None, "growth":item_rate})
    if selected is not None:
        card["real_questions"] = [q for q in card["real_questions"] if q["content_id"] in selected]
        row["question_count"] = len(card["real_questions"])
        if card["summary_source"] and card["summary_source"]["content_id"] not in selected:
            card.update(summary=None, summary_source=None)
    return {"card":dict(card, **row, sources=sources), "score":score, "sources":sources, "trend":trend,
            "real_questions":card["real_questions"], "window":window}
