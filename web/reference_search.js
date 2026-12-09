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
const platforms={douyin:"抖音",xiaohongshu:"小红书",bilibili:"哔哩哔哩"};
const providerNames={codex:"本机 Codex",kimi:"Kimi",deepseek:"DeepSeek"};
const stages={idle:"尚未观看",watching:"正在观看全片",analyzing:"正在分析画面",success:"已完成全片画面分析",failed:"拆解失败",blocked:"暂时受限",partial:"观看或分析不完整"};
const busy=stage=>stage==="watching"||stage==="analyzing";
const timecode=n=>Number.isFinite(n)?Math.floor(n/60)+":"+String(Math.floor(n%60)).padStart(2,"0"):"—";
let session=null;
function active(s){return !!s&&s===session&&S.page==="referenceSearch"&&s.root.isConnected&&s.role===S.overview?.role;}
function clear(){
  clearTimeout(session?.timer);
  session?.polls.forEach(timer=>clearTimeout(timer));
  session=null;
}
function editing(){
  const s=session;
  return active(s)&&!!(s.searching||s.posting||s.saving||s.credentialBusy||s.opening||s.sending.size||s.input.value.trim()!==s.query||
    s.root.querySelector('[data-dirty], [aria-expanded="true"], #ref-config[open]'));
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
        <button type="submit" class="${canWrite()?"":"primary"}">搜索本地库</button>
        ${canWrite()?button("collect","立即采集",'class="primary" disabled'):""}
      </div>
      <div class="ref-line ref-examples">试试这些${examples.map(([label,text],i)=>button("example",label,`data-index="${i}" title="${text}"`)).join("")}</div>
    </form>
    <div class="ref-monitor">
      <div id="ref-browser"></div>
      ${admin()?`<details class="ref-profile"><summary>绑定「AI教培专用」账号</summary>
        <p>首次使用请在AI教培专用加载项目的 chrome-reference 扩展，再刷新本页。它只操作看板新建的三站标签页。管理员配对一次后可切回只读，需保持此账号的看板标签页打开。</p>
        <div class="ref-line">${button("connect-main","绑定当前账号为 AI教培专用")}${button("dedicated","解绑并使用独立窗口")}</div>
        <div id="ref-profile-note" role="status"></div>
      </details>`:""}
      <div id="ref-open-note" role="status" class="ref-message"></div>
      <div id="ref-status" aria-live="polite">正在读取采集状态…</div>
      <div class="ref-muted">立即采集使用所选平台，每小时采集覆盖三站。关键词会发到平台网页，请勿填写敏感信息。采集不调用视觉模型，受限时保留历史结果。${canWrite()?"":" 当前只读。切换到内容运营或管理员后可登录、采集和保存参考。"}</div>
    </div>
    <div class="ref-models">
      <div id="ref-providers" class="ref-line"></div>
      ${admin()?`<details id="ref-config"><summary>管理模型密钥</summary>
        <form id="ref-credentials" autocomplete="off">
          <label>模型服务<select name="provider" aria-label="密钥所属服务"><option value="kimi">Kimi</option><option value="deepseek">DeepSeek</option></select></label>
          <label>API 密钥<input type="password" name="key" required maxlength="512" autocomplete="new-password" spellcheck="false" placeholder="仅用于本机服务"></label>
          <button type="submit">保存密钥</button>${button("delete-key","删除本机密钥")}
        </form>
        <div class="ref-muted">密钥仅保存在本机服务端，文件权限为 0600，不会回显。服务端环境变量优先，删除本机文件中的密钥不会清除环境变量。</div>
        <div id="ref-config-note" role="status"></div>
      </details>`:""}
    </div>
  </section>
  <nav id="ref-boxes" aria-label="热点转原创参考框" class="ref-line"></nav>
  <div class="ref-line ref-history">${button("recent-watches","观片记录",'aria-pressed="false"')}${button("return-search","返回搜索结果","hidden")}</div>
  <div id="ref-feedback" role="status"></div>
  <div id="ref-results"></div>`;
}
function paintSources(s,d){
  const browser=d.browser||{},providers=d.providers||[];
  const main=s.find('[data-ref="connect-main"]');
  if(main){
    const ready=document.documentElement.dataset.referenceExtension==="ready";
    main.disabled=!ready||d.running;
    s.find('[data-ref="dedicated"]').disabled=!browser.primary||d.running;
    s.find("#ref-profile-note").textContent=!ready?"未检测到本机看板扩展。":document.documentElement.dataset.referenceNotice||"已检测到本机看板扩展。";
  }
  const statuses={idle:"待检查",success:"采集成功",partial:"部分可用",blocked:"需处理",failed:"采集失败",running:"采集中",login_required:"待登录"};
  s.find("#ref-browser").innerHTML=`<div class="ref-line"><strong>本机 Chrome · ${browser.primary?"AI教培专用":"独立窗口"}</strong>
    <span class="ref-muted">${esc(browser.message||"首次使用请在专用浏览器窗口完成登录。")}</span></div>
    ${document.documentElement.dataset.referenceFingerprint?`<details class="ref-profile"><summary>当前窗口的配对指纹 · ${esc(document.documentElement.dataset.referenceFingerprint.slice(0,12))}</summary><code style="overflow-wrap:anywhere">${esc(document.documentElement.dataset.referenceFingerprint)}</code></details>`:""}
    <div class="ref-sites">${Object.entries(platforms).map(([id,label])=>{
      const info=browser.platforms?.find(p=>p.id===id)||{};
      return `<div class="ref-site"><div class="ref-line"><strong>${label}</strong>
        ${badge(statuses[info.state]||"待检查",info.state==="success"?"accent":["blocked","failed","login_required"].includes(info.state)?"warn":"")}
        ${canWrite()?button("open","打开登录",`data-platform="${id}" aria-label="打开${label}登录页" ${!browser.available||s.opening?"disabled":""}`):""}</div>
        ${info.message?`<div class="ref-muted">${esc(info.message)}</div>`:""}</div>`;
    }).join("")}</div>`;
  s.find("#ref-providers").innerHTML=`<strong>多模态拆解</strong>
    ${providers.map(p=>badge((providerNames[p.id]||p.label)+" · "+(p.configured?"已配置":"未配置"),p.configured?"accent":"warn")).join("")}
    <span class="ref-muted">${providers.some(p=>p.configured)?"优先使用本机 Codex 的 ChatGPT 登录，模型推理需联网。其他模型仅在手动选中后调用。":admin()?"请在本机登录 Codex，或配置备选模型。":"请管理员配置模型并逐片审批。"}</span>`;
}
function paintStatus(s,error){
  const d=s.status,node=s.find("#ref-status");
  if(!d){node.innerHTML=`采集状态暂不可用 · ${esc(error)} ${button("retry-status","重试")}`;return;}
  paintSources(s,d);
  const run=d.last_run;
  const collect=s.find('[data-ref="collect"]');
  if(collect){
    collect.disabled=!!(s.posting||d.running||error||!d.browser?.available);
    collect.textContent=s.posting?"提交中…":d.running?"采集中…":"立即采集";
  }
  const names={running:"采集中",success:"已完成",completed:"已完成",partial:"部分完成",blocked:"平台受限",failed:"采集失败",stale:"数据待更新",skipped:"已跳过"};
  const state=d.running?"running":run?.state;
  const disabled=s.posting||d.running||error?"disabled":"";
  const write=canWrite();
  const monitor=write?button("toggle",d.enabled?"已开启":"已关闭",`class="ref-switch" role="switch" aria-checked="${!!d.enabled}" aria-label="每小时自动采集" ${disabled}`):(d.enabled?"已开启":"已关闭");
  node.innerHTML=`<div class="ref-line">
    <strong>每小时自动采集</strong>${monitor}
    ${write?button("update","更新定时需求",disabled):""}
    ${state?badge(names[state]||state,["failed","partial","stale","blocked"].includes(state)?"warn":"accent"):""}
    </div>
    <div class="ref-line ref-muted">
      <span>三站定时需求 · ${esc(d.query||"未指定")}</span>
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
  const platform=s.find("#ref-platform").value;
  if((collect||enabled)&&!query){toast("请先填写要在网页搜索的创作需求");s.input.focus();return;}
  s.posting=true;s.statusId++;clearTimeout(s.timer);paintStatus(s);
  try{
    const d=await api(collect?"references/collect":"references/settings","POST",collect?{query,platform}:{enabled,query});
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
async function openSite(s,platform){
  if(!canWrite()||s.opening||!s.status?.browser?.available||!Object.hasOwn(platforms,platform))return;
  const note=s.find("#ref-open-note");
  s.opening=true;paintStatus(s);note.textContent="正在打开本机 Chrome…";
  try{
    const d=await api("references/open","POST",{platform});
    if(active(s))note.textContent=d.message||"请在新打开的窗口中完成登录，返回看板后点击立即采集。";
  }catch(e){if(active(s))note.textContent="无法打开登录页 · "+e.message;}
  finally{if(active(s)){s.opening=false;paintStatus(s);}}
}
async function saveCredential(s,remove){
  if(!admin()||s.credentialBusy)return;
  const f=s.find("#ref-credentials"),note=s.find("#ref-config-note"),provider=f.elements.provider.value;
  const field=f.elements.key,key=remove?"":field.value.trim();
  if(remove&&!confirm("确认删除本机保存的 "+providerNames[provider]+" 密钥？"))return;
  if(!remove&&!key){note.textContent="请填写有效的 API 密钥。";return;}
  field.value="";s.credentialBusy=true;s.statusId++;note.textContent="正在更新…";
  Array.from(f.elements).forEach(el=>el.disabled=true);
  try{
    const d=await api("references/credential","POST",{provider,key});
    if(!active(s))return;
    s.status=d;paintStatus(s);planPoll(s);
    note.textContent=providerNames[provider]+(remove?" 本机密钥已删除。":" 密钥已保存，首次调用时验证。");
    for(const body of s.root.querySelectorAll(".ref-analysis:not([hidden])")){
      if(!busy(body.dataset.state)&&!body.hasAttribute("data-sending"))readVision(s,body.closest(".ref-result"));
    }
  }catch(e){if(active(s))note.textContent="密钥未更新，请核对服务和权限后重试。";}
  finally{if(active(s)){s.credentialBusy=false;Array.from(f.elements).forEach(el=>el.disabled=false);}}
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
    s.saved=Object.fromEntries(boxes.map(([key])=>[key,new Map((data[key]||[]).map(v=>[v.content_id,v]))]));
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
    const prior=s.saved?.[key].get(item.content_id),suggested=item.suggested_boxes?.includes(key);
    const update=prior&&(prior.snapshot_id!==item.snapshot_id||item.vision_state==="success"&&prior.vision_state!=="success");
    const saved=prior&&!update;
    const checked=saved||(writable&&(row.hasAttribute("data-dirty")?selected.has(key):suggested));
    return `<label class="${saved?"ref-saved":""}"><input type="checkbox" value="${key}" ${checked?"checked":""} ${!writable||saved?"disabled":""}>${name}${saved?" · 已存":update?" · 更新证据":suggested?" · 推荐":""}</label>`;
  }).join("");
  area.innerHTML=`<div class="ref-line">${choices}</div>${canWrite()?button("save","保存到热点转原创"):""}`;
  const save=area.querySelector("button");
  if(save)save.disabled=!window.ReferenceShelves&&!area.querySelector("input:checked:not(:disabled)");
}
async function saveBoxes(s,row){
  if(!canWrite()||!s.saved||row.hasAttribute("data-busy"))return;
  if(s.searching){toast("正在更新搜索结果，请稍后保存");return;}
  const item=s.items[row.dataset.index],query=s.query;
  if(window.ReferenceShelves){
    const selected=[...row.querySelectorAll('.ref-options input:checked')].map(el=>el.value);
    return window.ReferenceShelves.openSaveModal({...item,query,boxes:selected,carrier_type:"video"});
  }
  const choices=[...row.querySelectorAll(".ref-options input:checked:not(:disabled)")];
  if(!choices.length)return;
  s.saving++;s.boxId++;row.dataset.busy="";
  const save=row.querySelector('[data-ref="save"]');
  save.disabled=true;save.textContent="保存中…";
  row.querySelectorAll(".ref-options input").forEach(input=>input.disabled=true);
  const errors=[];
  for(const el of choices){
    if(!active(s)||!canWrite())return;
    const box=el.value;
    try{
      const result=await api("references/boxes","POST",{action:"save",box,content_id:item.content_id,snapshot_id:item.snapshot_id,reason:item.reason,query});
      s.saved[box].set(item.content_id,result.item||item);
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
      <span class="ref-stage">${stageBadge(v.vision_state)}</span>
      ${(v.matched||[]).map(m=>badge(m)).join("")}
      <span class="ref-muted">采集于 ${times(v.observed_at)}</span>
    </div>
    ${videoCard(v,{history:false})}
    <div class="ref-reason"><strong>推荐理由</strong>${esc(v.reason||"暂无数据")}</div>
    <div class="ref-action">${button("analysis","全片拆解",`aria-expanded="false" aria-controls="ref-analysis-${index}"`)}</div>
    <div class="ref-analysis" id="ref-analysis-${index}" hidden></div>
    <div class="ref-options" role="group" aria-label="选择参考框"></div>
    <div class="ref-save-note" role="status"></div>
  </section>`;
}
function stageBadge(state){
  return badge(stages[state]||stages.idle, state==="success"?"accent":busy(state)?"":"warn");
}
function consent(s){
  if(!admin())return '<div class="ref-muted">请管理员核对作品授权和本片请求上限后启动拆解。</div>';
  const providers=s.status?.providers||[],limits=s.status?.vision||{};
  const activeProvider=providers.find(p=>p.configured)?.id;
  const max=Math.min(limits.max_calls,activeProvider==="codex"?limits.codex_remaining:limits.remaining);
  if(!s.status?.browser?.available)return '<div class="ref-error">请先检查本机 Chrome 状态，再打开平台登录页。</div>';
  if(!providers.some(p=>p.configured))return '<div class="ref-muted">请先登录本机 Codex，或在「管理模型密钥」中配置 Kimi 或 DeepSeek。</div>';
  if(!Number.isInteger(max)||max<1)return '<div class="ref-error">当前没有可用请求额度，请核对当日预算和单片上限。</div>';
  return `<form class="ref-consent">
    <div class="ref-consent-fields"><label>视觉模型
      <select name="provider" required>${providers.filter(p=>Object.hasOwn(providerNames,p.id)).map(p=>
        `<option value="${esc(p.id)}" ${p.configured?"":"disabled"}>${esc(providerNames[p.id])} · ${esc(p.model)}${p.configured?"":" · 未配置"}</option>`).join("")}</select>
    </label><label>本片请求上限（次）<input name="calls" type="number" min="1" max="${max}" step="1" inputmode="numeric" placeholder="1～${max}" required></label></div>
    <div class="ref-muted">今日还可调用 <span data-ref-remaining>${esc(max)}</span> 次。本片最长 ${esc(limits.max_seconds)} 秒，按约 ${esc(limits.step)} 秒间隔取帧。长视频可能需要多次请求。<span data-ref-api ${activeProvider==="codex"?"hidden":""}>${Number.isFinite(limits.reserve_usd_per_call)?"每次在本机预留 "+esc(limits.reserve_usd_per_call)+" 美元预算，实际费用以服务商账单为准。":""}</span></div>
    <label class="ref-check"><input type="checkbox" name="rights" required><span>我有权将本片的无声画面交给所选模型分析。平台公开标注与字幕另行核对。</span></label>
    <label class="ref-check"><input type="checkbox" name="paid" required><span data-ref-billing>${billing(activeProvider)}</span></label>
    <button class="primary" type="submit" data-ref="watch" disabled>确认授权并拆解本片</button>
  </form>`;
}
const soundExtensions=["mp4","mov","m4v","m4a","wav","aif","aiff","mp3","caf"];
function soundEndpoint(){
  const url=new URL("/api/references/sound",location.href);
  return url.protocol==="http:"&&["127.0.0.1","localhost"].includes(url.hostname)?url.href:null;
}
function soundEvidence(sound){
  if(!sound)return "";
  const rows=Array.isArray(sound.observations)?sound.observations:[];
  const seconds=n=>Number.isFinite(n)?esc(Number(n.toFixed(3)))+" 秒":"—";
  return `<details class="ref-sound-evidence"><summary>本机声音时窗证据 · ${esc(sound.windows)} 个时窗</summary>
    <div class="ref-muted">${esc(sound.model)} · 原件 ${seconds(sound.duration)} · 覆盖 ${seconds(sound.first)} 至 ${seconds(sound.last)}</div>
    <div class="ref-muted">连续命中同一类别的时窗合并显示，百分比为该段最高置信度。一个时窗可能同时出现多类声音。</div>
    <ol class="ref-timeline">${rows.map(o=>{
      const score=Number.isFinite(o.confidence)&&o.confidence>=0&&o.confidence<=1?Math.round(o.confidence*1000)/10+"%":"—";
      return `<li><span>${seconds(o.start)}–${seconds(o.end)}</span><div>${esc(o.label)} · ${score}</div></li>`;
    }).join("")}</ol>${rows.length?"":'<div class="ref-muted">没有达到记录条件的声音标签。</div>'}</details>`;
}
function soundForm(v){
  if(!canWrite()||!soundEndpoint()||v.id==null||v.id==="")return "";
  return `<details class="ref-sound"><summary>${v.local_sound?"重新核验本机原件":"用本机原件核验声音"}</summary>
    <form autocomplete="off">
      <div class="ref-muted">报告时长约 ${esc(v.duration)} 秒。系统会核对时长，无法自动区分等长的不同作品，请确认原件版本。声音只在这台 Mac 上分析，不外传、不播放、不导出。</div>
      <label>选择本机文件 · 最大 40 MiB<input name="file" type="file" accept="${soundExtensions.map(x=>"."+x).join(",")}" required></label>
      <div class="ref-muted">${soundExtensions.join("、").toUpperCase()}</div>
      <label class="ref-check"><input type="checkbox" name="same_edition" required disabled><span>我已核对文件与这条视频是同一版本。</span></label>
      <button class="primary" type="submit" data-ref="sound" disabled>在本机分析声音</button>
      <div role="status" class="ref-message"></div>
    </form></details>`;
}
function bindSound(s,row,v){
  const body=row.querySelector(".ref-analysis"),form=body.querySelector(".ref-sound form");
  if(!form)return;
  const item=s.items[row.dataset.index],input=form.elements.file,check=form.elements.same_edition;
  const submit=form.querySelector("button"),note=form.querySelector('[role="status"]');
  const current=()=>active(s)&&canWrite()&&form.isConnected&&s.items[row.dataset.index]===item;
  const extension=file=>file?.name.match(/\.([a-z0-9]+)$/i)?.[1].toLowerCase();
  function valid(file){
    if(!file)return false;
    if(!soundExtensions.includes(extension(file)))note.textContent="请选择列出的本机文件格式。";
    else if(!file.size||file.size>40*1024*1024)note.textContent="文件为空或超过 40 MiB，请重新选择。";
    else return true;
    return false;
  }
  input.onchange=()=>{
    note.textContent="";check.checked=false;submit.disabled=true;
    check.disabled=!valid(input.files[0]);
  };
  check.onchange=()=>{submit.disabled=check.disabled||!check.checked;};
  form.onsubmit=async e=>{
    e.preventDefault();
    const file=input.files[0],url=soundEndpoint();
    if(!current()||!url||body.hidden||s.sending.has(item.content_id)||submit.disabled||
       check.disabled||!check.checked||!valid(file))return;
    if(s.searching){note.textContent="请在搜索更新完成后再提交。";return;}
    input.disabled=check.disabled=submit.disabled=true;
    s.sending.add(item.content_id);body.dataset.sending="";
    note.textContent="正在读取本机文件…";
    try{
      const encoded=await new Promise((resolve,reject)=>{
        const reader=new FileReader();
        reader.onload=()=>resolve(reader.result.split(",")[1]);
        reader.onabort=reader.onerror=()=>reject(Error());
        reader.readAsDataURL(file);
      });
      if(!current()||body.hidden||!check.checked||file!==input.files[0])return;
      note.textContent="正在本机分类声音，首次启动可能需要约一分钟，请保留此页面…";
      const response=await fetch(url,{method:"POST",mode:"same-origin",redirect:"error",cache:"no-store",
        headers:{"Content-Type":"application/json"},body:JSON.stringify({content_id:item.content_id,
          snapshot_id:item.snapshot_id,watch_id:v.id,same_edition:true,extension:extension(file),file:encoded})});
      if(!current())return;
      if(!response.ok){
        note.textContent=({401:"登录已过期，请重新登录。",403:"当前账号无权核验原件。",409:"观片记录已变更，请刷新报告。",
          413:"文件过大，请选择 40 MiB 以内的原件。",400:"无法核验原件，请检查格式、时长及作品版本。",503:"本机声音分类器暂不可用。"})[response.status]||"分析未完成，请核对原件与本机服务后重试。";
        return;
      }
      const data=await response.json();
      if(!current())return;
      if(data.vision?.id!==v.id||data.vision.state!=="success"||!data.vision.local_sound||
         !(data.vision.duration>0&&data.vision.frame_count>0)||!Array.isArray(data.vision.segments)||
         !data.vision.segments.length||!Array.isArray(data.dimensions)||data.dimensions.length!==7)throw Error();
      paintVision(s,row,data);
      const evidence=body.querySelector(".ref-sound-evidence");
      if(evidence)evidence.open=true;
    }catch{
      if(current())note.textContent="未能确认分析结果。请重新打开报告核对记录后再试。";
    }finally{
      s.sending.delete(item.content_id);delete body.dataset.sending;
      if(form.isConnected){
        form.reset();input.disabled=false;check.disabled=submit.disabled=true;
      }
    }
  };
}
function paintVision(s,row,data){
  const body=row.querySelector(".ref-analysis"),item=s.items[row.dataset.index];
  if(data.content_id!==item.content_id||data.snapshot_id!==item.snapshot_id)throw Error("视频快照已更新，请刷新数据");
  const v=data.vision||{},state=Object.hasOwn(stages,v.state)?v.state:"idle";
  const timeline=Array.isArray(v.segments)?v.segments:[];
  const complete=state==="success"&&v.duration>0&&v.frame_count>0&&timeline.length&&data.dimensions?.length===7;
  const stage=state==="success"&&!complete?"partial":state;
  const details=[v.model||providerNames[v.provider],v.duration>0?timecode(v.duration):"",v.frame_count>0?v.frame_count+" 帧":"",
    Number.isInteger(v.calls)?v.calls+" 次请求":""].filter(Boolean);
  row.querySelector(".ref-stage").innerHTML=stageBadge(stage);
  const message=stage==="idle"?"搜索结果只用于筛选候选。须完整观看并分析画面后才能查看报告。":
    stage!==state?"缺少全片证据，暂不显示报告。":v.message||"";
  body.dataset.loaded="yes";body.dataset.state=stage;
  body.innerHTML=`<div class="ref-vision-state" role="status">
      <div class="ref-line">${stageBadge(stage)}<span class="ref-muted">${esc(details.join(" · "))}</span></div>
      ${message?`<div>${esc(message)}</div>`:""}
      ${busy(stage)?'<progress aria-label="正在处理本片"></progress>':""}
      ${stage==="blocked"?'<div class="ref-muted">请核对平台登录、视频是否可观看和模型配置。平台要求验证时请在所选 Chrome 窗口内完成。</div>':""}
    </div>`;
  if(!complete){
    if(!busy(stage))body.insertAdjacentHTML("beforeend",v.locked||state==="success"?
      '<div class="ref-muted">本片已锁定。请先核对模型服务商的调用记录与费用，避免重复扣费。</div>':consent(s));
    return;
  }
  item.vision_state="success";paintOptions(s,row);
  const levels={verified:badge("画面证据","accent"),inferred:badge("推断","warn"),missing:badge("暂无数据")};
  body.insertAdjacentHTML("beforeend",`<div class="ref-muted">平台观片全程静音，视觉模型只接收无声画面。配音与音乐另查字幕、平台标注及核验资料。${v.local_sound?"本报告另含本机原件的声音分类证据。":"尚无本机原件的声音分类证据。"}</div>
    ${v.annotations?.clock==="player"?'<div class="ref-muted">按作品页进度条和整秒片长估算时码，复核时请对照原片。</div>':""}
    ${v.summary?`<h3>全片概览</h3><div>${esc(v.summary)}</div>`:""}
    <a class="ref-report-link" href="?reference=${encodeURIComponent(item.content_id)}#videoSearch">单独查看本片拆解</a>
    ${window.ReferenceShelves?.button({...item,carrier_type:"video",boxes:["structure"]})||""}
    <h3>分段观察</h3>
    <ol class="ref-timeline">${timeline.map(seg=>`<li>
      <span>${timecode(seg.start)}–${timecode(seg.end)}</span><div>${esc(seg.summary)}
      ${seg.readings?.length?`<details><summary>查看 ${seg.readings.length} 帧依据</summary>${seg.readings.map(x=>`<p>${esc(x.at)} 秒 · ${esc(x.note)}</p>`).join("")}</details>`:""}</div></li>`).join("")}</ol>
    ${soundEvidence(v.local_sound)}${soundForm(v)}
    <h3>七维拆解</h3>`+data.dimensions.map(d=>`<section>
      <div class="ref-line"><strong>${esc(d.label)}</strong>${d.basis?badge(d.basis,d.status==="verified"?"accent":"warn"):levels[d.status]||levels.missing}</div>
      <div>${esc(d.summary||"暂无数据")}</div>
      ${d.evidence?.length?`<ul class="ref-muted ref-evidence">${d.evidence.map(note=>`<li>${esc(note)}</li>`).join("")}</ul>`:""}
      ${d.key==="voice"?'<a class="ref-report-link" href="#voiceAnalysis">查看配音核验与人声测量</a>':d.key==="music"?'<a class="ref-report-link" href="#musicAnalysis">查看曲目资料与样本使用频次</a>':""}
      ${canWrite()&&["voice","music"].includes(d.key)?button("observation",d.key==="voice"?"登记本片配音":"登记本片曲目",'data-page="'+d.key+'Analysis"'):""}
      ${d.advice?`<div class="ref-tip">建议 · ${esc(d.advice)}</div>`:""}
    </section>`).join(""));
  bindSound(s,row,v);
}
function stopPoll(s,body){
  clearTimeout(s.polls.get(body));s.polls.delete(body);
}
async function readVision(s,row,approval){
  const body=row.querySelector(".ref-analysis"),item=s.items[row.dataset.index];
  if(!active(s)||!body.isConnected||!item||s.sending.has(item.content_id))return;
  stopPoll(s,body);
  const request=String(Number(body.dataset.request||0)+1);body.dataset.request=request;
  if(approval){
    s.sending.add(item.content_id);body.dataset.sending="";
    body.textContent="正在提交本片授权…";
  }else if(!body.dataset.loaded){body.textContent="正在核对全片观看记录…";}
  try{
    const data=await (approval?api("references/watch","POST",approval):api("references/analysis/"+encodeURIComponent(item.content_id)));
    if(!active(s)||!body.isConnected||body.dataset.request!==request)return;
    const wasBusy=busy(body.dataset.state);
    paintVision(s,row,data);
    if(busy(body.dataset.state)&&!body.hidden){
      s.polls.set(body,setTimeout(()=>readVision(s,row),2500));
    }else if(approval||wasBusy)readStatus(s);
  }catch(e){
    if(!active(s)||!body.isConnected||body.dataset.request!==request)return;
    delete body.dataset.loaded;
    body.dataset.state="error";
    body.innerHTML=`<div class="ref-error" role="alert">${approval?"提交结果待确认，请先核对任务状态。":""}${esc(e.message)}
      ${button("retry-analysis","重新读取状态")}</div>`;
  }finally{
    if(approval){s.sending.delete(item.content_id);delete body.dataset.sending;}
  }
}
function toggleAnalysis(s,row,b){
  const body=row.querySelector(".ref-analysis");
  body.hidden=!body.hidden;b.setAttribute("aria-expanded",String(!body.hidden));
  b.textContent=body.hidden?"全片拆解":"收起拆解";
  if(body.hidden){
    stopPoll(s,body);body.querySelector(".ref-consent")?.reset();
    const file=body.querySelector(".ref-sound input[type=file]");
    if(file&&!file.disabled){file.value="";file.dispatchEvent(new Event("change"));}
    return;
  }
  readVision(s,row);
}
function billing(provider){
  return provider==="codex"?"我同意使用本机已登录的 Codex 账号额度进行联网分析，不自动切换到付费 API。":"我批准本片在上述次数内按量付费。次数上限不等于金额上限。";
}
function canApprove(s,f){
  const p=f.elements.provider.value,n=f.elements.calls.valueAsNumber;
  const limits=s.status?.vision;
  return admin()&&s.status?.browser?.available&&s.status.providers.some(m=>m.id===p&&m.configured)
    &&Number.isInteger(n)&&n>0&&n<=Math.min(limits.max_calls,p==="codex"?limits.codex_remaining:limits.remaining)
    &&f.elements.rights.checked&&f.elements.paid.checked;
}
function submitVision(s,f){
  if(!active(s)||!canApprove(s,f))return;
  const row=f.closest(".ref-result"),item=s.items[row.dataset.index];
  if(!item||s.searching||s.sending.has(item.content_id)||row.querySelector(".ref-analysis").hidden)return;
  readVision(s,row,{content_id:item.content_id,snapshot_id:item.snapshot_id,provider:f.elements.provider.value,
    authorized:true,approve_calls:f.elements.calls.valueAsNumber});
}
async function search(s){
  if(s.saving){toast("正在保存参考，请稍后搜索");return;}
  const seq=++s.searchId,query=s.input.value.trim(),platform=s.find("#ref-platform").value;
  const params=new URLSearchParams();
  if(s.work)params.set("work",s.work);
  else if(s.watched)params.set("watched","1");
  else if(query||s.hasRequested)params.set("q",query);
  s.find('[data-ref="recent-watches"]').setAttribute("aria-pressed",String(!!s.watched));
  s.find('[data-ref="return-search"]').hidden=!(s.work||s.watched);
  s.hasRequested=true;
  if(platform)params.set("platform",platform);
  const feedback=s.find("#ref-feedback"),results=s.find("#ref-results");
  s.searching=true;feedback.textContent="正在匹配参考视频…";results.setAttribute("aria-busy","true");
  try{
    const data=await api("references/search"+(params.size?"?"+params:""));
    if(!active(s)||s.searchId!==seq)return;
    s.query=s.work||s.watched?query:data.query||query;
    if(s.input.value.trim()===query){s.input.value=s.query;s.input.dispatchEvent(new Event("input"));}
    const intent=data.intent||{};
    const labels=[...(intent.topics||[]),...(intent.dimensions||[]),...(intent.recent?[intent.days?"近 "+intent.days+" 天":"近期发布"]:[])];
    feedback.textContent="";
    const serialized=JSON.stringify([data,s.watched,s.work]);
    if(serialized===s.rendered)return;
    s.polls.forEach(timer=>clearTimeout(timer));s.polls.clear();
    s.rendered=serialized;s.items=data.items;
    results.innerHTML=`<div class="ref-line ref-summary">
      <h2>${s.work?"指定视频":s.watched?"观片记录":"推荐视频"} <span>${s.items.length}${data.total>s.items.length?` / ${esc(data.total)}`:""}</span></h2>
      ${[...new Set(labels)].map(t=>badge(t)).join("")}
      </div>${data.notice?`<p class="ref-muted">${esc(data.notice)}</p>`:""}
      <div class="ref-grid">${s.items.map(resultHTML).join("")}</div>
      ${s.items.length?"":`<div class="ops-panel ref-empty"><strong>暂无匹配视频</strong><div>试试缩短需求、切换平台，或稍后再查。</div></div>`}`;
    for(const row of results.querySelectorAll(".ref-result"))paintOptions(s,row);
    if(s.work&&data.items.length===1)results.querySelector('[data-ref="analysis"]').click();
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
  const credentials=s.find("#ref-credentials");
  if(credentials){
    credentials.onsubmit=e=>{e.preventDefault();saveCredential(s,false);};
    credentials.elements.provider.onchange=()=>{credentials.elements.key.value="";s.find("#ref-config-note").textContent="";};
    s.find("#ref-config").ontoggle=e=>{if(!e.target.open)credentials.elements.key.value="";};
  }
  s.root.onsubmit=e=>{
    if(e.target.matches(".ref-consent")){e.preventDefault();submitVision(s,e.target);}
  };
  function updateConsent(e){
    const form=e.target.closest(".ref-consent");
    if(!form)return;
    if(e.target.name==="provider"){
      const provider=e.target.value,limits=s.status.vision;
      const max=Math.min(limits.max_calls,provider==="codex"?limits.codex_remaining:limits.remaining);
      form.elements.calls.max=max;form.elements.calls.placeholder="1～"+max;
      form.querySelector("[data-ref-remaining]").textContent=max;
      form.querySelector("[data-ref-billing]").textContent=billing(provider);
      form.querySelector("[data-ref-api]").hidden=provider==="codex";
    }
    if(["provider","calls"].includes(e.target.name)){
      form.elements.rights.checked=false;form.elements.paid.checked=false;
    }
    form.querySelector('[data-ref="watch"]').disabled=!canApprove(s,form);
  }
  s.root.oninput=updateConsent;
  function resetView(){
    s.work="";s.watched=false;
    const url=new URL(location.href);
    if(url.searchParams.has("reference")){
      url.searchParams.delete("reference");history.replaceState(null,"",url);
    }
  }
  s.find("#ref-form").onsubmit=e=>{e.preventDefault();resetView();search(s);};
  s.find("#ref-platform").onchange=()=>search(s);
  s.input.oninput=()=>{
    const b=s.find('[data-ref="update"]');
    if(b)b.hidden=!s.status.enabled||s.input.value.trim()===s.status.query;
  };
  s.root.onchange=e=>{
    updateConsent(e);
    if(!e.target.matches(".ref-options input"))return;
    const row=e.target.closest(".ref-result");row.dataset.dirty="";
    row.querySelector('[data-ref="save"]').disabled=!row.querySelector("input:checked:not(:disabled)");
    row.querySelector(".ref-save-note").textContent="";
  };
  s.root.onclick=e=>{
    const b=e.target.closest("[data-ref]");
    if(!b||b.disabled||!active(s))return;
    const action=b.dataset.ref,row=b.closest(".ref-result");
    if(action==="recent-watches"){resetView();s.watched=true;search(s);}
    if(action==="return-search"){resetView();s.hasRequested=!!s.input.value.trim();search(s);}
    if(action==="collect")resetView();
    if(action==="example"){resetView();s.input.value=examples[b.dataset.index][1];s.input.oninput();search(s);}
    if(action==="refresh")refresh(s);
    if(action==="open")openSite(s,b.dataset.platform);
    if(action==="connect-main"&&admin()){
      const fingerprint=document.documentElement.dataset.referenceFingerprint;
      if(fingerprint&&confirm("确认当前 Chrome 窗口为 AI教培专用？绑定后仅此账号接收网页任务。")){
        api("references/browser","POST",{primary:true,fingerprint}).then(()=>readStatus(s)).catch(e=>toast(e.message));
      }
    }
    if(action==="dedicated"&&admin()&&confirm("解除当前账号绑定并切换到独立 Chrome 窗口？")){
      api("references/browser","POST",{primary:false}).then(()=>readStatus(s)).catch(e=>toast(e.message));
    }
    if(action==="delete-key")saveCredential(s,true);
    if(action==="retry-boxes")readBoxes(s);
    if(action==="retry-status")readStatus(s);
    if(action==="analysis")toggleAnalysis(s,row,b);
    if(action==="observation"&&canWrite()){
      const id=s.items[row.dataset.index].content_id;
      LocalOps.openObservation(b.dataset.page,id).catch(err=>toast(err.message));
    }
    if(action==="retry-analysis")readVision(s,row);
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
    statusId:0,searchId:0,boxId:0,saving:0,items:[],polls:new Map(),sending:new Set()};
  const work=new URLSearchParams(location.search).get("reference");
  if(work&&/^[A-Za-z0-9:_-]{1,128}$/.test(work))s.work=work;
  bind(s);paintBoxes(s);
  return refresh(s);
}
document.addEventListener("reference-boxes-saved",()=>{if(active(session))readBoxes(session);});
document.addEventListener("reference-connected",()=>{
  const s=session;
  if(active(s))setTimeout(()=>{if(active(s))readStatus(s);},300);
});
window.ReferenceSearch={show,editing,clear};
})();
