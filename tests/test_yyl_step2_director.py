"""Acceptance tests for Step 2 Director Video Prompts workbench."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from intelligence import (
    dashboard_workspace,
    materials,
    operations,
    production_courses,
    reference_schedule,
    reference_watch,
    service,
    video_structures,
    yyl_prompt,
    yyl_studio,
    yyl_teardown,
    yyl_thumbnail,
)
from intelligence.store import Store, pack, stamp
from tests import test_dashboard_production as fixture


class Step2DirectorUnitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="yyl-step2-unit-", dir="/tmp")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.fx = fixture.ProductionTest()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.store = self.fx.store
        with self.store.connect() as con:
            dashboard_workspace.initialize(con)
            operations.initialize(con)
            con.executescript(production_courses.SCHEMA + video_structures.SCHEMA + reference_schedule.SCHEMA)
            reference_watch.migrate(con)
            self.cid = con.execute("SELECT id FROM raw_content LIMIT 1").fetchone()[0]
        yyl_studio.initialize(self.store)
        self.sheet = self.root / "contact-sheet.jpg"
        subprocess.run(
            [materials.ffmpeg(), "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=c=#223344:s=320x180",
             "-frames:v", "1", str(self.sheet)],
            check=True, capture_output=True, timeout=15,
        )
        self.step1_fixture = dict(
            status="completed",
            title="手把手带你做宠物搞笑短片",
            platform="douyin",
            author="测试导演",
            url="https://www.douyin.com/video/123456",
            formula=dict(
                topic_formula="低门槛复刻反差萌短片",
                structure_formula="3秒成片钩子 → 三步真机实操 → 成片闭环号召",
                title_cover_formula="手把手教学 + 强画面锚点",
                visual_hook_formula="前3秒直接放出拟人化动作高光画面",
                pacing_formula="平均 2.4 秒一切，说哪点哪",
                adaptation_example=dict(
                    new_title="手把手教你做打工人嘴替短片",
                    target_duration_seconds=45,
                    spoken_script="- **选题**：《手把手教你做「老板深夜改需求」打工人嘴替短片》\n- **结构**：0-5s 先放成片吸引停留 → 5-20s 切屏幕演示生成首帧 → 20-35s 演示尾帧无缝衔接\n- **画面想法**：真人不露脸，只拍桌面显示器与机械键盘手部操作",
                    visual_plan="桌面俯拍与屏幕特写交替",
                ),
            ),
            timeline_alignment=[
                dict(segment="钩子：成片预演", time_range="00:00–00:04", visual="近景展示猫咪直立敲门的反差萌成片画面", spoken="刷到这种反差短片，其实手机就能做。", synergy="画面先行半秒入词", why_effective="先给结果建立信任"),
                dict(segment="步骤一：生成定妆图", time_range="00:04–00:12", visual="俯拍特写手指在屏幕输入定妆提示词并点击生成", spoken="第一步先生成一张主角定妆图锁死角色长相。", synergy="说哪点哪降低认知负荷", why_effective="操作路径清晰"),
                dict(segment="步骤二：尾帧续接", time_range="00:12–00:22", visual="特写暂停在第一段视频最后一帧截图并垫入下一段", spoken="第二步把上一段最后一帧截图作为下一段首帧。", synergy="动作与口播卡点同步", why_effective="解决跨段换脸痛点"),
            ],
            persona=dict(tags=["AI实操"], audio_memory="干脆快语速口播", visual_memory="桌面真机俯拍与醒目步骤字幕", positioning="零基础工具实操"),
            top_3_takeaways=["成片钩子前置", "真机俯拍去录屏感", "尾帧截图保证连续性"],
            next_action="套用三步结构拍一条新主题实操",
            adapted_script="- **选题**：《手把手教你做「老板深夜改需求」打工人嘴替短片》\n- **结构**：0-5s 先放成片吸引停留 → 5-20s 切屏幕演示生成首帧 → 20-35s 演示尾帧无缝衔接\n- **画面想法**：真人不露脸，只拍桌面显示器与机械键盘手部操作",
            full_transcript="刷到这种反差短片，其实手机就能做。第一步先生成一张主角定妆图锁死角色长相。第二步把上一段最后一帧截图作为下一段首帧。",
            metrics_summary=dict(duration_seconds=22.0, cut_count=9, avg_shot_sec=2.4, palette_hex=["#223344", "#e8a848", "#f4f1ea"]),
            contact_sheet_path=str(self.sheet),
        )
        self.project = dict(id="a" * 32, revision=1, title="导演工作台单测", step1=self.step1_fixture)

    def test_breakdown_multimodal_passthrough_and_dual_reuse_modes(self):
        captured = []

        def fake_runner(body):
            captured.append(body)
            # Return None-equivalent invalid text so local_rules compilation is also verified,
            # while inspecting the exact multimodal payload sent to Gemini/ChatGPT.
            content = body["messages"][1]["content"]
            self.assertIsInstance(content, list, "接触表存在时必须以多模态列表传给模型")
            self.assertEqual(content[1]["type"], "image_url")
            self.assertTrue(content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,"))
            payload = json.loads(content[0]["text"])
            self.assertIn("breakdown_context", payload)
            self.assertEqual(len(payload["breakdown_context"]["timeline_alignment"]), 3)
            plan = payload["plan"]
            return "## 导演判断\n\n已结合拆解时间轴与接触表生成。\n\n" + "\n\n".join(r["full_block_markdown"] for r in plan)

        with patch.object(yyl_teardown, "agy_executable", return_value="/fixture/agy"):
            adapt_res = yyl_prompt.generate_prompts(
                self.store,
                self.project,
                dict(
                    provider="gemini",
                    gear="auto",
                    short_style="auto",
                    tone="auto",
                    reuse_mode="adapt",
                    script_text=self.step1_fixture["adapted_script"],
                ),
                "editor",
                runner=fake_runner,
            )
        self.assertEqual(len(captured), 1)
        self.assertEqual(adapt_res["generation"]["provider"], "gemini")
        self.assertEqual((adapt_res["gear"], adapt_res["short_style"], adapt_res["tone"]), ("short_video", "multi_shot", "phone"))
        self.assertTrue(adapt_res["auto_matched"]["active"])
        self.assertIn("9 处切镜", adapt_res["auto_matched"]["reason"])
        self.assertTrue(adapt_res["validation"]["valid"], adapt_res["validation"])
        self.assertTrue(json.loads(adapt_res["skill_validator_output"])["pass"], adapt_res["skill_validator_output"])
        # Outline labels must be expanded into clean narration, never spoken literally as "- 选题："
        for seg in adapt_res["segments"]:
            self.assertNotIn("**选题**", seg["prompt_text"])
            self.assertNotIn("画面想法：", seg["prompt_text"])
            self.assertTrue(seg.get("continuity_tip"))
        self.assertGreaterEqual(len(adapt_res["reference_prep"]), 2)
        self.assertEqual(adapt_res["breakdown_summary"]["timeline_count"], 3)

        # Recreate mode works even with empty script_text and 1:1 restores original timeline beats
        recreate_res = yyl_prompt.generate_prompts(
            self.store,
            self.project,
            dict(provider="local_rules", gear="auto", short_style="auto", tone="auto", reuse_mode="recreate", script_text=""),
            "editor",
        )
        self.assertTrue(recreate_res["validation"]["valid"], recreate_res["validation"])
        self.assertTrue(json.loads(recreate_res["skill_validator_output"])["pass"], recreate_res["skill_validator_output"])
        self.assertIn("猫咪直立敲门", recreate_res["full_markdown"])
        self.assertIn("最后一帧截图", recreate_res["full_markdown"])
        # Negated buzzwords ("不要精修") in phone look must pass, while positive buzzwords still fail
        seg_md = recreate_res["segments"][0]["full_block_markdown"]
        self.assertTrue(yyl_prompt.validate_prompts(seg_md.replace("保留真实材质纹理", "保留真实材质纹理，不要精修与大片滤镜"), tone="phone")["valid"])
        self.assertFalse(yyl_prompt.validate_prompts(seg_md.replace("保留真实材质纹理", "IMAX 精修大片质感"), tone="phone")["valid"])

    def test_step2_direct_loaders_cache_invalidation_and_single_segment_rewrite(self):
        benchmarks = self.root / "benchmarks"
        arch_dir = benchmarks / "douyin-测试账号"
        assets_dir = arch_dir / "assets-2026-12-10-demo"
        assets_dir.mkdir(parents=True)
        (assets_dir / "contact-sheet.jpg").write_bytes(self.sheet.read_bytes())
        sample_md = Path("/Users/kumi/Desktop/AI数据看板/benchmarks/douyin-谷导鼓捣AI/2026-12-10-手把手带你做宠物AI搞笑视频-看完交作业.md").read_text(encoding="utf-8")
        (arch_dir / "2026-12-10-demo.md").write_text(sample_md, encoding="utf-8")

        # Seed a saved video_structure_report in SQLite
        report_payload = dict(
            title="结构库高表现实操模板",
            platform="bilibili",
            url="https://www.bilibili.com/video/BV1xx411c7mD",
            dimensions=[
                dict(key="opening", label="开头钩子", value="特写对比图直入主题", reason="前3秒留存锚点", evidence_ids=["e1"]),
                dict(key="narrative", label="叙事推进", value="俯拍三步拆解演示", reason="步骤递进清晰", evidence_ids=["e2"]),
                dict(key="ending", label="结尾引导", value="中景总结并引导复核", reason="行动明确", evidence_ids=["e3"]),
            ],
            evidence=[
                dict(id="e1", start=0, end=4, quote="先看前后对比结果。"),
                dict(id="e2", start=4, end=11, quote="只改这一个关键参数。"),
                dict(id="e3", start=11, end=16, quote="按模板试一遍就能复现。"),
            ],
            adaptations=[dict(template="three_step", steps=["先展示最终对比图。", "演示核心参数调整。", "给出复现核对清单。"])],
        )
        with self.store.tx() as con:
            now = stamp()
            con.execute(
                "INSERT INTO tasks(id,kind,state,input,created,due,started,dedup) VALUES('t_rep_step2','video_structure','success','{}',?,?,?,'video_structure:h1')",
                (now, now, now),
            )
            con.execute(
                "INSERT INTO video_structure_report(id,content_id,version,task_id,input_hash,created_at,payload) VALUES(?,?,?,?,?,?,?)",
                ("rep_step2_fixture", self.cid, 1, "t_rep_step2", "h1", now, pack(report_payload)),
            )

        with patch.dict(os.environ, {"YYL_BENCHMARKS_DIR": str(benchmarks)}):
            snap = yyl_studio.snapshot(self.store)
            self.assertTrue(any(r["id"] == "rep_step2_fixture" for r in snap["structure_reports"]))
            created = yyl_studio.write(self.store, dict(action="create_project", title="直连测试"))["project"]
            self.assertEqual(created["model_config"]["provider"], "gemini")

            # Load benchmark archive directly onto Step 2
            loaded_arch = yyl_studio.write(
                self.store,
                dict(action="load_benchmark_archive", project_id=created["id"], archive_relpath="douyin-测试账号/2026-12-10-demo.md", target_step=2),
            )["project"]
            self.assertEqual(loaded_arch["current_step"], 2)
            self.assertTrue(loaded_arch["step1"]["contact_sheet_url"].startswith("/api/yyl-studio/media/"))

            gen1 = yyl_studio.write(
                self.store,
                dict(action="run_step2_prompts", project_id=created["id"], provider="local_rules", reuse_mode="recreate", script=""),
            )["project"]
            self.assertGreaterEqual(len(gen1["step2"]["segments"]), 2)
            first_seg0 = gen1["step2"]["segments"][0]["prompt_text"]

            # Single-segment rewrite on segment_index=1 preserves segment 0 and passes validator
            rewritten = yyl_studio.write(
                self.store,
                dict(
                    action="rewrite_step2_segment",
                    project_id=created["id"],
                    provider="local_rules",
                    segment_index=1,
                    instruction="改成俯拍特写双手在机械键盘上快速敲击回车键",
                ),
            )["project"]
            self.assertEqual(rewritten["step2"]["segments"][0]["prompt_text"], first_seg0)
            self.assertIn("机械键盘", rewritten["step2"]["segments"][1]["prompt_text"])
            self.assertEqual(rewritten["step2"]["segments"][1]["last_rewrite_instruction"], "改成俯拍特写双手在机械键盘上快速敲击回车键")
            self.assertTrue(rewritten["step2"]["validated"])
            self.assertTrue(json.loads(rewritten["step2"]["skill_validator_output"])["pass"])

            # Loading structure report onto Step 2 switches breakdown anchor and invalidates Step 2
            loaded_rep = yyl_studio.write(
                self.store,
                dict(action="load_structure_report", project_id=created["id"], report_id="rep_step2_fixture", target_step=2),
            )["project"]
            self.assertEqual(loaded_rep["current_step"], 2)
            self.assertEqual(loaded_rep["step1"]["source_kind"], "structure_report")
            self.assertTrue(loaded_rep["step2"]["stale"])


BROWSER_SCRIPT = r"""
const cp=require('child_process'),assert=require('assert/strict'),path=require('path');
(async()=>{
 const [chromeBin,root,origin]=process.argv.slice(1);
 const proc=cp.spawn(chromeBin,['--headless=new','--disable-gpu','--no-first-run','--disable-background-networking',
  '--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1',
  '--remote-debugging-port=0','--user-data-dir='+path.join(root,'chrome-profile'),'about:blank'],{stdio:['ignore','ignore','pipe']});
 let ws;
 try{
  const endpoint=await new Promise((r,j)=>{let b='';proc.stderr.on('data',d=>{b+=d;const m=b.match(/DevTools listening on (ws:\/\/[^\s]+)/);if(m)r(m[1]);});proc.on('error',j);});
  ws=new WebSocket(endpoint);await new Promise((r,j)=>{ws.onopen=r;ws.onerror=j;});
  let seq=0;const pending=new Map(),errors=[];
  ws.onmessage=e=>{const m=JSON.parse(e.data);if(pending.has(m.id)){const [r,j]=pending.get(m.id);pending.delete(m.id);m.error?j(Error(m.error.message)):r(m.result);}
   else if(m.method==='Runtime.exceptionThrown')errors.push(m.params.exceptionDetails.exception?.description||m.params.exceptionDetails.text);
   else if(m.method==='Log.entryAdded'&&/content security|inline style|violat/i.test(m.params.entry.text))errors.push(m.params.entry.text);};
  const call=(method,params={},sessionId)=>new Promise((r,j)=>{const id=++seq;pending.set(id,[r,j]);ws.send(JSON.stringify({id,method,params,sessionId}));});
  const {targetId}=await call('Target.createTarget',{url:'about:blank'}),{sessionId:s}=await call('Target.attachToTarget',{targetId,flatten:true});
  await call('Runtime.enable',{},s);await call('Log.enable',{},s);await call('Page.enable',{},s);
  await call('Browser.grantPermissions',{origin,permissions:['clipboardReadWrite','clipboardSanitizedWrite']});
  const evaluate=async expression=>{const r=await call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true,userGesture:true},s);if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);return r.result.value;};
  const wait=async(expression,timeout=45000)=>{const t0=Date.now();while(Date.now()-t0<timeout){if(await evaluate(expression))return;await new Promise(r=>setTimeout(r,80));}throw Error('Timeout: '+expression+' | status='+await evaluate("document.querySelector('#yyl-status')?.textContent"));};
  const click=async sel=>{await wait('!!document.querySelector('+JSON.stringify(sel)+')');await evaluate(`(()=>{const e=document.querySelector(${JSON.stringify(sel)});if(e.disabled)throw Error('Disabled: '+${JSON.stringify(sel)});e.scrollIntoView({block:'center'});e.click();})()`);};
  const field=async(name,val)=>evaluate(`(()=>{const e=document.querySelector('[name="${name}"]');e.value=${JSON.stringify(val)};e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));})()`);
  const btn=(a,id)=>`[data-agent-action="yyl-${a}"]${id!==undefined?`[data-id="${id}"]`:''}`;
  const auditLayout=async tag=>{
   for(const width of [1440,390])for(const theme of ['light','dark']){
    await call('Emulation.setDeviceMetricsOverride',{width,height:1000,deviceScaleFactor:1,mobile:false},s);
    await evaluate(`document.documentElement.dataset.theme=${JSON.stringify(theme)}`);
    const st=await evaluate("({overflow:document.documentElement.scrollWidth>innerWidth+1,styles:document.querySelectorAll('#workspace [style]').length})");
    assert.equal(st.overflow,false,`Overflow at ${tag} ${width} ${theme}`);
    assert.equal(st.styles,0,`Inline styles found at ${tag}`);
    assert.deepEqual(errors,[]);
   }
   await call('Emulation.setDeviceMetricsOverride',{width:1440,height:1000,deviceScaleFactor:1,mobile:false},s);
  };

  await call('Emulation.setDeviceMetricsOverride',{width:1440,height:1000,deviceScaleFactor:1,mobile:false},s);
  await call('Page.navigate',{url:origin+'/#videoStructures'},s);
  await wait('!!document.querySelector("#yyl-form")');

  // Jump straight to Step 2 without running Step 1 first
  await click(btn('step','2'));
  await wait("document.querySelector('.yyl-step-heading span')?.textContent==='第 2 步 / 5'");

  // Verify default model is Gemini AND all 4 models remain selectable & synced across header and Step 2 bar
  const modelCheck=await evaluate(`(()=>{
   const selects=[...document.querySelectorAll('[data-yyl-provider]')];
   return {count:selects.length,values:selects.map(x=>x.value),options:[...selects[1].options].map(o=>o.value)};
  })()`);
  assert.equal(modelCheck.count,2);
  assert.deepEqual(modelCheck.values,['gemini','gemini']);
  assert.deepEqual(modelCheck.options,['gemini','chatgpt','kimi','deepseek']);

  // Verify target tool and aspect ratio options are unchanged
  const toolAspect=await evaluate(`({
   tools:[...document.querySelector('[name=tool]').options].map(o=>o.value),
   ratios:[...document.querySelector('[name=aspect_ratio]').options].map(o=>o.value)
  })`);
  assert.deepEqual(toolAspect.tools,['seedance-2.5','seedance-2.0','libtv','dreamina','tt_ai']);
  assert.deepEqual(toolAspect.ratios,['9:16','16:9']);

  // Cycle models in Step 2's inline selector and confirm header selector syncs
  for(const provider of ['chatgpt','kimi','deepseek','gemini']){
   await evaluate(`(()=>{const s=document.querySelectorAll('[data-yyl-provider]')[1];s.value=${JSON.stringify(provider)};s.dispatchEvent(new Event('change',{bubbles:true}));})()`);
   await wait("![...document.querySelectorAll('[data-yyl-provider]')].some(e=>e.disabled)");
   assert.equal(await evaluate("document.querySelector('#yyl-model-provider').value"),provider);
  }
  // Switch to deepseek (no paid approval in test env -> deterministic rules fallback, keeping test zero-cost & offline)
  await evaluate(`(()=>{const s=document.querySelectorAll('[data-yyl-provider]')[1];s.value='deepseek';s.dispatchEvent(new Event('change',{bubbles:true}));})()`);
  await wait("![...document.querySelectorAll('[data-yyl-provider]')].some(e=>e.disabled)");

  // Load benchmark archive directly from Step 2 bridge picker
  const archVal=await evaluate("[...document.querySelector('[name=step2_archive_relpath]').options].find(o=>o.value.endsWith('.md'))?.value");
  assert(archVal,'Expected benchmark archive option on Step 2');
  await field('step2_archive_relpath',archVal);
  await click(btn('load-archive-step2'));
  await wait("document.querySelector('#yyl-status')?.textContent.includes('拆解存档已挂载至本步')");
  await wait("document.querySelector('.yyl-bridge-thumb img')?.naturalWidth>0");
  assert(await evaluate("document.querySelector('.yyl-breakdown-bridge').textContent.includes('已直连拆解')"));

  // Run Step 2 in default 'adapt' mode with auto-matched profile
  await click(btn('run','2'));
  await wait("document.querySelector('#yyl-status')?.textContent==='本步内容已保存。'");
  assert(await evaluate("document.querySelector('.yyl-pass').textContent.includes('✓ 已过自检')"));
  assert(await evaluate("document.querySelector('.yyl-pass').textContent.includes('同结构换题改编')"));
  // Validator debug panel is collapsed by default when valid
  assert.equal(await evaluate("document.querySelector('.yyl-validator').open"),false);
  assert(await evaluate("document.querySelectorAll('.yyl-prep-card').length>=2"));
  assert(await evaluate("document.querySelectorAll('.yyl-continuity-tip').length>=1"));

  // Copy reference prep prompt & pure segment prompt
  await click(btn('copy-prep','0'));
  assert((await evaluate("navigator.clipboard.readText()")).length>8);
  await click(btn('copy-text','0'));
  assert.equal(await evaluate("navigator.clipboard.readText()"),await evaluate("document.querySelector('#yyl-prompt-0').textContent"));
  await auditLayout('step2-adapt');

  // Single-segment local rewrite on Segment 0
  await evaluate("document.querySelector('.yyl-rewrite-box').open=true");
  await field('rewrite_instruction_0','改成俯拍特写双手敲击机械键盘并按下回车');
  await click(btn('rewrite-segment','0'));
  await wait("document.querySelector('#yyl-status')?.textContent.includes('第 1 段提示词已按意见重写')");
  assert(await evaluate("document.querySelector('#yyl-prompt-0').textContent.includes('机械键盘')"));

  // Switch to 'recreate' mode with empty script box -> 1:1 original timeline restoration
  await click('[name=reuse_mode][value=recreate]');
  await field('script','');
  await click(btn('run','2'));
  await wait("document.querySelector('#yyl-status')?.textContent==='本步内容已保存。'");
  assert(await evaluate("document.querySelector('.yyl-pass').textContent.includes('原片镜头级还原')"));
  await auditLayout('step2-recreate');

  // Load saved structure report directly on Step 2
  await evaluate("document.querySelector('.yyl-bridge-picker').open=true");
  await field('step2_report_id','rep_browser_fixture');
  await click(btn('load-structure-report'));
  await wait("document.querySelector('#yyl-status')?.textContent.includes('结构库报告已挂载至本步')");
  assert(await evaluate("document.querySelector('.yyl-breakdown-bridge').textContent.includes('结构库浏览器模板')"));
  await auditLayout('step2-structure-report');

  console.log(JSON.stringify({passed:true,errors:errors.length}));
 }finally{if(ws)ws.close();proc.kill();await new Promise(r=>proc.once('close',r));}
})().catch(e=>{console.error(e.stack||e);process.exitCode=1;});
"""


@unittest.skipUnless(yyl_thumbnail.chrome_binary() and yyl_thumbnail.node_binary(), "Real Chrome + Node required")
class Step2DirectorBrowserTest(unittest.TestCase):
    def test_real_browser_step2_director_workbench(self):
        with tempfile.TemporaryDirectory(prefix="yyl-step2-browser-", dir="/tmp") as tmp:
            folder = Path(tmp).resolve()
            benchmarks = folder / "benchmarks"
            arch_dir = benchmarks / "douyin-浏览器验收"
            assets_dir = arch_dir / "assets-2026-12-10-pet"
            assets_dir.mkdir(parents=True)
            subprocess.run(
                [materials.ffmpeg(), "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=c=#243447:s=480x270",
                 "-frames:v", "1", str(assets_dir / "contact-sheet.jpg")],
                check=True, capture_output=True, timeout=15,
            )
            sample_md = Path("/Users/kumi/Desktop/AI数据看板/benchmarks/douyin-谷导鼓捣AI/2026-12-10-手把手带你做宠物AI搞笑视频-看完交作业.md").read_text(encoding="utf-8")
            (arch_dir / "2026-12-10-pet.md").write_text(sample_md, encoding="utf-8")

            fx = fixture.ProductionTest()
            fx.setUp()
            self.addCleanup(fx.doCleanups)
            store = fx.store
            with store.tx() as con:
                dashboard_workspace.initialize(con)
                operations.initialize(con)
                con.executescript(production_courses.SCHEMA + video_structures.SCHEMA + reference_schedule.SCHEMA)
                reference_watch.migrate(con)
                cid = con.execute("SELECT id FROM raw_content LIMIT 1").fetchone()[0]
                now = stamp()
                con.execute(
                    "INSERT INTO tasks(id,kind,state,input,created,due,started,dedup) VALUES('t_rep_browser','video_structure','success','{}',?,?,?,'video_structure:h2')",
                    (now, now, now),
                )
                con.execute(
                    "INSERT INTO video_structure_report(id,content_id,version,task_id,input_hash,created_at,payload) VALUES(?,?,?,?,?,?,?)",
                    ("rep_browser_fixture", cid, 2, "t_rep_browser", "h2", now, pack(dict(
                        title="结构库浏览器模板",
                        platform="douyin",
                        dimensions=[
                            dict(key="opening", label="开场钩子", value="近景反差开场", reason="抓住注意力", evidence_ids=["e1"]),
                            dict(key="narrative", label="主体拆解", value="俯拍操作演示", reason="直观清晰", evidence_ids=["e2"]),
                        ],
                        evidence=[dict(id="e1", start=0, end=5, quote="开场先看效果。"), dict(id="e2", start=5, end=12, quote="三步完成配置。")],
                        adaptation=[dict(template="demo", steps=["先给对比结论。", "三步演示关键设置。"])],
                    ))),
                )
            yyl_studio.initialize(store)
            server = service.LocalServer(("127.0.0.1", 0), store, {r: r + "-step2-test" for r in service.ROLES}, local_role="admin")
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with patch.dict(os.environ, {"YYL_BENCHMARKS_DIR": str(benchmarks)}):
                    run = subprocess.run(
                        [yyl_thumbnail.node_binary(), "-e", BROWSER_SCRIPT, yyl_thumbnail.chrome_binary(), str(folder), f"http://127.0.0.1:{server.server_port}"],
                        capture_output=True, text=True, timeout=180,
                    )
                self.assertEqual(run.returncode, 0, run.stderr + "\n" + run.stdout)
                result = json.loads(run.stdout.strip().splitlines()[-1])
                self.assertTrue(result["passed"])
                self.assertEqual(result["errors"], 0)
            finally:
                server.shutdown()
                server.server_close()
                thread.join()


if __name__ == "__main__":
    unittest.main()
