"use strict";
(()=>{
 const {define,button,field,pick,filters,hint,pager,dialog,post}=LocalOps;
 const options=(rows,empty)=>({...empty,...Object.fromEntries(rows.map(r=>[r.id,r.title]))});
 function render({key,data:d,query:q}){
   if(key==="motionRef")return ['<a href="#motion">前往动效分析</a>',filters(field("参考视频","q",q.q))+
     panel("原创动效参考",table(["来源","观测范围","最大帧差 · 灰阶","原创应用"],d.items.map(r=>[
        link(r.title,r.url),esc(r.scope),r.value+(r.ms==null?"":" · "+r.ms/1000+" 秒"),esc(r.tip)
     ]),"请先在动效分析中测量有授权的画面。")+pager(d))+'<a href="#fusion">结合选题制作方案</a>'];
   const docs=d.items.map((r,i)=>`<article><h3>${esc(r.title)} · v${r.version}</h3>
     ${link("选题来源",r.url)} · ${when(r.created_at)} ${r.report?link(r.report.basis,r.report.url):""} ${r.motion?link("动效来源",r.motion.url):""}
     <p>${esc(r.brief)}</p>${r.applied_version?"已写入选题 v"+r.applied_version:canWrite()?button("应用到选题","apply",i):""}
     <button data-prod-open="${esc(r.event_id)}" data-stage="topics" data-item="${esc(r.topic_id)}">查看选题</button>
   </article>`).join("");
   return [canWrite()&&d.topics.length?button("融合选题","compose","","primary"):"",
    hint("当前使用本地规则，结合教培知识点、自有场景、结构规律与可选动效，不调用生成模型。方案保留来源，应用后选题需重新确认。")+
    '<a href="#topicAgent">管理原创选题（当前可用 '+d.topics.length+' 条）</a>'+
    panel("融合方案",(docs||hint("尚未保存创作方案。如果旧选题的来源版本已变化，请在原创选题中基于最新热点生成选题，再准备自有场景。"))+pager(d))];
 }
 function act({key,data:d},action,id){
   if(action==="apply")return dialog("确认应用到选题",hint("将创作方案保存为新的原创表达，原版保留，已有关联脚本不自动重做。")+hint(d.items[id].brief),
     ()=>post(key,{action,id:d.items[id].id}),"确认应用");
   dialog("融合选题与原创素材",pick("选题","topic_id",options(d.topics))+field("自己的演示场景","idea","","required maxlength=130")+
     pick("结构参考","report_id",options(d.reports,{"":"通用教学结构"}))+
     pick("动效参考","motion_id",options(d.samples,{"":"不使用动效参考"})),f=>{
       const topic=d.topics.find(t=>t.id===f.topic_id);
       return post(key,{action,...f,event_id:topic.event_id,version:topic.version});
     },"生成并保存方案");
 }
 define(["motionRef","fusion"],render,act);
})();
