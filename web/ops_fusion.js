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
 const currentNote=a=>a&&!a.current?hint("配方或脚本已有新版本，此产物仅作历史追溯，请重新生成和审核。"):"";
 function referenceCards(p){
   return `<div class="original-reference-grid">${boxes.map(([key,label,path])=>{
     const r=p.references[key];
     return `<section class="original-slot original-slot-${key}"><div class="original-slot-heading"><span class="original-dimension">${String(boxes.findIndex(b=>b[0]===key)+1).padStart(2,"0")}</span><h3>${label}</h3></div>${r?
       `<div class="original-slot-tags"><span class="ops-tag">冻结快照</span><span class="ops-tag">${esc(r.clip_start_sec??"—")}–${esc(r.clip_end_sec??"—")} 秒</span></div>`+
       `<div class="original-slot-source">${link(r.title||"查看原视频",r.original_url)}</div>`+
       hint(`${names[r.platform]||r.platform} · ${status(r)} · ${r.carrier_type||"载体未标注"}`)+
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
   if(stage==="recipe")return controls(writable?button("配置四维参考","project-bind")+button("手动刷新参考快照","project-refresh-refs")+button("编辑人物场景一致性","project-continuity")+button("生成融合方案","project-compose","","primary"):"")+
     hint(`配方冻结 v${p.recipe_version} · 公共参考条目更新或删除不会改写本项目。`)+referenceCards(p)+
     `<details><summary>人物 / 服装 / 场景 / 光线 / 运动方向</summary>${json(p.continuity)}</details>`+
     (p.brief?currentNote(p.brief)+`<article><h3>融合方案 v${p.brief.version}</h3><p>${esc(p.brief.brief)}</p>`+
       hint("本地规则初稿，未调用生成模型。请完善原创细节并核验来源。")+
       `<details><summary>热点公开事实 / 待核对来源</summary>${json(p.brief.public_facts)}</details>`+
       `<details><summary>借鉴的结构、动效与视觉手法</summary>${json(p.brief.borrowed_techniques)}</details>`+
       `<details><summary>本团队原创演示设计</summary>${json(p.brief.original_design)}</details></article>`:hint("完成定位和参考拼装后生成融合方案。"));
   if(stage==="script")return controls(writable?button(p.script?"按当前方案生成新版本":"一键生成初始逐镜脚本","project-script-generate")+(p.script?button("逐镜手工编辑","project-script-edit","","primary"):""):"")+
     (p.script?currentNote(p.script)+hint(`当前脚本 v${p.script.version} · 配方 v${p.script.recipe_version} · ${p.script.duration_seconds} 秒`)+shotsView(p.script.shots)+
       `<section class="original-history"><h3>完整历史与版本对比</h3>${versionDiff(p.history.script)}</section>`:hint("先生成融合方案，再保存项目独立脚本。"));
   if(stage==="board")return controls(writable?button("从当前脚本建立分镜","project-board-build")+(p.storyboard?button("修订画面与动作","project-board-edit"):"")+
     (admin()&&p.storyboard?.current&&p.storyboard.status==="pending"?button("审核通过","project-approve","","primary")+button("退回修改","project-reject"):""):"")+
     hint("分镜与脚本冻结版本绑定。管理员审核通过后才能生成下游交付包；修订后重新审核。")+
     (p.storyboard?currentNote(p.storyboard)+hint(`分镜 v${p.storyboard.version} · 脚本 v${p.storyboard.script_version} · ${{pending:"待审核",approved:"审核通过",rejected:"已退回"}[p.storyboard.status]} · ${p.storyboard.review_note||"尚无审核说明"}`)+shotsView(p.storyboard.shots)+
       `<details><summary>分镜审核历史</summary>${json(p.history.storyboard.map(b=>({version:b.version,script_version:b.script_version,status:b.status,review_note:b.review_note,reviewer:b.reviewer})))}</details>`:hint("尚未建立分镜。"));
   if(stage==="delivery")return controls((writable?button("生成三类交付包","project-delivery","","primary"):"")+(p.delivery?button("复制 JSON","project-copy-json")+button("导出 JSON","project-export-json")+button("复制清单","project-copy-checklist")+button("导出清单","project-export-checklist"):""))+
     (p.delivery?currentNote(p.delivery)+hint(`交付包 v${p.delivery.version} · 脚本 v${p.delivery.script_version} · 分镜 v${p.delivery.storyboard_version}`)+
       `<details open><summary>Seedance 导演提示词草案</summary>${hint(p.delivery.seedance.note)}${json(p.delivery.seedance)}</details>`+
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
     <div class="original-stage" role="tabpanel">${stageBody(p,stage)}</div></section>`:
     `<div class="original-empty"><h2>每条视频，一个独立项目</h2><p>同一热点可同时尝试不同受众、时长和创作方式。选择项目查看配方、脚本、分镜、交付与发布回执。</p></div>`;
   return (!canWrite()?hint("当前为「只读查看」角色，新建和编辑按钮已隐藏。请点击右上角「切换角色」并选择本机 data/access.json（内容运营或管理员）登录。"): "")+
     filters(pick("项目状态","status",{"":"全部状态",...states},q.status||""))+
     `<div class="original-workspace"><aside class="original-projects" aria-label="原创项目看板"><h2>原创视频项目 · ${filtered.length}</h2>${cards||hint("还没有匹配的项目。新建项目，或从四维参考框开始。")}</aside>${detail}</div>`+
     panel("脚本库结构套用",'<a href="#structureTemplates">从冻结母版生成热点原创脚本</a> · <a href="#scripts">查看脚本与账号结构推荐</a>');
 }
 function render(state){
   if(state.key==="motionRef")return legacyRender(state);
   const quick=state.query.view==="quick";
   const switcher=`<div class="original-view-switch" aria-label="融合工作区视图">${button("原创视频项目工作区","project-view","projects",quick?"":"primary")}${button("快捷选题融合方案","project-view","quick",quick?"primary":"")}</div>`;
   if(quick){const [actions,body]=legacyRender(state);return [actions,switcher+body];}
   return [canWrite()?button("新建原创视频项目","project-new","","primary"):"",switcher+projectWorkspace(state)];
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
 async function act(state,action,id){
   if(!action.startsWith("project-"))return legacyAct(state,action,id);
   const {data:d,query:q,key}=state,p=d.project;
   if(action==="project-view")return LocalOps.update({view:id});
   if(action==="project-open")return LocalOps.update({...q,project_id:id,view:"projects"});
   if(action==="project-stage")return LocalOps.update({...q,stage:id});
   const requestId=crypto.randomUUID();
   const send=(action,fields={})=>post(key,{action,project_id:p?.id,revision:p?.revision,request_id:requestId,...fields});
   if(action==="project-new"||action==="project-derive"){
     const base=action==="project-derive"?{topic_id:p.topic_id}:{};
     return dialog("新建独立原创视频项目",specForm(d,base)+selectors(d),async f=>{
       const references=collectRefs(f),topic=d.topics.find(t=>t.id===f.topic_id);
       const r=await send("create_project",{...f,references,event_id:topic?.event_id||(action==="project-derive"?p.event_id:null)});
       await LocalOps.update({...q,project_id:r.id,status:"",stage:"recipe"});
     });
   }
   if(!p)throw Error("请先打开项目");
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
   if(action==="project-compose")return dialog("生成当前配方融合方案",hint("使用项目冻结来源与原创场景生成本地规则初稿；重复生成相同配方会复用已有方案。"),()=>send("compose_project"));
   if(action==="project-script-generate")return dialog("生成逐镜脚本新版本",hint("按当前配方建立可编辑初稿，旧脚本与审核历史完整保留。"),()=>send("save_project_script",{base_version:p.script_version}));
   if(action==="project-script-edit")return dialog("逐镜编辑并冻结新版本",shotForm(p),f=>send("save_project_script",{base_version:p.script_version,shots:readShots(f,p.script.shots)}));
   if(action==="project-board-build")return dialog("建立项目分镜",hint("将当前脚本冻结为待审核分镜。"),()=>send("review_project_storyboard",{decision:"build",script_version:p.script_version,storyboard_version:p.storyboard?.version||0}));
   if(action==="project-board-edit")return dialog("修订项目分镜",shotForm(p,true),f=>send("review_project_storyboard",{decision:"save",script_version:p.script_version,storyboard_version:p.storyboard.version,shots:readShots(f,p.storyboard.shots)}));
   if(action==="project-approve"||action==="project-reject")return dialog(action==="project-approve"?"管理员审核通过":"管理员退回修改",area("审核说明","note","","required maxlength=1000"),f=>send("review_project_storyboard",{...f,decision:action==="project-approve"?"approve":"reject",script_version:p.script_version,storyboard_version:p.storyboard.version}));
   if(action==="project-delivery")return dialog("生成下游交付包",hint("从管理员审核通过的当前分镜生成 Seedance 草案、剪映执行单和真人拍摄通告单。"),()=>send("build_project_delivery"));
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
 define(["motionRef","fusion"],render,act);
})();
