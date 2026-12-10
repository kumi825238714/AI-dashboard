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
   · ${when(r.observed_at)}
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
    panel("脚本库结构套用","<a href=\"#structureTemplates\">使用已有模板写脚本</a> · <a href=\"#scripts\">查看脚本与账号结构推荐</a>")+panel("融合方案",(docs||hint("尚未保存创作方案。如果旧选题的来源版本已变化，请在原创选题中基于最新热点生成选题，再准备自有场景。"))+pager(d))];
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
 const states={draft:"待写脚本",scripting:"脚本已出",review:"脚本已出",producing:"分镜就绪",published:"已发布",archived:"已归档"};
 const platforms={douyin:"抖音",xiaohongshu:"小红书",bilibili:"B站",weibo:"微博"};
 const modes={all:"全部交付",seedance:"Seedance",jianying:"剪映",live_action:"真人拍摄"};
 const genres=Object.fromEntries(["AI 知识科普","工具演示","教学口播","行业新闻","创意短片","剧情短片","课程宣传","品牌宣传","获客短视频"].map(x=>[x,x]));
 const continuityLabels={character:"人物",wardrobe:"服装",scene:"场景",lighting:"光线",motion_direction:"运动方向"};
 const stages={recipe:"① 四维参考",script:"② 原创脚本",board:"③ 分镜画面"};
 const stageHints={recipe:"选素材 · 一键配齐",script:"选开头 · 改台词 · 听语速",board:"看镜头 · 直接导出开拍/开剪"};
 const shotLabels={role:"这一段的作用",visual:"画面 / 录屏要求",action:"主体动作",narration:"口播台词",subtitle:"花字字幕",sound:"音效",transition:"转场",material_source:"素材 / 教具"};
 const area=(label,name,value="",attrs="")=>`<label>${esc(label)}<textarea name="${esc(name)}" rows="3" ${attrs}>${esc(value)}</textarea></label>`;
 const controls=html=>`<div class="original-actions">${html}</div>`;
 const engine=()=>localStorage.getItem("fusion_engine")==="local_rules"?"local_rules":"llm";
 const provider=()=>localStorage.getItem("fusion_provider")||"codex";
 const hookIndex=p=>Number(p.script?.hook_index??localStorage.getItem("fusion_hook_"+p.id)??0);
 const seconds=ms=>String(Math.round(Number(ms)/100)/10);
 const timecode=ms=>`${String(Math.floor(ms/60000)).padStart(2,"0")}:${String(Math.floor(ms/1000)%60).padStart(2,"0")}`;
 function hooks(p){
   if(!p.brief?.hook_variants)return "";
   const writable=canWrite()&&p.status!=="archived";
   return `<section class="fusion-hooks"><h3>点选一个最抓人的前 3 秒开头</h3>${p.brief.hook_variants.map((h,i)=>{
     const label=hookIndex(p)===i?"已选开头":"选用这个开头";
     return `<article class="${hookIndex(p)===i?"is-selected":""}">${writable?`<button type="button" class="fusion-hook-select" data-local="project-hook" data-key="${i}" aria-label="${label}" aria-pressed="${hookIndex(p)===i}">`:'<div class="fusion-hook-select">'}<strong>开头 ${"ABC"[i]}</strong><span class="ops-tag">${esc(h.style)}</span><span class="fusion-hook-line">${esc(h.opening_line)}</span>${writable?`<small>${label}</small></button>`:"</div>"}</article>`;
   }).join("")}</section>`;
 }
 function mediaView(p){
   const a=p.artifacts||{};
   return (artifactCurrent(p,a.animatic)?`<section class="fusion-player"><h3>有声动态样片</h3><video controls preload="metadata" playsinline src="${esc(a.animatic.url)}"></video>${a.animatic.renderer!=="coretext_chinese"?hint("当前样片使用简化字卡，可打开字幕轨查看中文。"):""}</section>`:"")+
     controls([a.jianying_bundle,a.hypit_bundle].filter(x=>artifactCurrent(p,x)).map(x=>`<a class="fusion-download" href="${esc(x.url)}" download>${esc(x===a.jianying_bundle?"再次下载剪映草稿包":"下载 Hypit 工程包")}</a>${x===a.jianying_bundle?hint("解压后按包内使用说明导入剪映，再替换自己的素材。"):""}`).join(""));
 }
 const artifactCurrent=(p,x)=>Boolean(p.storyboard?.current&&x&&x.script_version===p.script_version&&x.storyboard_version===p.storyboard.version);
 function scriptCards(p,writable){
   return `<div class="fusion-script-list">${p.script.shots.map((s,i)=>{
     const t=s.timing,over=t?.over_budget_ms>0;
     const timing=t?.measured?(over?`⚠️ 念不完（超时 ${seconds(t.over_budget_ms)} 秒）`:`✅ 实测 ${seconds(t.measured_ms)} 秒`):"待试听测语速";
     return `<article class="fusion-script-card ${over?"fusion-over-budget":""}"><header><strong>第 ${i+1} 段 · ${seconds(s.start_ms)}–${seconds(s.end_ms)} 秒（${esc(s.role)}）</strong><span class="ops-tag">${timing}</span>${writable?controls(button("AI 换句话","project-rewrite-custom",s.shot_id)+button("一键缩字","project-rewrite",s.shot_id)):""}</header><dl><dt>口播台词</dt><dd>${esc(s.narration||"（此段无口播）")}</dd><dt>屏幕花字</dt><dd>${esc(s.subtitle||"（无）")}</dd></dl></article>`;
   }).join("")}</div>`;
 }
 const currentNote=a=>a&&!a.current?hint("参考或台词已修改，重新生成后即可继续。"):"";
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
   const titles={hotspot:"🔥 热点参考（讲什么）",structure:"🧩 视频结构参考（怎么讲）",motion:"⚡ 动效参考（怎么动）",style:"🎨 视觉风格参考（长啥样）"};
   return `<div class="original-reference-grid">${["hotspot","structure","motion","style"].map(key=>{
     const r=p.references[key];
     return `<section class="original-slot original-slot-${key}"><div class="original-slot-heading"><h3>${titles[key]}</h3>${canWrite()&&p.status!=="archived"?button("更换","project-bind-slot",key):""}</div>${r?
       `<div class="original-slot-source">${link(r.title||"查看原视频",r.original_url)}</div>`+
       hint(names[r.platform]||r.platform)+
       quantBadges(key,r)+
       `<p class="original-slot-summary">${esc(r.advice||r.summary||"看看原作，从中挑一个适合自己的表达方法。")}</p>`:
       hint("还没选素材，点击更换或一键配齐。")}</section>`;
   }).join("")}</div>`;
 }
 function shotsView(shots){
   return LocalOps.shotTimeline(shots)+boardCards(shots);
 }
 function boardCards(shots=[],delivery){
   return `<div class="shot-cards">${shots.map((s,i)=>`<article class="shot-card"><header class="shot-card-head"><h3>镜头 ${i+1}（${timecode(s.start_ms)} – ${timecode(s.end_ms)}）· ${esc(s.role)}</h3><span class="ops-tag">${esc(s.transition||"直接切换")}</span>${delivery?button("复制本镜 AI 提示词","project-seedance-shot",i):""}</header><dl class="shot-card-facts"><div class="fusion-wide"><dt>画面怎么拍 / 录什么屏</dt><dd>${esc([s.visual,s.action].filter(Boolean).join("；"))}</dd></div><div class="shot-narration"><dt>对应口播台词</dt><dd>${esc(s.narration||"（此镜无口播）")}</dd></div><div><dt>屏幕花字</dt><dd>${esc(s.subtitle||"（无）")}</dd></div></dl></article>`).join("")}</div>`;
 }
 function versionDiff(history){
   if(history.length<2)return hint("保存新脚本后可逐镜对比历史版本。");
   const latest=history[0];
   return history.slice(1).map(old=>{
     const rows=[];
     for(const s of latest.shots){
       const before=old.shots.find(v=>v.shot_id===s.shot_id);
       for(const k of ["start_ms","end_ms",...Object.keys(shotLabels)])if(!before||before[k]!==s[k])rows.push(["第 "+(latest.shots.indexOf(s)+1)+" 镜",esc(shotLabels[k]||({start_ms:"开始秒数",end_ms:"结束秒数"}[k])),esc(before?(k.endsWith("_ms")?seconds(before[k]):before[k]):"新增镜头"),esc(k.endsWith("_ms")?seconds(s[k]):s[k])]);
     }
     for(const s of old.shots)if(!latest.shots.some(v=>v.shot_id===s.shot_id))rows.push([esc(s.shot_id),"镜头","原版本包含","已移除"]);
     return `<details><summary>v${old.version} → v${latest.version} · ${rows.length} 处变化</summary>${table(["镜头","字段","旧版本","当前版本"],rows,"内容相同，保存时间不同。")}${shotsView(old.shots)}</details>`;
   }).join("");
 }
 function publishCards(p){
   return p.history.publish.length?p.history.publish.map(r=>`<article class="fusion-publish-card"><h3>${link(platforms[r.platform]||"查看作品",r.url)}</h3>${hint("记录于 "+new Date(r.observed_at*1000).toLocaleString())}<dl>${Object.entries({views:"播放",likes:"点赞",comments:"评论",favorites:"收藏",shares:"分享",completion_rate:"完播率",retention_3s:"前 3 秒留存",leads:"线索"}).map(([k,label])=>`<div><dt>${label}</dt><dd>${r.metrics[k]==null?"未填写":k.endsWith("rate")||k==="retention_3s"?Math.round(r.metrics[k]*10000)/100+"%":esc(r.metrics[k])}</dd></div>`).join("")}</dl></article>`).join(""):hint("还没有登记发布数据。");
 }
 function stageBody(p,stage){
   const writable=canWrite()&&p.status!=="archived";
   if(stage==="recipe")return `<div class="fusion-step-intro">${hint("拼齐「讲什么、怎么讲、怎么动、长啥样」四个参考即可写稿，空着的框可一键自动填满。")}${writable?button("✨ 智能配齐空框","project-auto-fill"):""}</div>`+referenceCards(p)+
     (writable?`<footer class="fusion-step-footer">${button("下一步：AI 一键写脚本 →","project-step1-next","","primary")}</footer>`:"");
   if(stage==="script"){
     if(!p.script)return `<div class="fusion-stage-empty">${hint("参考选好了，让 AI 帮你把想法写成台词。")}${writable?button("✨ AI 一键生成脚本","project-step1-next","","primary"):""}</div>`;
     return currentNote(p.script)+hooks(p)+`<div class="fusion-section-heading"><h3>逐段口播</h3>${p.script.quality_check?`<span class="ops-tag">脚本质量评分 ${esc(p.script.quality_check.total)}/100</span>`:""}${writable?button("✏️ 修改台词","project-script-edit"):""}</div>`+
       (p.script.audio_url?`<section class="fusion-player" aria-label="语音试听"><audio controls preload="metadata" src="${esc(p.script.audio_url)}"></audio></section>`:"")+scriptCards(p,writable)+
       `<footer class="fusion-step-footer"><div class="original-actions">${writable?button("🔊 试听语音测语速","project-tts"):""}${button("📺 全屏提词器","project-teleprompter")}${button("📋 复制全部台词","project-copy-script")}${writable?button("重新写一版","project-regenerate"):""}</div>${writable?button("下一步：生成分镜 →","project-step2-next","","primary"):""}</footer>`;
   }
   if(!p.storyboard?.current)return `<div class="fusion-stage-empty">${hint("把当前台词变成一眼看懂的镜头。")}${writable?button("✨ 根据当前脚本生成分镜","project-step2-next","","primary"):""}${p.storyboard?currentNote(p.storyboard):""}</div>`;
   return `<section class="fusion-export-bar"><strong>${p.delivery?.current?"分镜已就绪":"分镜已保存"} · 真人拍导拍摄单，剪辑师剪导剪映包，AI 生成复制提示词</strong>${controls((writable?button("🎬 导出剪映草稿包","project-jianying","","primary"):"")+(writable||p.delivery?.current?button("🤖 复制 AI 视频提示词","project-seedance-copy")+button("📄 下载真人拍摄单","project-export-checklist"):"")+(writable?button("▶ 预览有声动态样片","project-animatic"):""))}</section>`+mediaView(p)+
     `<div class="fusion-section-heading"><h3>分镜画面</h3>${writable?button("✏️ 修改画面描述","project-board-edit"):""}</div>`+LocalOps.shotTimeline(p.storyboard.shots)+boardCards(p.storyboard.shots,p.delivery?.current?p.delivery:null);
 }
 function projectWorkspace(state){
   const {data:d,query:q}=state,p=d.project,stage=stages[q.stage]?q.stage:"recipe";
   const cards=d.projects.map(row=>`<article class="original-card ${p?.id===row.id?"is-selected":""}"><h3>${button(row.title,"project-open",row.id)}</h3>${hint(`${platforms[row.target_platform]} · ${row.duration_seconds}秒`)}<span class="original-status">${states[row.status]||"待写脚本"}</span></article>`).join("");
   const detail=p?`<section class="original-detail"><div id="fusion-progress-slot" class="fusion-progress-slot"></div><div class="original-detail-head"><div class="fusion-title-line"><h2>${esc(p.title)}</h2><details class="fusion-more-menu"><summary>⋯ 更多</summary><div>${canWrite()?button("修改项目信息","project-edit")+button("复制配方做下一条","project-clone")+button("登记发布数据","project-publish"):""}${button("历史版本记录","project-history")}${canWrite()?button(p.status==="archived"?"恢复项目":"归档项目","project-archive")+button("导出 Hypit 工程包","project-hypit"):""}</div></details></div>${hint(`${platforms[p.target_platform]} · ${p.duration_seconds} 秒`)}</div>
     <div class="original-tabs" role="tablist" aria-label="原创项目阶段">${Object.entries(stages).map(([k,v])=>`<button type="button" role="tab" aria-label="${v}" aria-selected="${k===stage}" data-local="project-stage" data-key="${k}"><strong>${v}</strong><small>${stageHints[k]}</small></button>`).join("")}</div>
     <div class="original-stage" role="tabpanel">${stageBody(p,stage)}</div></section>`:
     `<div class="original-empty"><h2>从一个想法，做出一条原创视频</h2><p>新建项目，选参考、写台词、看分镜。</p></div>`;
   return (!canWrite()?hint("当前工作台为只读模式。"): "")+
     `<div class="original-workspace"><aside class="original-projects" aria-label="我的原创项目"><h2>我的原创项目</h2>${cards||hint("还没有项目，先写下你的第一个想法。")}<a class="fusion-library-link" href="#structureTemplates">脚本库结构套用</a></aside>${detail}</div>`;
 }
 function render(state){
   if(state.key==="motionRef")return legacyRender(state);
   const pending=sessionStorage.getItem("open_original_project_id"),route=sessionStorage.getItem("fusion_pending_route");
   if(pending&&/^[a-f0-9]{32}$/.test(pending)||route){
     sessionStorage.removeItem("open_original_project_id");sessionStorage.removeItem("fusion_pending_route");
     const next={...(route?JSON.parse(route):state.query),...(pending?{project_id:pending}:{})};
     setTimeout(()=>LocalOps.update(next).catch(e=>toast(e.message)),0);
   }else if(state.query.view!=="quick"&&!state.query.project_id&&state.data.projects.length){
     setTimeout(()=>LocalOps.update({...state.query,project_id:state.data.projects[0].id}).catch(e=>toast(e.message)),0);
   }else if(state.query.stage==="delivery"){
     setTimeout(()=>LocalOps.update({...state.query,stage:"board"}).catch(e=>toast(e.message)),0);
   }else if(state.query.stage==="publish"&&state.data.project){
     setTimeout(()=>LocalOps.update({...state.query,stage:"board"}).then(()=>act(state,"project-publish")).catch(e=>toast(e.message)),0);
   }
   if(state.query.view==="quick")return legacyRender(state);
   return [(canWrite()?button("新建原创项目","project-new","","primary"):"")+button("⚙️ 设置","project-settings"),projectWorkspace(state)];
 }
 function specForm(d,p={},topic=true){
   return field("① 视频标题","title",p.title||"","required maxlength=160")+
     `<div class="original-form-grid">${pick("② 发布平台","target_platform",platforms,p.target_platform||"douyin")}${field("③ 目标时长（秒）","duration_seconds",p.duration_seconds||30,"type=number min=5 max=120 required")}</div>`+
     area("④ 这条视频想讲什么 / 怎么演示","idea",p.idea||"","required maxlength=1000")+
     pick("关联公司课程（可选）","course_id",options(d.courses||[],{"":"不关联课程"}),p.course_id||"")+
     `<details class="fusion-optional"><summary>更多可选设置（已填好默认值，可跳过）</summary>`+
     field("目标受众","target_audience",p.target_audience||"AI 技能学习者","required maxlength=160")+
     pick("内容体裁","content_genre",genres,p.content_genre||"教学口播")+
     field("业务目标","business_goal",p.business_goal||"知识分享","required maxlength=160")+
     pick("交付方式","delivery_mode",modes,p.delivery_mode||"all")+
     (topic?pick("关联热点选题","topic_id",options(d.topics,{"":"独立项目"}),p.topic_id||"")+selectors(d):"")+"</details>";
 }
 function collectRefs(f){
   const refs={};for(const [k] of boxes){if(f["ref_"+k])refs[k]=f["ref_"+k];delete f["ref_"+k];}return refs;
 }
 function shotForm(p,board=false){
   const shots=board?p.storyboard.shots:p.script.shots;
   const input=(s,i,k)=>area(shotLabels[k],`shot_${i}_${k}`,s[k]||"",`${["role","visual"].includes(k)?"required":""} ${board&&["role","narration","subtitle"].includes(k)?"readonly":""} maxlength=${["visual","narration"].includes(k)?3000:1000}`);
   return hint(board?"改好画面后保存，即可继续导出。台词请回到第二步修改。":`每段时间首尾相接，总长 ${p.duration_seconds} 秒。台词太长时可先一键缩字。`)+
     shots.map((s,i)=>`<fieldset class="original-shot-form"><legend>第 ${i+1} ${board?"镜":"段"}</legend>
       <div class="original-form-grid">${field("开始（秒）",`shot_${i}_start_seconds`,s.start_ms/1000,`type=number min=0 step=0.001 required ${board?"readonly":""}`)}${field("结束（秒）",`shot_${i}_end_seconds`,s.end_ms/1000,`type=number min=0.001 step=0.001 required ${board?"readonly":""}`)}</div>
       ${(board?["visual","action"]:["narration","subtitle"]).map(k=>input(s,i,k)).join("")}<details class="fusion-optional"><summary>更多镜头设置</summary>${Object.keys(shotLabels).filter(k=>!(board?["visual","action"]:["narration","subtitle"]).includes(k)).map(k=>input(s,i,k)).join("")}</details></fieldset>`).join("");
 }
 function readShots(f,shots){
   return shots.map((s,i)=>({shot_id:s.shot_id,start_ms:Math.round(Number(f[`shot_${i}_start_seconds`])*1000),end_ms:Math.round(Number(f[`shot_${i}_end_seconds`])*1000),
     ...Object.fromEntries(Object.keys(shotLabels).map(k=>[k,f[`shot_${i}_${k}`]]))}));
 }
 function download(value,name,type){
   const u=URL.createObjectURL(new Blob([value],{type})),a=document.createElement("a");a.href=u;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(u),1000);
 }
 function downloadArtifact(artifact){
   const a=document.createElement("a");a.href=artifact.url;a.download=artifact.name||"";document.body.append(a);a.click();a.remove();
 }
 function filmingChecklist(p){
   const lines=[p.title,`${platforms[p.target_platform]} · ${p.duration_seconds} 秒`,"","拍摄准备",...Object.entries(continuityLabels).map(([k,label])=>`${label}：${p.continuity[k]||"按现场准备"}`)];
   p.storyboard.shots.forEach((s,i)=>lines.push("",`镜头 ${i+1}（${timecode(s.start_ms)} – ${timecode(s.end_ms)}）· ${s.role}`,`画面：${s.visual}`,`动作：${s.action||"按画面完成演示"}`,`口播：${s.narration||"无"}`,`屏幕花字：${s.subtitle||"无"}`,`音效：${s.sound||"无"}；转场：${s.transition||"直接切换"}`,`准备素材 / 教具：${s.material_source||"自有素材"}`));
   return lines.join("\n");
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
 const workingProjects=new Set();
 async function act(state,action,id){
   if(!action.startsWith("project-"))return legacyAct(state,action,id);
   const {data:d,key}=state,q={...state.query},p=d.project;
   if(workingProjects.has(p?.id))return ProgressUI.focus();
   if(action==="project-settings"||action==="project-provider")return dialog("创作台设置",
     pick("编导模型","provider",{codex:"Codex gpt-6.2-astra · 本机免费",kimi:"Kimi · 按 API 用量计费",deepseek:"DeepSeek · 按 API 用量计费",openai:"OpenAI · 按 API 用量计费",local_rules:"经典本地规则 v1 · 免费"},engine()==="local_rules"?"local_rules":provider())+
     controls(button("管理公司课程库","project-courses")),f=>{
       localStorage.setItem("fusion_provider",f.provider);localStorage.setItem("fusion_engine",f.provider==="local_rules"?"local_rules":"llm");
       return LocalOps.update(q);
     });
   if(action==="project-courses")return courseDialog();
   if(action==="project-view")return LocalOps.update({view:id});
   if(action==="project-open")return LocalOps.update({...q,project_id:id,view:"projects"});
   if(action==="project-stage"&&!["board","delivery"].includes(id))return LocalOps.update({...q,stage:id});
   let current=p,fellBack=false,progressContext=null;
   const requestSpan=(command,fields)=>{
     if(["project-animatic","project-jianying","project-hypit"].includes(action)){
       if(command==="review_project_storyboard")return fields.decision==="approve"?[12,22,1,6]:[0,12,0,6];
       if(command==="build_project_delivery")return [22,35,2,6];
       return p.delivery?.current?undefined:[35,100,3,6];
     }
     return command==="ai_compose_project"?[0,48,0,6]:command==="ai_generate_script"?[48,100,3,6]:command==="review_project_storyboard"?(fields.decision==="approve"?[45,70,3,9]:[0,45,0,9]):command==="build_project_delivery"?[70,100,6,9]:undefined;
   };
   // Every chained mutation gets a fresh request ID and the revision returned by a new read.
   const send=(action,fields={})=>{const body={action,project_id:current?.id,revision:current?.revision,request_id:crypto.randomUUID(),...fields};return progressContext?progressContext.api("ops/"+key,"POST",body,requestSpan(action,fields)):post(key,body);};
   const mutate=async(action,fields={})=>{
     const result=await send(action,fields);
     current=(await api("ops/fusion?project_id="+encodeURIComponent(current.id))).project;
     if(result.fallback)fellBack=true;
     return result;
   };
   const paid=()=>engine()==="llm"&&["kimi","deepseek","openai"].includes(provider());
   const aiFields=()=>({engine:engine(),provider:provider(),hook_index:hookIndex(current),
     ...(paid()?{approved:true,budget_cap_usd:d.fusion_budget.reserve_usd_per_call}:{})});
   const run=async(task,stage=q.stage)=>{
     workingProjects.add(p.id);
     try{await ProgressUI.run({title:"原创项目 · "+(stages[stage]||"创作与导出"),target:"#fusion-progress-slot",task:async ctx=>{progressContext=ctx;return task();}});await LocalOps.update({...q,stage});if(fellBack)toast("已使用本地规则完成，可在设置中切换模型。");}
     catch(e){await LocalOps.update(q);throw e;}
     finally{progressContext=null;workingProjects.delete(p.id);}
   };
   const ensureDelivery=async()=>{
     if(current.delivery?.current)return true;
     if(!canWrite()||current.status==="archived")throw Error("当前项目只能查看，请先恢复项目或使用可编辑账号。");
     if(!current.script?.current)throw Error("请先在第二步生成当前参考的脚本。");
     if(!current.storyboard?.current||current.storyboard.status==="rejected"){

       await mutate("review_project_storyboard",{decision:"build",script_version:current.script_version,storyboard_version:current.storyboard?.version||0});
     }
     if(current.storyboard.status==="pending"&&admin())await mutate("review_project_storyboard",{
       decision:"approve",note:"创作台确认分镜",script_version:current.script_version,storyboard_version:current.storyboard.version});
     if(current.storyboard.status!=="approved")return false;
     await mutate("build_project_delivery",{engine:engine()});
     return true;
   };
   const requireDelivery=async()=>{if(!await ensureDelivery())throw Error("分镜已保存；当前账号没有导出权限，请使用本机管理员账号继续。");};
   const generate=force=>run(async()=>{
     if(force||!current.brief?.current){

       await mutate("ai_compose_project",aiFields());
     }

     await mutate("ai_generate_script",{...aiFields(),base_version:current.script_version});
   },"script");
   if(action==="project-new"||action==="project-derive"){
     const base=action==="project-derive"?{topic_id:p.topic_id}:{};
     return dialog("新建原创项目",specForm(d,base),async f=>{
       const references=collectRefs(f),topic=d.topics.find(t=>t.id===f.topic_id);
       const r=await send("create_project",{...f,references,event_id:topic?.event_id||(action==="project-derive"?p.event_id:null)});
       await LocalOps.update({...q,project_id:r.id,status:"",stage:"recipe"});
     },"创建项目");
   }
   if(!p)throw Error("请先打开项目");
   if(action==="project-stage")return p.storyboard?.current&&!p.delivery?.current&&admin()&&p.status!=="archived"?
     run(()=>ensureDelivery(),"board"):LocalOps.update({...q,stage:"board"});
   if(action==="project-step1-next"||action==="project-regenerate"||action==="project-script-generate"||action==="project-compose"){
     const force=action==="project-regenerate",calls=force||!p.brief?.current?2:1;
     return paid()?dialog("确认本次编导费用",hint(`使用 ${provider()}，本次最多调用 ${calls} 次，合计预留 $${Math.round(d.fusion_budget.reserve_usd_per_call*calls*10000)/10000}。确认后自动写好脚本。`),()=>generate(force),"确认费用并写脚本"):generate(force);
   }
   if(action==="project-step2-next"||action==="project-board-build"||action==="project-delivery")return run(async()=>{
     if(!await ensureDelivery())toast("分镜已保存；当前账号没有导出权限。");
   },"board");
   if(action==="project-teleprompter")return teleprompter(p);
   if(action==="project-copy-script"){
     await navigator.clipboard.writeText(p.script.shots.map((s,i)=>`第 ${i+1} 段\n口播：${s.narration||"无"}\n花字：${s.subtitle||"无"}`).join("\n\n"));
     return toast("已复制全部台词和花字");
   }
   if(action==="project-auto-fill")return run(async()=>{
     const missingSlots=boxes.map(([k])=>k).filter(k=>!p.references[k]);
     if(!missingSlots.length)return toast("四个参考框均已绑定，无需补齐");
     const result=await progressContext.api("references/auto-fill","POST",{project_id:p.id,slots:missingSlots,duration_seconds:p.duration_seconds,
       ...(p.references.hotspot?.content_id?{content_id:p.references.hotspot.content_id,snapshot_id:p.references.hotspot.snapshot_id}:{})});
     const refs=result.box_ids||result.references;
     if(!refs||typeof refs!=="object"||Array.isArray(refs))throw Error("暂时没有找到合适的参考，请手动选择。");
     const missing=Object.fromEntries(Object.entries(refs).filter(([k])=>boxes.some(([box])=>box===k)&&!p.references[k]));
     if(!Object.keys(missing).length)return toast("暂时没有找到新的参考，已选素材保持不变。");
     await mutate("bind_references",{references:missing});
   });
   if(action==="project-hook")return run(async()=>{
     if(current.script)await mutate("switch_hook_variant",{hook_index:Number(id),engine:engine()});
     localStorage.setItem("fusion_hook_"+p.id,String(id));
   });
   if(action==="project-tts")return run(async()=>{await mutate("measure_project_tts",{engine:engine()});});
   if(["project-animatic","project-jianying","project-hypit"].includes(action))return run(async()=>{
     await requireDelivery();
     const kind={"project-animatic":"animatic","project-jianying":"jianying_bundle","project-hypit":"hypit_bundle"}[action];
     if(!artifactCurrent(current,current.artifacts?.[kind])){

       await mutate({"project-animatic":"render_project_animatic","project-jianying":"export_jianying_bundle","project-hypit":"export_hypit_bundle"}[action],{engine:engine()});
     }
     if(action!=="project-animatic")downloadArtifact(current.artifacts[kind]);
   },"board");
   if(action==="project-rewrite"||action==="project-rewrite-custom"){
     const rewrite=f=>run(async()=>{await mutate("ai_rewrite_shot",{...aiFields(),mode:"tighten",...f,shot_id:id});});
     if(action==="project-rewrite"&&!paid())return rewrite({});
     return dialog(action==="project-rewrite"?"一键缩字":"AI 换句话",
       (paid()?hint(`本次使用 ${provider()}，预留 $${d.fusion_budget.reserve_usd_per_call}。`):"")+
       (action==="project-rewrite"?hint("缩短台词，让语速更自然。"):pick("修改方向","mode",{tighten:"缩短台词",punchier:"说得更有吸引力",visual:"演示得更清楚"})+area("希望怎么改（可选）","instruction","","maxlength=1000")),rewrite,"生成");
   }
   if(action==="project-seedance-copy"||action==="project-seedance-shot")return run(async()=>{
     await requireDelivery();
     const v=current.delivery.seedance,selected=action==="project-seedance-shot"?[v.shot_prompts[Number(id)]]:(v.segments?.length?v.segments:v.shot_prompts);
     await navigator.clipboard.writeText(selected.map(x=>x.prompt).join("\n\n---\n\n"));
     toast("已复制 AI 视频提示词，可直接粘贴到即梦 Seedance");
   });
   if(action==="project-export-checklist")return run(async()=>{
     await requireDelivery();download(filmingChecklist(current),`${current.title}-真人拍摄单.txt`,"text/plain;charset=utf-8");
   });
   if(action==="project-edit")return dialog("修改项目信息",specForm(d,p,false),f=>run(()=>mutate("update_project",f)));
   if(action==="project-clone")return dialog("复制配方做下一条",hint("沿用结构、动效和风格参考，为下一条视频写个新想法。")+
     field("视频标题","title",p.title+" · 下一条","required maxlength=160")+area("这条视频想讲什么","idea","","required maxlength=1000")+
     pick("关联热点选题","topic_id",options(d.topics,{"":"不关联选题"}))+pick("热点参考","ref_hotspot",options(d.boxes.hotspot,{"":"不选热点参考"})),async f=>{
       const topic=d.topics.find(t=>t.id===f.topic_id),references=collectRefs(f);
       const r=await send("clone_recipe",{...f,references,event_id:topic?.event_id||null});await LocalOps.update({...q,project_id:r.id,stage:"recipe",status:""});
     },"创建下一条");
   if(action==="project-bind-slot"||action==="project-bind"){
     const slots=action==="project-bind-slot"?boxes.filter(([box])=>box===id):boxes;
     return dialog("更换参考素材",slots.map(([box,label])=>pick(label,"ref_"+box,options(d.boxes[box],{"":"保持当前选择","__clear__":"暂不选素材"}))).join(""),f=>run(async()=>{
       const references=collectRefs(f),clear_references=Object.keys(references).filter(k=>references[k]==="__clear__");
       for(const k of clear_references)delete references[k];
       if(Object.keys(references).length||clear_references.length)await mutate("bind_references",{references,clear_references});
     }));
   }
   if(action==="project-script-edit")return dialog("修改台词",shotForm(p),f=>run(()=>mutate("save_project_script",{base_version:p.script_version,shots:readShots(f,p.script.shots)})));
   if(action==="project-board-edit")return dialog("修改画面描述",shotForm(p,true),f=>run(async()=>{
     await mutate("review_project_storyboard",{decision:"save",script_version:p.script_version,storyboard_version:p.storyboard.version,shots:readShots(f,p.storyboard.shots)});
     if(!await ensureDelivery())toast("画面已保存；当前账号没有导出权限。");
   },"board"));
   if(action==="project-history")return modal("历史版本记录",`<div class="local-form">${hint("每次修改都会保留原稿，可展开查看。")}${versionDiff(p.history.script)}<h3>发布表现</h3>${publishCards(p)}</div>`);
   if(action==="project-archive")return dialog(p.status==="archived"?"恢复项目":"归档项目",hint("台词、分镜和历史记录都会保留。"),()=>run(()=>mutate("update_project",{status:p.status==="archived"?"draft":"archived"})));
   if(action==="project-publish"){
     const approved=p.history.script.filter(s=>p.history.storyboard.some(b=>b.script_version===s.version&&b.status==="approved"));
     if(!canWrite()||!approved.length)return modal("发布表现",publishCards(p)+(!approved.length?hint("先生成分镜，发布视频后就能在这里记录表现。"):""));
     return dialog("登记发布数据",publishCards(p)+pick("发布的脚本","script_version",Object.fromEntries(approved.map(s=>[s.version,`第 ${s.version} 版 · ${platforms[s.target_platform]}`])))+
       field("作品链接","url","","type=url required")+field("数据记录时间","observed_at",new Date(Date.now()-60000-new Date().getTimezoneOffset()*60000).toISOString().slice(0,16),"type=datetime-local required")+
       area("数据从哪里看到","provenance","","required maxlength=1000")+`<div class="original-form-grid">`+
       Object.entries({views:"播放",retention_3s:"前 3 秒留存率 %",completion_rate:"完播率 %",likes:"点赞",comments:"评论",favorites:"收藏",shares:"分享",leads:"线索"}).map(([k,label])=>field(label,k,"",`type=number min=0 ${["retention_3s","completion_rate"].includes(k)?"max=100 step=0.01":"step=1"}`)).join("")+"</div>",f=>run(()=>{
       const metrics={};for(const k of ["views","retention_3s","completion_rate","likes","comments","favorites","shares","leads"]){metrics[k]=f[k]===""?null:Number(f[k])/(["retention_3s","completion_rate"].includes(k)?100:1);delete f[k];}
       return mutate("record_project_publish",{...f,observed_at:new Date(f.observed_at).toISOString(),metrics});
     }));
   }
 }
 const normalizeProjectHash=()=>{if(location.hash.startsWith("#fusion?")){
   const params=new URLSearchParams(location.hash.split("?")[1]),route={view:"projects",stage:"recipe"},id=params.get("project_id");
   if(id&&/^[a-f0-9]{32}$/.test(id))route.project_id=id;
   if(params.get("view")==="quick")route.view="quick";
   const stage=params.get("stage");if(stages[stage]||stage==="publish"||stage==="delivery")route.stage=stage==="delivery"?"board":stage;
   sessionStorage.setItem("fusion_pending_route",JSON.stringify(route));location.replace("#fusion");
 }};
 window.addEventListener("hashchange",normalizeProjectHash);normalizeProjectHash();
 document.addEventListener("original-project-created",e=>{
   const id=e.detail?.project_id;
   // A hash change from another module is handled by render after its data loads.
   if(location.hash!=="#fusion"||S.page!=="localOps"||!document.querySelector(".original-workspace")||!/^[a-f0-9]{32}$/.test(id||""))return;
   sessionStorage.removeItem("open_original_project_id");
   LocalOps.update({project_id:id,view:"projects",stage:"recipe"}).catch(err=>toast(err.message));
 });
 define(["motionRef","fusion"],render,act);
})();
