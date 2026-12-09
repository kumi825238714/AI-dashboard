"use strict";
(()=>{
 const {define,button,field,pick,filters,hint,pager,post,update}=LocalOps;
 function render({data:d,query:q}){
   const bar=filters(pick("查看范围","scope",{starred:"已收藏",all:"全部脚本版本"},q.scope)+field("脚本正文","q",q.q));
   const list=table(["脚本内容","版本","秒","保存时间","收藏时间","来源",...(canWrite()?["操作"]:[])],d.items.map((r,i)=>[
     '<details><summary>'+esc(r.text?.slice(0,42)||r.id)+'</summary><pre>'+esc(r.text??"无正文")+'</pre></details>'+(window.ReferenceShelves?.button({script_id:r.id,script_version:r.version,title:r.text?.slice(0,80),duration_seconds:r.duration_seconds})||""),
     "v"+r.version,r.duration_seconds??"—",when(r.saved_at),when(r.starred_at),link("原文",r.source_url),
     ...(canWrite()?[button(r.starred_at?"取消收藏":"收藏此版",r.starred_at?"unstar":"star",i)]:[])
   ]),q.scope==="all"?"尚无匹配的已保存脚本。":"收藏夹暂无匹配记录，切换至「全部脚本版本」可添加。");
   return ['<a href="#originalScripts">前往原创脚本</a>',bar+hint("工作区共享收藏。每一版独立保存，取消收藏不会删除脚本。")+panel("脚本版本",list+pager(d))];
 }
 async function act({key,data,query},action,index){
   const {id,version}=data.items[Number(index)];
   await post(key,{action,id,version});
   if(location.hash==="#"+key)await update(query);
 }
 define(["scriptFavorites"],render,act);
})();
