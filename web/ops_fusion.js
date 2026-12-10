"use strict";
(()=>{
 const {define,button,field,pick,filters,hint,pager,dialog,post}=LocalOps;
 const options=(rows,empty)=>({...empty,...Object.fromEntries(rows.map(r=>[r.id,r.title]))});
 const boxes=[
   ["hotspot","热点参考","hotspotReference"],["motion","动效参考","motionRef"],
   ["structure","视频结构参考","structureReference"],["style","视觉风格参考","styleReference"]
 ];
 const status=r=>r.status==="observed"?"有局部观测":"待核验";
 const source=r=>`${link(r.title||"查看原视频",r.original_url)} · ${esc(names[r.platform]||r.platform)} · ${status(r)}
   · 快照 ${esc(r.snapshot_id)} · ${when(r.observed_at)}
   ${r.summary?hint(r.summary):""}${r.evidence?.length?hint("依据 · "+r.evidence.join("、")):""}
   ${r.reason?hint("保存备注 · "+r.reason):""}`;
 function selectedSources(refs){
   if(!refs)return "";
   return boxes.filter(([box])=>refs[box]).map(([box,label])=>
     `<div><strong>${label}</strong> · ${source(refs[box])}</div>`).join("");
 }
 function selectors(d){
   return boxes.map(([box,label])=>{
     const rows=d.boxes[box].map(r=>({id:r.id,title:`${names[r.platform]||r.platform} · ${r.title||"未提供标题"} · ${status(r)}`}));
     return pick(label,"ref_"+box,options(rows,{"":rows.length?"不使用":"尚未保存视频"}));
   }).join("");
 }
 function legacyRender({key,data:d,query:q}){
   if(key==="motionRef")return ['<a href="#motion">前往动效分析</a>',filters(field("参考视频","q",q.q))+
     panel("原创动效参考",table(["来源","观测范围","最大帧差 · 灰阶","原创应用"],d.items.map(r=>[
        link(r.title,r.url),esc(r.scope),r.value+(r.ms==null?"":" · "+r.ms/1000+" 秒"),esc(r.tip)
     ]),"请先在动效分析中测量有授权的画面。")+pager(d))+'<a href="#fusion">结合选题制作方案</a>'];
   const docs=d.items.map((r,i)=>`<article><h3>${esc(r.title)} · v${r.version}</h3>
     ${link("选题来源",r.url)} · ${when(r.created_at)} ${r.report?link(r.report.basis,r.report.url):""} ${r.motion?link("动效来源",r.motion.url):""}
     ${r.references?`<details><summary>查看参考来源（${Object.keys(r.references).length}）</summary>${selectedSources(r.references)}</details>`:""}
     <p>${esc(r.brief)}</p>${r.applied_version?"已写入选题 v"+r.applied_version:canWrite()?button("应用到选题","apply",i):""}
     <button data-prod-open="${esc(r.event_id)}" data-stage="topics" data-item="${esc(r.topic_id)}">查看选题</button>
   </article>`).join("");
   return [canWrite()&&d.topics.length?button("融合选题","compose","","primary"):"",
    hint("当前使用本地规则，结合教培知识点、自有场景、结构规律与可选动效，不调用生成模型。方案保留来源，应用后选题需重新确认。")+
    '<a href="#topicAgent">管理原创选题（当前可用 '+d.topics.length+' 条）</a>'+
    panel("已保存的参考视频",boxes.map(([box,label,path])=>
      `<a href="#${path}">${label}（${d.boxes[box].length}）</a>`).join(" · ")+
      ' · <a href="#videoSearch">寻找视频</a>'+hint("融合时每类可选一条。只保存来源和观察依据，素材使用权需另行核对。"))+
    panel("脚本库结构套用","<a href=\"#structureTemplates\">从冻结母版生成热点原创脚本</a> · <a href=\"#scripts\">查看脚本与账号结构推荐</a>")+panel("融合方案",(docs||hint("尚未保存创作方案。如果旧选题的来源版本已变化，请在原创选题中基于最新热点生成选题，再准备自有场景。"))+pager(d))];
 }
 function legacyAct({key,data:d},action,id){
   if(action==="apply")return dialog("确认应用到选题",hint("将创作方案保存为新的原创表达，原版保留，已有关联脚本不自动重做。")+hint(d.items[id].brief)+selectedSources(d.items[id].references),
     ()=>post(key,{action,id:d.items[id].id}),"确认应用");
   dialog("融合选题与原创素材",pick("选题","topic_id",options(d.topics))+field("自己的演示场景","idea","","required maxlength=130")+
     pick("结构拆解报告","report_id",options(d.reports,{"":"通用教学结构"}))+
     pick("动效实测样本","motion_id",options(d.samples,{"":"不使用实测样本"}))+
     "<strong>选用参考框中的视频</strong>"+selectors(d)+'<div id="fusion-sources" aria-live="polite"></div>',f=>{
       const topic=d.topics.find(t=>t.id===f.topic_id);
       const references={};
       for(const [box] of boxes){
         if(f["ref_"+box])references[box]=f["ref_"+box];
         delete f["ref_"+box];
       }
       return post(key,{action,...f,references,event_id:topic.event_id,version:topic.version});
     },"生成并保存方案");
   const form=$("#modal form");
   form.addEventListener("change",()=>{
     const refs=Object.fromEntries(boxes.map(([box])=>[box,d.boxes[box].find(r=>r.id===form.elements["ref_"+box].value)]));
     $("#fusion-sources").innerHTML=selectedSources(refs);
   });
 }
 const states={draft:"草稿构思",scripting:"脚本打磨",review:"待审核",producing:"排产制作中",published:"已发布复盘",archived:"已归档"};
 const platforms={douyin:"抖音",xiaohongshu:"小红书",bilibili:"哔哩哔哩",weibo:"微博"};
 const modes={all:"全部交付",seedance:"Seedance",jianying:"剪映",live_action:"真人拍摄"};
 const genres=Object.fromEntries(["AI 知识科普","工具演示","教学口播","行业新闻","创意短片","剧情短片","课程宣传","品牌宣传","获客短视频"].map(x=>[x,x]));
 const continuityLabels={character:"人物",wardrobe:"服装",scene:"场景",lighting:"光线",motion_direction:"运动方向"};
 const stages={recipe:"四维配方与融合",script:"逐镜脚本与历史版本",board:"分镜审核",delivery:"下游交付导出",publish:"发布表现回执"};
 const shotLabels={role:"角色功能",visual:"画面 / 录屏要求",action:"主体动作",narration:"口播台词",subtitle:"花字字幕",sound:"音效",transition:"转场",material_source:"自有素材 / 教具槽位"};
 const area=(label,name,value="",attrs="")=>`<label>${esc(label)}<textarea name="${esc(name)}" rows="3" ${attrs}>${esc(value)}</textarea></label>`;
 const json=v=>`<pre>${esc(JSON.stringify(v,null,2))}</pre>`;
 const controls=html=>`<div class="original-actions">${html}</div>`;
 const engine=()=>localStorage.getItem("fusion_engine")==="local_rules"?"local_rules":"llm";
 const provider=()=>localStorage.getItem("fusion_provider")||"codex";
 const hookIndex=p=>Number(localStorage.getItem("fusion_hook_"+p.id)||p.script?.hook_index||0);
 function modeBar(d){
   return `<section class="fusion-mode-bar" aria-label="编导引擎切换"><div><strong>${engine()==="llm"?"智能编导模式 v2":"经典规则模式 v1"}</strong>${hint(engine()==="llm"?"大模型 + 语音测时 + 剪映 / 样片直出。失败保留历史并回退经典规则。":"纯本地确定性模板；人工编辑、历史与导出继续可用。")}</div>`+
     controls(button(engine()==="llm"?"一键退回经典规则 v1":"启用智能编导 v2","project-engine","",engine()==="llm"?"":"primary")+
     button("选择编导模型","project-provider")+button("管理公司课程库","project-courses"))+`<span class="ops-tag">${esc(provider())} · ${(d.providers||[]).find(v=>v.id===provider())?.configured?"已配置":"未就绪，将使用经典规则"}</span></section>`;
 }
 function hooks(p){
   if(!p.brief?.hook_variants)return "";
   return `<section class="fusion-hooks"><h3>3 版黄金钩子</h3>${hint("选择后用于下一次生成；已有脚本时保存首镜新版本。旧版本完整保留。")}${p.brief.hook_variants.map((h,i)=>`<article class="${hookIndex(p)===i?"is-selected":""}"><strong>${esc(h.style)}</strong><p>${esc(h.opening_line)}</p>${hint(h.opening_visual)}${canWrite()?button(hookIndex(p)===i?"已选钩子":"选用此钩子","project-hook",i):""}</article>`).join("")}</section>`;
 }
 function mediaView(p){
   const a=p.artifacts||{},current=x=>x&&x.script_version===p.script_version&&x.storyboard_version===p.storyboard?.version;
   return (p.script?.audio_url?`<section class="fusion-player"><h3>整片中文 TTS 试读</h3><audio controls preload="metadata" src="${esc(p.script.audio_url)}"></audio>${hint(p.script.timing_scope)}</section>`:"")+
     (current(a.animatic)?`<section class="fusion-player"><h3>动态分镜预演样片</h3><video controls preload="metadata" playsinline src="${esc(a.animatic.url)}"></video>${hint(a.animatic.scope)}${a.animatic.renderer!=="coretext_chinese"?hint("当前环境使用几何卡片兜底，请打开视频字幕轨查看中文。"):""}</section>`:"")+
     controls([a.jianying_bundle,a.hypit_bundle].filter(current).map(x=>`<a class="fusion-download" href="${esc(x.url)}" download>${esc(x.name)}</a>${hint(x.note||x.scope)}`).join(""));
 }
 function scriptTools(p,writable){
   if(!p.script)return "";
   const labels={hook:"前 3 秒钩子",naturalness:"口播自然度",fusion:"四维融合",practicality:"实操获得感",safety:"合规安全"};
   return controls(button("打开全屏提词器","project-teleprompter")+(writable?button("本机中文 TTS 试读测时","project-tts"):""))+mediaView(p)+hooks(p)+
     (p.script.quality_check?`<section class="fusion-quality"><h3>PDERR 五维自评 · ${esc(p.script.quality_check.total)} / 100</h3>${Object.entries(labels).map(([k,v])=>`<label>${v} ${esc(p.script.quality_check[k])}<progress value="${Number(p.script.quality_check[k])}" max="100"></progress></label>`).join("")}${hint(p.script.quality_check.scope)}${hint(p.script.quality_check.suggestions.join("；"))}</section>`:"")+
     `<div class="fusion-shot-tools">${p.script.shots.map(s=>`<article class="${s.timing?.over_budget_ms>0?"fusion-over-budget":""}"><strong>${esc(s.shot_id)} · ${esc(s.role)}</strong>${s.timing?.measured?hint(`实测 ${s.timing.measured_ms} ms / 预算 ${s.timing.budget_ms} ms · 超时 ${s.timing.over_budget_ms} ms`):hint("尚未真声测时")}${writable?controls(button("AI 一键缩字","project-rewrite",s.shot_id)+button("局部重写","project-rewrite-custom",s.shot_id)):""}</article>`).join("")}</div>`;
 }
 const currentNote=a=>a&&!a.current?hint("配方或脚本已有新版本，此产物仅作历史追溯，请重新生成和审核。"):"";
 function quantBadges(key,r){
   const extracted=r.extracted||{},tags=[];
   const tag=value=>`<span class="ops-tag">${esc(value)}</span>`;
   if(key==="style"&&extracted.quant_style?.status==="observed"){
     const q=extracted.quant_style;
     const colors=(Array.isArray(q.palette_hex)?q.palette_hex:[]).map(c=>typeof c==="string"?c:c?.hex).filter(c=>/^#[0-9a-f]{6}$/i.test(c)).slice(0,5);
     tags.push(...colors.map(c=>`<span class="ref-swatch" title="${c}"><svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><rect width="14" height="14" rx="3" fill="${c}"/></svg>${c}</span>`));
     tags.push(...[q.lighting_key,q.color_temp].filter(Boolean).map(tag));
   }
   if(key==="motion"&&extracted.quant_motion?.status==="observed"){
     const q=extracted.quant_motion;
     if(Number.isFinite(q.cut_count))tags.push(tag(`切镜 ${q.cut_count} 次`));
     if(Number.isFinite(q.avg_shot_sec))tags.push(tag(`平均镜头 ${q.avg_shot_sec} 秒`));
     if(q.cadence_label)tags.push(tag(q.cadence_label));
   }
   if(key==="structure"&&extracted.beat_sheet?.status==="observed"){
     const beats=extracted.beat_sheet.beats;
     tags.push(...[...new Set((Array.isArray(beats)?beats:[]).map(b=>b.stage).filter(Boolean))].map(tag));
   }
   if(key==="hotspot"&&extracted.buyer_modeling?.status==="observed"&&extracted.buyer_modeling.buyer_pain)tags.push(tag("学员痛点 · "+extracted.buyer_modeling.buyer_pain));
   return tags.length?`<div class="ref-quant-tags" data-fusion-quant="${key}">${tags.join("")}</div>`:"";
 }
 function referenceCards(p){
   return `<div class="original-reference-grid">${boxes.map(([key,label,path])=>{
     const r=p.references[key];
     return `<section class="original-slot original-slot-${key}"><div class="original-slot-heading"><span class="original-dimension">${String(boxes.findIndex(b=>b[0]===key)+1).padStart(2,"0")}</span><h3>${label}</h3></div>${r?
       `<div class="original-slot-tags"><span class="ops-tag">冻结快照</span><span class="ops-tag">${esc(r.clip_start_sec??"—")}–${esc(r.clip_end_sec??"—")} 秒</span></div>`+
       `<div class="original-slot-source">${link(r.title||"查看原视频",r.original_url)}</div>`+
       hint(`${names[r.platform]||r.platform} · ${status(r)} · ${r.carrier_type||"载体未标注"}`)+
       quantBadges(key,r)+
       `<p class="original-slot-summary">${esc(r.advice||r.summary||"尚无拆解建议，请核对原片。")}</p>`+
       `<details><summary>冻结来源哈希与拆解依据</summary>${hint(`冻结于 ${when(r.frozen_at)} · 观测于 ${when(r.observed_at)}`)}${r.reason?hint("保存备注 · "+r.reason):""}${json({snapshot_id:r.snapshot_id,source_hash:r.source_hash,sha256:r.sha256,summary:r.summary,advice:r.advice,extracted:r.extracted??null,evidence:r.evidence})}</details>`:
       hint("未绑定参考，可独立创作或从公共参考框选择。")}
       <a href="#${path}">管理公共${label}</a></section>`;
   }).join("")}</div>`;
 }
 function shotsView(shots){
   return LocalOps.shotTimeline(shots)+LocalOps.shotCards(shots||[]);
 }
 function versionDiff(history){
   if(history.length<2)return hint("保存新脚本后可逐镜对比历史版本。");
   const latest=history[0];
   return history.slice(1).map(old=>{
     const rows=[];
     for(const s of latest.shots){
       const before=old.shots.find(v=>v.shot_id===s.shot_id);
       for(const k of ["start_ms","end_ms",...Object.keys(shotLabels)])if(!before||before[k]!==s[k])rows.push([esc(s.shot_id),esc(shotLabels[k]||k),esc(before?.[k]??"新增镜头"),esc(s[k])]);
     }
     for(const s of old.shots)if(!latest.shots.some(v=>v.shot_id===s.shot_id))rows.push([esc(s.shot_id),"镜头","原版本包含","已移除"]);
     return `<details><summary>v${old.version} → v${latest.version} · ${rows.length} 处变化</summary>${table(["镜头","字段","旧版本","当前版本"],rows,"内容相同，保存时间不同。")}${shotsView(old.shots)}</details>`;
   }).join("");
 }
 function stageBody(p,stage){
   const writable=canWrite()&&p.status!=="archived";
   if(stage==="recipe")return controls(writable?button("配置四维参考","project-bind")+button("智能推荐配齐空缺参考框","project-auto-fill")+button("手动刷新参考快照","project-refresh-refs")+button("编辑人物场景一致性","project-continuity")+button("生成融合方案","project-compose","","primary"):"")+
     hint(`配方冻结 v${p.recipe_version} · 公共参考条目更新或删除不会改写本项目。`)+referenceCards(p)+
     `<details><summary>人物 / 服装 / 场景 / 光线 / 运动方向</summary>${json(p.continuity)}</details>`+
     (p.brief?currentNote(p.brief)+`<article><h3>融合方案 v${p.brief.version}</h3><p>${esc(p.brief.brief)}</p>`+
       hint(p.brief.generator==="llm"?`模型编导 · ${p.brief.provider} / ${p.brief.model} · 事实与合规仍需审核`:"本地规则初稿，未调用生成模型。请完善原创细节并核验来源。")+hooks(p)+(p.brief.buyer_modeling?`<details open><summary>买方三问</summary>${json(p.brief.buyer_modeling)}</details>`:"")+
       `<details><summary>热点公开事实 / 待核对来源</summary>${json(p.brief.public_facts)}</details>`+
       `<details><summary>借鉴的结构、动效与视觉手法</summary>${json(p.brief.borrowed_techniques)}</details>`+
       `<details><summary>本团队原创演示设计</summary>${json(p.brief.original_design)}</details></article>`:hint("完成定位和参考拼装后生成融合方案。"));
   if(stage==="script")return controls(writable?button(p.script?"按当前方案生成新版本":"一键生成初始逐镜脚本","project-script-generate")+(p.script?button("逐镜手工编辑","project-script-edit","","primary"):""):"")+
     (p.script?currentNote(p.script)+hint(`当前脚本 v${p.script.version} · 配方 v${p.script.recipe_version} · ${p.script.duration_seconds} 秒`)+scriptTools(p,writable)+shotsView(p.script.shots)+
       `<section class="original-history"><h3>完整历史与版本对比</h3>${versionDiff(p.history.script)}</section>`:hint("先生成融合方案，再保存项目独立脚本。"));
   if(stage==="board")return controls(writable?button("从当前脚本建立分镜","project-board-build")+(p.storyboard?button("修订画面与动作","project-board-edit"):"")+
     (admin()&&p.storyboard?.current&&p.storyboard.status==="pending"?button("审核通过","project-approve","","primary")+button("退回修改","project-reject"):""):"")+
     hint("分镜与脚本冻结版本绑定。管理员审核通过后才能生成下游交付包；修订后重新审核。")+
     (p.storyboard?currentNote(p.storyboard)+hint(`分镜 v${p.storyboard.version} · 脚本 v${p.storyboard.script_version} · ${{pending:"待审核",approved:"审核通过",rejected:"已退回"}[p.storyboard.status]} · ${p.storyboard.review_note||"尚无审核说明"}`)+shotsView(p.storyboard.shots)+
       `<details><summary>分镜审核历史</summary>${json(p.history.storyboard.map(b=>({version:b.version,script_version:b.script_version,status:b.status,review_note:b.review_note,reviewer:b.reviewer})))}</details>`:hint("尚未建立分镜。"));
   if(stage==="delivery")return controls((writable?button("生成三类交付包","project-delivery","","primary")+button("渲染动态样片","project-animatic")+button("导出剪映草稿 ZIP","project-jianying")+button("导出 Hypit 工程 ZIP","project-hypit"):"")+(p.script?button("打开全屏提词器","project-teleprompter"):"")+(p.delivery?button("复制全片提示词","project-seedance-copy")+button("复制 JSON","project-copy-json")+button("导出 JSON","project-export-json")+button("复制清单","project-copy-checklist")+button("导出清单","project-export-checklist"):""))+mediaView(p)+
     (p.delivery?currentNote(p.delivery)+hint(`交付包 v${p.delivery.version} · 脚本 v${p.delivery.script_version} · 分镜 v${p.delivery.storyboard_version}`)+
       `<details open><summary>Seedance 导演提示词草案</summary>${hint(p.delivery.seedance.note)}${p.delivery.seedance.shot_prompts.map((s,i)=>`<article><strong>${esc(s.shot_id)}</strong>${button("复制单镜提示词","project-seedance-shot",i)}<pre>${esc(s.prompt)}</pre></article>`).join("")}${json(p.delivery.seedance.segments||[])}</details>`+
       `<details><summary>剪映剪辑执行单 · 画面 / 配音 / 字幕轨</summary>${json(p.delivery.jianying)}</details>`+
       `<details><summary>真人拍摄通告单 · 景别 / 布光 / 提词 / 教具</summary>${json(p.delivery.live_action)}</details>`:
       hint("交付包仅生成可复制的提示词和执行清单，不提交外部生成、剪辑或发布任务。"));
   return controls(writable?button("登记真实发布回执","project-publish","","primary"):"")+
     hint("手工登记真实作品链接、观测时间与数据出处；未知指标留空，百分比按 0–100 填写。")+
     (p.history.publish.length?p.history.publish.map(r=>`<article><h3>脚本 v${r.script_version} · ${link(platforms[r.platform],r.url)}</h3>${hint(`观测 ${new Date(r.observed_at*1000).toLocaleString()} · 出处 ${r.provenance}`)}${json(r.metrics)}</article>`).join(""):hint("尚无发布回执。"));
 }
 function projectWorkspace(state){
   const {data:d,query:q}=state,p=d.project,stage=stages[q.stage]?q.stage:"recipe";
   const filtered=d.projects.filter(p=>!q.status||p.status===q.status);
   const cards=filtered.map(p=>`<article class="original-card ${q.project_id===p.id?"is-selected":""}"><span class="original-status">${states[p.status]}</span>
     <h3>${esc(p.title)}</h3>${hint(`${platforms[p.target_platform]} · ${p.duration_seconds} 秒 · 脚本 v${p.script_version}`)}
     ${p.event_id?hint("关联热点 · "+p.event_id.slice(0,12)):hint("独立创作项目")}${button("打开项目","project-open",p.id)}</article>`).join("");
   const detail=p?`<section class="original-detail"><div class="original-detail-head"><h2>${esc(p.title)}</h2>${hint(`${states[p.status]} · ${platforms[p.target_platform]} · ${p.duration_seconds} 秒 · ${p.target_audience}`)}
     ${controls((canWrite()?button("编辑项目定位","project-edit")+button("复制创作配方","project-clone")+(p.event_id?button("同热点派生新项目","project-derive"):"")+
       button(p.status==="archived"?"恢复草稿":"归档项目","project-archive"):"")+button("导出全链路资产包","project-export-all"))}</div>
     <div class="original-tabs" role="tablist" aria-label="原创项目阶段">${Object.entries(stages).map(([k,v])=>`<button type="button" role="tab" aria-selected="${k===stage}" data-local="project-stage" data-key="${k}">${v}</button>`).join("")}</div>
     <div class="original-stage" role="tabpanel">${p.last_generation?.notice?hint(p.last_generation.notice):""}${stageBody(p,stage)}</div></section>`:
     `<div class="original-empty"><h2>每条视频，一个独立项目</h2><p>同一热点可同时尝试不同受众、时长和创作方式。选择项目查看配方、脚本、分镜、交付与发布回执。</p></div>`;
   return (!canWrite()?hint("当前工作台为只读模式。"): "")+
     filters(pick("项目状态","status",{"":"全部状态",...states},q.status||""))+
     `<div class="original-workspace"><aside class="original-projects" aria-label="原创项目看板"><h2>原创视频项目 · ${filtered.length}</h2>${cards||hint("还没有匹配的项目。新建项目，或从四维参考框开始。")}</aside>${detail}</div>`+
     panel("脚本库结构套用",'<a href="#structureTemplates">从冻结母版生成热点原创脚本</a> · <a href="#scripts">查看脚本与账号结构推荐</a>');
 }
 function render(state){
   if(state.key==="motionRef")return legacyRender(state);
   const pending=sessionStorage.getItem("open_original_project_id");
   if(pending&&/^[a-f0-9]{32}$/.test(pending)){
     sessionStorage.removeItem("open_original_project_id");
     setTimeout(()=>LocalOps.update({...state.query,project_id:pending,view:"projects"}),0);
   }
   const quick=state.query.view==="quick";
   const switcher=`<div class="original-view-switch" aria-label="融合工作区视图">${button("原创视频项目工作区","project-view","projects",quick?"":"primary")}${button("快捷选题融合方案","project-view","quick",quick?"primary":"")}</div>`;
   if(quick){const [actions,body]=legacyRender(state);return [actions,switcher+body];}
   return [canWrite()?button("新建原创视频项目","project-new","","primary"):"",modeBar(state.data)+switcher+projectWorkspace(state)];
 }
 function specForm(d,p={},topic=true){
   return field("项目名称","title",p.title||"","required maxlength=160")+
     (topic?pick("关联热点选题（可独立创作）","topic_id",options(d.topics,{"":"独立项目"}),p.topic_id||""):"")+
     `<div class="original-form-grid">${pick("目标平台","target_platform",platforms,p.target_platform||"douyin")}${field("时长（5–120 秒）","duration_seconds",p.duration_seconds||15,"type=number min=5 max=120 required")}
     ${pick("内容体裁","content_genre",genres,p.content_genre||"教学口播")}${pick("交付方式","delivery_mode",modes,p.delivery_mode||"all")}</div>`+
     field("目标受众","target_audience",p.target_audience||"AI 技能学习者","required maxlength=160")+field("业务目标","business_goal",p.business_goal||"知识分享","required maxlength=160")+
     area("自有演示场景","idea",p.idea||"","required maxlength=1000")+pick("可选关联课程","course_id",options(d.courses||[],{"":"不关联课程"}),p.course_id||"");
 }
 function collectRefs(f){
   const refs={};for(const [k] of boxes){if(f["ref_"+k])refs[k]=f["ref_"+k];delete f["ref_"+k];}return refs;
 }
 function shotForm(p,board=false){
   const shots=board?p.storyboard.shots:p.script.shots;
   return hint(board?"分镜可修订画面、动作、音效、转场与素材；口播和时间修改请回到脚本阶段。":"逐镜编辑；每镜首尾须连续，总长须等于项目时长，口播超预算时保存会被阻止。")+
     shots.map((s,i)=>`<fieldset class="original-shot-form"><legend>镜头 ${i+1} · ${esc(s.shot_id)}</legend>
       <div class="original-form-grid">${field("开始 ms",`shot_${i}_start_ms`,s.start_ms,`type=number min=0 required ${board?"readonly":""}`)}${field("结束 ms",`shot_${i}_end_ms`,s.end_ms,`type=number min=1 required ${board?"readonly":""}`)}</div>
       ${Object.entries(shotLabels).map(([k,label])=>area(label,`shot_${i}_${k}`,s[k]||"",`${["role","visual"].includes(k)?"required":""} ${board&&["role","narration","subtitle"].includes(k)?"readonly":""} maxlength=${["visual","narration"].includes(k)?3000:1000}`)).join("")}</fieldset>`).join("");
 }
 function readShots(f,shots){
   return shots.map((s,i)=>({shot_id:s.shot_id,start_ms:Number(f[`shot_${i}_start_ms`]),end_ms:Number(f[`shot_${i}_end_ms`]),
     ...Object.fromEntries(Object.keys(shotLabels).map(k=>[k,f[`shot_${i}_${k}`]]))}));
 }
 function download(value,name,type){
   const u=URL.createObjectURL(new Blob([value],{type})),a=document.createElement("a");a.href=u;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(u),1000);
 }
 async function courseDialog(){
   const data=await api("production-courses"),rows=data.items||[];
   if(!admin())return modal("公司课程库",hint("管理员可在此新增、编辑与停用课程。")+rows.map(r=>`<article><h3>${esc(r.title)}</h3>${hint(r.direction)}${link("课程资料",r.source_url)}</article>`).join(""));
   dialog("管理公司课程库",pick("选择课程","course_edit_id",options(rows,{"":"新增课程"}))+field("课程名称","title","","required maxlength=120")+
     area("课程方向","direction","","required maxlength=1000")+field("关键词（逗号分隔）","keywords","","required")+
     field("资料链接","source_url","","type=url required")+pick("是否启用","active",{true:"启用",false:"停用"},"true"),async f=>{
       const id=f.course_edit_id;delete f.course_edit_id;
       await api("production-courses"+(id?"/"+encodeURIComponent(id):""),id?"PUT":"POST",{...f,keywords:f.keywords.split(/[,，]/).map(x=>x.trim()).filter(Boolean),active:f.active==="true"});
       toast("课程库已保存，可在项目定位中关联课程");
     });
   const form=$("#modal form");
   form.elements.course_edit_id.addEventListener("change",()=>{
     const row=rows.find(r=>r.id===form.elements.course_edit_id.value)||{title:"",direction:"",keywords:[],source_url:"",active:true};
     for(const k of ["title","direction","source_url"])form.elements[k].value=row[k];
     form.elements.keywords.value=row.keywords.join("，");form.elements.active.value=String(row.active);
   });
 }
 function teleprompter(p){
   if(!p.script)throw Error("请先保存脚本");
   const dialog=document.createElement("dialog");dialog.className="fusion-teleprompter teleprompter-size-lg";
   dialog.setAttribute("aria-label","全屏滚动提词器");
   dialog.innerHTML=`<header><strong>${esc(p.title)}</strong><button type="button" data-tele="close">关闭提词器</button></header><div class="teleprompter-controls">
     <label>字号<select data-tele="size"><option value="sm">小</option><option value="md">中</option><option value="lg" selected>大</option><option value="xl">超大</option></select></label>
     <label>滚动速度<input aria-label="滚动速度" data-tele="speed" type="range" min="5" max="120" value="35"></label>
     <button type="button" data-tele="start">倒计时 3 秒开拍</button><button type="button" data-tele="pause">暂停 / 继续</button><button type="button" data-tele="mirror">镜像翻转</button><button type="button" data-tele="reset">回到开头</button>
     <output aria-live="polite" class="teleprompter-countdown">准备</output></div><div class="teleprompter-scroll" tabindex="0"><div class="teleprompter-copy">${p.script.shots.map((s,i)=>`<section data-shot="${i}" class="${i===0?"is-current":""}"><small>${esc(s.shot_id)} · ${s.start_ms/1000}–${s.end_ms/1000} 秒</small><p>${esc(s.narration||"（无口播，保持画面）")}</p></section>`).join("")}</div></div>`;
   document.body.append(dialog);dialog.showModal();
   // Chrome excludes <dialog> from the Fullscreen API; keep its modal layer over the full page.
   const fullscreenRoot=document.documentElement;let ownsFullscreen=false;
   if(!document.fullscreenElement&&fullscreenRoot.requestFullscreen)fullscreenRoot.requestFullscreen().then(()=>{
     ownsFullscreen=true;if(!dialog.isConnected)document.exitFullscreen().catch(()=>{});
   }).catch(()=>{});
   const scroll=dialog.querySelector(".teleprompter-scroll"),output=dialog.querySelector("output"),abort=new AbortController();
   let active=false,frame=0,timer=0,last=0,count=0,position=0;
   const tick=now=>{
     if(active&&last){position+=Number(dialog.querySelector('[data-tele="speed"]').value)*(now-last)/1000;scroll.scrollTop=position;}
     last=now;
     const top=scroll.getBoundingClientRect().top+scroll.clientHeight*.30;
     const sections=[...dialog.querySelectorAll("[data-shot]")];
     const current=sections.find(s=>s.getBoundingClientRect().bottom>top)||sections.at(-1);
     sections.forEach(s=>s.classList.toggle("is-current",s===current));
     if(active&&scroll.scrollTop>=scroll.scrollHeight-scroll.clientHeight){active=false;output.textContent="本条结束";}
     frame=requestAnimationFrame(tick);
   };
   frame=requestAnimationFrame(tick);
   const cleanup=()=>{active=false;cancelAnimationFrame(frame);clearInterval(timer);abort.abort();if(ownsFullscreen&&document.fullscreenElement===fullscreenRoot)document.exitFullscreen().catch(()=>{});dialog.remove();};
   dialog.addEventListener("close",cleanup,{once:true});
   window.addEventListener("hashchange",()=>dialog.close(),{signal:abort.signal});
   scroll.addEventListener("scroll",()=>{if(!active)position=scroll.scrollTop;},{signal:abort.signal});
   dialog.addEventListener("change",e=>{if(e.target.dataset.tele==="size"){dialog.classList.remove("teleprompter-size-sm","teleprompter-size-md","teleprompter-size-lg","teleprompter-size-xl");dialog.classList.add("teleprompter-size-"+e.target.value);}},{signal:abort.signal});
   dialog.addEventListener("click",e=>{
     const action=e.target.dataset.tele;
     if(action==="close")dialog.close();
     if(action==="mirror")dialog.classList.toggle("teleprompter-mirror");
     if(action==="reset"){active=false;clearInterval(timer);position=0;scroll.scrollTop=0;output.textContent="准备";}
     if(action==="pause"){clearInterval(timer);active=!active;position=scroll.scrollTop;output.textContent=active?"录制中":"暂停";}
     if(action==="start"){active=false;clearInterval(timer);count=3;output.textContent=String(count);timer=setInterval(()=>{count--;output.textContent=count?String(count):"录制中";if(!count){clearInterval(timer);position=scroll.scrollTop;active=true;}},1000);}
   },{signal:abort.signal});
 }
 async function act(state,action,id){
   if(!action.startsWith("project-"))return legacyAct(state,action,id);
   const {data:d,query:q,key}=state,p=d.project;
   if(action==="project-engine"){
     localStorage.setItem("fusion_engine",engine()==="llm"?"local_rules":"llm");
     return LocalOps.update(q);
   }
   if(action==="project-provider")return dialog("选择编导引擎",pick("模型来源","provider",Object.fromEntries((d.providers||[]).map(v=>[v.id,`${v.id} · ${v.model||"规则"} · ${v.configured?"已配置":"未配置"} · ${v.billing==="api"?"API 需审批":v.billing==="subscription"?"订阅额度，零额外 API 费":"免费"}`])),provider()),f=>{localStorage.setItem("fusion_provider",f.provider);if(f.provider==="local_rules")localStorage.setItem("fusion_engine","local_rules");return LocalOps.update(q);});
   if(action==="project-courses")return courseDialog();
   if(action==="project-view")return LocalOps.update({view:id});
   if(action==="project-open")return LocalOps.update({...q,project_id:id,view:"projects"});
   if(action==="project-stage")return LocalOps.update({...q,stage:id});
   const requestId=crypto.randomUUID();
   const send=(action,fields={})=>post(key,{action,project_id:p?.id,revision:p?.revision,request_id:requestId,...fields});
   const aiFields=()=>({engine:engine(),provider:provider(),hook_index:hookIndex(p),...(engine()==="llm"&&["kimi","deepseek","openai"].includes(provider())?{approved:true,budget_cap_usd:d.fusion_budget.reserve_usd_per_call}:{})});
   const aiNotice=()=>engine()==="local_rules"?"当前使用经典本地规则，不调用模型。":`${provider()} 编导。${["kimi","deepseek","openai"].includes(provider())?`确认后批准本次 API 费用预留 $${d.fusion_budget.reserve_usd_per_call}，未知费用保留预算，不自动重试。`:"使用本机 Codex 订阅额度，不产生额外 API 扣费。"}`;
   const execute=async(action,fields={})=>{toast("正在处理，请保留页面…");const r=await send(action,fields);if(r.fallback)toast(r.fallback);await LocalOps.update(q);return r;};
   if(action==="project-new"||action==="project-derive"){
     const base=action==="project-derive"?{topic_id:p.topic_id}:{};
     return dialog("新建独立原创视频项目",specForm(d,base)+selectors(d),async f=>{
       const references=collectRefs(f),topic=d.topics.find(t=>t.id===f.topic_id);
       const r=await send("create_project",{...f,references,event_id:topic?.event_id||(action==="project-derive"?p.event_id:null)});
       await LocalOps.update({...q,project_id:r.id,status:"",stage:"recipe"});
     });
   }
   if(!p)throw Error("请先打开项目");
   if(action==="project-teleprompter")return teleprompter(p);
   if(action==="project-auto-fill"){
     const missingSlots=boxes.map(([k])=>k).filter(k=>!p.references[k]);
     if(!missingSlots.length)return toast("四个参考框均已绑定，无需补齐");
     const result=await api("references/auto-fill","POST",{project_id:p.id,slots:missingSlots,duration_seconds:p.duration_seconds,
       ...(p.references.hotspot?.content_id?{content_id:p.references.hotspot.content_id,snapshot_id:p.references.hotspot.snapshot_id}:{})});
     const refs=result.box_ids||result.references;
     if(!refs||typeof refs!=="object"||Array.isArray(refs))throw Error("智能配齐未返回有效参考框");
     const missing=Object.fromEntries(Object.entries(refs).filter(([k])=>boxes.some(([box])=>box===k)&&!p.references[k]));
     if(!Object.keys(missing).length)return toast("没有需要补齐的空缺参考框，已有冻结来源保持不变");
     return execute("bind_references",{references:missing});
   }
   if(action==="project-hook"){
     if(!p.script){localStorage.setItem("fusion_hook_"+p.id,String(id));return LocalOps.update(q);}
     const result=await execute("switch_hook_variant",{hook_index:Number(id),engine:engine()});
     localStorage.setItem("fusion_hook_"+p.id,String(id));return result;
   }
   if(action==="project-tts")return execute("measure_project_tts",{engine:engine()});
   if(action==="project-animatic")return execute("render_project_animatic",{engine:engine()});
   if(action==="project-jianying")return execute("export_jianying_bundle",{engine:engine()});
   if(action==="project-hypit")return execute("export_hypit_bundle",{engine:engine()});
   if(action==="project-rewrite"||action==="project-rewrite-custom")return dialog("单镜 AI 重写 · "+id,hint(aiNotice())+(action==="project-rewrite"?hint("缩短台词、降低语速，保存为新脚本版本后请重新测时。"):pick("重写方向","mode",{tighten:"缩字降速",punchier:"增强口语冲击力",visual:"细化实操画面"})+area("自定义修改要求（可选）","instruction","","maxlength=1000")),f=>execute("ai_rewrite_shot",{...aiFields(),mode:"tighten",...f,shot_id:id}),"确认生成新版本");
   if(action==="project-seedance-copy"||action==="project-seedance-shot"){
     const v=p.delivery.seedance,selected=action==="project-seedance-shot"?[v.shot_prompts[Number(id)]]:(v.segments||v.shot_prompts);
     await navigator.clipboard.writeText(selected.map(x=>x.prompt).join("\n\n---\n\n"));return toast("已复制导演提示词");
   }
   if(action==="project-edit")return dialog("编辑项目定位",specForm(d,p,false),f=>send("update_project",f));
   if(action==="project-clone")return dialog("复制创作配方",hint("保留结构、动效、风格、平台、时长、体裁、交付规格与一致性设定。新项目不携带旧脚本、旧热点与发布回执。")+
     field("新项目名称","title",p.title+" · 下一条","required maxlength=160")+area("新原创演示场景","idea","","required maxlength=1000")+
     pick("新热点选题","topic_id",options(d.topics,{"":"不关联选题"}))+pick("新热点参考","ref_hotspot",options(d.boxes.hotspot,{"":"不绑定热点参考"})),async f=>{
       const topic=d.topics.find(t=>t.id===f.topic_id),references=collectRefs(f);
       const r=await send("clone_recipe",{...f,references,event_id:topic?.event_id||null});await LocalOps.update({...q,project_id:r.id,stage:"recipe",status:""});
     },"创建下一条同系列项目");
   if(action==="project-bind")return dialog("配置独立四维参考",hint("未选择的槽位保留当前冻结参考；选择后即保存快照，不随公共参考框自动变化。")+
     boxes.map(([box,label])=>pick(label,"ref_"+box,options(d.boxes[box],{"":"保留当前冻结参考","__clear__":"解除该槽位绑定"}))).join("")+
     pick("可选结构报告","report_id",options(d.reports,{"__keep__":"保留当前冻结报告","":"解除报告绑定"}),"__keep__")+
     pick("可选动效实测","motion_id",options(d.samples,{"__keep__":"保留当前冻结样本","":"解除样本绑定"}),"__keep__"),f=>{
       const references=collectRefs(f),clear_references=Object.keys(references).filter(k=>references[k]==="__clear__");
       for(const k of clear_references)delete references[k];
       const auxiliary={};for(const k of ["report_id","motion_id"])if(f[k]!=="__keep__")auxiliary[k]=f[k];
       return send("bind_references",{...auxiliary,references,clear_references});
     });
   if(action==="project-refresh-refs")return dialog("手动刷新参考快照",hint("将公共框中仍存在的同一内容刷新为最新快照并形成新配方版本；已移除内容保留原冻结记录，刷新将提示失败。"),()=>send("refresh_project_references"));
   if(action==="project-continuity")return dialog("人物场景一致性设定",Object.entries(continuityLabels).map(([k,label])=>area(label,k,p.continuity[k],"required maxlength=1000")).join(""),f=>send("update_project",{continuity:f}));
   if(action==="project-compose")return dialog("生成当前配方融合方案",hint(aiNotice()),()=>execute("ai_compose_project",aiFields()),"确认生成方案");
   if(action==="project-script-generate")return dialog("生成逐镜脚本新版本",hint(aiNotice())+hint("旧脚本与审核历史完整保留，当前钩子 "+(hookIndex(p)+1)),()=>execute("ai_generate_script",{...aiFields(),base_version:p.script_version}),"确认生成脚本");
   if(action==="project-script-edit")return dialog("逐镜编辑并冻结新版本",shotForm(p),f=>send("save_project_script",{base_version:p.script_version,shots:readShots(f,p.script.shots)}));
   if(action==="project-board-build")return dialog("建立项目分镜",hint("将当前脚本冻结为待审核分镜。"),()=>send("review_project_storyboard",{decision:"build",script_version:p.script_version,storyboard_version:p.storyboard?.version||0}));
   if(action==="project-board-edit")return dialog("修订项目分镜",shotForm(p,true),f=>send("review_project_storyboard",{decision:"save",script_version:p.script_version,storyboard_version:p.storyboard.version,shots:readShots(f,p.storyboard.shots)}));
   if(action==="project-approve"||action==="project-reject")return dialog(action==="project-approve"?"管理员审核通过":"管理员退回修改",area("审核说明","note","","required maxlength=1000"),f=>send("review_project_storyboard",{...f,decision:action==="project-approve"?"approve":"reject",script_version:p.script_version,storyboard_version:p.storyboard.version}));
   if(action==="project-delivery")return dialog("生成下游交付包",hint("从管理员审核通过的当前分镜生成 Seedance 草案、剪映执行单和真人拍摄通告单。"),()=>send("build_project_delivery",{engine:engine()}));
   if(action==="project-archive")return dialog(p.status==="archived"?"恢复项目草稿":"归档项目",hint("保留全部冻结资产与历史版本。"),()=>send("update_project",{status:p.status==="archived"?"draft":"archived"}));
   if(action==="project-publish"){
     const approved=p.history.script.filter(s=>p.history.storyboard.some(b=>b.script_version===s.version&&b.status==="approved"));
     if(!approved.length)throw Error("请先完成管理员分镜审核");
     return dialog("登记真实线上发布回执",pick("发布对应脚本版本","script_version",Object.fromEntries(approved.map(s=>[s.version,`v${s.version} · ${platforms[s.target_platform]}`])))+
       field("作品 HTTPS 原始链接","url","","type=url required")+field("观测时间","observed_at",new Date(Date.now()-60000-new Date().getTimezoneOffset()*60000).toISOString().slice(0,16),"type=datetime-local required")+
       area("数据出处 provenance","provenance","","required maxlength=1000")+`<div class="original-form-grid">`+
       Object.entries({views:"播放",retention_3s:"前 3 秒留存率 %",completion_rate:"完播率 %",likes:"点赞",comments:"评论",favorites:"收藏",shares:"分享",leads:"线索"}).map(([k,label])=>field(label,k,"",`type=number min=0 ${["retention_3s","completion_rate"].includes(k)?"max=100 step=0.01":"step=1"}`)).join("")+"</div>",f=>{
       const metrics={};for(const k of ["views","retention_3s","completion_rate","likes","comments","favorites","shares","leads"]){metrics[k]=f[k]===""?null:Number(f[k])/(["retention_3s","completion_rate"].includes(k)?100:1);delete f[k];}
       return send("record_project_publish",{...f,observed_at:new Date(f.observed_at).toISOString(),metrics});
     });
   }
   if(action==="project-export-all")return download(JSON.stringify(p,null,2),`original-${p.id}-assets.json`,"application/json");
   const checklist=action.endsWith("checklist"),value=checklist?p.delivery.checklist:JSON.stringify(p.delivery,null,2);
   if(action.startsWith("project-copy-")){await navigator.clipboard.writeText(value);return toast("已复制交付内容");}
   if(action.startsWith("project-export-"))return download(value,`original-${p.id}-v${p.delivery.version}.${checklist?"txt":"json"}`,checklist?"text/plain":"application/json");
 }
 const normalizeProjectHash=()=>{if(location.hash.startsWith("#fusion?")){const id=new URLSearchParams(location.hash.split("?")[1]).get("project_id");if(id&&/^[a-f0-9]{32}$/.test(id))sessionStorage.setItem("open_original_project_id",id);location.replace("#fusion");}};
 window.addEventListener("hashchange",normalizeProjectHash);normalizeProjectHash();
 document.addEventListener("original-project-created",e=>{
   const id=e.detail?.project_id;
   // A hash change from another module is handled by render after its data loads.
   if(location.hash!=="#fusion"||S.page!=="localOps"||!document.querySelector(".original-view-switch")||!/^[a-f0-9]{32}$/.test(id||""))return;
   sessionStorage.removeItem("open_original_project_id");
   LocalOps.update({project_id:id,view:"projects",stage:"recipe"}).catch(err=>toast(err.message));
 });
 define(["motionRef","fusion"],render,act);
})();
