"use strict";
window.LocalOps=(()=>{
  const pages=new Map();
  let current,seq=0;
  const legacyLibraries=new Set();
  const path=key=>"ops/"+key;
  const button=(title,action,id="",cls="")=>`<button type="button" class="${cls}" data-local="${action}" data-key="${esc(id)}">${esc(title)}</button>`;
  const field=(title,name,value="",attrs="")=>`<label>${esc(title)}<input name="${name}" value="${esc(value)}" ${attrs}></label>`;
  const pick=(title,name,choices,value)=>`<label>${esc(title)}<select name="${name}">${Object.entries(choices).map(([key,text])=>`<option value="${esc(key)}" ${key===value?"selected":""}>${esc(text)}</option>`).join("")}</select></label>`;
  const hint=text=>`<p class="local-hint">${esc(text)}</p>`;
  const filters=body=>`<form id="local-filter" class="local-fields">${body}<button class="primary" type="submit">筛选</button>${button("重置","reset")}</form>`;
  const stats=rows=>`<div class="local-stats">${rows.map(([label,value])=>`<div><span>${esc(label)}</span><strong>${esc(value??"—")}</strong></div>`).join("")}</div>`;
  const pager=({page,pages,total})=>`<div class="local-pager">共 ${total} 条 ${page>1?button("上一页","page",page-1):""} 第 ${page} / ${pages||1} 页 ${page<pages?button("下一页","page",page+1):""}</div>`;
  const post=(key,data)=>api(path(key),"POST",data);
  function dialog(title,body,save,submit="保存"){
    modal(title,form('<div class="local-form">'+body+'</div>',submit));
    bindForm(f=>save(Object.fromEntries(new FormData(f)),f));
  }
  async function show(key,title){
    if(legacyLibraries.has(key)){
      S.page=key==="retrospective"?"retrospective":"scripts";
      return Production14.section(S.page);
    }
    const ticket=++seq,root=$("#workspace");
    if(!current||current.key!==key||current.role!==S.overview.role||!root.querySelector(".local-page")){
      current={key,title,query:{},role:S.overview.role};
      root.innerHTML=hint("正在读取本地记录…");
    }
    const state=current;
    try{
      const library=window.ScriptLibrary?.pages.includes(key);
      const data=await api(path(library?"scriptLibrary":key)+"?"+new URLSearchParams(library?{...state.query,view:key}:state.query));
      if(library&&!data.taxonomy){
        legacyLibraries.add(key);
        S.page=key==="retrospective"?"retrospective":"scripts";
        return Production14.section(S.page);
      }
      if(ticket!==seq||S.page!=="localOps"||location.hash!=="#"+key)return;
      state.data=data;
      const [actions,body]=pages.get(key).render(state);
      root.innerHTML='<div class="local-page">'+intro(title,actions||"")+body+'</div>';
      if(library&&key!=="scriptHistory")Studio1820.bindEntry("scripts",data.production,Production14.open);
      await window.ReferenceShelves?.render(root.firstElementChild,key);
    }catch(e){
      if(ticket===seq&&S.page==="localOps")root.innerHTML=intro(title)+`<p role="alert" class="error">读取失败 · ${esc(e.message)}</p>`+button("重试","refresh");
    }
  }
  function update(query){
    current.query=query;
    return show(current.key,current.title);
  }
  document.addEventListener("submit",e=>{
    if(e.target.id!=="local-filter")return;
    e.preventDefault();update(Object.fromEntries(new FormData(e.target)));
  });
  document.addEventListener("click",async e=>{
    const b=e.target.closest("[data-local]");
    if(!b||b.disabled||S.page!=="localOps"||!current)return;
    const {local:action,key:id}=b.dataset;
    b.disabled=true;
    try{
      if(action==="page")await update({...current.query,page:id});
      else if(action==="reset")await update({});
      else if(action==="refresh")await update(current.query);
      else await pages.get(current.key).act(current,action,id);
    }catch(err){toast(err.message);}
    finally{b.disabled=false;}
  });
  function editing(){
    return S.page==="localOps"&&!!document.querySelector(".local-page details[open], #local-filter[data-dirty]");
  }
  document.addEventListener("input",e=>{if(e.target.form?.id==="local-filter")e.target.form.dataset.dirty="1";});
  function define(keys,render,act){for(const key of keys)pages.set(key,{render,act});}
  async function openObservation(key,id){
    if(!canWrite()||!id||!["voiceAnalysis","musicAnalysis"].includes(key))return;
    await action("nav",key);
    if(!canWrite()||S.page!=="localOps"||location.hash!=="#"+key||current?.key!==key||
       !current.data||!document.querySelector("#workspace .local-page")||$("#modal").open)return;
    return pages.get(key).act(current,key==="voiceAnalysis"?"annotate":"add",id);
  }
  return {define,show,editing,update,openObservation,button,field,pick,hint,filters,stats,pager,dialog,post,legacy:key=>legacyLibraries.has(key)};
})();
