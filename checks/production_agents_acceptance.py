"""Validate the editorial agents against an isolated backup of real local evidence."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import secrets
import sqlite3
import sys
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from intelligence import service, jobs, value_scoring
from intelligence.store import Store


def run(source_path, destination):
    if destination.exists() or not source_path.is_file():
        raise ValueError("请传入现有来源库和一个新验收库路径")
    destination.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(source_path.resolve().as_uri()+"?mode=ro",uri=True)) as src:
        with closing(sqlite3.connect(destination)) as dest:
            src.backup(dest)
    store=Store(destination)
    keys={role:secrets.token_urlsafe(32) for role in service.ROLES}
    server=service.LocalServer(("127.0.0.1",0),store,keys)
    threading.Thread(target=server.serve_forever,daemon=True).start()

    def api(path,data=None,role="viewer",code=200):
        headers={"Authorization":"Bearer "+keys[role],"Content-Type":"application/json"}
        request=Request(f"http://127.0.0.1:{server.server_port}/api/"+path,headers=headers,
                        data=json.dumps(data).encode() if data is not None else None)
        try:
            with urlopen(request,timeout=60) as response:
                status,body=response.status,json.load(response)
        except HTTPError as err:
            with err:
                status,body=err.code,json.load(err)
        assert status==code,(path,status,body.get("error") if isinstance(body,dict) else None)
        return body

    def integrity():
        tables=("raw_content","metric_snapshot","source_evidence","datax_calls","cost_ledger","publish_metric")
        with store.connect() as c:
            return {t:c.execute("SELECT count(*) FROM "+t).fetchone()[0] for t in tables}

    def check_topics():
        courses=api("production-courses")["items"]
        api("production-courses",{},"editor",403)
        api("topic-agent/priority",{},"viewer",403)
        priority=api("topic-agent/priority",{},"editor")
        assert api("topic-agent/priority",{},"editor")["created_topics"]==0
        listed=api("dashboard/export?view=education&window=all")["items"]
        for row in listed:
            url="dashboard/events/"+row["id"]+"/production"
            state=api(url)
            if state["allow_script"] and row["total_score"] is not None and not state["topics"]:
                break
        else:
            raise AssertionError("需要一条带来源的可制作热点")
        def save(action,**args):
            nonlocal state
            state=api(url,{"action":action,"revision":state["revision"]}|args,"editor")
        save("generate_topics")
        topics=state["topics"]
        assert 3<=len(topics)<=5 and len({t["content_angle"] for t in topics})==len(topics)
        fields=("core_point","target_problem","content_angle","source_ids","course_ids","required_assets",
                "claims_to_verify","recommended_duration","seedance_feasibility","input_evidence","original_expression",
                "hotspot_facts","author_views")
        sources={s["content_id"] for s in state["sources"]}
        for t in topics:
            assert all(k in t for k in fields)
            assert t["title"] and t["core_point"] and t["source_ids"] and set(t["source_ids"]).issubset(sources)
            assert t["recommended_duration"] in state["durations"]
            assert set(t["course_ids"]).issubset({r["id"] for r in courses})
        first=topics[0]
        save("favorite_topic",topic_id=first["id"],enabled=True)
        favorite=next(t for t in state["topics"] if t["id"]==first["id"])
        assert favorite["favorite"] and favorite["version"]==first["version"]
        title=first["title"]+" · 课堂练习"
        save("edit_topic",topic_id=first["id"],title=title,core_point="用一道课堂练习核对原始出处。")
        save("set_topic",topic_id=first["id"],decision="accepted")
        save("generate_script",topic_id=first["id"],duration_seconds=first["recommended_duration"])
        saved=api(url)
        t=next(t for t in saved["topics"] if t["id"]==first["id"])
        script=next(s for s in saved["scripts"] if s["topic_id"]==t["id"])
        assert t["title"]==title and t["state"]=="accepted" and t["favorite"] and t["history"]
        assert script["topic_version"]==t["version"] and script["text"]
        assert [(t["id"],t["version"]) for t in topics[1:]]==[(t["id"],t["version"]) for t in saved["topics"][1:]]
        return {"event_id":row["id"],"source_url":state["sources"][0]["url"],"score":row["total_score"],
                "pool":row["pool"],"priority_run":priority,"courses":len(courses),"cards":len(topics),
                "angles":[t["direction"] for t in topics],"source_ids":first["source_ids"],"task":first["task_id"],
                "favorite":t["favorite"],"edited_version":t["version"],"script_id":script["id"],
                "duration_seconds":script["duration_seconds"]}

    def check_structures():
        candidates=api("structures/candidates")
        assert candidates["total"] and len(candidates["items"])<=25
        item=candidates["items"][0]
        api("structures/reports",{"content_id":item["content_id"]},"viewer",403)
        result=api("structures/reports",{"content_id":item["content_id"]},"editor")
        repeat=api("structures/reports",{"content_id":item["content_id"]},"editor")
        report=api("structures/reports/"+result["id"])
        assert report["id"]==repeat["id"]==result["id"] and report["version"]==repeat["version"]
        assert any(r["id"]==report["id"] for r in api("structures/reports")["items"])
        assert report["content_id"]==item["content_id"] and report["snapshot_id"]==item["snapshot_id"]
        for field in ("dimensions","templates","adaptation","evidence","scope","performance","input_hash","task_id"):
            assert report[field],field
        task=api("tasks/"+report["task_id"])
        assert task["state"]=="success" and task["logs"] and task["dependencies"]
        return {"candidates":candidates["total"],"title":report["title"],"url":report["url"],
                "report_id":report["id"],"version":report["version"],"task_id":task["id"],
                "scope":report["scope"],"dimension_count":len(report["dimensions"]),
                "snapshot_id":report["snapshot_id"],"performance":report["performance"]}

    def policy_replay():
        # Only this disposable database changes policy. Compare two runs over the same evidence.
        with store.tx() as c:
            original=value_scoring.get_policy(c)
            temporary=dict(original,priority_threshold=70,observe_threshold=55)
            tested=value_scoring.save_policy(c,temporary)
            assert tested["id"]!=original["id"]
            tid=jobs.create(c,"score",{}); claimed=jobs.claim_created(c,tid)
        def offline(*a,**kw):
            raise AssertionError("验收禁止联网采集或模型调用")
        jobs.run_claimed(store,claimed,fetch=offline,generate=offline)
        first=api("topic-agent/priority",{},"editor")
        assert first["created_events"]>0 and first["created_topics"]==4*first["created_events"]
        repeat=api("topic-agent/priority",{},"editor")
        assert repeat["eligible_count"]==first["eligible_count"] and repeat["created_topics"]==0
        return {"isolated_policy_id":tested["id"],"threshold":70,"count":first["created_events"],
                "topics":first["created_topics"],"repeat_new":repeat["created_topics"]}

    try:
        before=integrity()
        results={"module15":check_topics(),"module16":check_structures(),"isolated_policy_replay":policy_replay()}
        after=integrity()
        assert before==after
        return results|{"baseline":before,"final":after}
    finally:
        server.shutdown()
        server.server_close()


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("destination",type=Path)
    args=parser.parse_args()
    print(json.dumps(run(args.source,args.destination),ensure_ascii=False,indent=2))
