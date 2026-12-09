(function referenceSearch(){
"use strict";
const boxes=[
  ["hotspot","热点参考","hotspotReference"],["motion","动效参考","motionRef"],
  ["structure","视频结构参考","structureReference"],["style","视觉风格参考","styleReference"]
];
const examples=[
  ["教培动效","帮我找最近动效做得好的教培视频"],
  ["AI 动画光影","帮我找光影效果出色的 AI 动画视频"],
  ["热门科普","帮我找近期热门的知识科普类视频"],
  ["开头三秒","帮我找开头三秒特别吸引人的视频"],
  ["家庭教育画风","帮我找适合家庭教育内容的视觉风格参考"]
];
const times=t=>t?esc(when(t)):"暂无记录";
const badge=(text,level="")=>`<span class="ref-tag ${level}">${esc(text)}</span>`;
const button=(id,text,attr="")=>`<button type="button" data-ref="${id}" ${attr}>${text}</button>`;
let session=null;
function active(s){return !!s&&s===session&&S.page==="referenceSearch"&&s.root.isConnected&&s.role===S.overview?.role;}
function clear(){clearTimeout(session?.timer);session=null;}
function editing(){
  const s=session;
  return active(s)&&!!(s.searching||s.posting||s.saving||s.input.value.trim()!==s.query||
    s.root.querySelector('[data-dirty], [aria-expanded="true"]'));
}
function layout(){
  return `<div class="ops-intro">
    <div class="ops-breadcrumb">AI 视频搜索与拆解 <span>/</span> 智能寻找视频</div>
    <div class="ops-intro-line"><h1>智能寻找视频</h1>${button("refresh","刷新数据")}</div>
  </div>
  <section class="ops-panel ref-brief">
    <form id="ref-form" role="search">
      <label for="ref-query">创作需求</label>
      <div class="ref-fields">
        <input type="search" id="ref-query" maxlength="200" placeholder="描述主题、受众或想借鉴的效果" autocomplete="off">
        <select id="ref-platform" aria-label="筛选视频平台"><option value="">全部平台</option><option value="bilibili">哔哩哔哩</option><option value="douyin">抖音</option><option value="xiaohongshu">小红书</option></select>
        <button class="primary" type="submit">搜索参考视频</button>
      </div>
      <div class="ref-line ref-examples">试试这些${examples.map(([label,text],i)=>button("example",label,`data-index="${i}" title="${text}"`)).join("")}</div>
    </form>
    <div class="ref-monitor">
      <div id="ref-status" aria-live="polite">正在读取采集状态…</div>
      <div class="ref-muted">仅搜索本地库已采集的抖音、小红书和哔哩哔哩视频。手动与定时采集会读取 B 站免费公开热榜，并将提取的关键词发给 B 站搜索。请勿填写敏感信息。平台受限时沿用历史记录。${canWrite()?"":" 当前为只读模式。右上角切换到内容运营或管理员后，可控制采集和保存参考。"}</div>
    </div>
  </section>
  <nav id="ref-boxes" aria-label="热点转原创参考框" class="ref-line"></nav>
  <div id="ref-feedback" role="status"></div>
  <div id="ref-results"></div>`;
}
function paintStatus(s,error){
  const d=s.status,node=s.find("#ref-status");
  if(!d){node.innerHTML=`采集状态暂不可用 · ${esc(error)} ${button("retry-status","重试")}`;return;}
  const run=d.last_run;
  const names={running:"采集中",success:"已完成",completed:"已完成",partial:"部分完成",blocked:"平台受限",failed:"采集失败",stale:"数据待更新",skipped:"已跳过"};
  const state=d.running?"running":run?.state;
  const disabled=s.posting||d.running||error?"disabled":"";
  const write=canWrite();
  const monitor=write?button("toggle",d.enabled?"已开启":"已关闭",`class="ref-switch" role="switch" aria-checked="${!!d.enabled}" aria-label="每小时自动采集" ${disabled}`):(d.enabled?"已开启":"已关闭");
  node.innerHTML=`<div class="ref-line">
    <strong>每小时自动采集</strong>${monitor}
    ${write?button("update","更新定时需求",disabled)+button("collect",s.posting?"提交中…":d.running?"采集中…":"立即采集",disabled):""}
    ${state?badge(names[state]||state,["failed","partial","stale","blocked"].includes(state)?"warn":"accent"):""}
    </div>
    <div class="ref-line ref-muted">
      <span>定时需求 · ${esc(d.query||"公开热榜")}</span>
      <span>上次采集 · ${times(run?.ended_at||run?.started_at)}${run?.count!=null?` · ${esc(run.count)} 条`:""}</span>
      <span>下次采集 · ${d.enabled?d.next_at?times(d.next_at):"等待调度":"已关闭"}</span>
    </div>
    ${run?.message?`<div class="ref-message">${run.query&&run.query!==d.query?esc(run.query)+" · ":""}${esc(run.message)}</div>`:""}
    ${error?`<div class="ref-error">状态更新失败，已保留上次记录 · ${esc(error)} ${button("retry-status","重试")}</div>`:""}`;
  const update=s.find('[data-ref="update"]');
  if(update)update.hidden=!d.enabled||s.input.value.trim()===d.query;
}
function planPoll(s){
  clearTimeout(s.timer);
  if(s.status?.running||s.status?.enabled){
    s.timer=setTimeout(()=>{if(active(s))readStatus(s);},s.status.running?2500:60000);
  }
}
async function readStatus(s){
  if(s.posting)return;
  const request=++s.statusId;
  try{
    const d=await api("references/status");
    if(!active(s)||s.statusId!==request)return;
    const finished=s.status&&!d.running&&(s.status.running||s.status.last_run?.ended_at!==d.last_run?.ended_at);
    s.status=d;paintStatus(s);
    if(finished&&!editing())search(s);
  }catch(e){
    if(!active(s)||s.statusId!==request)return;
    paintStatus(s,e.message);
  }
  planPoll(s);
}
async function changeCollection(s,action){
  if(!canWrite()||s.posting||!s.status||s.status.running)return;
  const collect=action==="collect",enabled=action==="update"||!s.status.enabled;
  const query=collect||enabled?s.input.value.trim():s.status.query;
  s.posting=true;s.statusId++;clearTimeout(s.timer);paintStatus(s);
  try{
    const d=await api(collect?"references/collect":"references/settings","POST",collect?{query}:{enabled,query});
    if(!active(s))return;
    s.status=d;
    toast(collect?d.running?"已开始采集":d.last_run?.message||"采集请求已提交":d.enabled?"已保存每小时采集设置":"已关闭每小时自动采集");
    if(collect&&s.input.value.trim()===query)search(s);
  }catch(e){
    if(active(s))toast(e.message);
  }finally{
    if(active(s)){s.posting=false;paintStatus(s);planPoll(s);}
  }
}
function paintBoxes(s){
  s.find("#ref-boxes").innerHTML=`<strong>热点转原创</strong>${boxes.map(([key,name,hash])=>
    `<a href="#${hash}">${name} <b>${s.saved?s.saved[key].size:"—"}</b></a>`).join("")}
    ${s.boxError?`<span class="ref-error">参考框读取失败 · ${esc(s.boxError)}</span>${button("retry-boxes","重试")}`:""}`;
}
async function readBoxes(s){
  const seq=++s.boxId;
  try{
    const data=await api("references/boxes");
    if(!active(s)||s.boxId!==seq)return;
    s.saved=Object.fromEntries(boxes.map(([key])=>[key,new Set((data[key]||[]).map(v=>v.content_id))]));
    s.boxError="";
  }catch(e){
    if(!active(s)||s.boxId!==seq)return;
    s.boxError=e.message;
  }
  paintBoxes(s);
  for(const row of s.root.querySelectorAll(".ref-result"))paintOptions(s,row);
}
function paintOptions(s,row){
  const item=s.items[row.dataset.index],area=row.querySelector(".ref-options");
  const selected=new Set([...area.querySelectorAll("input:checked:not(:disabled)")].map(el=>el.value));
  const writable=canWrite()&&!!s.saved;
  const choices=boxes.map(([key,name])=>{
    const saved=s.saved?.[key].has(item.content_id),suggested=item.suggested_boxes?.includes(key);
    const checked=saved||(writable&&(row.hasAttribute("data-dirty")?selected.has(key):suggested));
    return `<label class="${saved?"ref-saved":""}"><input type="checkbox" value="${key}" ${checked?"checked":""} ${!writable||saved?"disabled":""}>${name}${saved?" · 已存":suggested?" · 推荐":""}</label>`;
  }).join("");
  area.innerHTML=`<div class="ref-line">${choices}</div>${canWrite()?button("save","保存到参考框"):""}`;
  const save=area.querySelector("button");
  if(save)save.disabled=!area.querySelector("input:checked:not(:disabled)");
}
async function saveBoxes(s,row){
  if(!canWrite()||!s.saved||row.hasAttribute("data-busy"))return;
  if(s.searching){toast("正在更新搜索结果，请稍后保存");return;}
  const item=s.items[row.dataset.index],query=s.query;
  const choices=[...row.querySelectorAll(".ref-options input:checked:not(:disabled)")];
  if(!choices.length)return;
  s.saving++;s.boxId++;row.dataset.busy="";
  const save=row.querySelector('[data-ref="save"]');
  save.disabled=true;save.textContent="保存中…";
  row.querySelectorAll("input").forEach(input=>input.disabled=true);
  const errors=[];
  for(const el of choices){
    if(!active(s)||!canWrite())return;
    const box=el.value;
    try{
      await api("references/boxes","POST",{action:"save",box,content_id:item.content_id,snapshot_id:item.snapshot_id,reason:item.reason,query});
      s.saved[box].add(item.content_id);
    }catch(e){errors.push(boxes.find(b=>b[0]===box)[1]+" · "+e.message);}
  }
  if(!active(s))return;
  s.saving--;delete row.dataset.busy;
  if(!errors.length)delete row.dataset.dirty;
  else row.dataset.dirty="";
  choices.forEach(el=>el.disabled=false);
  paintOptions(s,row);paintBoxes(s);
  const message=`已保存到 ${choices.length-errors.length} 个参考框`;
  row.querySelector(".ref-save-note").textContent=[message,...errors].join("　");
  toast(errors.length?"部分参考框未保存，请检查提示":message);
}
function resultHTML(v,index){
  return `<section class="ops-panel ref-result" data-index="${index}">
    <div class="ref-line ref-result-top">
      <b>${String(index+1).padStart(2,"0")}</b>
      ${v.status==="verified"?badge("有匹配证据","accent"):badge("候选 · 待核实","warn")}
      ${(v.matched||[]).map(m=>badge(m)).join("")}
      <span class="ref-muted">采集于 ${times(v.observed_at)}</span>
    </div>
    ${videoCard(v,{history:false})}
    <div class="ref-reason"><strong>推荐理由</strong>${esc(v.reason||"暂无数据")}</div>
    <div class="ref-action">${button("analysis","查看七维拆解",`aria-expanded="false" aria-controls="ref-analysis-${index}"`)}</div>
    <div class="ref-analysis" id="ref-analysis-${index}" hidden></div>
    <div class="ref-options" role="group" aria-label="选择参考框"></div>
    <div class="ref-save-note" role="status"></div>
  </section>`;
}
async function toggleAnalysis(s,row,b){
  const body=row.querySelector(".ref-analysis"),item=s.items[row.dataset.index];
  body.hidden=!body.hidden;b.setAttribute("aria-expanded",String(!body.hidden));
  b.textContent=body.hidden?"查看七维拆解":"收起七维拆解";
  if(body.hidden||body.dataset.loaded)return;
  body.textContent="正在读取拆解证据…";body.dataset.loaded="loading";
  try{
    const data=await api("references/analysis/"+encodeURIComponent(item.content_id));
    if(!active(s)||!body.isConnected)return;
    if(data.content_id!==item.content_id||data.snapshot_id!==item.snapshot_id)throw Error("视频快照已更新，请刷新数据");
    const levels={verified:badge("有证据","accent"),inferred:badge("推断","warn"),missing:badge("暂无数据")};
    body.innerHTML=`<div class="ref-muted">拆解依据已采集的证据。缺少画面、音轨或脚本时，请打开原视频核实。</div>`+
      data.dimensions.map(d=>`<section>
        <div class="ref-line"><strong>${esc(d.label)}</strong>${levels[d.status]||levels.missing}</div>
        <div>${esc(d.summary||"暂无数据")}</div>
        ${d.evidence?.length?`<div class="ref-muted">依据 · ${esc(d.evidence.join("、"))}</div>`:""}
        ${d.advice?`<div class="ref-tip">建议 · ${esc(d.advice)}</div>`:""}
      </section>`).join("");
    body.dataset.loaded="yes";
  }catch(e){
    if(!active(s)||!body.isConnected)return;
    delete body.dataset.loaded;
    body.innerHTML=`<div class="ref-error">${esc(e.message)} ${button("retry-analysis","重试")}</div>`;
  }
}
async function search(s){
  if(s.saving){toast("正在保存参考，请稍后搜索");return;}
  const seq=++s.searchId,query=s.input.value.trim(),platform=s.find("#ref-platform").value;
  const params=new URLSearchParams();
  if(query||s.hasRequested)params.set("q",query);
  s.hasRequested=true;
  if(platform)params.set("platform",platform);
  const feedback=s.find("#ref-feedback"),results=s.find("#ref-results");
  s.searching=true;feedback.textContent="正在匹配参考视频…";results.setAttribute("aria-busy","true");
  try{
    const data=await api("references/search"+(params.size?"?"+params:""));
    if(!active(s)||s.searchId!==seq)return;
    s.query=data.query||query;
    if(s.input.value.trim()===query){s.input.value=s.query;s.input.dispatchEvent(new Event("input"));}
    const intent=data.intent||{};
    const labels=[...(intent.topics||[]),...(intent.dimensions||[]),...(intent.recent?[intent.days?"近 "+intent.days+" 天":"近期发布"]:[])];
    feedback.textContent="";
    const serialized=JSON.stringify(data);
    if(serialized===s.rendered)return;
    s.rendered=serialized;s.items=data.items;
    results.innerHTML=`<div class="ref-line ref-summary">
      <h2>推荐视频 <span>${s.items.length}${data.total>s.items.length?` / ${esc(data.total)}`:""}</span></h2>
      ${[...new Set(labels)].map(t=>badge(t)).join("")}
      </div>${data.notice?`<p class="ref-muted">${esc(data.notice)}</p>`:""}
      <div class="ref-grid">${s.items.map(resultHTML).join("")}</div>
      ${s.items.length?"":`<div class="ops-panel ref-empty"><strong>暂无匹配视频</strong><div>试试缩短需求、切换平台，或稍后再查。</div></div>`}`;
    for(const row of results.querySelectorAll(".ref-result"))paintOptions(s,row);
  }catch(e){
    if(active(s)&&s.searchId===seq)feedback.textContent=`搜索失败 · ${e.message}${s.rendered?"，仍显示上次搜索结果。":""}`;
  }finally{
    if(active(s)&&s.searchId===seq){s.searching=false;results.removeAttribute("aria-busy");}
  }
}
function refresh(s){
  if(s.saving||s.posting)return;
  return Promise.all([readStatus(s),readBoxes(s),search(s)]);
}
function bind(s){
  s.find("#ref-form").onsubmit=e=>{e.preventDefault();search(s);};
  s.find("#ref-platform").onchange=()=>search(s);
  s.input.oninput=()=>{
    const b=s.find('[data-ref="update"]');
    if(b)b.hidden=!s.status.enabled||s.input.value.trim()===s.status.query;
  };
  s.root.onchange=e=>{
    if(!e.target.matches(".ref-options input"))return;
    const row=e.target.closest(".ref-result");row.dataset.dirty="";
    row.querySelector('[data-ref="save"]').disabled=!row.querySelector("input:checked:not(:disabled)");
    row.querySelector(".ref-save-note").textContent="";
  };
  s.root.onclick=e=>{
    const b=e.target.closest("[data-ref]");
    if(!b||b.disabled||!active(s))return;
    const action=b.dataset.ref,row=b.closest(".ref-result");
    if(action==="example"){s.input.value=examples[b.dataset.index][1];s.input.oninput();search(s);}
    if(action==="refresh")refresh(s);
    if(action==="retry-boxes")readBoxes(s);
    if(action==="retry-status")readStatus(s);
    if(action==="analysis")toggleAnalysis(s,row,b);
    if(action==="retry-analysis"){row.querySelector(".ref-analysis").hidden=true;toggleAnalysis(s,row,row.querySelector('[data-ref="analysis"]'));}
    if(action==="save")saveBoxes(s,row);
    if(["toggle","update","collect"].includes(action))changeCollection(s,action);
  };
}
function show(){
  if(active(session))return refresh(session);
  clear();
  const root=document.createElement("div");
  root.id="reference-search";root.innerHTML=layout();
  document.getElementById("workspace").replaceChildren(root);
  const s=session={root,find:sel=>root.querySelector(sel),role:S.overview?.role,query:"",input:root.querySelector("#ref-query"),
    statusId:0,searchId:0,boxId:0,saving:0,items:[]};
  bind(s);paintBoxes(s);
  return refresh(s);
}
window.ReferenceSearch={show,editing,clear};
})();
