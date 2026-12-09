"""Exercise real source evidence through the authenticated HTTP API on a fresh SQLite backup."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import secrets
import sqlite3
import sys
import threading
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from intelligence import dashboard14, service
from intelligence.store import Store


def run(source, destination):
    if destination.exists() or not source.is_file():
        raise ValueError("需要现有来源库和全新的验收库路径")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(source.resolve().as_uri()+'?mode=ro',uri=True)) as base:
        with closing(sqlite3.connect(destination)) as dest:
            base.backup(dest)
    store = Store(destination)
    keys = {r:secrets.token_hex(24) for r in service.ROLES}
    server = service.LocalServer(("127.0.0.1",0),store,keys)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def request(path, method="GET", body=None, role="viewer", expect=200):
        req = Request(f"http://127.0.0.1:{server.server_port}/api/"+path, method=method,
                      data=json.dumps(body).encode() if method!="GET" else None,
                      headers={"Authorization":"Bearer "+keys[role],"Content-Type":"application/json"})
        try:
            with urlopen(req,timeout=30) as resp:
                result,code=json.load(resp),resp.status
        except HTTPError as err:
            result,code=json.load(err),err.code
        assert code==expect,(path,code,result.get("error") if isinstance(result,dict) else "")
        return result

    def counts():
        with store.connect() as c:
            return {k:c.execute("select count(*) from "+k).fetchone()[0] for k in (
                "raw_content","metric_snapshot","source_evidence","cost_ledger","datax_calls")}

    before=counts()
    try:
        baseline=request("dashboard/export?window=all")
        assert len(baseline["items"])==baseline["total"]>25
        page1=request("dashboard")
        page2=request("dashboard?page=2")
        assert len(page1["items"])==25 and page2["items"][0]["id"]==baseline["items"][25]["id"]
        views={v:request("dashboard?view="+v)["total"] for v in sorted(dashboard14.VIEWS)}
        cards=sorted(baseline["items"],key=lambda r:r["category"]!="A")
        chosen=None
        for row in cards:
            candidate=request("dashboard/events/"+row["id"]+"?window=all")
            if candidate["production"]["allow_script"] and not candidate["production"]["revision"] and candidate["score"]["total_score"] is not None:
                chosen=candidate
                break
        assert chosen,"验收需要至少一条可核验且可制作的真实热点"
        card=chosen["card"]; event=card["id"]; path="dashboard/events/"+event
        state=chosen["production"]
        source=chosen["sources"][0]
        assert state["revision"]==0 and source["source_url"] and source["evidence_id"]
        filters={"platform":source["platform"],"category":card["category"],"q":card["title"][:5],
                 "window":"all","min_score":"0","quality":card["quality"],"lifecycle":card["lifecycle"]}
        filtered=request("dashboard/export?"+urlencode(filters))
        assert event in [r["id"] for r in filtered["items"]]
        preset=request("dashboard/presets","POST",{"name":"验收组合","filters":filters},"editor")
        assert request("dashboard/presets")["items"][0]["filters"]==filters
        request("dashboard/presets/"+preset["id"],"DELETE",{},"editor")
        assert not request("dashboard/presets")["items"]
        request(path+"/favorite","POST",{"enabled":True},"viewer",403)
        request(path+"/favorite","POST",{"enabled":True},"editor")
        request(path+"/note","POST",{"note":"已对照来源，保留本条制作验收。"},"editor")
        ref={k:source[k] for k in ("content_id","snapshot_id","evidence_id")}
        request(path+"/verify","POST",ref|{"snapshot_id":-1},"editor",400)
        request(path+"/verify","POST",ref,"editor")
        reread=request(path)
        assert reread["meta"]["favorite"] and reread["meta"]["note"] and reread["card"]["verified_current"]

        def action(operation,role="editor",expect=200,**fields):
            nonlocal state
            result=request(path+"/production","POST",{"action":operation,"revision":state["revision"]}|fields,role,expect)
            if expect==200:
                state=result
            return result

        args={"action":"generate_topics","revision":0,"request_id":secrets.token_hex(12)}
        state=request(path+"/production","POST",args,"editor")
        assert 3<=len(state["topics"])<=5 and len({t["angle"] for t in state["topics"]})==len(state["topics"])
        assert request(path+"/production","POST",args,"editor")["revision"]==1
        topic=state["topics"][0]["id"]
        # Exercise the real evidence path, never write reference selections to the source DB.
        references={}
        results=request("references/search?q=")
        assert results["items"]
        for index,box in enumerate(("hotspot","motion","style","structure")):
            video=results["items"][index%len(results["items"])]
            detail=request("references/analysis/"+video["content_id"])
            assert detail["snapshot_id"]==video["snapshot_id"] and len(detail["dimensions"])==(7 if detail["vision"]["state"]=="success" else 0)
            selection=dict(action="save",box=box,content_id=video["content_id"],
                           snapshot_id=video["snapshot_id"],reason=video["reason"])
            request("references/boxes","POST",selection,"viewer",403)
            entry=request("references/boxes","POST",selection,"editor")["item"]
            assert entry["original_url"]==video["original_url"] and entry["analysis_version"]==detail["version"]
            references[box]=entry["id"]
        plan=request("ops/fusion","POST",dict(action="compose",event_id=event,topic_id=topic,
                     version=state["topics"][0]["version"],idea="用自有教学素材演示一个操作",references=references),"editor")
        readback=next(row for row in request("ops/fusion")["items"] if row["id"]==plan["id"])
        assert {key:row["id"] for key,row in readback["references"].items()}==references
        action("generate_script",expect=400,topic_id=topic,duration_seconds=15)
        assert request(path+"/production")["failures"]
        action("set_topic",topic_id=topic,decision="accepted")
        action("generate_script",topic_id=topic,duration_seconds=15)
        script=state["scripts"][0]["id"]
        action("generate_storyboard",expect=400,script_id=script)
        action("edit_script",script_id=script,shot_index=0,patch={"transition":"停留一拍后切至核心镜头"})
        action("measure_script",script_id=script)
        action("submit_script",script_id=script)
        assert request("dashboard")["kpis"]["pending_reviews"]==1
        action("review_script",expect=403,script_id=script,approve=True)
        action("review_script","admin",script_id=script,approve=True,note="按原始来源核稿")
        action("generate_storyboard",script_id=script)
        board=state["storyboards"][0]
        assert sum(s["duration_seconds"] for s in board["shots"])==15
        action("generate_prompt",expect=400,storyboard_id=board["id"])
        action("review_storyboard","admin",storyboard_id=board["id"],approve=True)
        action("generate_prompt",storyboard_id=board["id"])
        prompt=state["prompts"][0]
        ready=prompt["package"]["ready"]
        action("plan",expect=200 if ready else 400,prompt_id=prompt["id"],owner="验收编辑",due_date="2026-12-11")
        saved=request(path+"/production")
        assert saved["revision"]==state["revision"] and len(saved["plans"])==int(ready)
        assert len(saved["prompts"][0]["package"]["shot_prompts"])==len(board["shots"])
        queue=request("dashboard/production")
        assert queue["generated_prompts"]>=1
        if ready:
            assert request(path)["card"]["production_state"]=="已排期"
        else:
            assert prompt["package"]["checks"]
        request("tasks/"+script+"/retry","POST",{},"admin",400)
        request("governance/records/storyboard","POST",{"script_id":script},"admin",400)
        # Test manual event merge only on a separate pair in this disposable copy.
        other=[r for r in cards if r["id"]!=event][:2]
        merge_path="dashboard/events/"+other[0]["id"]+"/merge"
        param={"other_event_id":other[1]["id"]}
        request(merge_path,"POST",param,"editor",403)
        merged=request(merge_path,"POST",param,"admin")
        assert len(request("dashboard/events/"+merged["event_id"])["sources"])>=2
        after=counts()
        assert before==after
        return {"events":baseline["total"],"pages":page1["pages"],"views":views,"event_id":event,
                "title":card["title"],"original_url":source["original_url"],"snapshot_id":source["snapshot_id"],
                "score":chosen["score"]["total_score"],"topics":len(saved["topics"]),
                "duration":15,"shots":len(board["shots"]),"script_version":state["scripts"][0]["version"],
                "prompt_version":state["prompts"][0]["version"],"revision":state["revision"],
                "plan_id":state["plans"][0]["id"] if ready else None, "prompt_ready":ready,"expected_failures":len(state["failures"]),
                "reference_boxes":list(references),"baseline":before,"final":after,"paid_call_delta":0}
    finally:
        server.shutdown()
        server.server_close()


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path);parser.add_argument("destination",type=Path)
    args=parser.parse_args()
    print(json.dumps(run(args.source,args.destination),ensure_ascii=False,indent=2))
