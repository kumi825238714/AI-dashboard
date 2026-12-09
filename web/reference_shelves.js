"use strict";
window.ReferenceShelves=(()=>{
  const shelves={hotspotReference:["hotspot","热点"],motionRef:["motion","动效"],structureReference:["structure","视频结构"],styleReference:["style","视觉风格"]};
  const labels={hotspot:"热点参考",structure:"视频结构参考",motion:"动效参考",style:"视觉风格参考"};
  const fields={core_facts:"核心事实摘要",controversy_or_contrast:"争议或反差",learner_questions:"真实学员提问",target_audience:"目标受众",course_direction:"潜在课程方向",hook_first_3s:"前 3 秒钩子",narrative_stages:"叙事阶段",segment_timing:"段落时长与占比",spoken_pacing:"口播节奏",ending_interaction:"结尾互动",lead_capture:"留资设计",cut_frequency:"切点与变化频率",camera_composition:"运镜与构图切换",emphasis_timing:"花字与高亮时机",optical_measurement:"授权光学测量",frame_layout:"画幅与分屏排版",palette:"主色调",lighting:"光影基调",continuity:"人物与场景连续性",director_parameters:"导演参数建议"};
  function button(target){
    const compact={};
    for(const k of ["event_id","content_id","snapshot_id","script_id","script_version","report_id","carrier_type","duration_seconds","title","clip_start_sec","clip_end_sec","reason","query","boxes"])if(target[k]!=null)compact[k]=target[k];
    return `<button type="button" data-reference-save="${esc(JSON.stringify(compact))}" ${canWrite()?"":'title="切换至内容运营或管理员角色以继续操作"'}>保存到热点转原创</button>`;
  }
  async function requireRole(continueAction,required="editor"){
    if(required==="admin"?admin():canWrite())return continueAction();
    document.querySelector(".ref-login-dialog")?.remove();
    const dialog=document.createElement("dialog");dialog.className="ref-save-dialog ref-login-dialog";
    dialog.innerHTML=`<form class="ref-save-form"><div class="ref-line"><h2>切换角色以继续操作</h2><button type="button" data-cancel aria-label="关闭">×</button></div><p>当前为${esc(roles[S.overview?.role]||"只读查看")}。请切换至${required==="admin"?"管理员":"内容运营 / 管理员"}角色。</p><p>使用本机密钥文件 <code>data/module-14/workspace/access.json</code> 中对应角色的密钥。登录后将继续刚才的操作。</p><label>角色密钥<input name="token" type="password" autocomplete="current-password" required></label><p role="alert" class="ref-error"></p><div class="ref-line"><button type="submit" class="primary">登录并继续</button><button type="button" data-cancel>取消</button></div></form>`;
    document.body.append(dialog);dialog.showModal();
    dialog.onclose=()=>dialog.remove();
    dialog.querySelectorAll("[data-cancel]").forEach(b=>b.onclick=()=>dialog.close());
    dialog.querySelector("form").onsubmit=async e=>{
      e.preventDefault();const submit=e.target.querySelector('[type="submit"]');submit.disabled=true;
      try{
        const response=await fetch("/api/login",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({token:e.target.elements.token.value.trim()})});
        const result=await response.json();if(!response.ok)throw Error(result.error||"登录失败");
        await refresh();
        if(required==="admin"?!admin():!canWrite())throw Error("此密钥权限不足，请使用"+(required==="admin"?"管理员":"内容运营或管理员")+"密钥");
        dialog.close();await continueAction();
      }catch(err){dialog.querySelector('[role="alert"]').textContent=err.message;}
      finally{submit.disabled=false;}
    };
    return dialog;
  }
  async function resolve(target){
    const t={...target};
    if(t.event_id&&!t.content_id){
      const source=await api("references/resolve?event_id="+encodeURIComponent(t.event_id));
      if(!source)throw Error("此热点没有可追溯的来源快照，暂不能归集");
      Object.assign(t,{content_id:source.content_id,snapshot_id:source.snapshot_id,title:source.title});
    }
    if(t.script_id||t.report_id){t.carrier_type=t.script_id?"script":"report";return t;}
    if(!t.content_id)throw Error("缺少可追溯的内容标识");
    if(!t.carrier_type||!Number.isFinite(t.duration_seconds)){
      const d=await api("content/"+encodeURIComponent(t.content_id)),b=d.body||{};
      t.carrier_type=b.content_type||"article";t.title=t.title||b.title;t.duration_seconds=b.duration_seconds;
      t.snapshot_id=t.snapshot_id??d.snapshots?.[0]?.id;
      t.cover_verified=(d.materials||[]).some(m=>m.kind==="cover_design"&&m.version==="cover-gray-v1"&&m.provenance&&m.observed_at===d.snapshots?.[0]?.at);
    }
    return t;
  }
  async function openSaveModal(target){
    if(!canWrite())return requireRole(()=>openSaveModal(target));
    document.querySelectorAll(".ref-save-dialog").forEach(old=>{old.close();old.remove();});
    const dialog=document.createElement("dialog");dialog.className="ref-save-dialog";
    dialog.innerHTML='<p role="status">正在读取来源与原创项目…</p><button type="button" data-close>取消</button>';
    document.body.append(dialog);dialog.showModal();
    dialog.addEventListener("close",()=>dialog.remove(),{once:true});
    const dismiss=()=>{dialog.close();dialog.remove();};
    dialog.addEventListener("click",e=>{if(e.target.closest("[data-close]"))dismiss();});
    try{
      const [source,projectResult]=await Promise.allSettled([resolve(target),api("ops/fusion")]);
      if(!dialog.isConnected)return;
      if(source.status!=="fulfilled")throw source.reason;
      const t=source.value,template=["script","report"].includes(t.carrier_type),video=t.carrier_type==="video";
      const projects=projectResult.status==="fulfilled"?(projectResult.value.data?.projects||projectResult.value.projects||[]):[];
      const allowed=template?["structure"]:video?Object.keys(labels):["hotspot",...(t.cover_verified?["style"]:[])];
      const defaults=new Set(template?["structure"]:video?(target.boxes?.length?target.boxes:["hotspot"]):["hotspot"]);
      const available=projects.filter(p=>p.id&&!['archived','deleted'].includes(p.status));
      const projectHint=projectResult.status==="rejected"?"原创项目读取失败，可先存入公共参考池":"暂无原创项目，将先存入公共参考池";
      dialog.innerHTML=`<form class="ref-save-form"><div class="ref-line"><h2>保存到热点转原创</h2><button type="button" data-close aria-label="关闭">×</button></div>
        <p>${esc(t.title||"已保存来源")} <span class="ops-tag">${template?"结构母版":video?"视频":"图文 / 资讯"}</span></p>
        ${template?"":'<label class="ref-manual-choice"><input type="checkbox" name="manual" checked>存入热点转原创 · 手动保存库</label>'}
        <fieldset><legend>参考维度（可多选，也可仅存入手动库）</legend><div class="ref-save-choices">${Object.entries(labels).map(([key,label])=>`<label><input name="boxes" type="checkbox" value="${key}" ${defaults.has(key)?"checked":""} ${!allowed.includes(key)||template||!video&&key==="hotspot"?"disabled":""}>${label}</label>`).join("")}</div>
          <small>${template?"脚本与结构报告仅作为视频结构母版。":video?"可选择 1–4 个参考框，缺失拆解会标为待核验。":"图文资讯存入热点参考；有授权封面实测时可选择视觉风格。"}</small></fieldset>
        <fieldset ${!video&&!template?"disabled":""}><legend>重点时间段（选填，开始秒–结束秒）</legend><div class="ref-save-times"><label>开始秒<input type="number" name="clip_start_sec" min="0" step="any" value="${esc(t.clip_start_sec??"")}"></label><label>结束秒<input type="number" name="clip_end_sec" min="0" step="any" value="${esc(t.clip_end_sec??"")}" ${Number.isFinite(t.duration_seconds)?`max="${t.duration_seconds}"`:""}></label></div><small>${Number.isFinite(t.duration_seconds)?`已知时长 ${esc(t.duration_seconds)} 秒。`:"未取得片长，服务器将按已有证据校验。"}</small></fieldset>
        <label>人工标签（逗号分隔）<input name="tags" maxlength="1000" placeholder="选题备选、爆款开头、AI实操" value="${esc((target.tags||[]).join(", "))}"></label>
        <label>借鉴要点备注（选填）<textarea name="reason" maxlength="1000" rows="3" placeholder="记录借鉴要点，备注不作为客观观测证据">${esc(target.note||t.reason||"")}</textarea></label>
        <fieldset><legend>归属目标</legend><label><input type="radio" name="destination" value="pool" checked>存入公共参考池</label><label><input type="radio" name="destination" value="project" ${available.length?"":"disabled"}>直接加入已有原创项目</label><select name="project_id" aria-label="选择原创项目" disabled><option value="">${available.length?"选择项目":projectHint}</option>${available.map(p=>`<option value="${esc(p.id)}">${esc(p.title||p.name||p.id)}</option>`).join("")}</select></fieldset>
        <p role="alert" class="ref-error"></p><div class="ref-line"><button type="submit" class="primary">确认保存</button><button type="button" data-close>取消</button></div></form>`;
      const form=dialog.querySelector("form"),error=form.querySelector('[role="alert"]');let busy=false;
      form.onchange=()=>{form.elements.project_id.disabled=form.elements.destination.value!=="project";};
      form.onsubmit=async e=>{
        e.preventDefault();if(busy)return;
        if(!canWrite()){error.textContent="权限已变更，请登录内容运营或管理员角色";return;}
        const boxes=[...form.querySelectorAll('[name="boxes"]:checked')].map(el=>el.value).filter(k=>allowed.includes(k));
        const start=form.elements.clip_start_sec.value,end=form.elements.clip_end_sec.value;
        const manual=!!form.elements.manual?.checked;
        if(!boxes.length&&!manual&&form.elements.destination.value!=="project"){error.textContent="请选择手动保存库、参考框或原创项目";return;}
        if((start!==""||end!=="")&&(start===""||end===""||Number(start)<0||Number(start)>=Number(end))){error.textContent="重点时间段须同时填写，且 0 ≤ 开始 < 结束";return;}
        const project=form.elements.destination.value==="project"?form.elements.project_id.value:null;
        if(project===""){error.textContent="请选择一个原创项目";return;}
        const payload={action:"save",boxes,reason:form.elements.reason.value,clip_start_sec:start===""?null:Number(start),clip_end_sec:end===""?null:Number(end)};
        for(const k of ["content_id","snapshot_id","script_id","script_version","report_id","query"])if(t[k]!=null)payload[k]=t[k];
        busy=true;const submit=form.querySelector('[type="submit"]');submit.disabled=true;error.textContent="";let saved=false;
        try{
          const result=await api(template?"references/boxes":"references/manual","POST",template?payload:{...payload,manual,tags:form.elements.tags.value.split(/[,，、\n]/).map(s=>s.trim()).filter(Boolean),project_id:project});saved=true;
          document.dispatchEvent(new CustomEvent("reference-boxes-saved",{detail:result}));
          if(project&&template)await api("ops/fusion","POST",{action:"bind_references",project_id:project,references:Object.fromEntries(Object.entries(result.items).map(([box,item])=>[box,item.id]))});
          document.dispatchEvent(new CustomEvent("manual-library-saved",{detail:result}));
          toast(project?"已保存参考并加入原创项目":manual?"已入手动保存库":"已保存到公共参考池");dismiss();
        }catch(err){error.textContent=(saved?"参考已存入公共池，但加入项目失败；可重试绑定。":"保存失败：")+err.message;}
        finally{busy=false;submit.disabled=false;}
      };
    }catch(err){dialog.querySelector('[role="status"]').textContent="无法打开归集面板："+err.message;}
    return dialog;
  }
  function readable(value){
    if(typeof value==="string")return value;
    if(Array.isArray(value))return value.map(readable).join("\n");
    if(value?.start_sec!=null)return `${value.start_sec}–${value.end_sec} 秒${Number.isFinite(value.ratio)?` · ${(value.ratio*100).toFixed(1)}%`:""} · ${value.stage||value.summary||"观片分段"}`;
    if(value?.question)return `${value.question}\n来源：${value.url||value.source_url||"待核验"}`;
    if(value?.guidance)return value.guidance;
    return JSON.stringify(value,null,2);
  }
  function elementsHTML(extracted){
    return Object.entries(fields).filter(([key])=>Object.hasOwn(extracted,key)).map(([key,label])=>{
      const item=extracted[key],observed=item&&(!Object.hasOwn(item,"status")||item.status!=="pending");
      return `<div class="ref-element"><dt>${label}</dt><dd>${observed?`<pre>${esc(readable(item.value??item))}</pre>`:"待核验 · 暂无证据"}${item?.scope?`<small>${esc(item.scope)}</small>`:""}${item?.evidence?.length?`<details><summary>对应证据</summary><pre>${esc(readable(item.evidence))}</pre></details>`:""}</dd></div>`;
    }).join("");
  }
  async function render(root,key){
    if(!Object.hasOwn(shelves,key))return;root.querySelector("[data-reference-shelf]")?.remove();
    const [box,label]=shelves[key],shelf=document.createElement("section");shelf.dataset.referenceShelf=box;shelf.className="ops-panel ref-shelf";
    const header=root.querySelector(".ops-intro,.intro,h1");if(header)header.after(shelf);else root.prepend(shelf);
    async function load(){
      try{
        const rows=(await api("references/boxes"))[box];if(!shelf.isConnected||location.hash!=="#"+key)return;
        shelf.innerHTML=`<div class="ops-panel-head"><h2>已保存的${label}参考 · ${rows.length}</h2><div class="actions"><a href="#videoSearch">寻找视频</a><a href="#fusion">前往原创项目创作</a></div></div>`+
          table(["作品与来源","重点时间段 / 借鉴备注","结构化要素与边界","保存时间","管理"],rows.map((r,i)=>[
            `${link(r.title||"查看来源",r.original_url)}<div class="muted">${esc(names[r.platform]||r.platform)} · ${esc(r.carrier_type||"video")}${r.script_version?` · 脚本 v${esc(r.script_version)}`:""}</div>`,
            `${r.clip_start_sec!=null?`<span class="ops-tag">${esc(r.clip_start_sec)}–${esc(r.clip_end_sec)} 秒</span>`:"全片 / 全文"}<p>${esc(r.reason||r.query||"暂无备注")}</p>`,
            `<details><summary>${r.status==="observed"?"有证据":"待核验"} · 快照 ${esc(r.snapshot_id)}</summary><dl class="ref-elements">${elementsHTML(r.extracted||{})}</dl><p>${esc(r.extracted?.compliance||"仅参考已核验部分，自行创作并核对权利。")}</p><small>${esc(r.extracted?.note_scope)}</small></details>`,
            esc(when(r.saved_at)),`<div class="ref-shelf-actions">${button({...r,boxes:[box]})}<button type="button" data-sync="${i}" ${canWrite()?"":"disabled"}>同步最新拆解</button><button type="button" data-unsave="${i}" ${canWrite()?"":"disabled"}>移除</button><a href="#fusion">前往创作</a></div>`
          ]),"从榜单、详情、视频拆解或脚本库保存参考后，即可在这里查看。");
        shelf.onclick=async e=>{
          const b=e.target.closest("[data-unsave],[data-sync]");if(!b||b.disabled)return;
          const sync=b.hasAttribute("data-sync"),item=rows[Number(sync?b.dataset.sync:b.dataset.unsave)];
          if(!sync&&!confirm("从"+label+"参考中移除《"+(item.title||"此内容")+"》？"))return;b.disabled=true;
          try{await api("references/boxes","POST",{action:sync?"sync":"remove",box,content_id:item.content_id,...(sync?{}:{snapshot_id:item.snapshot_id})});await load();}
          catch(err){b.disabled=false;toast(err.message);}
        };
      }catch(err){shelf.textContent="读取已保存的参考失败 · "+err.message;}
    }
    return load();
  }
  document.addEventListener("click",e=>{const b=e.target.closest("[data-reference-save]");if(!b||b.disabled)return;e.preventDefault();try{openSaveModal(JSON.parse(b.dataset.referenceSave));}catch(err){toast(err.message);}});
  // Production14 owns its markup. Reattach after each render without changing its source.
  let injecting=false,again=false;
  async function attachScriptEntries(){
    if(!["#scripts","#originalScripts","#scriptHistory"].includes(location.hash))return;
    if(injecting){again=true;return;}const root=document.querySelector("#workspace");if(!root||!root.querySelector("tbody tr"))return;
    injecting=true;const hash=location.hash;
    try{
      const scripts=await api("governance/records/script");if(location.hash!==hash)return;
      for(const row of root.querySelectorAll("tbody tr")){
        if(row.querySelector("[data-reference-save]"))continue;
        const opener=row.querySelector('[data-prod-open][data-stage="scripts"],[data-action="task"]');
        const id=opener?.dataset.item||opener?.dataset.id,version=Number(row.cells[1]?.textContent.match(/\bv(\d+)\b/)?.[1]),content=row.querySelector("pre")?.textContent;
        const matching=scripts.filter(s=>(id?s.id===id:content!=null&&s.text===content)&&(!version||s.version===version));
        if(matching.length!==1)continue;const script=matching[0];
        row.lastElementChild.insertAdjacentHTML("beforeend",button({script_id:script.id,script_version:script.version,title:script.text?.slice(0,80),duration_seconds:script.duration_seconds}));
      }
    }catch{/* Keep the production table usable when provenance cannot be read. */}
    finally{injecting=false;if(again){again=false;queueMicrotask(attachScriptEntries);}}
  }
  function observe(){const root=document.querySelector("#workspace");if(!root)return;new MutationObserver(changes=>{if(changes.some(c=>[...c.addedNodes].some(n=>n.nodeType===1&&!n.matches?.("[data-reference-save]"))))attachScriptEntries();}).observe(root,{childList:true,subtree:true});attachScriptEntries();}
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",observe,{once:true});else observe();
  return {render,openSaveModal,button,attachScriptEntries,requireRole};
})();
