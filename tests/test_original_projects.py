"""Real HTTP contract and project sandbox tests; all state lives in unique /tmp DBs."""
import json
import secrets
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from intelligence import dashboard_production, hotspots, jobs, ops_fusion, production_courses, service, store


class OriginalProjectsTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(prefix="original-projects-",dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.db=store.Store(self.root/"test.sqlite")
        self.keys={r:secrets.token_hex(24) for r in service.ROLES}
        server=service.LocalServer(("127.0.0.1",0),self.db,self.keys)
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.base=f"http://127.0.0.1:{server.server_port}/api/ops/fusion"
        with self.db.tx() as c:
            jobs.create(c,"import",dict(platform="bilibili",observed_at=store.stamp()-20,
                source_url="https://www.bilibili.com/video/BV1fmKc6DEWk/",provenance="隔离测试授权观测",
                records=[dict(bvid="BV1fmKc6DEWk",title="零基础 RAG 提示词实操课",description="用自己的文档练习检索问答。")]))
        jobs.run_one(self.db)
        with self.db.tx() as c:
            self.event=hotspots.cards(c)[0]["id"]
            self.topic=dashboard_production.apply(c,self.event,dict(action="generate_topics",revision=0),"editor")["topics"][0]
            self.cid,self.sid=c.execute("SELECT content,id FROM metric_snapshot").fetchone()
            # Authentic imported provenance is reused by each independent reference slot.
            from intelligence import reference_boxes
            self.refs={k:reference_boxes.write(c,dict(action="save",box=k,content_id=self.cid,snapshot_id=self.sid),"editor")["item"]["id"] for k in reference_boxes.BOXES}
            self.before=c.execute("SELECT body FROM dashboard_production_event WHERE event_id=?",(self.event,)).fetchone()[0]

    def call(self,data=None,role="editor",query=""):
        req=Request(self.base+query,data=None if data is None else json.dumps(data).encode(),
                    headers={"Authorization":"Bearer "+self.keys[role],"Content-Type":"application/json"})
        with urlopen(req) as response:
            return json.load(response)

    def create(self,**fields):
        return self.call(dict(action="create_project",title="独立原创演示",idea="自制检索卡片对照",**fields))

    def change(self,p,action,role="editor",**fields):
        return self.call(dict(action=action,project_id=p["id"],**fields),role)

    def detail(self,p):
        return self.call(query="?project_id="+p["id"])["project"]

    def bad(self,data,code=400,role="editor"):
        with self.assertRaises(HTTPError) as caught:
            self.call(data,role)
        self.assertEqual(caught.exception.code,code)
        return json.load(caught.exception)["error"]

    def scripted(self,**fields):
        p=self.create(**fields)
        self.change(p,"compose_project")
        self.change(p,"save_project_script")
        return p

    def approved(self,**fields):
        p=self.scripted(**fields)
        self.change(p,"review_project_storyboard",decision="build")
        self.change(p,"review_project_storyboard","admin",decision="approve",note="核对来源与原创演示通过")
        return p

    def test_read_contract_and_same_hotspot_independent_projects(self):
        a=self.create(event_id=self.event,topic_id=self.topic["id"],duration_seconds=15)
        b=self.create(event_id=self.event,topic_id=self.topic["id"],duration_seconds=45,target_audience="职场学习者")
        self.assertNotEqual(a["id"],b["id"])
        frozen=self.detail(a)
        self.change(b,"bind_references",references=self.refs)
        self.change(b,"compose_project")
        self.change(b,"save_project_script")
        self.assertEqual(self.detail(a),frozen)
        response=self.call(role="viewer")
        self.assertTrue({"items","page","pages","total","topics","reports","samples","boxes","projects"}<=response.keys())
        self.assertEqual(len(response["projects"]),2)
        self.assertTrue({"id","title","status","target_platform","duration_seconds","event_id","references","script_version","updated_at"}<=response["projects"][0].keys())
        with self.db.connect() as c:
            self.assertEqual(self.before,c.execute("SELECT body FROM dashboard_production_event WHERE event_id=?",(self.event,)).fetchone()[0])
            for table in ("datax_calls","cost_ledger"):
                self.assertEqual(c.execute("SELECT count(*) FROM "+table).fetchone()[0],0)

    def test_reference_freeze_delete_refresh_and_binding_contract(self):
        p=self.create()
        self.change(p,"bind_references",references=self.refs)
        frozen=self.detail(p)["references"]
        self.assertEqual(set(frozen),set(self.refs))
        self.assertTrue(all(len(r["source_hash"])==64 and r["frozen_at"] for r in frozen.values()))
        with self.db.tx() as c:
            c.execute("DELETE FROM reference_box_item")
        self.change(p,"compose_project")
        self.assertEqual(self.detail(p)["references"],frozen)
        self.assertEqual(self.detail(p)["brief"]["references"],frozen)
        self.bad(dict(action="refresh_project_references",project_id=p["id"]))
        self.bad(dict(action="bind_references",project_id=p["id"],references=self.refs))
        self.assertEqual(self.detail(p)["references"],frozen)
        self.bad(dict(action="bind_references",project_id=p["id"],references={}),403,"viewer")

    def test_extended_snapshot_and_manual_refresh_versions(self):
        p=self.create(references=self.refs)
        old=self.detail(p)
        with self.db.tx() as c:
            c.execute("""UPDATE reference_box_item SET body=json_set(body,'$.clip_start_sec',2,'$.clip_end_sec',4,
                '$.extracted',json(?)) WHERE box='style'""",(store.pack(dict(character="固定讲师",wardrobe="蓝色外套",scene="自有讲台",lighting="柔和侧光",motion_direction="从左向右")),))
        self.assertEqual(self.detail(p)["references"],old["references"])
        self.change(p,"refresh_project_references")
        current=self.detail(p)
        self.assertEqual(current["recipe_version"],2)
        self.assertEqual(current["references"]["style"]["clip_start_sec"],2)
        self.assertIn("蓝色外套",current["continuity"]["wardrobe"])
        self.assertNotEqual(current["references"]["style"]["source_hash"],old["references"]["style"]["source_hash"])
        self.assertEqual(current["history"]["recipe"][-1]["references"],old["references"])

    def test_script_versions_budget_validation_and_idempotency(self):
        p=self.scripted()
        first=self.detail(p)["script"]
        shots=deepcopy(first["shots"])
        shots[0]["visual"]="手绘原创检索示意图"
        self.change(p,"save_project_script",shots=shots,base_version=1)
        history=self.detail(p)["history"]["script"]
        self.assertEqual([s["version"] for s in history],[2,1])
        self.assertEqual(history[-1]["shots"],first["shots"])
        self.assertFalse(history[0]["shots"][0]["timing"]["measured"])
        shots[0]["narration"]="长台词"*200
        error=self.bad(dict(action="save_project_script",project_id=p["id"],shots=shots))
        self.assertIn("预算",error)
        for patch in (dict(start_ms=1),dict(end_ms=0),dict(shot_id=first["shots"][-1]["shot_id"])):
            wrong=deepcopy(first["shots"]);wrong[0].update(patch)
            self.bad(dict(action="save_project_script",project_id=p["id"],shots=wrong))
        self.assertEqual(self.detail(p)["script_version"],2)
        self.bad(dict(action="save_project_script",project_id=p["id"],base_version=1))
        request=dict(action="save_project_script",project_id=p["id"],base_version=2,request_id="script-retry")
        self.assertEqual(self.call(request),self.call(request))
        self.assertEqual(self.detail(p)["script_version"],3)

    def test_admin_review_and_stale_approval_delivery_gate(self):
        p=self.scripted()
        self.bad(dict(action="build_project_delivery",project_id=p["id"]))
        self.change(p,"review_project_storyboard",decision="build")
        for decision in ("approve","reject"):
            self.bad(dict(action="review_project_storyboard",project_id=p["id"],decision=decision,note="越权"),403)
        self.change(p,"review_project_storyboard","admin",decision="reject",note="完善原创演示")
        self.assertEqual(self.detail(p)["status"],"scripting")
        self.change(p,"review_project_storyboard",decision="build")
        self.change(p,"review_project_storyboard","admin",decision="approve",note="通过")
        self.change(p,"build_project_delivery")
        self.change(p,"save_project_script")
        detail=self.detail(p)
        self.assertFalse(detail["storyboard"]["current"])
        self.assertFalse(detail["delivery"]["current"])
        self.bad(dict(action="build_project_delivery",project_id=p["id"]))
        self.bad(dict(action="review_project_storyboard",project_id=p["id"],decision="approve",note="过期"),role="admin")

    def test_board_edits_preserve_script_and_invalidate_delivery(self):
        p=self.approved()
        self.change(p,"build_project_delivery")
        detail=self.detail(p)
        shots=deepcopy(detail["storyboard"]["shots"])
        shots[0]["visual"]="原创卡片特写"
        self.change(p,"review_project_storyboard",decision="save",shots=shots,storyboard_version=2)
        changed=self.detail(p)
        self.assertEqual(changed["storyboard"]["status"],"pending")
        self.assertEqual(changed["script"]["shots"],detail["script"]["shots"])
        self.assertFalse(changed["delivery"]["current"])
        self.bad(dict(action="review_project_storyboard",project_id=p["id"],decision="approve",note="过期",storyboard_version=2),role="admin")
        shots[0]["narration"]="偷改口播"
        self.bad(dict(action="review_project_storyboard",project_id=p["id"],decision="save",shots=shots))

    def test_three_deliveries_duration_boundaries_and_no_external_jobs(self):
        for duration in (5,30,31,120):
            with self.subTest(duration=duration):
                p=self.approved(duration_seconds=duration,references=self.refs)
                self.change(p,"build_project_delivery")
                self.change(p,"build_project_delivery")
                d=self.detail(p)
                self.assertEqual(len(d["history"]["delivery"]),1)
                package=d["delivery"]
                self.assertEqual(package["seedance"]["status"],"prompt_draft" if duration<=30 else "segmentation_required")
                self.assertFalse(package["seedance"]["submitted"])
                self.assertEqual(package["seedance"]["continuity"],d["continuity"])
                self.assertTrue(package["jianying"]["timeline"])
                self.assertTrue(package["live_action"]["shots"])
                self.assertIn("口播",package["checklist"])
                self.assertEqual(package["jianying"]["timeline"][-1]["end_ms"],duration*1000)
        with self.db.connect() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM tasks WHERE kind NOT IN ('import','topics')").fetchone()[0],0)

    def test_publish_url_time_metrics_version_and_nulls(self):
        p=self.approved(target_platform="bilibili")
        data=dict(action="record_project_publish",project_id=p["id"],script_version=1,
                  url="https://www.bilibili.com/video/BV1fmKc6DEWk/?from=share",observed_at=store.stamp()-5,
                  provenance="隔离验收手工回执，不代表真实播放表现",metrics=dict(views=120,retention_3s=0.75,completion_rate=0.4,leads=2))
        for patch in (dict(url="https://bilibili.com.evil.example/video/BV1fmKc6DEWk/"),
                      dict(url="https://www.bilibili.com/"),dict(url="http://www.bilibili.com/video/BV1fmKc6DEWk/"),
                      dict(platform="douyin"),dict(script_version=9),dict(observed_at=store.stamp()+86400),
                      dict(observed_at="2026-01-01T12:00"),dict(metrics={"retention_3s":80}),dict(metrics={"views":-1}),
                      dict(metrics={"likes":True}),dict(metrics={"bogus":1})):
            self.bad(dict(data,**patch))
        self.call(data)
        self.call(data)
        d=self.detail(p)
        self.assertEqual(d["status"],"published")
        self.assertEqual(len(d["history"]["publish"]),1)
        receipt=d["history"]["publish"][0]
        self.assertIsNone(receipt["metrics"]["likes"])
        self.assertEqual(receipt["metrics"]["leads"],2)
        self.change(p,"save_project_script")
        self.bad(dict(data,script_version=2))
        # Historical, genuinely published versions remain recordable after revision.
        self.call(dict(data,observed_at=store.stamp()-1,metrics={"views":200}))
        self.assertEqual(self.detail(p)["history"]["publish"][0]["script_version"],1)

    def test_clone_keeps_recipe_and_clears_old_lifecycle_and_hotspot(self):
        p=self.approved(references=self.refs,event_id=self.event,topic_id=self.topic["id"],duration_seconds=45)
        self.change(p,"build_project_delivery")
        self.change(p,"record_project_publish",script_version=1,url="https://www.douyin.com/video/123456",
                    observed_at=store.stamp()-5,provenance="隔离验收回执",metrics={})
        before=self.detail(p)
        clone=self.change(p,"clone_recipe",title="下一条同系列",idea="自有办公流程演示")
        d=self.detail(clone)
        self.assertEqual(d["cloned_from"],p["id"])
        self.assertIsNone(d["event_id"])
        self.assertIsNone(d["origin"])
        self.assertNotIn("hotspot",d["references"])
        self.assertEqual(d["continuity"],before["continuity"])
        for k in ("structure","motion","style"):
            self.assertEqual(d["references"][k],before["references"][k])
        for k in ("target_platform","duration_seconds","content_genre","delivery_mode"):
            self.assertEqual(d[k],before[k])
        self.assertEqual(d["script_version"],0)
        self.assertFalse(d["history"]["script"] or d["history"]["publish"] or d["history"]["storyboard"])
        self.assertEqual(self.detail(p),before)
        new=self.change(p,"clone_recipe",title="新热点",idea="新演示",references={"hotspot":self.refs["hotspot"]})
        self.assertEqual(self.detail(new)["references"]["hotspot"]["id"],self.refs["hotspot"])

    def test_course_validation_config_revision_and_archive(self):
        self.bad(dict(action="create_project",title="test",idea="test",course_id="missing"))
        with self.db.tx() as c:
            course=production_courses.save(c,dict(title="自有课程",direction="AI 实操",keywords=["AI"],source_url="https://example.org/course"))
        p=self.create(course_id=course["id"])
        self.change(p,"compose_project")
        self.assertEqual(self.detail(p)["brief"]["original_design"]["course"]["title"],"自有课程")
        old=self.detail(p)
        self.change(p,"update_project",duration_seconds=45,revision=old["revision"])
        self.assertFalse(self.detail(p)["brief"]["current"])
        self.bad(dict(action="update_project",project_id=p["id"],title="覆盖",revision=old["revision"]))
        self.bad(dict(action="update_project",project_id=p["id"],status="published"))
        self.change(p,"update_project",status="archived")
        self.bad(dict(action="compose_project",project_id=p["id"]))
        self.change(p,"update_project",status="draft")
        self.change(p,"compose_project")

    def test_input_validation_transactions_permissions_and_request_retry(self):
        request=dict(action="create_project",title="幂等创建",idea="独立演示",request_id="retry-one")
        self.assertEqual(self.call(request),self.call(request))
        self.bad(dict(request,title="另一个请求"))
        for patch in (dict(duration_seconds=4),dict(duration_seconds=121),dict(duration_seconds=True),
                      dict(target_platform="fake"),dict(content_genre="fake"),dict(delivery_mode="fake"),
                      dict(status="published"),dict(unknown="ignored"),
                      dict(references={"bad":"fake"}),dict(references={"style":"missing"}),dict(topic_id=self.topic["id"])):
            self.bad(dict(action="create_project",title="无效项目",idea="演示",**patch))
        self.bad(dict(action="create_project",title="无权",idea="演示"),403,"viewer")
        p=self.create()
        self.bad(dict(action="bind_references",project_id=p["id"],references={"hotspot":self.refs["hotspot"],"style":"missing"}))
        self.assertEqual(self.detail(p)["references"],{})
        self.assertEqual(len(self.call()["projects"]),2)
        with self.db.connect() as c:
            # The API audit and immutable snapshots are written in the same transaction.
            count=c.execute("SELECT count(*) FROM ops_original_project_audit").fetchone()[0]
            self.assertEqual(count,2)
            self.assertTrue(c.execute("SELECT count(*) FROM audit").fetchone()[0])

    def test_concurrent_projects_and_optimistic_lock(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            projects=list(pool.map(lambda n:self.create(event_id=self.event,topic_id=self.topic["id"],duration_seconds=15+30*n),range(2)))
        self.assertNotEqual(projects[0]["id"],projects[1]["id"])
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda p:self.change(p,"bind_references",references=self.refs),projects))
        p=self.detail(projects[0])
        def competing(title):
            try:
                self.change(p,"update_project",title=title,revision=p["revision"])
                return 200
            except HTTPError as error:
                return error.code
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(competing,["窗口 A","窗口 B"])),[200,400])
        self.assertEqual(self.detail(projects[1])["title"],"独立原创演示")

    def test_report_optics_freeze_and_idempotent_composition(self):
        from intelligence import ops_optics
        import base64
        with self.db.tx() as c:
            sample=ops_optics.write(c,"motion",dict(action="measure",content_id=self.cid,
                source="隔离测试授权灰阶采样",frames=[dict(ms=0,gray=base64.b64encode(bytes(576)).decode()),
                    dict(ms=1000,gray=base64.b64encode(bytes([120])*576).decode())]),"editor")
            # A persisted report fixture, not a model or remote observation.
            task=c.execute("SELECT id FROM tasks WHERE kind='import'").fetchone()[0]
            report=dict(id="fixture-report",title="隔离结构报告",url="https://www.bilibili.com/video/BV1fmKc6DEWk/",
                        templates=[dict(key="comparison",matched=True)],dimensions=[],evidence=[])
            c.execute("INSERT INTO video_structure_report VALUES(?,?,?,?,?,?,?)",
                      (report["id"],self.cid,1,task,"fixture",store.stamp(),store.pack(report)))
        p=self.create(report_id=report["id"],motion_id=sample["id"])
        self.change(p,"compose_project",report_id=report["id"],motion_id=sample["id"])
        self.change(p,"compose_project",report_id=report["id"],motion_id=sample["id"])
        d=self.detail(p)
        self.assertEqual(d["recipe_version"],1)
        self.assertEqual(len(d["history"]["brief"]),1)
        self.assertIn("同一输入",d["brief"]["original_design"]["outline"][0])
        self.assertEqual(d["motion"]["ms"],1000)
        with self.db.tx() as c:
            c.execute("DELETE FROM ops_optics")
            c.execute("DELETE FROM video_structure_report")
        self.change(p,"save_project_script")
        self.assertEqual(self.detail(p)["motion"],d["motion"])
        self.assertEqual(self.detail(p)["report"],d["report"])

    def test_style_observation_mapping_clear_and_clone_validation(self):
        with self.db.tx() as c:
            observed=lambda value:dict(status="observed",value=value,evidence=["隔离观察"])
            extracted=dict(continuity=observed("同一讲师与蓝色外套"),lighting=observed("柔和侧光"),
                           frame_layout=observed("竖屏讲师与录屏并列"))
            c.execute("UPDATE reference_box_item SET body=json_set(body,'$.extracted',json(?)) WHERE box='style'",(store.pack(extracted),))
        p=self.create(references=self.refs)
        d=self.detail(p)
        self.assertIn("柔和侧光",d["continuity"]["lighting"])
        self.assertIn("蓝色外套",d["continuity"]["wardrobe"])
        self.assertIn("录屏",d["continuity"]["scene"])
        self.bad(dict(action="clone_recipe",project_id=p["id"],duration_seconds=120))
        self.change(p,"bind_references",clear_references=["style"])
        changed=self.detail(p)
        self.assertNotIn("style",changed["references"])
        self.assertEqual(changed["continuity"],ops_fusion.CONTINUITY)
        self.assertIn("style",changed["history"]["recipe"][-1]["references"])


if __name__=="__main__":
    unittest.main()
