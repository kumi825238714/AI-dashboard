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
 function render({key,data:d,query:q}){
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
 function act({key,data:d},action,id){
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
 define(["motionRef","fusion"],render,act);
})();
