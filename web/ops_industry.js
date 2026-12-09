"use strict";
(()=>{
 const {define,button,field,pick,filters,hint,pager,dialog,post}=LocalOps;
 function render({query:q,data:d}){
   const categories=Object.fromEntries(Object.entries(d.counts).map(([k,v])=>[k,k+" · "+v]));
   const bar=filters(pick("行业","industry",{"":"全部行业",...categories},q.industry)+
     pick("平台","platform",{"":"全部平台",...names},q.platform)+field("标题、摘要或标签","q",q.q));
   const rules=admin()?'<details><summary>管理行业规则</summary>'+table(["行业","命中词","操作"],
     Object.entries(d.rules).map(([k,v])=>[esc(k),esc(v.join("、")),button("编辑","edit",k)+button("恢复默认或移除","resetRule",k)]))+'</details>':"";
   const rows=table(["原始内容","平台","行业与匹配依据","最后采集"],d.items.map(r=>[
     btn(r.title||"查看记录","item",r.id,"link")+" "+link("原文",r.original_url),esc(names[r.platform]||r.platform),
     Object.entries(r.matches).map(([k,v])=>"<b>"+esc(k)+"</b> "+esc(v.join("、"))).join("<br>"),when(r.last_seen)
   ]),"未匹配内容，可重置筛选或调整规则。");
   return [admin()?button("新增行业","add","","primary"):"",bar+hint("基于本地已采集的标题、摘要和标签匹配。内容可同时属于多个行业，列表按来源去重。行业规则不改变教培分类。")+rules+panel("行业内容",rows+pager(d))];
 }
 function act({key,data,query},action,id){
   if(action==="resetRule")return dialog("重置行业规则",hint("恢复「"+id+"」的内置规则。如为自定义行业将移除该规则，不删除来源。"),async()=>{
     await post(key,{action:"reset",name:id});delete query.industry;
   },"确认重置");
   dialog(id?"编辑行业规则":"新增行业",field("行业名称","name",id,id?"readonly":"required maxlength=30")+
     field("关键词，用逗号分隔","words",(data.rules[id]||[]).join("、"),"required"),
     f=>post(key,{name:f.name,action:"save",words:f.words.split(/[、,，]/).map(s=>s.trim()).filter(Boolean)}));
 }
 define(["industries"],render,act);
})();
