"""Silent, original geometric fixtures. No billable calls, live accounts or site APIs."""
import base64
import hashlib
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from intelligence import (jobs, ops_audio, reference_boxes, reference_codex, reference_local, reference_primary, reference_sound,
                          reference_listen, reference_schedule, reference_search, reference_vision, reference_watch, store)

IMAGES=json.loads((Path(__file__).parent/"fixtures/reference_silent_frames.json").read_text())


def images(n=5):
    return [dict(at=i/2,jpeg=IMAGES[i%2]) for i in range(n)]


def transport(endpoint, body, key):
    content=body["messages"][1]["content"]
    if isinstance(content,str):
        times=[x["start"] for x in json.loads(content.split("\n",1)[1])]
    else:
        times=[float(x["text"].split()[-1]) for x in content[1::2]]
    info=dict(summary="橙色方块从左侧移向右侧",at=[times[0],times[-1]],advice="用自制色块比较位置变化")
    result=dict(summary="深蓝色背景上的橙色方块",readings=[dict(at=t,note="方块在画面中") for t in times],
                analysis=dict(motion=info,visual=info,lighting=None,script=None,appeal=info))
    return dict(choices=[dict(finish_reason="stop",message=dict(content=json.dumps(result)))],usage={"total_tokens":12})


class VisionTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=store.Store(Path(self.tmp.name)/"test.sqlite")
        with self.db.connect() as c:
            c.executescript(reference_schedule.SCHEMA+reference_boxes.SCHEMA)
        ready=patch.object(reference_codex,"ready",return_value=True)
        ready.start()
        self.addCleanup(ready.stop)
        hide=patch.dict(os.environ,{},clear=True)
        hide.start()
        self.addCleanup(hide.stop)
        def site(db, **job):
            return dict(state="success",source_url="https://www.douyin.com/search/test",items=[
                dict(external_id="1234",title="标题绝不能送模型",original_url="https://www.douyin.com/video/1234")])
        reference_schedule.start(self.db,"动效",platform="douyin",send=site,background=False)
        with self.db.connect() as c:
            item=reference_search.search(c,"动效")["items"][0]
        self.data=dict(content_id=item["content_id"],snapshot_id=item["snapshot_id"],
                       provider="codex",authorized=True,approve_calls=1)

    def run_watch(self,frames=None,submit=transport,**changes):
        def browser(db,**cmd):
            self.assertEqual(cmd["url"],"https://www.douyin.com/video/1234")
            return dict(state="success",duration=2.15,frames=images() if frames is None else frames)
        return reference_watch.start(self.db,{**self.data,**changes},send=browser,transport=submit,background=False)

    def sound_fixture(self):
        # Model output fixture only. No recording or live model involved.
        rows=[dict(start=t,end=t+.975,scores=dict(speech=.98,music=.04))
              for t in (0,.24,.48,.72,.96,1.175)]
        return dict(windows=rows,duration=2.15,levels=[-15.]*43,periodic=[180.]*43)

    def test_sound_only_for_current_watch_local_and_idempotent(self):
        cid=self.data["content_id"]
        data=dict(content_id=cid,snapshot_id=self.data["snapshot_id"],watch_id="absent",extension="mp4",
                  file=base64.b64encode(b"0000ftyp"+b"0"*70).decode(),same_edition=True)
        def submit(**changes):
            return reference_schedule.write(self.db,"sound",{**data,**changes},"editor")
        with self.assertRaises(ValueError):
            submit()
        data["watch_id"]=self.run_watch()["vision"]["id"]
        raw=self.sound_fixture()
        raw["windows"][-1]["scores"]["music"]=.9
        with patch.object(reference_listen,"_run",return_value=raw) as mock:
            for invalid in [dict(snapshot_id=0),dict(watch_id="wrong"),dict(same_edition=1),
                            dict(extension="../../mp4"),dict(file="https://example.org/video"),
                            dict(extension="wav"),dict(path="/tmp/file"),dict(file="AA==")]:
                with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                    submit(**invalid)
            mock.assert_not_called()
            result=submit()
            self.assertEqual(submit(),result)
            mock.assert_called_once()
            self.assertFalse(mock.call_args.args[0].parent.exists())
        with self.db.connect() as c:
            self.assertEqual(result,reference_watch.analysis(c,cid))
            self.assertNotIn(data["file"],c.execute("select report from reference_watch").fetchone()[0])
        self.assertNotIn("sound_identity",str(result))
        sound=result["vision"]["local_sound"]
        self.assertEqual((sound["voice_hits"],sound["music_hits"],sound["last"]),(6,1,2.15))
        self.assertEqual(sound["speech_profile"]["pitch_hz"],[180]*3)
        dims={d["key"]:d for d in result["dimensions"]}
        self.assertEqual(dims["voice"]["basis"],"本机声音分类")
        self.assertEqual(dims["music"]["status"],"inferred")
        self.assertIn("授权范围待核实",dims["music"]["summary"])
        with patch.object(reference_listen,"_run",return_value=dict(raw,duration=5)),self.assertRaises(ValueError):
            submit(file=base64.b64encode(b"0000ftyp"+b"1"*70).decode())
        with self.db.connect() as c:
            self.assertEqual(reference_watch.analysis(c,cid),result)
        with self.db.tx() as c:
            c.executescript(ops_audio.SCHEMA)
            c.execute("INSERT INTO ops_audio_observation VALUES(?,?,?,?,?,?)",
                      ("verified",cid,"voiceAnalysis","测试",json.dumps(dict(mode="manual",duration=2,timbre="清亮")),5))
            voice=next(d for d in reference_watch.analysis(c,cid)["dimensions"] if d["key"]=="voice")
            self.assertEqual(voice["basis"],"人工核验")
            self.assertIn("基频中位数",str(voice["evidence"]))

    def test_sound_rejects_incomplete_or_invalid_model_evidence(self):
        def check(raw):
            return reference_listen.summarize(raw,2.15,.35,.65)
        for mutation in (lambda r:r["windows"].pop(),lambda r:r["windows"].pop(1),
                         lambda r:r["windows"][0]["scores"].update(music=True),
                         lambda r:r["windows"][1]["scores"].update(unknown=1),
                         lambda r:r["windows"][2]["scores"].update(speech=float("nan")),
                         lambda r:r["periodic"].pop(),lambda r:r["levels"].clear(),
                         lambda r:r["periodic"].__setitem__(1,999),lambda r:r.update(duration=False)):
            raw=self.sound_fixture()
            mutation(raw)
            with self.assertRaises(ValueError):
                check(raw)
        raw=self.sound_fixture()
        for row in raw["windows"]:
            row["scores"].update(music=.9)
        raw["levels"][8:15]=[-80]*7
        sound=check(raw)
        self.assertEqual(sound["quiet"],[[.4,.75]])
        self.assertIsNone(sound["speech_profile"])
        self.assertEqual(len(sound["observations"]),2)

    def test_sound_late_write_cannot_replace_newer_analysis(self):
        watch=self.run_watch()["vision"]["id"]
        data=dict(content_id=self.data["content_id"],snapshot_id=self.data["snapshot_id"],watch_id=watch,
                  extension="mp4",file=base64.b64encode(b"0000ftyp"+b"0"*70).decode(),same_edition=True)
        def raced(*args):
            with self.db.tx() as c:
                c.execute("UPDATE reference_watch SET report=json_set(report,'$.sound_identity.digest','new') WHERE id=?",(watch,))
            return self.sound_fixture()
        with patch.object(reference_listen,"_run",side_effect=raced), self.assertRaisesRegex(ValueError,"更新的声音"):
            reference_listen.analyze(self.db,data)
        with self.db.connect() as c:
            self.assertNotIn("local_sound",reference_watch.analysis(c,data["content_id"])["vision"])

    def test_watch_evidence_is_required_and_idempotent(self):
        calls=[]
        def verify(endpoint,body,key):
            calls.append((endpoint,key))
            self.assertNotIn("标题绝不能送模型",str(body))
            self.assertEqual(len(body["messages"][1]["content"]),11)
            return transport(endpoint,body,key)
        with self.assertRaises(ValueError):
            self.run_watch(authorized=False)
        with self.assertRaises(ValueError):
            self.run_watch(approve_calls=0)
        with self.assertRaises(ValueError):
            self.run_watch(snapshot_id=999)
        for case in ([],images()[1:],images()[:-1],images()[:1]+images()[2:],
                     images()[::-1],[dict(f,jpeg=IMAGES[0]) for f in images()],[dict(f,jpeg="broken") for f in images()]):
            self.assertFalse(self.run_watch(case,verify)["dimensions"])
        self.assertFalse(calls)
        detail=self.run_watch(submit=verify)
        self.assertEqual(detail["vision"]["state"],"success",detail)
        self.assertEqual(detail["vision"]["frame_count"],5)
        self.assertEqual(len(detail["dimensions"]),7)
        levels={d["key"]:d["status"] for d in detail["dimensions"]}
        self.assertEqual((levels["motion"],levels["voice"],levels["music"],levels["appeal"]),
                         ("verified","missing","missing","inferred"))
        self.assertEqual(self.run_watch(submit=verify),detail)
        self.assertEqual(calls,[(None,None)])
        with self.db.tx() as c:
            self.assertEqual(c.execute("SELECT state,actual_usd FROM cost_ledger").fetchone()[:],("subscription",0))
            self.assertEqual(reference_search.search(c,"动效")["items"][0]["status"],"verified")
            history=reference_schedule.read(c,"search",{"watched":["1"]})
            self.assertEqual(history["total"],1)
            self.assertEqual(history["items"][0]["vision_state"],"success")
            saved=reference_boxes.write(c,dict(action="save",box="motion",content_id=self.data["content_id"]),"editor")
            self.assertEqual(saved["item"]["status"],"observed")
            self.assertTrue(saved["item"]["evidence"])

    def test_budget_preflight_and_full_synthesis(self):
        with patch.dict(os.environ,{"INTEL_VISION_BATCH_FRAMES":"4"}):
            self.assertEqual(reference_vision.estimate_calls(2.15,images()),3)
            incomplete=self.run_watch()
            self.assertEqual((incomplete["vision"]["state"],incomplete["vision"]["calls"]),("blocked",0))
            full=self.run_watch(approve_calls=3)
            self.assertEqual(len(full["vision"]["segments"]),2)
            self.assertEqual(full["vision"]["calls"],3)
            self.assertEqual(full["vision"]["usage"]["total_tokens"],36)

    def test_verified_notes_replace_caption_clues_without_model_resubmission(self):
        cid=self.data["content_id"]
        def browser(db,**cmd):
            return dict(state="success",duration=2.15,frames=images(),
                        annotations=dict(version=1,credit="平台原声标注",captions=dict(han=2,words=3,gaps=1),ignored="私密资料"))
        def check(*args):
            self.assertNotIn("平台原声标注",str(args))
            return transport(*args)
        detail=reference_watch.start(self.db,self.data,send=browser,transport=check,background=False)
        dims={d["key"]:d for d in detail["dimensions"]}
        self.assertEqual(dims["voice"]["basis"],"字幕节奏")
        self.assertEqual(dims["voice"]["status"],"inferred")
        self.assertIn("实际发音速度、音色、情绪和停顿暂无数据",dims["voice"]["summary"])
        self.assertEqual(dims["music"]["basis"],"网页标注")
        self.assertNotIn("私密资料",str(detail))
        with self.db.tx() as c:
            c.executescript(ops_audio.SCHEMA)
            for kind,obs in [
                ("voiceAnalysis",dict(mode="manual",duration=2,characters_per_minute=180,timbre="清亮",mood="平静",
                                      pause_intervals=[dict(start_sec=.2,end_sec=.65)])),
                ("musicAnalysis",dict(track="测试曲目",artist="隔离署名",hotness=0,mood="轻快",applicable_scenes="课堂"))]:
                c.execute("INSERT INTO ops_audio_observation VALUES(?,?,?,?,?,?)",(kind,cid,kind,"内部依据",json.dumps(obs),5))
            updated=reference_watch.analysis(c,cid)
            self.assertEqual(updated["vision"]["calls"],1)
            self.assertNotIn("内部依据",str(updated))
            dims={d["key"]:d for d in updated["dimensions"]}
            self.assertEqual(dims["voice"]["basis"],"人工核验")
            for term in ["平静","清亮","180 字/分","0.2–0.65","0.45 秒"]:
                self.assertIn(term,str(dims["voice"]))
            self.assertEqual(dims["music"]["basis"],"曲目资料")
            for term in ["测试曲目","平台热度 0","授权范围暂无数据","1 条视频"]:
                self.assertIn(term,str(dims["music"]))
            self.assertNotIn("平台原声标注",str(dims["music"]))
            self.assertEqual(reference_search.search(c,"配音")["items"][0]["status"],"verified")

    def test_caption_hints_exclude_untrusted_and_duplicate_evidence(self):
        self.assertFalse(reference_sound.summarize(dict(version=1,credit="https://example.org",
            captions=dict(han=True,words=4,gaps=0),waveform=[1,2]),2))
        self.assertFalse(reference_sound.summarize(dict(version=1,captions=dict(han=2,words=4,gaps=1000)),2))
        def read(*args):
            reply=transport(*args)
            msg=reply["choices"][0]["message"]
            parsed=json.loads(msg["content"])
            for frame,n in zip(parsed["readings"],([2,1],[0,0],[False,2],None,[4,2])):
                frame["caption"]=n
            msg["content"]=json.dumps(parsed)
            return reply
        res=self.run_watch(submit=read)
        voice=next(d for d in res["dimensions"] if d["key"]=="voice")
        self.assertEqual(voice["basis"],"画面字幕线索")
        self.assertEqual(len(voice["evidence"]),2)
        self.assertEqual(voice,reference_sound.visual_captions(dict(segments=res["vision"]["segments"]*2)))

    def test_invalid_observations_never_unlock_a_report(self):
        for field in ("gap","invented","audio","extra","truncated"):
            def invalid(*args):
                response=transport(*args)
                ch=response["choices"][0]
                data=json.loads(ch["message"]["content"])
                if field=="gap": data["readings"].pop()
                if field=="invented": data["analysis"]["visual"]["at"]=[0.001]
                if field=="audio": data["summary"]="背景音乐轻快"
                if field=="extra": data["other"]=1
                if field=="truncated": ch["finish_reason"]="length"
                ch["message"]["content"]=json.dumps(data)
                return response
            detail=self.run_watch(submit=invalid)
            self.assertEqual(detail["vision"]["state"],"partial")
            self.assertEqual(detail["dimensions"],[])

    def test_vendor_separation_and_no_paid_retry(self):
        with self.db.tx() as c:
            for name in ["kimi","deepseek"]:
                reference_local.credential(c,dict(provider=name,key="private-"+name))
            self.assertNotIn("private-",str(reference_schedule.overview(c)))
            self.assertEqual((Path(self.tmp.name)/"reference-models.json").stat().st_mode&0o777,0o600)
        keys={"kimi":"private-kimi","deepseek":"private-deepseek"}
        for provider,url in (("kimi","https://api.moonshot.cn/"),("deepseek","https://api.deepseek.com/")):
            sent=[]
            def send(endpoint,body,key):
                sent.append((endpoint,key))
                return transport(endpoint,body,key)
            reference_vision.analyze(provider,2.15,images(),credentials=keys,transport=send,before_call=lambda:None)
            self.assertTrue(sent[0][0].startswith(url))
            self.assertEqual(sent[0][1],keys[provider])
        def fail(*args):
            raise OSError("private-kimi")
        failed=self.run_watch(provider="kimi",submit=fail)
        self.assertEqual(failed["vision"]["state"],"partial")
        self.assertNotIn("private-kimi",str(failed))
        self.assertTrue(failed["vision"]["locked"])
        self.assertEqual(self.run_watch(provider="kimi"),failed)
        with self.db.connect() as c:
            self.assertEqual(c.execute("SELECT state FROM cost_ledger").fetchone()[0],"unconfirmed")

    def test_only_selected_admin_profile_can_claim_once(self):
        with self.assertRaises(PermissionError):
            reference_schedule.write(self.db,"browser",dict(primary=True),"editor")
        secret="a"*64
        client=hashlib.sha256(secret.encode()).hexdigest()
        reference_schedule.write(self.db,"browser",dict(primary=True,fingerprint=client),"admin")
        with self.assertRaises(PermissionError):
            reference_primary.authorize(self.db,"b"*64)
        with self.assertRaises(PermissionError):
            reference_primary.authorize(self.db,client)
        self.assertEqual(reference_primary.authorize(self.db,secret),client)
        link=reference_primary.channel(self.tmp.name)
        with self.assertRaises(jobs.Blocked):
            reference_local.request(self.db,action="open",platform="douyin")
        self.assertFalse(link.poll(client,0))
        with ThreadPoolExecutor(1) as pool:
            work=pool.submit(reference_local.request,self.db,action="open",platform="douyin")
            offer=link.poll(client,2,preview=True)
            self.assertEqual(set(offer),{"offer"})
            self.assertEqual(reference_primary.handle(self.db,"next",dict(client=client,preview=True),"browser"),offer)
            self.assertFalse(link.poll(client,0,accept="stale"))
            job=reference_primary.handle(self.db,"next",dict(client=client,accept=offer["offer"]),"browser")
            self.assertFalse(link.poll(client,0,accept=offer["offer"]))
            self.assertEqual(job["job"]["platform"],"douyin")
            self.assertFalse(link.poll(client,0))
            with self.assertRaises(PermissionError):
                link.reply("invalid",job["id"],dict(state="success"))
            link.reply(client,job["id"],dict(state="success"))
            self.assertEqual(work.result(2)["state"],"success")
            with self.assertRaises(ValueError):
                link.reply(client,job["id"],dict(state="success"))
        reference_schedule.write(self.db,"browser",dict(primary=False),"admin")
        with self.assertRaises(PermissionError):
            link.poll(client,0)
