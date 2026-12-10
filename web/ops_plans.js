"use strict";
(()=>{
 const {define,button,pick,field,filters,pager,hint,dialog,post}=LocalOps;
 function render({data:d,query:q,key}){
   const edit=key==="editPlan";
   const list=d.items.map((r,i)=>`<article><h3>${esc(r.title)} · v${r.version}</h3>${when(r.created_at)} · ${link("原始来源",r.source_url)}
      · ${r.current?"当前版本":"脚本已变化 · 仅作历史参考"}
      <details><summary>查看逐镜清单</summary><pre>${esc(r.document)}</pre></details>
      ${button("导出文本","export",i)} ${button("复制清单","copy",i)}</article>`).join("");
   return [canWrite()&&d.scripts.length?button("生成方案","generate","","primary"):"",
    filters(field("脚本标题","q",q.q))+hint((edit?"导出剪映人工操作清单，不自动导入或代为剪辑。":"按脚本整理真人拍摄通告与逐镜动作，不自动开拍。")+
      "当前有 "+d.scripts.length+" 个已审核且实测合格的脚本可用。")+'<a href="#overview">查看生产队列与待审核脚本</a>'+
     panel("已保存的方案",(list||hint("尚无方案。请先完成试读与脚本审核。"))+pager(d))];
 }
 async function act({key,data:d},action,index){
   if(action==="generate")return dialog("选择已审核脚本",pick("标题与版本","index",Object.fromEntries(d.scripts.map((s,i)=>[i,s.title+" · v"+s.version]))),f=>{
     const s=d.scripts[f.index];return post(key,{action,script_id:s.id,version:s.version});
   },"生成并保存");
   const row=d.items[index];
   const contents=(row.current?"":"历史参考 · 原脚本状态已变更\n")+row.document;
   if(action==="copy"){await navigator.clipboard.writeText(contents);toast("清单已复制");return;}
   const a=document.createElement("a");
   a.href=URL.createObjectURL(new Blob([contents],{type:"text/plain;charset=utf-8"}));a.download=key+"-"+row.script_id+"-v"+row.version+".txt";a.click();
   setTimeout(()=>URL.revokeObjectURL(a.href),1000);
 }
 define(["editPlan","shootPlan"],render,act);
})();
