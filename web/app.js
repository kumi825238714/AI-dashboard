"use strict";
const $=s=>document.querySelector(s);
const esc=v=>String(v??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const names={douyin:"抖音",xiaohongshu:"小红书",bilibili:"哔哩哔哩",webintel:"行业资讯"};
const marks={douyin:"抖",xiaohongshu:"红",bilibili:"B",webintel:"讯"};
const states={fresh:"新鲜",success:"成功",partial:"部分可用",blocked:"受限",failed:"失败",idle:"尚未运行",queued:"待执行",running:"执行中",approval:"待费用审批",review:"待内容审核",rejected:"已驳回",stale:"历史数据"};
const kinds={reference_page:"本机网页搜集",reference_vision:"全片视觉分析",video_structure:"视频结构拆解",competitor_scan:"同行库存分析",competitor_research:"同行异常作品研究",score:"热点价值评分",classify:"热点分类",collect:"平台采集",import:"来源导入",trend:"趋势分析",market:"市场研究",topics:"选题筛选",daily:"每日行动",script:"短视频脚本",seedance_prompt:"视频生成提示词"};
const scopes={hot:"热点榜单",keyword:"关键词",account:"指定账号",snapshot:"补拍快照",import:"导入",topic:"指定话题",comments:"笔记评论"};
const roles={viewer:"只读查看",editor:"内容运营",admin:"管理员"};
const nav=[["home","▦","情报总览"],["content","▤","平台情报"],["news","◎","行业资讯"],["governance","◫","数据治理"],["hotspots","◇","教培热点"],["valueScores","Σ","热点价值评分"],["competitors","◎","同行监控"],["tasks","◷","任务调度"],["keywords","⌗","关键词中心"],["settings","⚙","调度设置"]];
const S={page:window.Dashboard14 ? "overview" : "home",platform:"",search:"",overview:null,items:[],tasks:[],terms:[],statuses:[]};
const when=t=>t==null?"—":new Date(t*1000).toLocaleString("zh-CN",{timeZone:"Asia/Shanghai",hour12:false});
const val=v=>v==null?"—":typeof v==="number"?v.toLocaleString("zh-CN"):String(v);
const badge=s=>`<span class="badge ${esc(s)}">${esc(states[s]||s)}</span>`;
const br=p=>`<span class="brand ${esc(p)}">${esc(marks[p])}</span>${esc(names[p])}`;
const details=(label,obj)=>`<details><summary>${esc(label)}</summary><pre>${esc(JSON.stringify(obj,null,2))}</pre></details>`;
const btn=(txt,action,arg="",cls="")=>`<button type="button" class="${cls}" data-action="${action}" data-id="${esc(arg)}">${esc(txt)}</button>`;
const link=(title,href)=>/^https?:\/\//i.test(href||"")?`<a target="_blank" rel="noreferrer" href="${esc(href)}">${esc(title)}</a>`:"—";
const select=(options,v)=>Object.entries(options).map(([k,n])=>`<option value="${esc(k)}" ${k===v?"selected":""}>${esc(n)}</option>`).join("");
const input=(label,key,v="",type="text",more="")=>`<label>${esc(label)}<input name="${key}" type="${type}" value="${esc(v)}" ${more}></label>`;
const check=(label,key,on)=>`<label class="check"><input name="${key}" type="checkbox" ${on?"checked":""}>${esc(label)}</label>`;
const list=v=>v.split(/[\n，,]/).map(s=>s.trim()).filter(Boolean);
const canWrite=()=>["editor","admin"].includes(S.overview?.role);
const admin=()=>S.overview?.role==="admin";
// Native progress elements keep this layer compatible with style-src 'self'.
window.ProgressUI=(()=>{
 const active=new Map();
 const clock=seconds=>{const n=Math.max(0,Math.floor(seconds||0));return `${String(Math.floor(n/60)).padStart(2,"0")}:${String(n%60).padStart(2,"0")}`;};
 const stagesOf=stages=>(stages||["准备上下文","执行分析","核验与保存"]).map((s,i)=>typeof s==="string"?{key:String(i),label:s}:s);
 const targetNode=target=>typeof target==="string"?document.querySelector(target):target;
 function markup(s,compact=false){
   const pct=Math.round(s.progress_pct),count=Math.min(4,s.stages.length);
   const steps=Array.from({length:count},(_,i)=>({...s.stages[Math.floor(i*s.stages.length/count)],start:Math.floor(i*s.stages.length/count)}));
   const current=Math.max(0,steps.findLastIndex(step=>step.start<=s.stage_index));
   return `<section class="ops-progress-card ${compact?"ops-progress-compact":""} ${s.state==='failed'?'ops-progress-failed':''}" data-op-id="${esc(s.opId)}" data-stage="${s.stage_index}" data-state="${s.state}" aria-label="${esc(s.title)}" aria-live="polite"><div class="ops-progress-head"><div><span class="ops-progress-badge">${s.state==='failed'?'执行失败':s.state==='success'?'已完成':`阶段 ${current+1} / ${steps.length}`}</span><h3>${esc(s.title)}</h3><p>${esc(s.detail||s.stages[s.stage_index]?.label||"已建立分析通道")}</p></div><strong>${pct}<small>%</small></strong></div><progress value="${pct}" max="100" aria-label="${esc(s.title)}"></progress><div class="ops-progress-stats"><span>已用时 <b data-ops-elapsed>${clock(s.elapsed_sec)}</b></span>${s.unit_total?`<span>进度 <b>${s.unit_current||0} / ${s.unit_total}</b> ${esc(s.unit_label||"")}</span>`:""}${s.eta_sec>0?`<span>预计剩余 ~${clock(s.eta_sec)}</span>`:""}</div>${compact?"":`<ol class="ops-progress-steps">${steps.map((step,i)=>`<li class="${s.state==='success'||i<current?'done':i===current?'current':'pending'}"><span>${s.state==='success'||i<current?'✓':i+1}</span>${esc(step.label)}</li>`).join("")}</ol>`}</section>`;
 }
 function layer(){
   const host=document.querySelector('dialog[open]')||document.querySelector('#layout .ops-content')||document.querySelector('#workspace');
   if(!host)return null;
   let node=document.querySelector('#ops-progress-layer');
   if(!node){node=document.createElement('div');node.id='ops-progress-layer';}
   if(node.parentNode!==host)host.prepend(node);
   return node;
 }
 function defaultTarget(){
   const dialog=document.querySelector("dialog[open]");
   const existing=dialog?.querySelector("[data-progress-slot], #prod-panel, #three-way-status")||(!dialog&&document.querySelector(".fusion-progress-slot, #yyl-progress-slot, .news-progress-slot"));
   if(existing)return existing;
   const host=dialog?.querySelector("#modalBody")||dialog||document.querySelector("#workspace");if(!host)return null;
   let slot=host.querySelector("#ops-default-progress-slot");if(!slot){slot=document.createElement("div");slot.id="ops-default-progress-slot";host.prepend(slot);}return slot;
 }
 function paint(s){
   let node=targetNode(s.target);
   if((!node&&s.target==="#ops-default-progress-slot")||(node&&!node.isConnected)){
     node=defaultTarget();s.target=node?.id?'#'+node.id:node;
   }
   if(node){let card=node.querySelector(`[data-op-id="${s.opId}"]`);const html=markup(s);if(card)card.outerHTML=html;else node.insertAdjacentHTML('afterbegin',html);}
   const top=layer();if(top){const old=top.querySelector(`[data-op-id="${s.opId}"]`);const html=markup(s,true);if(old)old.outerHTML=html;else top.insertAdjacentHTML('beforeend',html);}
 }
 function remount(){for(const s of active.values()){const node=targetNode(s.target);const top=document.querySelector('#ops-progress-layer');if((s.target==="#ops-default-progress-slot"&&!node)||(node&&!node.isConnected)||!top?.isConnected||!top.querySelector(`[data-op-id="${s.opId}"]`)||(node&&!node.querySelector(`[data-op-id="${s.opId}"]`)))paint(s);}}
 new MutationObserver(remount).observe(document.documentElement,{childList:true,subtree:true});
 function loading(title,detail="读取已保存记录"){return `<div class="ops-progress-card ops-progress-loading" data-progress-loading="1" role="status"><div class="ops-progress-head"><h3>${esc(title)}</h3><span>${esc(detail)}</span></div><progress value="38" max="100" aria-label="${esc(title)}"></progress></div>`;}
 async function run({title,stages,target,task}){
   const opId='op_'+(crypto.randomUUID?.()||Date.now().toString(36)+'_'+Math.random().toString(36).slice(2));
   const resolved=target||defaultTarget();
   const s={opId,title,stages:stagesOf(stages),target:typeof resolved==='object'&&resolved?.id?'#'+resolved.id:resolved,progress_pct:6,stage_index:0,detail:'已建立分析通道',state:'running',elapsed_sec:0,started:Date.now()};
   const slot=targetNode(s.target);for(const card of slot?.querySelectorAll(".ops-progress-card[data-op-id]")||[])if(!active.has(card.dataset.opId))card.remove();
   active.set(opId,s);paint(s);let polling=false,stopped=false;
   const update=data=>{if(stopped)return;s.progress_pct=Math.max(s.progress_pct,Math.min(99,Number(data.progress_pct)||0));for(const key of ['detail','unit_current','unit_total','unit_label','eta_sec'])if(key in data)s[key]=data[key];if(data.stages?.length&&(!stages||data.stages.length===s.stages.length))s.stages=data.stages.map((v,i)=>v.label==='后续阶段'?(s.stages[i]||v):v);s.stage_index=Math.max(s.stage_index,Math.min(s.stages.length-1,Number(data.stage_index)||0));s.elapsed_sec=(Date.now()-s.started)/1000;paint(s);};
   const poll=setInterval(async()=>{if(polling||stopped)return;polling=true;try{const r=await api(`progress/${opId}`);if(!stopped&&r.state!=='pending')update(r);}catch(e){if(!stopped){s.detail='进度连接中断：'+e.message;paint(s);}}finally{polling=false;}},350);
   const timer=setInterval(()=>{s.elapsed_sec=(Date.now()-s.started)/1000;document.querySelectorAll(`[data-op-id="${opId}"] [data-ops-elapsed]`).forEach(n=>n.textContent=clock(s.elapsed_sec));remount();},1000);
   const ctx={opId,api:(path,method='GET',body,span)=>api(path,method,body,{'X-Progress-Id':opId,...(span?{'X-Progress-Span':span.join(',')}:{})}),clientAdvance:({stageIndex,pct,detail,unitCurrent,unitTotal,unitLabel})=>update({stage_index:stageIndex,progress_pct:pct,detail,unit_current:unitCurrent,unit_total:unitTotal,unit_label:unitLabel})};
   try{const result=await task(ctx);stopped=true;s.state='success';s.progress_pct=100;s.stage_index=s.stages.length-1;s.detail='结果已保存';s.eta_sec=0;paint(s);return result;}
   catch(error){stopped=true;s.state='failed';s.detail=error.message;paint(s);throw error;}
   finally{stopped=true;clearInterval(poll);clearInterval(timer);active.delete(opId);const top=document.querySelector('#ops-progress-layer');if(s.state==='success')top?.querySelector(`[data-op-id="${opId}"]`)?.remove();if(top&&!top.children.length)top.remove();}
 }
 function focus(){document.querySelector('.ops-progress-card[data-op-id]')?.scrollIntoView({behavior:'smooth',block:'center'});}
 function title(path,body){const action=body?.action;const labels={load_benchmark_archive:"载入对标拆解报告",load_structure_report:"载入结构拆解报告",draft_step4_brief:"提炼封面排版方案",run_step1_breakdown:"全片深度拆解",sync_step1_to_pool:"同步四维参考",run_step2_prompts:"生成导演提示词",rewrite_step2_segment:"局部重写单段提示词",run_step3_remotion:"渲染动态讲解素材",run_step4_thumbnail:"生成三比例封面",run_step5_bundle:"打包后期终混素材",generate_topics:"生成选题",generate_script:"生成口播脚本",regenerate_script:"重写口播脚本",resize_script:"改编脚本时长",measure_script:"中文试读测时",generate_storyboard:"生成分镜",generate_prompt:"生成视频提示词",approve_run:"抖音三路检索与指标补全"};return labels[action]||({"structures/reports":"视频结构拆解","topic-agent/priority":"生成优先池选题","references/collect":"采集参考视频","references/auto-fill":"智能配齐参考框","references/boxes":"保存四维参考","references/manual":"保存来源与量化证据","dashboard/collect-videos":"采集前 20 视频","governance/events/rebuild":"重算热点事件","evaluation/seed":"提取标注样本"})[path]||({classify:"热点分类计算",score:"热点价值评分",competitor_scan:"同行记录分析"})[body?.kind]||"核验并保存工作台记录";}
 return {run,loading,focus,title};
})();

async function api(path,method="GET",body,progressHeaders){
 if(method!=="GET"&&!progressHeaders&&!/^(login|logout|exports\/json|references\/(next|progress|reply|watch|watch-file))$/.test(path))return ProgressUI.run({title:ProgressUI.title(path,body),task:ctx=>ctx.api(path,method,body)});
 const opt={method,headers:{"X-Local-Dashboard":"view",...progressHeaders}};
 if(method!=="GET"){opt.headers["Content-Type"]="application/json";opt.body=JSON.stringify(body||{})}
 const r=await fetch("/api/"+path,opt);const result=await r.json();
 if(r.ok&&result.progress_async&&progressHeaders?.["X-Progress-Id"]){for(;;){await new Promise(resolve=>setTimeout(resolve,350));const status=await api("progress/"+progressHeaders["X-Progress-Id"]);if(status.state==="failed")throw Error(status.detail);if(status.state==="pending")throw Error("进度记录已失效，请在任务记录核对执行结果");if(status.state==="success")break;}}
 if(!r.ok){if(r.status===401||r.status===403)toast("当前工作台没有此操作权限");const error=new Error(result.error||String(r.status));error.status=r.status;throw error}
 return result;
}
function toast(s){$("#toast").textContent=s;$("#toast").hidden=false;clearTimeout(toast.t);toast.t=setTimeout(()=>$("#toast").hidden=true,4200)}
async function saveJsonExport(payload,filename,{notify=true}={}){
 const result=await api("exports/json","POST",{filename,payload});
 if(notify&&result?.path)toast("已保存到 "+result.path);
 return result;
}
window.saveJsonExport=saveJsonExport;
function modal(title,body){$("#modalTitle").textContent=title;$("#modalBody").innerHTML=body;if(!$("#modal").open)$("#modal").showModal()}
function bindForm(fn){$("#modal form").onsubmit=async e=>{e.preventDefault();const submit=e.target.querySelector('[type="submit"]')||e.submitter;if(submit)submit.disabled=true;
 try{await fn(e.target);$("#modal").close();await refresh();toast("已保存")}catch(err){let msg=$("#modal .error");if(!msg){msg=document.createElement("p");msg.className="error";e.target.append(msg)}msg.textContent=err.message}finally{if(submit)submit.disabled=false}}}
function form(body,submit="保存"){return `<form>${body}<div><button type="submit" class="primary">${esc(submit)}</button></div></form>`}
const intro=(heading,actions="")=>`<div class="intro"><div><div class="eyebrow">${esc(new Date().toLocaleDateString("zh-CN",{timeZone:"Asia/Shanghai",year:"numeric",month:"long",day:"numeric",weekday:"long"}))}</div><h1>${esc(heading)}</h1></div><div class="actions">${actions}</div></div>`;
const panel=(head,body,action="")=>`<section class="panel"><div class="sectionhead"><h2>${esc(head)}</h2>${action}</div>${body}</section>`;
const table=(heads,rows,empty)=>rows.length?`<div class="tablewrap"><table><thead><tr>${heads.map(h=>`<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>${rows.map(row=>`<tr>${row.map(col=>`<td>${col}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`:`<div class="empty">${esc(empty)}</div>`;
function growthLabel(g){
 if(!g)return "—";
 if(g.is_fast!==null)return g.is_fast?"快速增长":"未达阈值";
 const reasons={not_applicable:"不适用（榜单词条）",no_previous_snapshot:"未知（首次观测）",short_window:"未知（窗口过短）",missing_counts:"未知（互动数缺失）",counter_decrease:"未知（计数回落）"};
 return reasons[g.reason]||"未知";
}
const videoMetrics={likes:"点赞量",comments:"评论量",favorites:"收藏量",shares:"转发量",impressions:"曝光量",views:"播放量"};
const videoValue=value=>Number.isFinite(value)&&value>=0?val(value):"暂无数据";
function videoUrl(value,cover=false){
 try{
   const u=new URL(value);
   if(u.username||u.password||!(u.protocol==="https:"||(!cover&&u.protocol==="http:")))return "";
   return esc(u.href);
 }catch{return "";}
}
function videoCard(video,{heading="",history=true}={}){
 const url=videoUrl(video.original_url),cover=videoUrl(video.cover,true);
 const author=video.author?.name||video.author?.nickname||video.author;
 const date=typeof video.published_at==="string"?Date.parse(video.published_at)/1000:video.published_at;
 const published=Number.isFinite(date)?when(date):"暂无数据";
 const title=video.title&&video.title===heading?"":`<strong class="hot-video-title">${esc(video.title||"暂无数据")}</strong>`;
 const image=cover?`<img src="${cover}" alt="原视频封面" loading="lazy" decoding="async" referrerpolicy="no-referrer">`:"";
 const original=url?`<a href="${url}" target="_blank" rel="noopener noreferrer">查看原视频<span aria-hidden="true"> ↗</span></a>`:"原视频链接 · 暂无数据";
 const counts=Object.entries(videoMetrics).map(([key,label])=>{
   const value=videoValue(video.metrics?.[key]);
   return `<div><dt>${label}</dt><dd data-metric="${key}" class="${value==="暂无数据"?"is-missing":""}">${value}</dd></div>`;
 }).join("");
 return `<article class="hot-video" data-video="${esc(video.content_id)}">
   <div class="hot-video-cover">${image}<span>封面暂无数据</span></div>
   <div class="hot-video-info">${title}
     <div class="ref-batch-tags">${(video.search_batches||[]).map(k=>`<span class="ops-tag">${esc({douyin_hot_top20:"抖音热榜 Top20",kw_ai_top20:"AI 关键词 Top20",kw_ai_edu_top20:"AI教培 Top20"}[k]||k)}</span>`).join("")}${video.in_manual_library?'<span class="ops-tag ops-fresh">已入手动库</span>':""}</div>
     <div class="hot-video-byline"><b>${esc(names[video.platform]||video.platform||"暂无数据")}</b>
       <span>${esc(typeof author==="string"&&author.trim()?author:"暂无数据")}</span><span>发布于 ${published}</span></div>
     <div class="hot-video-links">${original}${history?btn("历史快照","item",video.content_id,"link"):""}</div>
   </div><dl class="hot-video-counts">${counts}</dl><div class="video-heat">综合热度 ${["likes","comments","favorites","shares"].some(k=>Number.isFinite(video.metrics?.[k]))?val(["likes","comments","favorites","shares"].reduce((n,k)=>n+(Number.isFinite(video.metrics?.[k])?video.metrics[k]:0),0)):"暂无数据"} <small>已提供的四项互动数之和</small></div>
 </article>`;
}
document.addEventListener("error",event=>{
 if(event.target.matches?.(".hot-video-cover img"))event.target.remove();
},true);
function contentTable(items){
 const showGrowth=items.some(r=>r.platform==="douyin");
 return table(["平台","内容","作者","播放","收藏",...(showGrowth?["抖音快速增长"]:[]),"观测时间"],items.map(r=>[br(r.platform),btn(r.body.title||r.body.publisher_label||r.external_id,"item",r.id,"link"),esc(r.body.author?.name||r.body.author||"—"),val(r.metrics.views),val(r.metrics.favorites),...(showGrowth?[growthLabel(r.derived.rapid_growth)]:[]),when(r.last_seen)]),"当前筛选下暂无采集记录");
}
function tasksTable(ts){return table(["任务","输入","状态","计划执行","任务记录"],ts.map(t=>[esc(kinds[t.kind]),esc([names[t.input.platform],scopes[t.input.scope],t.input.query||t.input.target||t.input.business_id].filter(Boolean).join(" · ")||"工作区"),badge(t.state),when(t.due),btn(t.id.slice(0,8),"task",t.id,"link")]),"暂无任务")}
function taskList(){
 const tokens=location.hash==="#tokenUsage";
 if(!tokens&&location.hash!=="#aiSpend")return intro(window.Dashboard14?"Agent 运行中心":"任务调度",canWrite()?btn("创建任务","newtask","","primary"):"")+panel("执行队列",tasksTable(S.tasks),btn("刷新","refresh"));
 const tasks=S.tasks.filter(t=>["script","seedance_prompt"].includes(t.kind)&&t.input.workflow!=="dashboard_production");
 return intro(tokens?"Token 消耗":"AI 使用成本",btn("刷新","refresh"))+
   panel("按任务查看",'<p class="minor">从最近 300 条任务中筛选模型任务。点击任务记录查看'+(tokens?"输入与输出 Token":"实际费用与预留费用")+'。缺失的调用记录不计为零。</p>'+tasksTable(tasks));
}
function taskUsage(t){
 if(!["#tokenUsage","#aiSpend"].includes(location.hash))return "";
 const c=t.cost;
 if(!c)return '<p class="minor">此任务暂无模型调用记录。</p>';
 return location.hash==="#tokenUsage"?
   table(["调用方","输入 Token","输出 Token"],[[esc(c.provider||"—"),val(c.input_tokens),val(c.output_tokens)]]):
   table(["调用方","实际费用（美元）","预留费用（美元）"],[[esc(c.provider||"—"),esc(c.actual_usd??"—"),esc(c.reserved_usd??"—")]]);
}
function home(){
 const o=S.overview;
 const kpis=[["内容记录",o.content],["历史快照",o.snapshots],["待执行及运行中",o.queue],["待人工审核",o.reviews]];
 const feeds=o.sources.map(f=>`<div class="feed"><h3>${br(f.platform)}</h3>${badge(f.status)} ${badge(f.quality_status)}<p>${val(f.content_count)} 条内容 · ${f.at?when(f.at):"等待首次采集"}</p>上次成功 ${when(f.last_success_at)} · ${btn("查看来源","source",f.platform,"link")}</div>`).join("");
 const actions=S.tasks.find(t=>t.kind==="daily"&&t.state==="success")?.output?.actions||[];
 return intro("情报总览",canWrite()?btn("创建任务","newtask","","primary"):"")+`<div class="kpis">${kpis.map(([n,v])=>`<div class="kpi"><span>${n}</span><b>${val(v)}</b></div>`).join("")}</div>`+panel("平台采集状态",`<div class="feeds">${feeds}</div>`)+panel("最近采集",contentTable(S.items.slice(0,7)),btn("全部情报","nav","content","link"))+panel("每日行动",actions.length?`<div class="pad">${actions.map(a=>`<p>${esc(a.action)} ${a.source?btn("查看依据","item",a.source.content_id,"link"):""}</p>`).join("")}</div>`:'<div class="empty">等待每日行动任务生成建议。</div>',canWrite()?btn("生成建议","daily"):"");
}
function contents(){
 const videos=location.hash==="#videoDetails";
 const platforms={"":"全部平台",...names};
 if(videos)delete platforms.webintel;
 const filtered=S.items.filter(r=>(!videos||r.body.content_type==="video")&&(!S.platform||r.platform===S.platform)&&String(r.body.title||r.body.publisher_label||"").toLowerCase().includes(S.search.toLowerCase()));
 const body=videos?filtered.map(r=>videoCard(r.video||{...r.body,platform:r.platform,content_id:r.id,metrics:r.metrics,original_url:r.body.original_url||r.body.url})).join("")||'<div class="empty">当前筛选下暂无视频</div>':contentTable(filtered);
 return intro(videos?"热点视频详情":S.platform?names[S.platform]+"情报":"平台情报",canWrite()?btn("创建采集任务","newtask","","primary"):"")+`<div class="tools"><div class="filters">${Object.entries(platforms).map(([k,n])=>`<button data-action="filter" data-id="${k}" aria-current="${k===S.platform}">${n}</button>`).join("")}</div><input id="search" aria-label="筛选标题" placeholder="筛选已采集标题" value="${esc(S.search)}"></div>`+panel("内容与历史快照",body);
}
const classLabels={A:"直接教培",B:"模型与工具",C:"AI 技术与行业",D:"有教学关联的社会热点",E:"仅监控"};
const valueFactorNames = {
  relevance: "AI 教培相关度", growth: "热度增长速度", conversion: "短视频内容转化价值",
  demand: "用户学习需求", acquisition: "商业获客潜力", freshness: "热点新鲜度"
};
const valueIndicatorNames = {
  platform_heat: "平台热度", education_relevance: "教培相关度", spread_potential: "传播潜力",
  knowledge_value: "知识科普价值", acquisition_value: "课程获客价值", competition: "内容竞争程度",
  video_feasibility: "视频生成可行性", data_credibility: "数据可信度"
};
const valuePools = {priority: "优先选题", observe: "观察", low: "降低优先级", unscored: "待补数据"};
const valueStatuses = {complete: "完整", partial: "部分数据", unscorable: "无法评分"};
const valueLevels = {high: "高", medium: "中", low: "低"};
const valueView = {run: "", replayPolicy: "", page: 1};
const scoreNumber = (value, unit="") => Number.isFinite(value) ? val(value) + unit : "—";
const shortVersion = id => String(id || "").slice(0, 10);

async function readValueScores(run, policy) {
  const query = new URLSearchParams();
  if (run) query.set("run", run);
  if (policy) query.set("policy", policy);
  const path = policy ? "value-scores/backtest" : "value-scores";
  return api(path + (query.size ? "?" + query.toString() : ""));
}

async function loadValueScores() {
  const {run, replayPolicy} = valueView;
  const result = await readValueScores(run, replayPolicy);
  if (valueView.run === run && valueView.replayPolicy === replayPolicy) S.valueScores = result;
}

function valueScorePage() {
  const data = S.valueScores;
  const historyMode = Boolean(valueView.run);
  const replay = Boolean(valueView.replayPolicy);
  const actions = (historyMode ? btn("返回最新评分", "valueLatest") : "") + btn("历史与回测", "valueHistory")
    + (admin() ? btn("配置权重与阈值", "valuePolicy") : "")
    + (canWrite() ? btn("重新评分", "valueRecalculate", "", "primary") : "");
  const pageSize = 25;
  const pages = Math.max(1, Math.ceil(data.items.length / pageSize));
  valueView.page = Math.min(Math.max(1, valueView.page), pages);
  const offset = (valueView.page - 1) * pageSize;
  const columns = ["热点事件", "综合分", ...(replay ? ["原始分", "变化"] : []), "数据完整性", "置信度", "选题池", "自动优先资格"];
  const rows = data.items.slice(offset, offset + pageSize).map(item => [
    btn(item.title, "valueDetail", item.event_id, "link"), scoreNumber(item.total_score),
    ...(replay ? [scoreNumber(item.original_total_score), scoreNumber(item.score_delta)] : []),
    esc(valueStatuses[item.status]), esc(valueLevels[item.confidence_level]), esc(valuePools[item.pool]),
    item.auto_eligible ? "通过" : "未通过"
  ]);
  const summary = data.run_id ? `<p class="minor">计算于 ${when(data.computed_at ?? data.items[0]?.computed_at)} · 批次 ${esc(shortVersion(data.run_id))} · 策略 ${esc(shortVersion(data.policy.id))}${replay ? " · 回测于 " + when(data.backtested_at) : ""}</p>` : "";
  const pager = pages > 1 ? `<nav class="listing-pager" aria-label="评分页码"><button data-action="valuePrev" ${valueView.page === 1 ? "disabled" : ""}>上一页</button><span class="minor" role="status">第 ${valueView.page} / ${pages} 页</span><button data-action="valueNext" ${valueView.page === pages ? "disabled" : ""}>下一页</button></nav>` : "";
  const heading = replay ? "历史证据回测" : historyMode ? "历史评分" : "最新评分";
  return intro("热点价值评分", actions) + summary + panel(heading + " · " + val(data.items.length),
    table(columns, rows, "尚无评分结果") + pager);
}

function valueEvidence(refs) {
  if (!Array.isArray(refs) || !refs.length) return "—";
  const links = [...new Set(refs.flatMap(ref => [ref.original_url, ref.url, ref.source_url]).filter(Boolean))];
  return links.map((u, i) => link("来源 " + (i + 1), u)).join(" · ") +
    details("查看证据（" + refs.length + "）", refs);
}

function valueDetail(eventId) {
  const entry = S.valueScores.items.find(item => item.event_id === eventId);
  if (!entry) throw Error("当前批次中找不到该热点");
  const parts = Object.entries(valueFactorNames).map(([key, label]) => {
    const f = entry.factors[key];
    return [esc(label), scoreNumber(f.value), scoreNumber(f.weight, "%"), scoreNumber(f.effective_weight, "%"),
      scoreNumber(f.contribution ?? (Number.isFinite(f.value) && Number.isFinite(f.effective_weight)
        ? Math.round(f.value * f.effective_weight) / 100 : null)), esc(f.reason || "—"), valueEvidence(f.evidence)];
  });
  const independent = Object.entries(valueIndicatorNames).map(([key, label]) => {
    const indicator = entry.indicators[key];
    return [esc(label), scoreNumber(indicator.value), esc(indicator.reason || "—"), valueEvidence(indicator.evidence)];
  });
  const missing = (entry.missing || []).map(k => valueFactorNames[k] || k).join("、");
  const gate = (entry.gate_reasons || []).join("；");
  modal(entry.title, `<p><strong>综合分 ${scoreNumber(entry.total_score)}</strong> · ${esc(valueStatuses[entry.status])} · ${esc(valuePools[entry.pool])}</p>` +
    `<p>置信度 ${esc(valueLevels[entry.confidence_level])}（${scoreNumber(entry.confidence)}） · 自动优先资格${entry.auto_eligible ? "通过" : "未通过"}</p>` +
    (gate ? `<p>门禁依据　${esc(gate)}</p>` : "") + (missing ? `<p>缺失项　${esc(missing)}</p>` : "") +
    `<p class="minor">计算于 ${when(entry.computed_at)} · 策略 ${esc(shortVersion(S.valueScores.policy.id))}</p>` +
    "<h3>综合分计算</h3>" + table(["评分项", "单项分", "配置权重", "有效权重", "加权得分", "评分与扣分依据", "来源"], parts, "") +
    "<h3>独立指标</h3>" + table(["指标", "得分", "指标依据", "来源"], independent, "") +
    '<p class="hint">评分用于安排选题及生产优先级。播放量和涨粉量须按发布后的实际观测记录。</p>');
}

async function editValuePolicy() {
  const policy = await api("value-scores/policy");
  const inputs = Object.entries(valueFactorNames).map(([k, label]) =>
    '<div class="score-factor">' + input(label + "（%）", k, policy.weights[k], "number", 'min="0" max="100" step="any" required') +
    check(label + "为必填项", "required_" + k, policy.required.includes(k)) + "</div>").join("");
  const limits = input("优先选题最低分", "priority_threshold", policy.priority_threshold, "number", 'min="0" max="100" step="any" required') +
    input("观察池最低分", "observe_threshold", policy.observe_threshold, "number", 'min="0" max="100" step="any" required') +
    input("自动优先最低置信度（0–1）", "min_confidence", policy.min_confidence, "number", 'min="0" max="1" step="any" required');
  modal("评分策略", form('<fieldset><legend>权重与必填项</legend><p class="hint">权重合计须为 100%。缺少必填项时综合分留空，缺少可选项时按可用权重重算。</p>' +
    inputs + '</fieldset><fieldset><legend>入池阈值</legend>' + limits + '</fieldset>', "保存策略"));
  bindForm(async f => {
    const d = new FormData(f);
    const weights = Object.fromEntries(Object.keys(valueFactorNames).map(k => [k, Number(d.get(k))]));
    if (Math.abs(Object.values(weights).reduce((a, b) => a + b, 0) - 100) > 0.000001) throw Error("六项权重的合计须为 100%");
    await api("value-scores/policy", "PUT", {
      id: policy.id, weights, required: Object.keys(weights).filter(k => d.has("required_" + k)),
      priority_threshold: Number(d.get("priority_threshold")), observe_threshold: Number(d.get("observe_threshold")),
      min_confidence: Number(d.get("min_confidence"))
    });
  });
}

async function valueHistory() {
  const h = await api("value-scores/history");
  if (!h.runs.length) { modal("历史与回测", '<p class="empty">尚无已保存的评分批次</p>'); return; }
  const runs = Object.fromEntries(h.runs.map(r => [r.id, when(r.computed_at) + " · " + shortVersion(r.id)]));
  const policyLabel = p => "版本 " + p.version + " · " + when(p.created_at);
  const policies = Object.fromEntries(h.policies.map(p => [p.id, policyLabel(p)]));
  modal("历史与回测", `<form><label>评分批次<select name="run">${select(runs, valueView.run || S.valueScores.run_id)}</select></label>` +
    `<label>评分策略<select name="policy">${select({"":"查看当时的评分", ...policies}, valueView.replayPolicy)}</select></label>` +
    '<p class="hint">选择其他策略可用该批次保存的证据重算，并与当时的分数比较。</p><div><button class="primary" type="submit">查看结果</button></div></form>');
  const f = $("#modal form");
  f.onsubmit = async e => {
    e.preventDefault();
    const d = new FormData(f), run = d.get("run"), policy = d.get("policy");
    const submit = f.querySelector('[type="submit"]'); submit.disabled = true;
    try {
      const result = await readValueScores(run, policy);
      Object.assign(valueView, {run, replayPolicy: policy, page: 1});
      S.valueScores = result;
      $("#modal").close(); render();
    } catch (err) { toast(err.message); } finally { submit.disabled = false; }
  };
}

const peerPlatforms = {douyin:"抖音", xiaohongshu:"小红书", bilibili:"B站", weibo:"微博"};
const peerKinds = {creator:"AI 博主", institution:"培训机构", paid_knowledge:"知识付费账号", other:"其他同行"};
const peerMetrics = {views:"播放", likes:"点赞", favorites:"收藏", comments:"评论", shares:"分享", coins:"投币", danmaku:"弹幕", followers:"粉丝", reposts:"转发"};
const peerCaps = {douyin:"DataXAPI · 按次审批", xiaohongshu:"DataXAPI · 按次审批", bilibili:"B站免费公开来源", weibo:"仅授权导入"};
const peerView = {account:"",group:"",page:1};
const peerPath = id => "competitors/accounts/" + encodeURIComponent(id);

async function loadPeers() {
  const selected = peerView.account;
  const [directory, detail] = await Promise.all([api("competitors"), selected ? api(peerPath(selected)) : null]);
  S.peerDirectory = directory;
  if (peerView.account === selected) S.peerDetail = detail;
}
const peerName = (map, key) => esc(map[key] || key || "—");
const peerCurrency = price => price ? esc([val(price.amount), price.currency, price.unit].filter(Boolean).join(" ")) : "—";
function peerProof(proof) {
  if (!proof) return "—";
  return link("来源", proof.url || proof.source_url) + details("观测凭据", proof);
}
function peerMetricsText(metrics) {
  return esc(Object.entries(metrics || {}).filter(([k,v]) => k in peerMetrics && Number.isFinite(v))
    .map(([k,v]) => peerMetrics[k] + " " + val(v)).join(" · ") || "—");
}

function peersPage() {
  if (peerView.account && S.peerDetail) return peerAccountPage(S.peerDetail);
  const {accounts, groups} = S.peerDirectory;
  const groupNames = Object.fromEntries(groups.map(g => [g.id, g.name]));
  if (peerView.group && peerView.group !== "-" && !(peerView.group in groupNames)) peerView.group = "";
  const members = accounts.filter(a => !peerView.group || (a.group_id || "-") === peerView.group);
  const actions = admin() ? btn("管理分组","peerGroups") + btn("添加同行","peerEdit","","primary") : "";
  const groupFilter = `<label class="listing-topic">分组<select id="peer-group-filter">${select({"":"全部分组","-":"未分组",...groupNames},peerView.group)}</select></label>`;
  return intro("同行监控",actions) + panel("监控账号 · " + val(members.length),
    table(["平台","同行账号","类型","分组","监控状态","采集方式"], members.map(a => [
      peerName(peerPlatforms,a.platform),btn(a.name,"peerOpen",a.id,"link"),
      peerName(peerKinds,a.kind),esc(a.group_name || "未分组"),a.enabled ? "监控中" : "已暂停",esc(peerCaps[a.platform])
    ]),"当前分组没有监控账号"),groupFilter);
}

function peerAccountPage(d) {
  const a=d.account, items=d.items, summary=d.summary, frequency=d.frequency;
  const paid = ["douyin","xiaohongshu"].includes(a.platform);
  const collect = a.enabled && admin() && a.platform !== "weibo" ? btn(paid ? "申请采集审批" : "创建免费采集任务","peerCollect",a.id) : "";
  const actions = btn("账号列表","peerList") + (a.enabled && canWrite() ? btn("分析已有记录","peerScan",a.id) : "") +
    collect + (admin() ? btn("导入授权观测","peerImport",a.id) + btn("编辑账号","peerEdit",a.id) : "");
  const attempt = (d.tasks || []).find(t => t.kind === "collect");
  const meta = `<p class="minor">${peerName(peerPlatforms,a.platform)} · ${peerName(peerKinds,a.kind)} · ${esc(a.group_name || "未分组")} · ${a.enabled ? "监控中" : "已暂停"} · ${link("公开主页",a.profile_url)}</p>` +
    (attempt ? `<p>最近采集　${badge(attempt.state)} · ${when(attempt.ended || attempt.created)} · ${btn("查看任务记录","task",attempt.id,"link")}</p>` : "");
  const pages = Math.max(1,Math.ceil(items.length/25));
  peerView.page = Math.max(1,Math.min(peerView.page,pages));
  const first=(peerView.page-1)*25;
  const pagesUI = pages>1 ? `<nav class="listing-pager" aria-label="同行作品分页"><button data-action="peerPrev" ${peerView.page===1?"disabled":""}>上一页</button><span>第 ${peerView.page} / ${pages} 页</span><button data-action="peerNext" ${peerView.page===pages?"disabled":""}>下一页</button></nav>` : "";
  const recent = table(["作品与历史","发布时间","最近观测","分类","时长（秒）","互动"],
    items.slice(first,first+25).map(r=>[btn(r.title || r.external_id,"peerItem",r.external_id,"link"),
      when(r.published_at),when(r.observed_at),esc(r.category || "—"),scoreNumber(r.duration_seconds),
      peerMetricsText(r.metrics)]),"尚无该账号可核验的作品") + pagesUI;
  const followerRows = d.follower_history.map(r=>[when(r.at),scoreNumber(r.followers),
    scoreNumber(r.change),peerProof(r.evidence)]);
  const top = (summary.performance || []).map(p=>[link(p.title || p.external_id,p.url),peerName(peerMetrics,p.metric),scoreNumber(p.value)]);
  const questionRows = (summary.questions || []).map(q=>[esc(q.question),val(q.sample_count),details("查看依据",q.evidence)]);
  const anomalies = d.anomalies.map(r=>[link(r.title||r.external_id,r.url),peerName(peerMetrics,r.metric),scoreNumber(r.value),
    scoreNumber(r.median),scoreNumber(r.ratio),val(r.sample_count),when(r.observed_at),peerProof(r.evidence)+details("对比作品",r.baseline)]);
  return intro(a.name,actions)+meta+panel("历史作品 · "+val(items.length),recent)+panel("更新与竞争动向",
    '<div class="pad">'+
    `<p>可核验发布时间的作品 ${val(frequency.sample_count)} 条 · 每周发布 ${scoreNumber(frequency.posts_per_week)} 条</p>`+
    `<p class="minor">发布窗口　${when(frequency.first_published_at)} ～ ${when(frequency.last_published_at)}</p>`+
    `<p>内容方向　${esc((summary.categories || []).map(c=>c.category+"（"+c.count+"）").join("、") || "暂无分类证据")}</p>`+
    `<p>竞争情况　${esc(summary.competition || "缺少可比样本")}</p><p>需求缺口　${esc(summary.unmet_demand || "暂无明确缺口证据")}</p>`+
    (summary.competition_samples?.length ? details("竞争方向依据",summary.competition_samples) : "") +
    (summary.unmet_demand_samples?.length ? details("需求缺口依据",summary.unmet_demand_samples) : "") +
    '</div>')+panel("表现较好的作品",table(["作品","平台指标","原始值"],top,"暂无可比较的作品指标"))+
    panel("粉丝变化",table(["观测时间","粉丝数","变化","依据"],followerRows,"尚无可核验的粉丝记录"))+
    panel("常见问题",table(["公开问题","样本数","来源"],questionRows,"尚无已取得的公开提问"))+
    panel("异常高表现作品",table(["作品","对比指标","观测值","基线中位数","倍率","样本数","观测时间","依据"],anomalies,"暂无达到阈值的作品"))+
    panel("研究任务",table(["任务","状态","创建时间"],(d.research_tasks || []).map(t=>[
      btn(shortVersion(t.id),"task",t.id,"link"),badge(t.state),when(t.created)]),"暂无研究任务"));
}

function peerItem(id) {
  const r=S.peerDetail.items.find(item=>item.external_id===id);
  if (!r) throw Error("当前账号找不到该作品");
  const properties = [["内容分类",r.category],["标题形式",r.title_format],["封面风格",r.cover_style],
    ["推广方式",r.promotion],["课程定位",r.course_position]].map(([name,value])=>[name,esc(value || "—")]);
  properties.push(["公开价格",peerCurrency(r.price)],["视频时长（秒）",scoreNumber(r.duration_seconds)],
    ["已取得的问题",esc((r.real_questions || []).join("、") || "—")] );
  modal(r.title||r.external_id,`<p>${link("作品原文",r.url)} · 发布于 ${when(r.published_at)}</p>`+
    table(["维度","最新观测"],properties,"")+ "<h3>历次观测</h3>"+
    table(["观测时间","互动","价格","来源"],(r.history||[]).map(h=>[
      when(h.observed_at),peerMetricsText(h.metrics),peerCurrency(h.price),peerProof(h.evidence)]),"尚无历史快照"));
}

async function editPeer(id) {
  const a=S.peerDirectory.accounts.find(x=>x.id===id);
  const groups=Object.fromEntries(S.peerDirectory.groups.map(g=>[g.id,g.name]));
  const platform = a ? `<p>${peerName(peerPlatforms,a.platform)} · ${esc(a.external_id)}</p>` :
    `<label>平台<select name="platform">${select(peerPlatforms,"douyin")}</select></label>`+
    input("平台账号 ID","external_id","","text","required");
  const body=platform+input("账号名称","name",a?.name || "","text","required")+
    `<div class="row"><label>类型<select name="kind">${select(peerKinds,a?.kind || "creator")}</select></label><label>分组<select name="group_id">${select({"":"未分组",...groups},a?.group_id || "")}</select></label></div>`+
    input("监控间隔（分钟）","interval_minutes",a?.interval_minutes ?? 120,"number",'min="1" max="525600" required')+
    '<div class="row">'+input("异常基线最少作品数","min_samples",a?.min_samples ?? 5,"number",'min="2" max="100000" required')+
    input("异常高表现倍率（大于 1）","outlier_ratio",a?.outlier_ratio ?? 3,"number",'min="1" max="1000000" step="any" required')+'</div>'+
    check("启用监控","enabled",a?.enabled ?? true) +
    '<p class="hint">按周期分析已入库作品。B站同时尝试免费账号采集；抖音和小红书的付费采集需逐次审批。</p>';
  modal(a ? "编辑同行账号" : "添加同行账号",form(body)+(a ? btn("移除监控账号","peerDelete",id,"link") : ""));
  bindForm(async f=>{
    const fields=Object.fromEntries(new FormData(f));
    const payload={...fields,group_id:fields.group_id || null,enabled:f.elements.enabled.checked,
      interval_minutes:Number(fields.interval_minutes),min_samples:Number(fields.min_samples),outlier_ratio:Number(fields.outlier_ratio)};
    await api(a ? peerPath(id) : "competitors/accounts",a?"PUT":"POST",payload);
  });
}

function peerGroups() {
  modal("同行分组",btn("新建分组","peerGroupEdit")+table(["名称","操作"],S.peerDirectory.groups.map(g=>[
    esc(g.name),btn("改名","peerGroupEdit",g.id)+btn("删除","peerGroupDelete",g.id)]),"暂无分组"));
}
function peerGroupEdit(id) {
  const g=S.peerDirectory.groups.find(row=>row.id===id);
  modal(g ? "修改分组" : "新建分组",form(input("名称","name",g?.name || "","text","required")));
  bindForm(f=>api(g?"competitors/groups/"+encodeURIComponent(id):"competitors/groups",g?"PUT":"POST",{name:f.elements.name.value}));
}
function peerImport(id) {
  const example={external_id:"作品原生 ID",author_id:S.peerDetail.account.external_id,title:"原文标题",
    url:"作品原始链接",observed_at:"实际观测时间（含时区）",provenance:"授权资料出处",
    metrics:{likes:null,followers:null},real_questions:null,price:null};
  modal("导入授权作品观测",form('<label>单次观测 JSON<textarea name="record" rows="11" required></textarea></label>'+
    details("查看字段示例",example)+
    '<p class="hint">可选字段包括 published_at、media_type、duration_seconds、category、title_format、cover_style、promotion、course_position。价格使用 amount、currency、unit。缺失值可省略或填 null。</p>',"保存观测"));
  bindForm(async f=>{
    let record;
    try {record=JSON.parse(f.elements.record.value);} catch {throw Error("请输入有效的 JSON 对象");}
    if (!record || typeof record!=="object" || Array.isArray(record)) throw Error("每次导入一个作品观测对象");
    await api(peerPath(id)+"/observations","POST",record);
  });
}

async function peerAction(action,id) {
  if(action==="peerEdit")return editPeer(id);
  if(action==="peerGroups")return peerGroups();
  if(action==="peerGroupEdit")return peerGroupEdit(id);
  if(action==="peerImport")return peerImport(id);
  if(action==="peerItem")return peerItem(id);
  if(action==="peerOpen" || action==="peerList"){
    const selected=action==="peerOpen"?id:"";
    const detail=selected ? await api(peerPath(selected)) : null;
    Object.assign(peerView,{account:selected,page:1});S.peerDetail=detail;render();return;
  }
  if(action==="peerNext" || action==="peerPrev"){peerView.page += action==="peerNext"?1:-1;render();return;}
  if(action==="peerDelete" || action==="peerGroupDelete"){
    const account=action==="peerDelete";
    if(!confirm(account?"确认移除这个监控账号？":"确认删除分组？组内账号将转入未分组。"))return;
    await api(account?peerPath(id):"competitors/groups/"+encodeURIComponent(id),"DELETE");
    if(account)Object.assign(peerView,{account:"",page:1});
    $("#modal").close();await refresh();return;
  }
  if(action==="peerScan" || action==="peerCollect"){
    const scan=action==="peerScan";
    const task=scan ? await api("tasks","POST",{kind:"competitor_scan",input:{account_id:id}}) :
      await api(peerPath(id)+"/collect","POST",{});
    S.page="tasks";await refresh();toast("已创建任务 · "+shortVersion(task.id));return;
  }
}

function hotspotsPage(){
 const add=canWrite()?btn("运行分类任务","classify"):"";
 const actions=add+(admin()?btn("人工标注与评测","evaluation"):"");
 return intro("教培热点",actions)+panel("热点卡",table(["事件","教培分类","受众","相关度","置信度","推荐动作"],(S.cards||[]).map(c=>[btn(c.title,"hotspot",c.id,"link"),esc(c.category+" · "+classLabels[c.category]),esc(c.audience.join("、")),val(c.score),val(c.confidence),esc(c.action)]),"尚无可分类的来源"));
}
function showCard(id){
 const c=S.cards.find(x=>x.id===id);
 const sources=c.sources.map(s=>link(names[s.platform]||s.platform,s.original_url||s.url)).join(" · ");
 modal(c.title,`<p>${esc(c.category+" · "+classLabels[c.category])} · ${esc(c.lifecycle)} · 首次发现 ${when(c.first_seen)}</p><p>${esc(c.summary||"")}</p><p>${esc(c.reason)}</p>${sources}<p>${esc(c.action)}</p>`+
 details("学习者和可讲知识点",{受众:c.audience,知识点:c.knowledge_points,教学切口:c.teaching_angle})+
 details("真实问题、风险和评判依据",{问题:c.real_questions,风险:c.risks,维度:c.dimensions,来源:c.sources})+
 (c.category==="D"&&admin()?btn("审核关联自然度与风险","reviewHotspot",id):""));
}
function reviewCard(id){
 const c=S.cards.find(x=>x.id===id);
 modal("审核教学关联",form(check("现有来源支持自然的教学关联","naturalness",false)+check("风险核验通过","risk",false)+input("核验依据","note","","text","required")));
 bindForm(async f=>api("hotspots/review/"+id,"POST",{version:c.version,naturalness:f.elements.naturalness.checked,risk:f.elements.risk.checked,note:f.elements.note.value}));
}
async function evaluationDesk(){
 const [rows,r]=await Promise.all([api("evaluation/samples"),api("evaluation/results")]);
 S.blindSamples=rows;
 modal("人工标注与评测",btn("从已有来源抽样","seedLabels")+" "+btn("查看 Codex 标注","assistedLabels")+`<p>已标 ${val(r.labeled)} / ${val(r.total)} · 准确率 ${r.accuracy==null?"待标注":(100*r.accuracy).toFixed(1)+"%"} · 相关度平均绝对误差 ${val(r.relevance_mae)}</p><p>Codex 辅助标注 ${val(r.by_origin?.codex?.labeled||0)} 条 · 分类一致率 ${r.by_origin?.codex?.accuracy==null?"—":(100*r.by_origin.codex.accuracy).toFixed(1)+"%"} · 相关度平均绝对误差 ${val(r.by_origin?.codex?.relevance_mae)}</p>`+
 table(["样本","来源","标注"],rows.map(s=>[esc(s.title),esc(s.kind==="content"?"已采集内容":"验收情境"),btn(s.label?"复核标注":"独立标注","labelSample",s.id)]),"暂无盲标样本")+details("人工标注的分类覆盖及混淆矩阵",{覆盖不足:r.missing_classes,混淆矩阵:r.confusion_matrix}));
}
function labelSample(id){
 const s=S.blindSamples.find(x=>x.id===id),l=s.label||{};
 modal("独立标注",`<p>${esc(s.title)}</p><p>${esc(s.text||"")}</p><p>${s.source_url?link("原始来源",s.source_url):esc(s.source)}</p>`+
 form(`<label>分类<select name="category" required><option value="">请选择</option>${select(classLabels,l.category||"")}</select></label>`+input("教培相关度（0–100）","relevance",l.relevance??"","number",'min="0" max="100" required')+input("标注者","annotator","","text","required")));
 bindForm(async f=>api("evaluation/label/"+id,"POST",{category:f.elements.category.value,relevance:Number(f.elements.relevance.value),annotator:f.elements.annotator.value,expected_version:l.version||0}));
}
function governance(){
 const {events,candidates}=S.governance;
 return intro("数据治理",admin()?btn("审核合并或拆分","eventDecision")+" "+btn("重算事件","rebuildEvents"):"")+
 panel("来源事件",table(["事件","平台","首个观测平台","内容数","来源"],events.map(e=>[esc(e.title),esc(e.platforms.map(p=>names[p]||p).join("、")),esc((e.first_platforms||[e.first_platform]).map(p=>names[p]||p).join("、")||"—"),val(e.content_count),e.members.map(m=>btn(m.title||m.id,"item",m.id,"link")).join(" ")]),"尚无数据"))+
 panel("待审核的相似内容",table(["内容一","内容二","置信度","依据"],candidates.map(c=>[btn(c.left,"item",c.left,"link"),btn(c.right,"item",c.right,"link"),val(c.confidence),esc((c.reasons||[]).join("、"))]),"暂无待审核候选"));
}
function eventDecision(){
 const members=S.governance.events.flatMap(e=>e.members),choices=Object.fromEntries(members.map(m=>[m.id,m.title||m.id]));
 modal("审核事件归属",form(`<label>内容一<select name="left">${select(choices,"")}</select></label><label>内容二<select name="right">${select(choices,"")}</select></label><label>决定<select name="action">${select({merge:"合并到同一事件",split:"拆分成不同事件"},"merge")}</select></label>`));
 bindForm(async f=>{await api("governance/events/decision","POST",Object.fromEntries(new FormData(f)))});
}
function auditWindows(data){
 const windowStatus={observed:"有完整观测",partial:"部分指标可算",no_snapshot:"尚无观测",no_baseline:"缺少早期观测",outside_tolerance:"窗口偏差过大",not_applicable:"不适用"};
 const labels={"1h":"1 小时","6h":"6 小时","24h":"24 小时","7d":"7 天","30d":"30 天"};
 return `<h3>数据质量</h3>${badge(data.quality.status)} · 上次成功 ${when(data.quality.last_success_at)} · 置信度 ${val(data.quality.confidence)}`+
 table(["对照窗口","实际跨度（秒）","互动变化","状态"],Object.entries(data.windows).map(([key,w])=>[esc(labels[key]||key),val(w.actual_seconds),esc(Object.entries(w.change||{}).filter(([,v])=>v!=null).map(([k,v])=>k+" "+(v>0?"+":"")+v).join("，")||"—"),esc(windowStatus[w.status]||w.status)]),"")+
 details("质量依据及平台内百分位",{"质量":data.quality,"百分位":data.percentile})+details("窗口对应的原始观测",data.windows);
}
function news(){
 queueMicrotask(()=>NewsWorkspace.show("news"));
 return ProgressUI.loading("行业资讯");
}
function keywords(){return intro("关键词中心",admin()?btn("管理分类","categories")+btn("新增关键词","keyword","","primary"):"")+panel("行业监控词库",table(["关键词","一级 / 二级分类","同义词","优先级","监控周期","状态"],S.terms.map(k=>[btn(k.term,"keyword",k.id,"link")+(k.brand?" · 品牌":""),esc(k.category+" / "+k.subcategory),esc(k.synonyms.join("、")||"—"),val(k.priority),val(k.minutes)+" 分钟",k.enabled?"启用":"暂停"]),"词库为空"))}
function settings(){const cfg=S.overview.settings;return intro("调度设置",admin()?btn("编辑设置","config","","primary"):"")+panel("分层监控",table(["平台","定时采集","热榜","关键词最低间隔","重点账号"],Object.entries(cfg.platforms).map(([k,v])=>[br(k),v.enabled?"开启":"暂停",v.hot_minutes+" 分钟",v.keyword_minutes+" 分钟",v.account_minutes+" 分钟"]),""))+panel("预算与追踪",`<div class="pad">今日采集请求 ${S.overview.budget.request||0} / ${cfg.daily_requests}，模型尝试 ${S.overview.budget.model_attempt||0} / ${cfg.daily_model_calls}。<p>补拍窗口 ${esc(cfg.snapshot_hours.join(" / "))} 小时。每日行动于上海时间 ${cfg.daily_hour} 时后生成。</p></div>`)}
function render(){
 if(window.Dashboard14){
   const current=Dashboard14.menuKey(S.page);
   if(location.hash!=="#"+current)history.replaceState(null,"",location.pathname+location.search+"#"+current);
   Dashboard14.navigation(S.page,nav);
   if(Dashboard14.handles(S.page))return Dashboard14.show(S.page);
 } else $("#nav").innerHTML=nav.map(([id,icon,n])=>`<button class="navbtn" aria-current="${id===S.page}" data-action="nav" data-id="${id}"><span aria-hidden="true" class="navicon">${icon}</span>${n}</button>`).join("");
 const views={home,content:contents,keywords,settings,news,governance,hotspots:hotspotsPage,valueScores:valueScorePage,competitors:peersPage,tasks:taskList};
 $("#workspace").innerHTML=views[S.page]();
 if($("#peer-group-filter"))$("#peer-group-filter").onchange=e=>{peerView.group=e.target.value;render()};
 if($("#search"))$("#search").oninput=e=>{const pos=e.target.selectionStart;S.search=e.target.value;render();$("#search").focus();$("#search").setSelectionRange(pos,pos)};
}
async function loadLegacyData(){
 [S.items,S.tasks,S.terms,S.statuses,S.news,S.governance]=await Promise.all(["content","tasks","keywords","status","web-intelligence","governance/events"].map(p=>api(p)));
 S.legacyReady=true;
}
function clearRoleView(resetNavigation=true){
 if(resetNavigation)window.Dashboard14?.clear();
 S.legacyReady=false;
 $("#workspace").replaceChildren();$("#session").textContent="";
 if($("#modal").open)$("#modal").close();
}
async function refresh(){
 const overview=await api("overview");
 if(S.overview && S.overview.role!==overview.role)clearRoleView(false);
 S.overview=overview;
 if(!window.Dashboard14 || !Dashboard14.handles(S.page))await loadLegacyData();
 if(S.page==="competitors")await loadPeers();
 if(S.page==="hotspots")S.cards=await api("hotspots");
 if(S.page==="valueScores" && !valueView.run)await loadValueScores();
 $("#login").hidden=true;$("#layout").hidden=false;$("#session").innerHTML=S.overview.local_workbench&&S.overview.role==="admin"?"本机工作台":esc(roles[S.overview.role])+" "+btn("切换角色","logout");return render();
}
async function login(key){
 try{await api("login","POST",{token:key});$("#key").value="";$("#loginerr").textContent="";await refresh();return true}
 catch(e){$("#loginerr").textContent=e.message;return false}
}
$("#guest-return")?.addEventListener("click",()=>{refresh().catch(err=>toast(err.message))});
$("#loginform").onsubmit=e=>{e.preventDefault();login($("#key").value.trim())};
$("#keyfile").onchange=async e=>{try{const f=e.target.files[0];if(f)await login(JSON.parse(await f.text())[$("#keyrole").value]);e.target.value=""}catch(_){$("#loginerr").textContent="无法读取角色密钥文件"}};
$("#close").onclick=()=>$("#modal").close();
function keywordDialog(id){const k=S.terms.find(k=>k.id===id)||{term:"",category:"",subcategory:"",priority:5,minutes:60,enabled:true,synonyms:[],excludes:[],combinations:[]};
 if(!admin()){modal(k.term,details("监控词配置",k).replace("<details>","<details open>"));return}
 modal(id?"编辑关键词":"新增关键词",form(input("关键词","term",k.term,"text","required")+`<div class="row">${input("一级分类","category",k.category,"text","required")}${input("二级分类","subcategory",k.subcategory,"text","required")}</div>`+["synonyms","excludes","combinations"].map((key,i)=>input(["同义词（逗号分隔）","排除词（逗号分隔）","搜索组合（逗号分隔）"][i],key,k[key].join("，"))).join("")+`<div class="row">${input("优先级 1–10","priority",k.priority,"number",'min="1" max="10" required')}${input("监控间隔（分钟）","minutes",k.minutes,"number",'min="1" required')}</div>`+check("品牌词","brand",k.brand)+check("启用监控","enabled",k.enabled))+(id?btn("删除此词","delkeyword",id):""));
 bindForm(async f=>{const d=Object.fromEntries(new FormData(f));for(const key of ["synonyms","excludes","combinations"])d[key]=list(d[key]);for(const key of ["brand","enabled"])d[key]=f.elements[key].checked;d.minutes=Number(d.minutes);d.priority=Number(d.priority);await api(id?"keywords/"+id:"keywords",id?"PUT":"POST",d)});
}
async function categoryDialog(){
 const rows=await api("categories"),roots=rows.filter(r=>!r.parent_id);
 const parentName=id=>rows.find(v=>v.id===id)?.name||"";
 modal("管理行业分类",table(["一级分类","二级分类","操作"],rows.map(r=>[esc(r.parent_id?parentName(r.parent_id):r.name),esc(r.parent_id?r.name:"—"),btn("改名","catrename",r.id,"link")+" "+btn("删除","catdelete",r.id,"link")]),"暂无分类")+form(`<label>添加到<select name="parent"><option value="">一级分类</option>${roots.map(r=>`<option value="${esc(r.id)}">${esc(r.name)} 的二级分类</option>`).join("")}</select></label>`+input("新分类名称","name","","text","required"),"新增分类"));
 bindForm(async f=>{await api("categories","POST",{name:f.elements.name.value,parent_id:f.elements.parent.value||null})});
}
function newTask(){const choices={collect:kinds.collect,pipeline:"采集、分析及行动建议",trend:kinds.trend,market:kinds.market,topics:kinds.topics,daily:kinds.daily};
 modal("创建任务",form(`<label>任务类型<select name="kind">${select(choices,"collect")}</select></label><fieldset id="collectFields"><legend>采集目标</legend><div class="row"><label>平台<select name="platform">${select(Object.fromEntries(Object.entries(names).filter(([k])=>k!=="webintel")),S.platform||"bilibili")}</select></label><label>范围<select name="scope">${select({hot:"热点榜单",keyword:"关键词",account:"指定账号",snapshot:"补拍快照",topic:"小红书话题",comments:"小红书笔记评论"},"keyword")}</select></label></div><label id="videoScopeField">视频范围<select name="video_scope"><option value="">不限内容类型</option><option value="all">全网 · 所有行业视频</option><option value="ai_all">AI全网 · AI 相关视频</option><option value="education">AI教培 · AI 教学与培训视频</option></select></label><label id="termField">监控词<select name="keyword_id">${S.terms.filter(t=>t.enabled).map(t=>`<option value="${t.id}">${esc(t.term)}</option>`).join("")}</select></label><div id="targetField" hidden>${input("目标内容或账号 ID","target")}</div></fieldset>`,"创建"));
 const f=$("#modal form");const sync=()=>{for(const opt of [...f.elements.scope.options].filter(o=>["topic","comments"].includes(o.value)))opt.disabled=f.elements.platform.value!=="xiaohongshu";if(f.elements.scope.selectedOptions[0]?.disabled)f.elements.scope.value="keyword";$("#collectFields").hidden=!["collect","pipeline"].includes(f.elements.kind.value);$("#videoScopeField").hidden=f.elements.video_scope.disabled=!["hot","keyword"].includes(f.elements.scope.value)||(f.elements.scope.value==="hot"&&f.elements.platform.value==="xiaohongshu");$("#termField").hidden=f.elements.scope.value!=="keyword";$("#targetField").hidden=!["account","snapshot","topic","comments"].includes(f.elements.scope.value)};f.onchange=sync;sync();
 bindForm(async f=>{const d=Object.fromEntries(new FormData(f)),kind=d.kind;delete d.kind;if(!d.video_scope)delete d.video_scope;if(d.scope!=="keyword")delete d.keyword_id;if(!["account","snapshot","topic","comments"].includes(d.scope))delete d.target;if(kind==="pipeline")await api("pipeline","POST",d);else await api("tasks","POST",{kind,input:kind==="collect"?d:{}});S.page="tasks"});
}
const govLabels={event_window_hours:"事件时间窗（小时）",event_candidate_threshold:"人工审核候选阈值",event_auto_threshold:"自动合并阈值",window_tolerance_ratio:"历史窗口允许偏差比例",stale_hours:"数据过期时长（小时）",min_confidence:"优先生产最低置信度"};
const dimensionLabels={education_relevance:"直接教学相关度",explainability:"科普价值",skill_transfer:"技能教学",user_demand:"用户需求",short_form:"短视频适配",brand_acquisition:"品牌与获客",natural_fit:"关联自然度"};
function classSettings(cfg){
 return `<fieldset><legend>教培热点准入与评分</legend><div class="row">${input("最低相关度","cls_score",cfg.min_score,"number",'min="0" max="100" required')}${input("最低置信度","cls_conf",cfg.min_confidence,"number",'min="0" max="1" step="any" required')}${Object.entries(dimensionLabels).map(([k,label])=>input(label+"权重","cls_"+k,cfg.weights[k],"number",'min="0" max="100" required')).join("")}</div></fieldset>`;
}
const featureLabels={title:"标题",semantic:"语义近似",entities:"实体",keywords:"关键词",time:"时间"};
function govSettings(cfg){
 return `<fieldset><legend>数据治理</legend><div class="row">${Object.entries(govLabels).map(([k,label])=>input(label,"gov_"+k,cfg[k],"number",'step="any" required')).join("")}${Object.entries(featureLabels).map(([k,label])=>input(label+"权重","weight_"+k,cfg.event_weights[k],"number",'min="0" max="100" required')).join("")}</div></fieldset>`;
}
function feedSettings(cfg){
 return `<fieldset><legend>定时采集行业资讯</legend>${Object.entries(S.news.sources).map(([id,label])=>check(label,"feed_"+id,cfg.sources.includes(id))).join("")}${input("采集间隔（分钟）","feed_minutes",cfg.minutes,"number",'min="1" max="43200" required')}${input("单源每次最多条数","feed_limit",cfg.limit??30,"number",'min="1" max="200" required')}</fieldset>`;
}
function growthSettings(rule){
 return `<fieldset><legend>抖音快速增长</legend><div class="row">${input("最短观测窗口（分钟）","growthMinutes",rule.min_window_minutes,"number",'min="1" max="43200" required')}${input("每小时新增赞评藏转合计阈值","growthRate",rule.min_interactions_per_hour,"number",'min="1" max="10000000" required')}</div></fieldset>`;
}
function configDialog(){const cfg=S.overview.settings;modal("编辑调度设置",form(Object.entries(cfg.platforms).map(([p,v])=>`<fieldset><legend>${names[p]}</legend>${check("开启定时采集",p+"_on",v.enabled)}<div class="row">${["hot_minutes","keyword_minutes","account_minutes"].map((k,i)=>input(["热榜间隔（分）","关键词间隔（分）","账号间隔（分）"][i],p+"_"+k,v[k],"number",'min="1" required')).join("")}</div>${input("监控账号 ID（逗号分隔）",p+"_accounts",v.accounts.join("，"))}</fieldset>`).join("")+classSettings(cfg.classifier)+govSettings(cfg.governance)+feedSettings(cfg.web_monitor)+growthSettings(cfg.douyin_growth)+input("快照小时（逗号分隔）","hours",cfg.snapshot_hours.join("，"))+`<div class="row">${["daily_requests","daily_model_calls","daily_hour","track_min_favorites","track_min_likes","low_follower_limit","priority_weight","growth_weight","demand_weight","daily_model_usd","input_usd_per_million","output_usd_per_million","datax_daily_usd","datax_max_call_usd"].map((k,i)=>input(["每日请求上限","每日模型尝试上限","每日建议生成时间（小时）","追踪收藏阈值","追踪点赞阈值","低粉账号粉丝上限","关键词优先级权重","增长权重","需求信号权重","每日模型美元预算","每百万输入 Token 美元","每百万输出 Token 美元","DataXAPI 每日美元预算","DataXAPI 单次美元限价"][i],k,cfg[k],"number",'min="0" step="any" required')).join("")}</div>`));
 bindForm(async f=>{const d=structuredClone(cfg),e=f.elements;for(const [p,v] of Object.entries(d.platforms)){v.enabled=e[p+"_on"].checked;v.accounts=list(e[p+"_accounts"].value);for(const k of ["hot_minutes","keyword_minutes","account_minutes"])v[k]=Number(e[p+"_"+k].value)}
 d.classifier.min_score=Number(e.cls_score.value);d.classifier.min_confidence=Number(e.cls_conf.value);
 for(const k of Object.keys(dimensionLabels))d.classifier.weights[k]=Number(e["cls_"+k].value);
 for(const k of Object.keys(govLabels))d.governance[k]=Number(e["gov_"+k].value);
 for(const k of Object.keys(featureLabels))d.governance.event_weights[k]=Number(e["weight_"+k].value);
 d.web_monitor={minutes:Number(e.feed_minutes.value),limit:Number(e.feed_limit.value),sources:Object.keys(S.news.sources).filter(id=>e["feed_"+id].checked)};
 d.douyin_growth={min_window_minutes:Number(e.growthMinutes.value),min_interactions_per_hour:Number(e.growthRate.value)};
 d.snapshot_hours=list(e.hours.value).map(Number);Object.keys(d).filter(k=>typeof d[k]==="number").forEach(k=>d[k]=Number(e[k].value));await api("settings","PUT",d)});
}
function growthHistory(snaps){
 const rule=snaps[0].derived.rapid_growth.rule;
 return `<h3>抖音快速增长</h3><p>相邻快照至少间隔 ${val(rule.min_window_minutes)} 分钟，赞、评、藏、转合计每小时新增达到 ${val(rule.min_interactions_per_hour)} 次即判定为快速增长。</p>`+
  table(["观测时间","间隔（分钟）","新增互动","每小时新增互动","判定"],snaps.map(s=>{
   const g=s.derived.rapid_growth;
   return [when(s.at),val(g.window_seconds==null?null:g.window_seconds/60),val(g.interaction_change),val(g.interactions_per_hour),growthLabel(g)];
  }),"");
}
function notePerformance(snapshot){
 const low=snapshot.derived.low_follower_high_favorites,rate=snapshot.derived.rates?.favorites_per_view;
 return table(["收藏数","播放量","收藏／播放","低粉高收藏"],[[val(snapshot.metrics.favorites),val(snapshot.metrics.views),rate==null?"数据不足":(100*rate).toFixed(2)+"%",low==null?"数据不足":low?"达到阈值":"未达到阈值"]],"");
}
async function item(id){const [r,g]=await Promise.all([api("content/"+id),api("governance/content/"+id)]),b=r.body,ss=r.snapshots,s=ss[0],m=s.metrics;
 const source=r.video?videoCard(r.video,{heading:b.title,history:false}):`<div>${br(r.platform)} · ${link("查看原始内容",b.url)}</div>`;
 const columns=r.video?videoMetrics:{views:"播放",likes:"点赞",favorites:"收藏",comments:"评论"};
 modal(b.title||b.publisher_label||b.external_id,source+`<p>${esc(b.description||b.summary||"")}</p><div class="actions">${canWrite()?(r.platform==="webintel"?"":btn("加入快照追踪","track",id))+btn("调度创作","generate",id):""}</div>`+
 table(["观测时间",...Object.values(columns),"证据"],ss.map(v=>[when(v.at),...Object.keys(columns).map(k=>(r.video?videoValue:val)(v.metrics[k])),btn("原始响应","evidence",v.evidence,"link")]),"")+(r.platform==="douyin"?growthHistory(ss):"")+(["image","video"].includes(b.content_type)&&r.platform==="xiaohongshu"?notePerformance(s):"")+auditWindows(g)+details("平台原始指标",m)+details("变化、分母比率及采集窗口",s.derived)+details("分析与需求信号",s.analysis)+(r.linked_comments?.length?details("已采集的笔记评论",r.linked_comments):"")+(r.materials?.length?details("授权素材分析与来源",r.materials):"")+details("内容字段",b));}
async function task(id){const t=await api("tasks/"+id);const out=t.output||{};let actions="";
 const managed=t.input?.workflow==="dashboard_production";
 if(managed){
   const stage={topics:"topics",script:"scripts",seedance_prompt:"prompts"}[t.kind]||"topics";
   actions+='<button data-prod-open="'+esc(t.input.event_id)+'" data-stage="'+stage+'" data-item="'+esc(t.kind==="topics"?"":id)+'">打开热点制作工作台</button>';
 }
 if(!managed&&admin()&&["review","approval"].includes(t.state))actions+=btn(t.state==="approval"?"批准本次计费调用":"通过内容审核","approve",id)+btn("驳回","reject",id);
 if(admin()&&t.state==="queued"&&t.kind==="collect"&&t.input.video_scope&&t.quote)actions+=btn("执行已批准的采集","run-approved-video",id);
 if(!managed&&admin()&&["failed","blocked"].includes(t.state)&&!["script","seedance_prompt"].includes(t.kind))actions+=btn("重试","retry",id);
 if(!managed&&canWrite()&&["script","seedance_prompt"].includes(t.kind)&&["approval","failed","blocked","review"].includes(t.state))actions+=btn("编辑人工草稿","editdraft",id);
 actions+=btn("复制结果","copy",id)+btn("导出 JSON","export",id);if(out.evidence)actions+=btn("查看原始证据","evidence",out.evidence);
 modal(kinds[t.kind],taskUsage(t)+`<div>${badge(t.state)} <code>${esc(id)}</code></div>${t.quote?"<p>DataXAPI 单次最高 US$"+esc(t.quote.max_usd)+" · "+esc(t.quote.endpoint)+"</p>":""}<div class="actions">${actions}</div>`+details("任务输入",t.input)+(t.prior_attempts?.length?details("历史尝试",t.prior_attempts):"")+(t.datax_billing?details("DataXAPI 扣费回执",t.datax_billing):"")+(t.cost?details("调用与费用记录",t.cost):"")+details("执行输出",out).replace("<details>","<details open>")+`<div>依赖 ${t.dependencies.map(d=>btn(d.slice(0,8),"task",d,"link")).join(" ")||"无"}</div>`+table(["时间","状态","日志"],t.logs.map(l=>[when(l.at),badge(l.state),esc(l.message)]),""));
}
async function action(a,id){
 if(a==="logout"){
   if(canWrite())await api("logout","POST");
   clearRoleView();S.overview=null;
   $("#layout").hidden=true;$("#login").hidden=false;$("#session").textContent="";$("#loginerr").textContent="";$("#key").focus();return;
 }
 if(a.startsWith("peer"))return peerAction(a,id);
 if(a==="nav"){
   const target=window.Dashboard14?Dashboard14.route(id):id;
   const key=window.Dashboard14?Dashboard14.menuKey(target,id):target;
   S.page=target; S.search="";
   if(key==="videoDetails")S.platform="";
   if(window.Dashboard14 && location.hash!=="#"+key)history.pushState(null,"",location.pathname+location.search+"#"+key);
   if(window.Dashboard14 && !Dashboard14.handles(target) && !S.legacyReady)await loadLegacyData();
   if(target==="competitors")await loadPeers();
   if(target==="valueScores")await loadValueScores();
   if(target==="hotspots")S.cards=await api("hotspots");
   if(S.page===target)return render();
   return;
 }
 if(a==="filter"){S.platform=id;render();return}
 if(a==="refresh"){await refresh();return}
 if(a==="newtask")return newTask();
 if(a==="keyword")return keywordDialog(id);
 if(a==="categories")return categoryDialog();
 if(a==="catrename"){const rows=await api("categories"),r=rows.find(x=>x.id===id);modal("修改分类名称",form(input("分类名称","name",r.name,"text","required")));bindForm(async f=>api("categories/"+id,"PUT",{name:f.elements.name.value}));return}
 if(a==="catdelete"){if(confirm("仅可删除没有关键词和子分类的空分类，确认删除？")){await api("categories/"+id,"DELETE");await refresh();await categoryDialog()}return}
 if(a==="valueDetail")return valueDetail(id);
 if(a==="valuePolicy")return editValuePolicy();
 if(a==="valueHistory")return valueHistory();
 if(a==="valuePrev"||a==="valueNext"){valueView.page+=a==="valuePrev"?-1:1;render();return}
 if(a==="valueLatest"){Object.assign(valueView,{run:"",replayPolicy:"",page:1});await loadValueScores();render();return}
 if(a==="valueRecalculate"){
   const task=await api("tasks","POST",{kind:"score",input:{}});
   Object.assign(valueView,{run:"",replayPolicy:"",page:1});
   S.page="tasks";await refresh();toast("评分任务已创建 · "+shortVersion(task.id));return;
 }
 if(a==="classify"){await api("tasks","POST",{kind:"classify",input:{}});S.page="tasks";await refresh();return}
 if(a==="hotspot")return showCard(id);
 if(a==="reviewHotspot")return reviewCard(id);
 if(a==="evaluation")return evaluationDesk();
 if(a==="assistedLabels"){
  const rows=(await api("evaluation/samples?assisted=1")).filter(r=>r.assisted_label);
  modal("Codex 辅助标注",table(["内容","类别","相关度","理由"],rows.map(r=>[esc(r.title||r.text),esc(r.assisted_label.category),val(r.assisted_label.relevance),esc(r.assisted_label.reason)]),"暂无辅助标注"));return
 }
 if(a==="seedLabels"){await api("evaluation/seed","POST",{});return evaluationDesk()}
 if(a==="labelSample")return labelSample(id);
 if(a==="eventDecision")return eventDecision();
 if(a==="rebuildEvents"){await api("governance/events/rebuild","POST",{});await refresh();return}
 if(a==="collectfeed"){await NewsWorkspace.collect(id);return}
 if(a==="config")return configDialog();
 if(a==="item")return item(id);
 if(a==="task")return task(id);
 if(a==="delkeyword"){if(confirm("删除后，该词的待执行采集将停止。确认删除？")){await api("keywords/"+id,"DELETE");$("#modal").close();await refresh()}return}
 if(a==="source"){const f=S.overview.sources.find(s=>s.platform===id);modal(names[id]+"数据源",`<p>${badge(f.status)} ${esc(f.message)}</p><p>最近一次新增数据 ${when(f.last_success)}</p>`+table(["时间","范围","状态","详情"],S.statuses.filter(s=>s.platform===id).slice(0,30).map(s=>[when(s.at),esc(scopes[s.scope]),badge(s.status),btn("打开任务","task",s.task,"link")]),"尚无请求记录")+btn("浏览平台情报","platform",id));return}
 if(a==="platform"){$("#modal").close();S.platform=id;S.page="content";render();return}
 if(a==="evidence"){const d=await api("evidence/"+id);modal("原始来源证据",`<div>${link("打开来源",d.source_url)} · ${when(d.collected_at)}</div><div class="minor wrap">SHA-256 ${esc(d.sha256)}</div>`+details("原始响应",d.response).replace("<details>","<details open>"));return}
 if(a==="daily"){await api("tasks","POST",{kind:"daily"});S.page="tasks";await refresh();return}
 if(a==="track"){await api("content/"+id+"/track","POST");toast("已加入追踪池");return}
 if(a==="generate"){
  modal("调度创作",form(`<label>类型<select name="kind">${select({chain:"脚本审核后生成 Seedance 提示词",script:kinds.script,seedance_prompt:kinds.seedance_prompt},"chain")}</select></label>`+input("业务 ID","business_id",id,"text","required")+input("输入版本","input_version","1","text","required")+input("目标时长（秒）","duration",30,"number",'min="1" max="600" required')+input("依赖任务 ID（可选）","dep"),"创建待审批任务"));
  bindForm(async f=>{
   const d=Object.fromEntries(new FormData(f));
   const payload={input:{content_id:id,business_id:d.business_id,input_version:d.input_version,params:{duration_seconds:Number(d.duration)}},dependencies:d.dep.trim()?[d.dep.trim()]:[]};
   if(d.kind==="chain")await api("creation-pipeline","POST",payload);
   else await api("tasks","POST",{...payload,kind:d.kind});
   S.page="tasks";
  });return;
 }
 if(a==="approve"||a==="reject"){await api("tasks/"+id+"/review","POST",{approve:a==="approve"});await refresh();return task(id)}
 if(a==="run-approved-video"){const result=await api("dashboard/video-tasks/"+id+"/run","POST",{});await refresh();toast(result.message);return task(id)}
 if(a==="retry"){const r=await api("tasks/"+id+"/retry","POST");await refresh();return task(r.id)}
 if(a==="editdraft"){const t=await api("tasks/"+id),r=await api("content/"+t.input.content_id),draft=t.output?.draft;modal("编辑人工草稿",form(`<label>正文<textarea name="text" rows="9" required>${esc(draft?.text||"")}</textarea></label>`+input("时长（秒）","duration",draft?.duration_seconds||t.input.params?.duration_seconds||30,"number",'min="1" max="600" required')));bindForm(async f=>{await api("tasks/"+id+"/draft","POST",{version:t.output?.version||0,draft:{text:f.elements.text.value,content_id:r.id,source_url:r.body.url,duration_seconds:Number(f.elements.duration.value)}})});return}
 if(a==="copy"||a==="export"){const t=await api("tasks/"+id);const payload=t.output||t;if(a==="copy"){await navigator.clipboard.writeText(JSON.stringify(payload,null,2));toast("已复制结果")}else{await saveJsonExport(payload,id+".json")}}
}
document.addEventListener("click",e=>{const b=e.target.closest("[data-action]");if(b)action(b.dataset.action,b.dataset.id).catch(err=>toast(err.message))});
window.addEventListener("hashchange",()=>{
 if(window.Dashboard14 && S.overview && !$("#layout").hidden){
   const key=location.hash.slice(1);
   if(Dashboard14.route(key)!==S.page||$("#nav").dataset.active!==key)action("nav",key).catch(err=>toast(err.message));
 }
});
const visit=location.hash.slice(1);
if(window.Dashboard14 && !visit.startsWith("visit-"))S.page=Dashboard14.route(visit);
async function openWorkbench(){
 if(visit.startsWith("visit-")){
   history.replaceState(null,"",location.pathname+location.search);
   if(await login(visit))return;
 }
 await refresh();
}
openWorkbench().catch(e=>{if($("#login").hidden)toast(e.message)});
setInterval(()=>{if(!document.hidden&&!$("#layout").hidden&&!$("#modal").open&&!window.Dashboard14?.editing()&&!["INPUT","TEXTAREA","SELECT"].includes(document.activeElement.tagName))refresh().catch(e=>toast(e.message))},15000);
