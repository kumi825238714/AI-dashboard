"""Silent, original geometric fixtures. No billable calls, live accounts or site APIs."""
import hashlib
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from intelligence import (jobs, reference_boxes, reference_codex, reference_local, reference_primary,
                          reference_schedule, reference_search, reference_vision, reference_watch, store)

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
            job=link.poll(client,2)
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
