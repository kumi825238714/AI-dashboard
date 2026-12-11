"""v2 contracts with injected model replies; real isolated SQLite, FFmpeg and Chrome."""
import importlib.util
import json
import os
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from intelligence.runtime_paths import node_binary
from intelligence import fusion_director as director, fusion_media as media, ops_fusion, service, store, model

ROOT=Path(__file__).resolve().parents[1]
BRIEF=dict(brief="用自制检索卡演示证据核验。",buyer_modeling=dict(audience="AI 初学者",learn_now="核验一条检索证据",stay_reason="先展示错误对照"),
           hook_variants=[dict(style=s,opening_line=line,opening_visual="原创对照卡特写") for s,line in zip(director.HOOK_STYLES,["答案靠谱吗？","又答错了吗？","看这组对照。"])],
           outline=["提出证据问题","自有输入演示","核验与自测"],anti_copy_guardrails=["只借结构，不复制原台词"])
QUALITY={**{k:80 for k in director.DIMENSIONS},"total":80,"suggestions":["继续核验每一处事实"]}


def shot(i,start,end):
    return dict(shot_id=f"s{i}",start_ms=start,end_ms=end,role="问题" if i==1 else "实操",
                visual="自有检索卡片",action="指出证据位置",narration="看对照。" if i==1 else "查证据。",subtitle="核对",sound="讲师口播",transition="切卡高亮",material_source="自制卡片")


def response(value):
    return {"choices":[{"finish_reason":"stop","message":{"content":json.dumps(value,ensure_ascii=False)}}]}


class FusionV2Test(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(prefix="fusion-v2-",dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.db=store.Store(self.root/"test.sqlite")
        self.keys={r:secrets.token_hex(24) for r in service.ROLES}
        self.server=service.LocalServer(("127.0.0.1",0),self.db,self.keys,local_role="admin")
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base=f"http://127.0.0.1:{self.server.server_port}"
        self.addCleanup(patch.stopall)
        patch("intelligence.reference_codex.ready",return_value=False).start()
        self.p=self.call("create_project",title="隔离原创检索演示",idea="用自制卡片核验证据",duration_seconds=15)

    def call(self,action,**fields):
        data=dict(action=action,**fields)
        if action!="create_project":
            data.setdefault("project_id",self.p["id"])
        return ops_fusion.handle_store(self.db,"fusion",data,"admin")

    def detail(self):
        with self.db.connect() as c:
            return ops_fusion._detail(c,self.p["id"])

    def ai(self,action,value,**fields):
        data=dict(action=action,project_id=self.p["id"],provider="codex",**fields)
        return ops_fusion.handle_store(self.db,"fusion",data,"admin",runner=lambda body:response(value))

    def scripted(self):
        self.ai("ai_compose_project",BRIEF)
        return self.ai("ai_generate_script",dict(shots=[shot(1,0,3000),shot(2,3000,10000),shot(3,10000,15000)],quality_check=QUALITY))

    def approved(self):
        self.call("review_project_storyboard",decision="build")
        self.call("review_project_storyboard",decision="approve",note="隔离测试人工审批")

    def http(self,path,headers=None):
        return urlopen(Request(self.base+path,headers=headers or {}),timeout=20)

    def test_brief_three_hooks_buyer_schema_and_subscription(self):
        self.ai("ai_compose_project",BRIEF,request_id="brief-1")
        p=self.detail()
        self.assertEqual(len(p["history"]["brief"]),1)
        self.assertEqual(len(p["brief"]["hook_variants"]),3)
        self.assertEqual(p["brief"]["buyer_modeling"],BRIEF["buyer_modeling"])
        self.assertEqual(p["brief"]["generator"],"llm")
        self.assertEqual(p["brief"]["model"],"gpt-6.2-astra")
        with self.db.connect() as c:
            row=c.execute("SELECT * FROM cost_ledger").fetchone()
            self.assertEqual((row["state"],row["actual_usd"],row["reserved_usd"]),("subscription",0,0))
        for bad in (dict(BRIEF,extra="dirty"),dict(BRIEF,brief=42),dict(BRIEF,hook_variants=BRIEF["hook_variants"][:2]),dict(BRIEF,outline=[{}])):
            with self.assertRaises(ValueError):
                director.validate_brief(bad)

    def test_timeline_alignment_quality_and_hook_switch(self):
        self.ai("ai_compose_project",BRIEF)
        raw=[shot(1,10,3010),shot(2,4000,11000),shot(3,11001,16001)]
        self.ai("ai_generate_script",dict(shots=raw,quality_check=QUALITY),hook_index=1)
        p=self.detail()
        self.assertEqual(p["script"]["shots"][0]["start_ms"],0)
        self.assertEqual(p["script"]["shots"][-1]["end_ms"],15000)
        for a,b in zip(p["script"]["shots"],p["script"]["shots"][1:]):
            self.assertEqual(a["end_ms"],b["start_ms"])
        self.assertEqual(p["script"]["quality_check"]["total"],80)
        self.call("switch_hook_variant",hook_index=2)
        new=self.detail()
        self.assertEqual(new["script_version"],2)
        self.assertEqual(new["script"]["shots"][0]["narration"],BRIEF["hook_variants"][2]["opening_line"])
        self.assertEqual(new["history"]["script"][-1],{k:v for k,v in p["history"]["script"][-1].items() if k!="current"})

    def test_single_shot_rewrite_preserves_other_shots_and_history(self):
        self.scripted()
        p=self.detail()
        target={k:v for k,v in p["script"]["shots"][1].items() if k!="timing"}
        target.update(narration="核对。",visual="自制证据特写")
        self.ai("ai_rewrite_shot",dict(shot=target),shot_id="s2",mode="tighten")
        new=self.detail()
        self.assertEqual(new["script_version"],2)
        self.assertEqual(new["script"]["shots"][0],p["script"]["shots"][0])
        self.assertEqual(new["script"]["shots"][2],p["script"]["shots"][2])
        self.assertEqual(new["history"]["script"][-1],{k:v for k,v in p["history"]["script"][-1].items() if k!="current"})
        self.assertEqual(new["script"]["shots"][1]["narration"],"核对。")

    def test_paid_approval_reservation_no_real_transport_and_retry(self):
        data=dict(action="ai_compose_project",project_id=self.p["id"],provider="kimi",request_id="paid-once",revision=self.p["revision"])
        calls=[]
        def transport(url,body,key):
            calls.append((url,body["model"]))
            with self.db.tx() as c:
                self.assertEqual(c.execute("SELECT state FROM cost_ledger").fetchone()[0],"reserved")
            return response(BRIEF)
        with patch.dict(os.environ,{"KIMI_API_KEY":"isolated-test-key"}):
            with self.assertRaises(PermissionError):
                ops_fusion.handle_store(self.db,"fusion",data,"editor",transport=transport)
            data.update(approved=True,budget_cap_usd=.1)
            with self.assertRaises(PermissionError):
                ops_fusion.handle_store(self.db,"fusion",data,"editor",transport=transport)
            first=ops_fusion.handle_store(self.db,"fusion",data,"admin",transport=transport)
            self.assertEqual(first,ops_fusion.handle_store(self.db,"fusion",data,"admin",transport=transport))
        self.assertEqual(len(calls),1)
        with self.db.connect() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM cost_ledger").fetchone()[0],1)
            self.assertEqual(c.execute("SELECT count FROM usage WHERE kind='model_attempt'").fetchone()[0],1)
            row=c.execute("SELECT * FROM cost_ledger").fetchone()
            self.assertEqual(row["reserved_usd"],.1)
            self.assertIsNone(row["actual_usd"])

    def test_budget_exhaustion_and_unavailable_fallback(self):
        with self.db.tx() as c:
            c.execute("INSERT INTO usage VALUES(?,'model_attempt',999)",(store.day(),))
        with self.assertRaisesRegex(ValueError,"预算"):
            self.ai("ai_compose_project",BRIEF)
        result=self.call("ai_compose_project",engine="local_rules")
        self.assertEqual(result["engine"],"local_rules")
        self.call("ai_generate_script",engine="local_rules")
        self.assertTrue(self.detail()["script"]["shots"])
        with self.db.tx() as c:
            c.execute("DELETE FROM usage")
        def offline(body):
            raise model.Unavailable("offline")
        result=ops_fusion.handle_store(self.db,"fusion",dict(action="ai_compose_project",project_id=self.p["id"]),"editor",runner=offline)
        self.assertIn("fallback",result)
        self.assertEqual(self.detail()["brief"]["generator"],"local_rules")

    def test_classic_mode_remains_usable_with_invalid_model_credentials(self):
        (self.root/"reference-models.json").write_text("invalid credentials")
        self.call("ai_compose_project",engine="local_rules")
        self.call("ai_generate_script",engine="local_rules")
        with self.http("/api/ops/fusion?project_id="+self.p["id"]) as result:
            self.assertTrue(json.load(result)["project"]["script"]["shots"])
        with self.db.connect() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM cost_ledger").fetchone()[0],0)

    def test_checkpoint_v1_reads_and_writes_database_after_v2(self):
        self.scripted()
        source=subprocess.run(["git","show","470f3a6:intelligence/ops_fusion.py"],cwd=ROOT,capture_output=True,text=True,check=True).stdout
        filename=self.root/"checkpoint_ops_fusion.py"
        filename.write_text(source,encoding="utf-8")
        spec=importlib.util.spec_from_file_location("intelligence.checkpoint_ops_fusion",filename)
        old=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(old)
        with self.db.tx() as c:
            old.write(c,"fusion",dict(action="save_project_script",project_id=self.p["id"]),"editor")
            detail=old.read(c,"fusion",dict(project_id=self.p["id"]),"editor")["project"]
            self.assertEqual(detail["script_version"],2)
            self.assertTrue(detail["script"]["shots"])

    def test_paid_failure_keeps_reservation_and_same_request_cannot_rebill(self):
        data=dict(action="ai_compose_project",project_id=self.p["id"],provider="deepseek",request_id="uncertain-once",approved=True,budget_cap_usd=.1)
        calls=[]
        def offline(*args):
            calls.append(1)
            raise OSError("isolated network failure")
        with patch.dict(os.environ,{"DEEPSEEK_API_KEY":"isolated-test-key"}):
            first=ops_fusion.handle_store(self.db,"fusion",data,"admin",transport=offline)
            again=ops_fusion.handle_store(self.db,"fusion",data,"admin",transport=offline)
        self.assertEqual(first,again)
        self.assertEqual(len(calls),1)
        self.assertIn("fallback",first)
        with self.db.connect() as c:
            r=c.execute("SELECT * FROM cost_ledger").fetchone()
            self.assertEqual(r["state"],"unconfirmed")
            self.assertEqual(r["reserved_usd"],.1)
            self.assertIsNone(r["actual_usd"])

    def test_invalid_json_falls_back_without_dirty_asset(self):
        result=self.ai("ai_compose_project",dict(BRIEF,dirty="injection"))
        self.assertIn("fallback",result)
        self.assertNotIn("dirty",self.detail()["brief"])
        for bad in (-1,float("nan"),True,101,"80"):
            with self.assertRaises(ValueError):
                director.quality(dict(QUALITY,hook=bad))

    def test_unlocked_model_revision_conflict_and_duplicate_inflight(self):
        data=dict(action="ai_compose_project",project_id=self.p["id"],request_id="concurrent")
        def runner(body):
            with self.assertRaisesRegex(ValueError,"执行"):
                ops_fusion.handle_store(self.db,"fusion",data,"editor",runner=lambda body:response(BRIEF))
            # This competing write must complete while the model runner is on stack.
            self.call("update_project",title="并发修改保留")
            return response(BRIEF)
        with self.assertRaisesRegex(ValueError,"生成期间"):
            ops_fusion.handle_store(self.db,"fusion",data,"editor",runner=runner)
        p=self.detail()
        self.assertEqual(p["title"],"并发修改保留")
        self.assertIsNone(p["brief"])
        with self.db.connect() as c:
            self.assertEqual(c.execute("SELECT status FROM fusion_v2_request").fetchone()[0],"failed")

    def test_v1_switch_proceeds_while_model_is_running(self):
        data=dict(action="ai_compose_project",project_id=self.p["id"],request_id="slow-model")
        def runner(body):
            result=self.call("ai_compose_project",engine="local_rules",request_id="instant-v1")
            self.assertEqual(result["engine"],"local_rules")
            self.call("ai_generate_script",engine="local_rules",request_id="instant-script")
            return response(BRIEF)
        with self.assertRaisesRegex(ValueError,"生成期间"):
            ops_fusion.handle_store(self.db,"fusion",data,"admin",runner=runner)
        self.assertEqual(self.detail()["brief"]["generator"],"local_rules")
        self.assertTrue(self.detail()["script"]["shots"])

    def test_frozen_inputs_course_and_quantified_reference_prompt(self):
        p=self.detail()
        p["references"]={"style":{"extracted":{"quant_style":{"palette":["#001122","#AABBCC"]}}},"motion":{"extracted":{"quant_motion":{"average_shot_seconds":2}}}}
        p["course"]=dict(title="公司实操课",direction="核验证据",keywords=["检索"],source_url="https://example.org/course")
        prompt=director.prompt("ai_compose_project",p,None,None,{},dict(reserve_ms=200))
        payload=json.loads(prompt[1]["content"])
        self.assertEqual(payload["input"]["course"],p["course"])
        self.assertEqual(payload["input"]["references"],p["references"])

    def test_speech_sentence_boundary_compliance_and_strict_fields(self):
        policy=dict(fast_cps=5,comfortable_cps=4,reserve_ms=200)
        self.assertEqual(director.fit_narration("看。"+"说明"*30+"。",1000,policy),"看。")
        with self.assertRaises(ValueError):
            director.fit_narration("超长台词"*50,1000,policy)
        with self.assertRaises(ValueError):
            director.compliance([dict(narration="立即报名",subtitle="")])
        for bad in (dict(shot(1,0,5000),extra=True),dict(shot(1,0,5000),end_ms=True),dict(shot(1,0,5000),visual={})):
            with self.assertRaises(ValueError):
                director.align_shots([bad],5,policy)

    def test_media_auth_range_traversal_and_symlink(self):
        folder=media.root(self.db,self.p["id"])
        folder.mkdir(parents=True)
        (folder/"voiceover-v1.m4a").write_bytes(b"0123456789")
        path=f"/api/fusion/media/{self.p['id']}/voiceover-v1.m4a"
        # The regular local admin mode explicitly authorizes same-origin native players.
        with self.http(path,{"Range":"bytes=2-5"}) as result:
            self.assertEqual(result.status,206)
            self.assertEqual(result.read(),b"2345")
            self.assertEqual(result.headers["Content-Type"],"audio/mp4")
        self.server.local_role="viewer"
        with self.assertRaises(HTTPError) as error:
            self.http(path)
        self.assertEqual(error.exception.code,401)
        with self.http(path,{"Authorization":"Bearer "+self.keys["viewer"]}) as result:
            self.assertEqual(result.status,200)
        for suffix in ("../test.sqlite","%2e%2e%2ftest.sqlite","voiceover-v1.m4a%00","file.sqlite"):
            with self.assertRaises(HTTPError) as error:
                self.http(f"/api/fusion/media/{self.p['id']}/"+suffix,{"Authorization":"Bearer "+self.keys["viewer"]})
            self.assertIn(error.exception.code,(400,404))
        (folder/"evil.m4a").symlink_to(self.root/"test.sqlite")
        with self.assertRaises(LookupError):
            media.safe_file(self.db,self.p["id"],"evil.m4a")
        with self.assertRaises(HTTPError) as error:
            self.http(path,{"Authorization":"Bearer "+self.keys["viewer"],"Origin":"https://evil.example"})
        self.assertEqual(error.exception.code,403)

    def test_seedance_closed_segments_and_locked_continuity(self):
        for duration in (5,15,16,30,31,120):
            p=dict(self.detail(),duration_seconds=duration)
            shots=[shot(1,0,duration*1000)]
            result=media.seedance(p,shots)
            self.assertEqual(result["segments"][0]["start_ms"],0)
            self.assertEqual(result["segments"][-1]["end_ms"],duration*1000)
            for s in result["segments"]:
                self.assertLessEqual(s["duration_seconds"],15)
                self.assertEqual(s["continuity"],p["continuity"])
                for layer in ("第一层","第二层","第三层","第四层","@图片1","@图片2"):
                    self.assertIn(layer,s["prompt"])
            self.assertFalse(result["submitted"])

    def test_portable_animatic_fallback_without_swift_or_tts(self):
        p=dict(self.detail(),duration_seconds=5)
        board=dict(version=1,shots=[shot(1,0,5000)])
        which=shutil.which
        with tempfile.TemporaryDirectory(dir=self.root) as folder, patch("intelligence.fusion_media.shutil.which",side_effect=lambda name:None if name=="swift" else which(name)):
            path=Path(folder)
            result=media.render_animatic(self.db,p,board,dict(version=1),path)
            self.assertEqual(result["renderer"],"geometric_fallback_with_soft_subtitles")
            self.assertFalse(result["has_tts"])
            raw=media.ff("-i",path/result["name"],"-map","0:v:0","-frames:v","1","-f","rawvideo","-pix_fmt","rgb24","pipe:1",capture=True)
            self.assertEqual(len(raw),540*960*3)
            self.assertGreater(media.duration_ms(path/result["name"]),4900)

    def test_real_tts_injected_synthesis_animatic_and_bundles(self):
        self.call("update_project",duration_seconds=5)
        self.ai("ai_compose_project",BRIEF)
        self.ai("ai_generate_script",dict(shots=[shot(1,0,3000),shot(2,3000,5000)],quality_check=QUALITY))
        old=self.detail()["script"]
        def tts(text,path,voice):
            # Acquires another writer inside synthesis to prove the DB is unlocked.
            with self.db.tx() as c:
                c.execute("INSERT INTO audit(at,role,action,resource) VALUES(0,'admin','test','tts unlocked')")
            media.ff("-f","lavfi","-i","sine=frequency=440:duration=0.7","-c:a","pcm_s16be",path)
        data=dict(action="measure_project_tts",project_id=self.p["id"],request_id="tts-once")
        ops_fusion.handle_store(self.db,"fusion",data,"admin",tts_runner=tts)
        p=self.detail()
        self.assertEqual(p["script_version"],old["version"]+1)
        self.assertEqual(p["history"]["script"][-1]["shots"],old["shots"])
        self.assertTrue(all(s["timing"]["measured"] for s in p["script"]["shots"]))
        self.assertTrue(all(650<s["timing"]["measured_ms"]<800 for s in p["script"]["shots"]))
        self.assertGreater(media.duration_ms(media.safe_file(self.db,p["id"],p["script"]["audio_url"].split("/")[-1])),4900)
        self.approved()
        self.call("build_project_delivery",engine="llm")
        self.assertTrue(self.detail()["delivery"]["seedance"]["segments"])
        self.call("render_project_animatic")
        self.call("export_jianying_bundle")
        self.call("export_hypit_bundle")
        p=self.detail()
        video=media.safe_file(self.db,p["id"],p["artifacts"]["animatic"]["name"])
        raw=media.ff("-i",video,"-map","0:v:0","-frames:v","1","-f","rawvideo","-pix_fmt","rgb24","pipe:1",capture=True)
        self.assertEqual(len(raw),540*960*3)
        self.assertGreater(media.duration_ms(video),4900)
        inspection=subprocess.run([media.materials.ffmpeg(),"-i",str(video)],capture_output=True,text=True).stderr
        self.assertIn("h264",inspection)
        self.assertIn("aac",inspection)
        with zipfile.ZipFile(media.safe_file(self.db,p["id"],p["artifacts"]["jianying_bundle"]["name"])) as archive:
            draft=json.loads(archive.read("draft_content.json"))
            self.assertEqual(draft,json.loads(archive.read("draft_info.json")))
            self.assertIn("install_draft.py",archive.namelist())
            self.assertEqual(draft["duration"],5000000)
            self.assertEqual(draft["canvas_config"]["height"],1920)
            self.assertEqual([t["type"] for t in draft["tracks"]],["video","text","text","audio"])
            self.assertEqual(draft["tracks"][0]["segments"][-1]["target_timerange"],dict(start=3000000,duration=2000000))
            self.assertTrue(json.loads(archive.read("draft_meta_info.json"))["draft_id"])
            self.assertIn("00:00:00,000 --> 00:00:03,000",archive.read("subtitles.srt").decode())
            self.assertTrue(any(n.startswith("assets/audio/") for n in archive.namelist()))
        with zipfile.ZipFile(media.safe_file(self.db,p["id"],p["artifacts"]["hypit_bundle"]["name"])) as archive:
            self.assertTrue({"Brief.md","Treatment.md","Timeline.md","script.md"}<=set(archive.namelist()))
            self.assertIn("reveal-1",archive.read("script.md").decode())
        self.assertTrue(p["delivery"]["seedance"]["segments"])
        self.assertFalse(p["artifacts"]["jianying_bundle"]["import_verified"])
        self.browser_check(p)

    def test_jianying_installer_relinks_preserves_native_id_and_refuses_existing_work(self):
        with tempfile.TemporaryDirectory() as work:
            source=Path(work)/"bundle"
            target=Path(work)/"native-empty"
            (source/"assets/images").mkdir(parents=True)
            target.mkdir()
            (source/"assets/images/card.png").write_bytes(b"test fixture")
            (source/"subtitles.srt").write_text("",encoding="utf-8")
            (source/"install_draft.py").write_text(media.JIANYING_INSTALLER,encoding="utf-8")
            draft=dict(duration=1000000,tracks=[dict(segments=[dict(id="shot")])],materials=dict(videos=[dict(path="assets/images/card.png")]))
            (source/"draft_content.json").write_text(json.dumps(draft))
            native_meta=dict(draft_id="native-identity",draft_name="验收草稿")
            (target/"draft_meta_info.json").write_text(json.dumps(native_meta))
            (target/"draft_info.json").write_text(json.dumps(dict(duration=0,tracks=[])))
            command=[sys.executable,"-B",str(source/"install_draft.py"),"--draft-folder",str(target)]
            dry=subprocess.run(command,capture_output=True,text=True)
            self.assertEqual(dry.returncode,0,dry.stderr)
            self.assertFalse((target/"assets").exists())
            outside=Path(work)/"keep.srt"
            outside.write_text("existing user subtitle",encoding="utf-8")
            (target/"subtitles.srt").symlink_to(outside)
            rejected=subprocess.run(command+["--apply"],capture_output=True,text=True)
            self.assertNotEqual(rejected.returncode,0)
            self.assertEqual(outside.read_text(),"existing user subtitle")
            self.assertFalse((target/"assets").exists())
            self.assertFalse(list(target.glob("fusion-empty-backup-*.zip")))
            (target/"subtitles.srt").unlink()
            applied=subprocess.run(command+["--apply"],capture_output=True,text=True)
            self.assertEqual(applied.returncode,0,applied.stderr)
            installed=json.loads((target/"draft_info.json").read_text())
            self.assertEqual(installed,json.loads((target/"draft_content.json").read_text()))
            self.assertEqual(installed["materials"]["videos"][0]["path"],str(target.resolve()/"assets/images/card.png"))
            self.assertEqual(json.loads((target/"draft_meta_info.json").read_text())["draft_id"],"native-identity")
            backups=list(target.glob("fusion-empty-backup-*.zip"))
            self.assertEqual(len(backups),1)
            with zipfile.ZipFile(backups[0]) as archive:
                self.assertEqual(json.loads(archive.read("draft_meta_info.json")),native_meta)
            before=(target/"draft_info.json").read_bytes()
            retry=subprocess.run(command+["--apply"],capture_output=True,text=True)
            self.assertNotEqual(retry.returncode,0)
            self.assertIn("非空草稿",retry.stderr)
            self.assertEqual((target/"draft_info.json").read_bytes(),before)

    def browser_check(self,p):
        node=node_binary()
        chrome=Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
        module=Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright"
        if not node or not chrome.is_file() or not module.is_dir():
            self.skipTest("真实 Chrome / Playwright 未安装")
        script=self.root/"browser.cjs"
        script.write_text(BROWSER,encoding="utf-8")
        result=subprocess.run([node,str(script),str(module),str(chrome),self.base,p["id"]],capture_output=True,text=True,timeout=90)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn('"passed":true',result.stdout)
        print("fusion_browser_evidence="+result.stdout.strip())


class RollbackTest(unittest.TestCase):
    def setUp(self):
        spec=importlib.util.spec_from_file_location("rollback",ROOT/"scripts/rollback_fusion_v2.py")
        self.module=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)

    def test_status_and_hot_backup_restore_only_temporary_database(self):
        result=subprocess.run(["python3","-B",str(ROOT/"scripts/rollback_fusion_v2.py"),"--status"],capture_output=True,text=True,check=True)
        self.assertTrue(json.loads(result.stdout)["anchor_matches"])
        dry=subprocess.run(["python3","-B",str(ROOT/"scripts/rollback_fusion_v2.py"),"--restore-code","--dry-run"],capture_output=True,text=True,check=True)
        self.assertTrue(json.loads(dry.stdout)["anchor_matches"])
        self.assertFalse(json.loads(dry.stdout)["applied"])
        with tempfile.TemporaryDirectory(dir="/tmp") as folder:
            root=Path(folder)
            for name,value in (("current.sqlite","current"),("backup.sqlite","old")):
                with sqlite3.connect(root/name) as c:
                    c.execute("CREATE TABLE sample(value TEXT)")
                    c.execute("INSERT INTO sample VALUES(?)",(value,))
            dry=self.module.restore_db(root/"current.sqlite",root/"backup.sqlite")
            self.assertFalse(dry["applied"])
            applied=self.module.restore_db(root/"current.sqlite",root/"backup.sqlite",apply=True)
            with sqlite3.connect(root/"current.sqlite") as c:
                self.assertEqual(c.execute("SELECT value FROM sample").fetchone()[0],"old")
            with sqlite3.connect(applied["safety_backup"]) as c:
                self.assertEqual(c.execute("SELECT value FROM sample").fetchone()[0],"current")
            (root/"bad.sqlite").write_text("not sqlite")
            with self.assertRaises(ValueError):
                self.module.restore_db(root/"current.sqlite",root/"bad.sqlite",apply=True)

    def test_code_rollback_preserves_dirty_index_and_untracked_files(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as folder:
            root=Path(folder)
            run=lambda *args:self.module.git(root,*args)
            run("init");run("config","user.email","isolated@example.invalid");run("config","user.name","Isolated test")
            (root/"tracked").write_text("old")
            run("add","tracked");run("commit","-m","anchor")
            anchor=run("rev-parse","HEAD")
            run("tag",self.module.ANCHOR)
            (root/"tracked").write_text("new")
            run("add","tracked");run("commit","-m","current")
            (root/"tracked").write_text("staged")
            run("add","tracked")
            (root/"tracked").write_text("unstaged")
            (root/"untracked").write_text("keep me")
            with patch.object(self.module,"EXPECTED",anchor[:7]):
                before=run("status","--porcelain")
                self.module.restore_code(root)
                self.assertEqual(run("status","--porcelain"),before)
                result=self.module.restore_code(root,apply=True)
            self.assertEqual(run("rev-parse","HEAD"),anchor)
            self.assertTrue(result["stash_snapshot"])
            self.assertEqual(run("show",result["stash_snapshot"]+":tracked"),"unstaged")
            self.assertEqual(run("show",result["stash_snapshot"]+"^2:tracked"),"staged")
            self.assertEqual(run("show",result["stash_snapshot"]+"^3:untracked"),"keep me")


BROWSER=r'''
const {chromium}=require(process.argv[2]);
(async()=>{
 const browser=await chromium.launch({executablePath:process.argv[3],headless:true,args:['--disable-background-networking','--no-first-run']});
 const base=process.argv[4],id=process.argv[5],errors=[],results=[];
 try{
  for(const width of [1440,390]){
   const page=await browser.newPage({viewport:{width,height:950}});
   page.on('pageerror',e=>errors.push(e.message));
   page.on('console',m=>{if(m.type()==='error')errors.push(m.text());});
   await page.addInitScript(pid=>{sessionStorage.setItem('open_original_project_id',pid);if(!localStorage.getItem('fusion_engine'))localStorage.setItem('fusion_engine','llm');window.cspErrors=[];document.addEventListener('securitypolicyviolation',e=>window.cspErrors.push(e.violatedDirective));},id);
   await page.goto(base+'/#fusion');
   await page.locator('.original-detail h2').waitFor();
   await page.locator('[data-local=project-settings]').click();
   await page.locator('#modal [name=provider]').selectOption('local_rules');
   await page.locator('#modal button[type=submit]').click();await page.locator('#modal').waitFor({state:'hidden'});
   await page.reload();await page.locator('[data-local=project-settings]').click();
   if(await page.locator('#modal [name=provider]').inputValue()!=='local_rules')throw Error('settings not persisted');
   await page.locator('#modal [name=provider]').selectOption('codex');
   await page.locator('#modal button[type=submit]').click();await page.locator('#modal').waitFor({state:'hidden'});
   await page.locator('[data-local=project-settings]').click();
   await page.getByRole('button',{name:'管理公司课程库',exact:true}).click();
   await page.getByLabel('课程名称',{exact:true}).fill('隔离课程 '+width);
   await page.getByLabel('课程方向',{exact:true}).fill('AI 检索实操');
   await page.getByLabel('关键词（逗号分隔）',{exact:true}).fill('检索，证据');
   await page.getByLabel('资料链接（选填）',{exact:true}).fill('https://example.org/isolated-course-'+width);
   await page.locator('#modal button[type=submit]').click();await page.locator('#modal').waitFor({state:'hidden'});await page.waitForTimeout(350);
   await page.locator('[data-local=project-settings]').click();
   await page.getByRole('button',{name:'管理公司课程库',exact:true}).click();
   await page.locator('#modal select[name=course_edit_id]').waitFor();
   const option=await page.locator('#modal select[name=course_edit_id] option').filter({hasText:'隔离课程 '+width}).getAttribute('value');
   await page.locator('#modal select[name=course_edit_id]').selectOption(option);
   await page.getByLabel('课程方向',{exact:true}).fill('课程编辑已核验');
   await page.locator('#modal button[type=submit]').click();await page.locator('#modal').waitFor({state:'hidden'});await page.waitForTimeout(350);
   await page.getByRole('tab',{name:'② 原创脚本',exact:true}).click();
   await page.locator('audio').waitFor();
   await page.locator('audio').evaluate(el=>el.play());await page.waitForTimeout(100);await page.locator('audio').evaluate(el=>el.pause());
   await page.getByRole('button',{name:'📺 全屏提词器',exact:true}).click();
   await page.locator('.fusion-teleprompter').waitFor();
   await page.locator('[data-tele=size]').selectOption('xl');
   await page.getByRole('button',{name:'镜像翻转',exact:true}).click();
   await page.getByRole('button',{name:'倒计时 3 秒开拍',exact:true}).click();
   await page.waitForTimeout(3400);
   if(await page.locator('.teleprompter-countdown').textContent()!=='录制中')throw Error('countdown failed');
   await page.getByRole('button',{name:'关闭提词器',exact:true}).click();
   const audioReady=await page.locator('audio').evaluate(el=>el.readyState);
   await page.getByRole('tab',{name:'③ 分镜画面',exact:true}).click();
   await page.locator('video').waitFor();
   await page.locator('video').evaluate(el=>el.play());await page.waitForTimeout(150);await page.locator('video').evaluate(el=>el.pause());
   const metrics=await page.evaluate(()=>({overflow:document.documentElement.scrollWidth>innerWidth,csp:window.cspErrors.length,raw:document.querySelectorAll('.original-detail pre').length,video:document.querySelector('video').readyState,inline:document.querySelectorAll('[style]').length}));
   if(metrics.overflow||metrics.csp||metrics.inline||metrics.raw||metrics.video<2||audioReady<2)throw Error(JSON.stringify({width,...metrics}));
   if(width===390){
    await page.getByRole('tab',{name:'② 原创脚本',exact:true}).click();
    // Hook switches create real script versions; perform after both media checks.
    await page.getByRole('button',{name:'选用这个开头',exact:true}).last().click();
    await page.waitForTimeout(500);
    const hook=await page.locator('.fusion-hooks article.is-selected').textContent();
    if(!hook.includes('结果对照先行型'))throw Error('hook selection failed');
   }
   results.push({width,...metrics,hook:width===390});await page.close();
  }
  if(errors.length)throw Error(errors.join('\n'));
  console.log(JSON.stringify({passed:true,results,errors}));
 }catch(e){const pages=browser.contexts().flatMap(c=>c.pages());for(const p of pages){console.log((await p.locator('body').innerText()).slice(-18000));console.log(JSON.stringify({errors}));await p.screenshot({path:'/tmp/fusion-b-browser-fail.png'});}throw e;}finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
'''


if __name__=="__main__":
    unittest.main()
