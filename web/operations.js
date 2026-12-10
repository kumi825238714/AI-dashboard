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
  const shotSeconds=ms=>Number.isFinite(ms)?String(Math.round(ms)/1000):"—";
  function shotTimeline(shots=[]){
    // Position from actual timestamps, preserving gaps and unequal shot durations.
    // SVG geometry attributes also work under the app's strict style-src CSP.
    const valid=shots.map((shot,index)=>({shot,index})).filter(({shot:s})=>
      Number.isFinite(s.start_ms)&&Number.isFinite(s.end_ms)&&s.start_ms>=0&&s.end_ms>s.start_ms);
    if(!valid.length)return "";
    const total=Math.max(...valid.map(({shot:s})=>s.end_ms));
    return `<section class="shot-timeline" aria-label="分镜时长比例时间轴">
      <div class="shot-timeline-head"><strong>分镜时间轴</strong><span>${shots.length} 镜 · ${shotSeconds(total)} 秒</span></div>
      <svg class="shot-timeline-track" width="100%" height="40" role="img" aria-label="${esc(valid.map(({shot:s,index:i})=>`镜${i+1} · ${shotSeconds(s.start_ms)}–${shotSeconds(s.end_ms)}s`).join('，'))}">
        ${valid.map(({shot:s,index:i})=>`<svg class="shot-timeline-segment shot-tone-${i%4}" x="${s.start_ms/total*100}%" width="${(s.end_ms-s.start_ms)/total*100}%" height="40"><title>${esc(`镜${i+1} · ${shotSeconds(s.start_ms)}–${shotSeconds(s.end_ms)}s · ${s.role||''}`)}</title><rect width="100%" height="40"/><text x="8" y="24">镜${i+1} · ${shotSeconds(s.start_ms)}–${shotSeconds(s.end_ms)}s</text></svg>`).join("")}
      </svg><div class="shot-timeline-scale"><span>0s</span><span>${shotSeconds(total)}s</span></div>
      <ol class="shot-timeline-legend">${valid.map(({shot:s,index:i})=>`<li class="shot-tone-${i%4}">镜${i+1} · ${shotSeconds(s.start_ms)}–${shotSeconds(s.end_ms)}s</li>`).join("")}</ol>
    </section>`;
  }
  function shotCards(shots=[],className="original-shot",timingPolicy){
    return `<div class="shot-cards">${shots.map((s,i)=>{
      const budget=s.end_ms-s.start_ms-(s.narration?timingPolicy?.reserve_ms:0);
      const timing=s.timing||(s.speech_estimate&&Number.isFinite(budget)?{...s.speech_estimate,budget_ms:budget,comfortable:s.speech_estimate.comfortable_ms<=budget}:null);
      return `<article class="${className} shot-card shot-tone-${i%4}">
      <div class="shot-card-head"><span class="shot-index">${String(i+1).padStart(2,"0")}</span><h3>${esc(s.role||"分镜")}</h3><span class="shot-time">${shotSeconds(s.start_ms)}–${shotSeconds(s.end_ms)}s</span></div>
      <dl class="shot-card-facts"><div><dt>画面 / 录屏</dt><dd>${esc(s.visual||"尚未填写")}</dd></div><div><dt>主体动作</dt><dd>${esc(s.action||"尚未填写")}</dd></div><div class="shot-narration"><dt>口播台词</dt><dd>${esc(s.narration||"无")}</dd></div></dl>
      <div class="shot-budget"><span class="ops-tag ${timing?(timing.comfortable?"ops-fresh":"ops-stale"):""}">${timing?(timing.comfortable?"口播预算可容纳":"建议精简口播"):"口播待测时"}</span>${timing?`<small>估算 ${esc(timing.fast_ms)}–${esc(timing.comfortable_ms)} ms / 预算 ${esc(timing.budget_ms)} ms · 非录音实测</small>`:""}</div>
      <details class="shot-execution"><summary>字幕、音效与执行素材</summary><dl>${[["花字字幕",s.subtitle],["音效",s.sound],["转场",s.transition],["素材来源",s.material_source]].map(([label,value])=>`<div><dt>${label}</dt><dd>${esc(value||"无")}</dd></div>`).join("")}</dl></details>
    </article>`;}).join("")}</div>`;
  }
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
      root.innerHTML=ProgressUI.loading("本地记录");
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
  return {define,show,editing,update,openObservation,button,field,pick,hint,filters,stats,pager,dialog,post,shotTimeline,shotCards,legacy:key=>legacyLibraries.has(key)};
})();
