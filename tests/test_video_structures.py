"""Isolated test observations. No remote traffic, production records or model calls."""
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from intelligence import bilibili, jobs, store, video_structures as structures, xiaohongshu


class StructureTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store=store.Store(Path(tmp.name)/"structures.sqlite")
        with self.store.connect() as c:
            c.executescript(structures.SCHEMA)
        tx=self.store.tx()
        self.c=tx.__enter__()
        self.addCleanup(tx.__exit__,None,None,None)
        self.at=int(time.time())-600
        self.cues=[{"start":0.1,"end":2.4,"text":"为什么需要原创的剧情演示？"},
                   {"start":4,"end":5.2,"text":"第一步打开这个示例。"},
                   {"start":18.1,"end":19.9,"text":"示例结束，请关注我的频道。"}]

    def collect(self,values=(30,40,50,200), at=None, **top):
        at=self.at if at is None else at
        items=[]
        for index,count in enumerate(values,1):
            raw={"bvid":"av"+str(index), "title":f"零基础 AI 教程：用 RAG 做检索练习 {index}",
                 "duration":20,"pic":"https://i0.hdslb.com/bfs/test.jpg",
                 "stat":{"view":count}}
            if index==len(values):
                raw.update(top)
            items.append(bilibili.normalize_record(raw))
        request={"platform":"bilibili","scope":"hot"}
        task=jobs.create(self.c,"collect",request)
        with patch.object(jobs,"stamp",return_value=at):
            jobs.record_collection(self.c,task,request,{"items":items,"response":{"fixture":True},
                                   "observed_at":at,"status":"success","source_url":"https://api.bilibili.com/x/web-interface/popular"},store.config(self.c))

    def material(self,row,kind,version,body,*,url=None,sha="a"*64):
        self.c.execute("""INSERT INTO material_analysis(content,observed_at,kind,version,sha256,source_url,provenance,created,result)
                         VALUES(?,?,?,?,?,?,?,?,?)""",(row["content_id"],row["observed_at"],kind,version,sha,url or row["url"],
                                                       "隔离测试素材",time.time(),json.dumps(body)))

    def full(self,row,**values):
        payload={"complete":True,"expected_seconds":20,"measured_seconds":20,"sample_fps":2,"sample_count":40,
                 "opening":[{"second":0,"luma":16},{"second":1,"luma":48}],
                 "ending":[{"second":18,"luma":64},{"second":19.5,"luma":90}],
                 "change_threshold":15,"change_count":4,"comparisons":39,"min_luma":12,"max_luma":110}
        self.material(row,"full_video_structure","full-gray-2fps-v1",dict(payload,**values),sha="b"*64)

    def test_metadata_only_partial_subtitles_and_comments_never_claim_video_structure(self):
        self.collect(subtitles=self.cues,comments=[{"rpid":12,"text":"这个步骤怎么学？"}])
        row,=structures.candidates(self.c)["items"]
        report=structures.analyze(self.c,row["content_id"])
        dims={d["key"]:d for d in report["dimensions"]}
        self.assertEqual(set(dims),set(structures.DIMENSIONS))
        self.assertEqual(report["performance"]["sample_size"],4)
        self.assertEqual(report["performance"]["percentile"],100)
        self.assertFalse(report["scope"]["complete_video"])
        self.assertTrue(any(e["kind"]=="timed_text" for e in report["evidence"]))
        self.assertTrue(any(e["kind"]=="learner_question" for e in report["evidence"]))
        self.assertEqual(len(report["templates"]),7)
        for key in ("opening","cover","visual_frequency","visual_contrast","people","emotion","ending","interaction","narrative","follow"):
            self.assertIsNone(dims[key]["value"],key)
            self.assertTrue(dims[key]["reason"],key)
        self.assertEqual(dims["duration"]["value"],"20 秒")
        self.assertTrue(dims["title"]["value"])
        self.assertFalse(next(t for t in report["templates"] if t["key"]=="drama")["matched"])
        self.assertTrue(next(t for t in report["templates"] if t["key"]=="tutorial")["matched"])
        self.assertNotIn(self.cues[0]["text"],json.dumps(report,ensure_ascii=False))
        self.assertEqual(report,structures.analyze(self.c,row["content_id"]))
        task=self.c.execute("SELECT kind,state,input,output FROM tasks WHERE id=?",(report["task_id"],)).fetchone()
        self.assertEqual((task["kind"],task["state"]),("video_structure","success"))
        self.assertEqual(json.loads(task["output"])["report_id"],report["id"])
        self.assertEqual(json.loads(task["input"])["input_hash"],report["input_hash"])
        self.assertEqual(self.c.execute("SELECT count(*) FROM deps WHERE task=?",(report["task_id"],)).fetchone()[0],1)
        self.assertEqual([r[0] for r in self.c.execute("SELECT state FROM logs WHERE task=? ORDER BY seq",(report["task_id"],))],["running","success"])

    def test_checked_complete_video_unlocks_bounded_observations_only(self):
        self.collect(subtitles=self.cues)
        row,=structures.candidates(self.c)["items"]
        initial=structures.analyze(self.c,row["content_id"])
        self.full(row)
        later=structures.analyze(self.c,row["content_id"])
        self.assertEqual(later["version"],2)
        self.assertNotEqual(initial["input_hash"],later["input_hash"])
        self.assertTrue(later["scope"]["complete_video"])
        dims={d["key"]:d for d in later["dimensions"]}
        self.assertIn("提问",dims["opening"]["value"])
        self.assertIn("关注引导",dims["ending"]["value"])
        self.assertIn("画面",dims["ending"]["value"])
        self.assertIn("39",dims["visual_frequency"]["value"])
        self.assertIn("98",dims["visual_contrast"]["value"])
        self.assertIn("步骤",dims["narrative"]["value"])
        self.assertIsNone(dims["people"]["value"])
        self.assertIsNone(dims["emotion"]["value"])
        self.assertEqual(structures.get_report(self.c,initial["id"]),initial)
        self.assertEqual([r["version"] for r in structures.reports(self.c,{"platform":"bilibili"})["items"]],[2,1])
        evidence={e["id"] for e in later["evidence"]}
        for entry in [*later["dimensions"],*later["templates"],*later["adaptation"]]:
            self.assertTrue(set(entry["evidence_ids"])<=evidence)
        self.assertEqual(structures.candidates(self.c,{"q":"RAG"})["items"][0]["report_id"],later["id"])

    def test_reviewed_visual_performance_is_bound_to_the_full_material_and_timecodes(self):
        self.collect()
        row,=structures.candidates(self.c)["items"]
        notes=[{"dimension":"people","start":1,"end":2.5,"observation":"人物抬手指向操作区域。"},
               {"dimension":"emotion","start":3,"end":5,"observation":"表情从微笑转为皱眉，语速随之放慢。"},
               {"dimension":"narrative","start":4,"end":8,"observation":"画面先呈现待办问题，再演示一次点击。"},
               {"dimension":"opening","start":0.5,"end":2,"observation":"开场出现左右排列的两组样本。"},
               {"dimension":"ending","start":18,"end":19,"observation":"收尾停在结果列表。"},
               {"dimension":"visual_contrast","start":5,"end":7,"observation":"左右两侧呈现冷暖色块。"}]
        self.full(row,observations=[*reversed(notes),notes[0]])
        doc=structures.analyze(self.c,row["content_id"])
        annotated=[e for e in doc["evidence"] if e["kind"]=="reviewed_segment"]
        self.assertEqual(len(annotated),6)
        self.assertEqual([e["start"] for e in annotated],sorted(e["start"] for e in annotated))
        dims={d["key"]:d for d in doc["dimensions"]}
        for e in annotated:
            self.assertEqual((e["content_id"],e["snapshot_id"],e["url"],e["sha256"]),
                             (row["content_id"],row["snapshot_id"],row["url"],"b"*64))
            self.assertIn("人工逐时码核验",e["label"])
            self.assertIn(e["id"],dims[e["dimension"]]["evidence_ids"])
            self.assertIn(e["observation"],dims[e["dimension"]]["value"])
        self.assertIn("外显",dims["emotion"]["reason"])
        self.assertIn("明暗跨度",dims["visual_contrast"]["value"])
        self.assertEqual(structures.analyze(self.c,row["content_id"])["id"],doc["id"])

    def test_review_notes_cannot_promote_partial_media_or_unobserved_intervals(self):
        self.collect()
        row,=structures.candidates(self.c)["items"]
        positive={"dimension":"people","start":1,"end":2,"observation":"人物抬手指向画面。"}
        self.material(row,"first_three_seconds","opening-gray-2fps-v1",{"observations":[positive]})
        partial=structures.analyze(self.c,row["content_id"])
        self.assertFalse(any(e["kind"]=="reviewed_segment" for e in partial["evidence"]))
        self.full(row,observations=[dict(positive,start=-1),dict(positive,end=21),dict(positive,start=True),
                                    dict(positive,dimension="opening",end=4),dict(positive,dimension="ending"),
                                    dict(positive,dimension="interaction"),dict(positive,observation=""),
                                    dict(positive,dimension="emotion",observation="他很焦虑。"),
                                    dict(positive,dimension="emotion",observation="他的真实动机是吸引注意力。")])
        doc=structures.analyze(self.c,row["content_id"])
        self.assertTrue(doc["scope"]["complete_video"])
        self.assertFalse(any(e["kind"]=="reviewed_segment" for e in doc["evidence"]))
        self.assertIsNone(next(d for d in doc["dimensions"] if d["key"]=="people")["value"])
        self.assertEqual(doc["version"],partial["version"]+1)

    def test_no_cross_platform_count_no_substitute_for_rank_and_no_image_promotion(self):
        self.collect((100,200,300))
        self.assertEqual(structures.candidates(self.c)["total"],0)
        self.collect((100,200,300,0),at=self.at+10)
        cid=self.c.execute("SELECT id FROM raw_content WHERE external_id='av4'").fetchone()[0]
        with self.assertRaises(ValueError):
            structures.analyze(self.c,cid)
        self.c.execute("UPDATE raw_content SET body=json_set(body,'$.content_type','image') WHERE external_id='av3'")
        self.assertEqual(structures.candidates(self.c)["total"],0)
        self.c.execute("UPDATE video_structure_policy SET min_samples=2")
        self.assertEqual(structures.candidates(self.c)["items"][0]["external_id"],"av2")
        with self.assertRaises(ValueError):
            structures.candidates(self.c,{"page":0})

    def test_cover_requires_actual_attached_image_and_pagination_precedes_report_generation(self):
        self.c.execute("UPDATE video_structure_policy SET min_percentile=1")
        items=[]
        for i in range(30):
            raw={"note_id":f"{i+1:024x}","title":"AI 提示词教程 "+str(i),"type":"video",
                 "image_list":[{"url_default":"https://cdn.example/cover.jpg"}],"collected_count":i+1}
            items.append(xiaohongshu.normalize_record(raw))
        req={"platform":"xiaohongshu","scope":"keyword","query":"AI教程"}
        tid=jobs.create(self.c,"collect",req)
        with patch.object(jobs,"stamp",return_value=self.at):
            jobs.record_collection(self.c,tid,req,{"status":"success","observed_at":self.at,"items":items,
                                   "response":{"fixture":True},"source_url":"https://api.dataxapi.com/v1/xiaohongshu/search"},
                                   store.config(self.c))
        first=structures.candidates(self.c,{"platform":"xiaohongshu"})
        second=structures.candidates(self.c,{"platform":"xiaohongshu","page":2})
        self.assertEqual((first["total"],len(first["items"]),len(second["items"])),(29,25,4))
        row=first["items"][0]
        self.material(row,"cover_design","cover-gray-v1",{"quadrant_mean_luma_0_255":[7,90,133,144],"rms_contrast_0_255":55})
        report=structures.analyze(self.c,row["content_id"])
        dims={v["key"]:v for v in report["dimensions"]}
        self.assertIn("55",dims["cover"]["value"])
        self.assertIsNone(dims["opening"]["value"])
        self.assertFalse(report["scope"]["complete_video"])

    def test_attachment_to_other_work_duration_or_time_does_not_unlock_full_analysis(self):
        self.collect(subtitles=self.cues)
        row,=structures.candidates(self.c)["items"]
        self.full(row,expected_seconds=45)
        self.material(row,"first_three_seconds","opening-gray-2fps-v1",{"samples":[
            {"sample_second":0,"mean_luma_0_255":22,"mean_abs_change_0_255":None},
            {"sample_second":0.5,"mean_luma_0_255":26,"mean_abs_change_0_255":4}]})
        # An expressly different video URL invalidates even a valid material type and checksum.
        self.material(row,"cover_design","cover-gray-v1",{"quadrant_mean_luma_0_255":[1,2,3,4],"rms_contrast_0_255":2},
                      url="https://www.bilibili.com/video/av1/")
        report=structures.analyze(self.c,row["content_id"])
        self.assertFalse(report["scope"]["complete_video"])
        dims={d["key"]:d for d in report["dimensions"]}
        for key in ("cover","opening","ending","narrative","visual_frequency"):
            self.assertIsNone(dims[key]["value"])
        self.collect((31,42,50,201),at=self.at+30)
        later=structures.analyze(self.c,row["content_id"])
        self.assertFalse(any(e.get("material_id") for e in later["evidence"]))
