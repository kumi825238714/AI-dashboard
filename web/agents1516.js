"use strict";
window.Agents1516=(function buildProductionAgents(){
"use strict";
const platformLabels={douyin:"抖音",xiaohongshu:"小红书",bilibili:"哔哩哔哩",weibo:"微博",webintel:"行业资讯"};
const pools={priority:"优先选题",observe:"观察池",low:"低优先级",unscored:"待补数据"};
const metricLabels={views:"播放",likes:"点赞",favorites:"收藏",shares:"分享",comments:"评论",coins:"投币",danmaku:"弹幕",reposts:"转发"};
const directions=["AI 知识科普","工具教学","实操教程","行业新闻解读","认知反差","职场效率","创意展示","企业应用案例","学习避坑","课程获客"];
const fields={target_problem:"目标问题",core_point:"唯一核心知识点",content_angle:"创作角度",audience:"目标受众",video_goal:"视频目标",
  original_expression:"原创表达",recommended_duration:"推荐时长（秒）",recommended_platforms:"推荐平台",difficulty:"制作难度",
  spread_potential:"传播潜力",acquisition_value:"获客价值",content_risks:"内容风险",required_assets:"所需素材",claims_to_verify:"需核验的说法",
  seedance_feasibility:"Seedance 制作可行性",course_ids:"匹配课程"};
const arrays=new Set(["audience","required_assets","claims_to_verify","content_risks"]);
const topicState={tab:"candidates",pool:"eligible",q:"",page:1,courses:[],batch:""};
const structState={tab:"workflow",platform:"",q:"",page:1};
const reportViews={
 frameAnalysis:{keys:["cover","visual_frequency","visual_contrast","people","emotion"]},
 scriptAnalysis:{keys:["opening","knowledge","narrative","ending","interaction","acquisition","follow"]}
};
function selectTab(page,tab){
 if(!tab){if(page==="videoStructures"&&location.hash==="#videoStructures")structState.tab="workflow";return;}
 const state=page==="topicAgent"?topicState:structState;
 Object.assign(state,{tab,page:1,q:""},page==="topicAgent"?{pool:"eligible"}:{platform:""});
}
let epoch=0,reportEpoch=0;
const activeWrites=new Set();
const blank=(s)=>`<p class="ops-empty">${esc(s)}</p>`;
const label=(v,no="—")=>v==null||v===""?esc(no):esc(v);
const numeric=(v,unit="")=>Number.isFinite(v)?esc(val(v))+esc(unit):"—";
const at=t=>Number.isFinite(t)?esc(when(t)):"—";
const button=(name,a,id="",cls="")=>`<button type="button" class="${cls}" data-agent-action="${a}" data-id="${esc(id)}">${esc(name)}</button>`;
const linkTo=(url,title)=>{
  try{const u=new URL(url);if(!["https:","http:"].includes(u.protocol)||u.username||u.password)return "—";
    return `<a href="${esc(u.href)}" target="_blank" rel="noopener noreferrer">${esc(title)}</a>`;}catch{return "—";}
};
const chips=items=>items?.length?items.map(v=>`<span class="ops-tag">${esc(v)}</span>`).join(" "):"—";
const optionalList=(items,empty,itemHTML)=>items?.length?`<ul class="agent-simple-list">${items.map(x=>`<li>${itemHTML(x)}</li>`).join("")}</ul>`:blank(empty);
const urlParams=obj=>new URLSearchParams(Object.entries(obj).filter(([,v])=>v!==""&&v!=null)).toString();
const buildTabs=(tabs,current)=>`<div class="ops-tabs agent-tabs">${Object.entries(tabs).map(([key,text])=>`<button type="button" data-agent-action="tab" data-id="${key}" aria-pressed="${key===current}">${esc(text)}</button>`).join("")}</div>`;
const filters=(values,nameItems)=>`<form id="agent-filters" class="agent-filters">${nameItems}<label>关键词<input type="search" name="q" maxlength="200" value="${esc(values.q)}" placeholder="筛选标题"></label><button type="submit">查询</button>${button("重置","reset")}</form>`;
function pagination(current,total,pages){
 return `<div class="ops-pages"><span>共 ${numeric(total)} 条 · 第 ${numeric(current)} / ${numeric(Math.max(1,pages||0))} 页</span><button type="button" data-agent-action="prev" ${current<=1?"disabled":""}>上一页</button><button type="button" data-agent-action="next" ${current>=pages||!total?"disabled":""}>下一页</button></div>`;
}
function localPage(items,state){
 const pages=Math.max(1,Math.ceil(items.length/25));state.page=Math.min(Math.max(1,state.page),pages);
 return {items:items.slice((state.page-1)*25,state.page*25),total:items.length,pages,page:state.page};
}
function summaryText(value){
 if(Array.isArray(value))return value.map(s=>typeof s==="string"?s:s?.text).filter(Boolean).join("、");
 return typeof value==="string"||typeof value==="number"?String(value):"";
}
function poolMatch(row,pool){
 if(pool==="eligible")return ["priority","observe"].includes(row.pool);
 return !pool||row.pool===pool;
}
async function topicPage(){
 const tab=topicState.tab;
 const tabs=buildTabs({candidates:"热点输入",cards:"选题库",courses:"公司课程方向"},tab);
 let body;
 if(tab==="courses"){
    const {items}=await api("production-courses");topicState.courses=items;
    const list=localPage(items,topicState);
    body=panel("已登记课程方向",table(["课程","课程方向","关键词","资料来源","状态",...(admin()?["编辑"]:[])],list.items.map(c=>[
      label(c.title),label(c.direction),chips(c.keywords),linkTo(c.source_url,"查看资料"),c.active?"使用中":"已停用",
      ...(admin()?[button("编辑","course",c.id,"link")]:[])]),"尚无已登记、可核实的自有课程资料。")+pagination(list.page,list.total,list.pages),
      admin()?button("登记课程方向","course","","primary"):"");
 }else if(tab==="cards"){
    const [data,legacy]=await Promise.all([api("dashboard/production"),api("governance/records/topic")]);
    const current=data.topics||[],ids=new Set(current.map(x=>x.id));
    const rows=[...current,...legacy.filter(x=>!ids.has(x.id)).map(x=>({...x,legacy:true}))].filter(x=>String(x.title||x.idea||x.event_title||"").toLowerCase().includes(topicState.q.toLowerCase()))
      .sort((a,b)=>(b.saved_at||b.created_at||0)-(a.saved_at||a.created_at||0));
    const list=localPage(rows,topicState);
    body=filters(topicState,"")+panel("已保存选题",table(["名称","方向","处理状态","收藏","版本","保存时间"],list.items.map(c=>[
      c.legacy?btn(c.idea||c.title||"打开历史记录","task",c.task_id||c.id,"link"):`<button class="link" data-prod-open="${esc(c.event_id)}" data-stage="topics" data-item="${esc(c.id)}">${esc(c.title||c.id)}</button>`,
      label(c.direction),c.legacy?"历史业务记录":label({accepted:"已采纳",pending:"待确认",rejected:"已驳回"}[c.state]||c.state),
      c.favorite==null?"—":c.favorite?"已收藏":"未收藏",numeric(c.version),at(c.saved_at)]),"暂无符合条件的已保存选题。")+pagination(list.page,list.total,list.pages));
 }else{
    const {items}=await api("dashboard/export?view=overview&sort=score");
    const found=items.filter(r=>poolMatch(r,topicState.pool)&&String(r.title||"").toLowerCase().includes(topicState.q.toLowerCase()));
    const list=localPage(found,topicState);
    const selector=`<label>选题范围<select name="pool">${select({eligible:"优先选题与观察池",priority:"优先选题",observe:"观察池","":"全部热点"},topicState.pool)}</select></label>`;
    body=filters(topicState,selector)+panel("热点输入",table(["热点 / 输入","选题池","综合分","评分来源","平台","数据质量","最近观测"],list.items.map(r=>[
      `<button class="link" data-prod-open="${esc(r.id)}" data-stage="topics">${esc(r.title||r.id)}</button>${window.ReferenceShelves?.button({event_id:r.id,title:r.title})||""}`,label(pools[r.pool]||r.pool),
      numeric(r.total_score),label({recorded:"已保存",preview:"实时预览"}[r.score_mode]),label((r.platforms||[]).map(p=>platformLabels[p]||p).join("、")),label(states[r.quality]||r.quality),at(r.last_seen)]),
      "当前范围没有热点。可切换选题池或查看全部热点。")+pagination(list.page,list.total,list.pages));
 }
 return intro(Dashboard14.menuTitle("topicAgent","热点转原创选题 Agent"),tab==="candidates"&&canWrite()?button("生成优先池选题","priority","","primary"):"")+tabs+
   (tab==="candidates"&&canWrite()?'<p class="minor">优先池批量生成使用已保存且通过自动准入的热点评分。</p>':"")+(tab==="candidates"&&topicState.batch?`<p role="status" class="agent-result">${esc(topicState.batch)}</p>`:"")+body;
}
function performanceText(p){
 if(!p)return "—";
 return `${label(metricLabels[p.metric]||p.metric)} ${numeric(p.value)} · 平台内百分位 ${numeric(p.percentile)} · 可比样本 ${numeric(p.sample_size)}`;
}
function structureRow(item,reportList){
 const reportId=reportList?item.id:item.report_id;
 return [linkTo(item.url,item.title||item.external_id),label(platformLabels[item.platform]||item.platform),performanceText(item.performance),
   at(item.observed_at),reportId?button("查看报告","report",reportId,"link"):"—",
   ...(reportList?[numeric(item.version),at(item.created_at)]:canWrite()?[button(reportId?"按当前证据拆解":"创建拆解报告","analyze",item.content_id)+button("送入五步工坊深拆","yyl-candidate",item.content_id)]:[])];
}
async function structurePage(){
 if(structState.tab==="workflow"){
   const work=await studioPage();
   if(work!==null)return work;
   structState.tab="candidates";
 }
 const s=structState, reportList=s.tab==="reports";
 const endpoint="structures/"+(reportList?"reports":"candidates")+"?"+urlParams({page:s.page,q:s.q,platform:s.platform});
 const list=await api(endpoint);
 s.page=list.page;
 const selector=`<label>平台<select name="platform">${select({"":"全部平台",douyin:"抖音",xiaohongshu:"小红书",bilibili:"哔哩哔哩"},s.platform)}</select></label>`;
 return intro(Dashboard14.menuTitle("videoStructures","爆款视频结构拆解 Agent"),studioModelControls())+buildTabs({workflow:"五步爆款成片工坊",candidates:"库内高表现候选",reports:"结构库"},s.tab)+filters(s,selector)+
   panel(reportList?"已保存结构报告":"高表现候选",table(["作品原文","平台","表现依据","采集时间","拆解报告",
     ...(reportList?["版本","保存时间"]:canWrite()?["操作"]:[])],list.items.map(r=>structureRow(r,reportList)),
     reportList?"当前范围没有持久化的结构报告。":"当前范围没有具备可核验高表现证据的作品。")+pagination(list.page,list.total,list.pages));
}
function evidenceRows(refs,ids){
 const set=new Set(ids||[]);
 const found=(refs||[]).filter(r=>set.has(r.id));
 if(!found.length)return "—";
 return found.map(r=>button(r.label||r.kind||r.id,"ref",r.id,"link")).join(" · ");
}
function structureReport(report){
 const refs=report.evidence||[],scope=report.scope||{};
 const keys=reportViews[location.hash.slice(1)]?.keys;
 const dimensions=(report.dimensions||[]).filter(d=>!keys||keys.includes(d.key));
 const evidence=optionalList(refs,"没有已保存的来源证据。",r=>{
   const timed=Number.isFinite(r.start)?` · ${numeric(r.start," 秒")}${Number.isFinite(r.end)?" 至 "+numeric(r.end," 秒"):""}`:"";
   return `<article data-agent-ref="${esc(r.id)}" tabindex="-1"><strong>${label(r.label||r.kind)}</strong> · ${linkTo(r.url,"打开来源")}<small>${at(r.observed_at)}${timed}${r.snapshot_id!=null?" · 快照 "+esc(r.snapshot_id):""}</small>
       ${r.source_url?linkTo(r.source_url,"采集来源"):""} ${r.evidence_id?btn("查看采集证据","evidence",r.evidence_id,"link"):""}</article>`;
 });
 const adaptation=optionalList(report.adaptation,"证据不足，尚无可推荐的原创改编建议。",a=>{
   const template=(report.templates||[]).find(t=>t.key===a.template)?.label||a.template||"主题级原创练习";
   return `<strong>${label(template)}</strong><ol>${(a.steps||[]).map(x=>`<li>${esc(x)}</li>`).join("")}</ol>${evidenceRows(refs,a.evidence_ids)}`;
 });
 return `<div class="agent-report"><h3>${label(report.title)}</h3><p>${linkTo(report.url,"作品原文")} · ${label(platformLabels[report.platform]||report.platform)} · 报告 v${numeric(report.version)} · ${at(report.created_at)}</p>
    <p>${performanceText(report.performance)}</p><h4>已取得的分析范围</h4>${chips(scope.levels)}
    ${scope.missing?.length?`<details><summary>范围限制（${scope.missing.length} 项）</summary>${optionalList(scope.missing,"",msg=>esc(msg))}</details>`:""}
    <h4>${keys?esc(Dashboard14.menuTitle("videoStructures","结构维度")):"结构维度"}</h4>${table(["维度","可核实观察","判断与限制","出处"],dimensions.map(d=>[label(d.label),label(summaryText(d.value),"未取得"),label(d.reason),evidenceRows(refs,d.evidence_ids)]),"暂无维度记录")}
    <h4 id="agent-templates">七类结构模板</h4>${table(["模板","匹配","依据"],(report.templates||[]).map(t=>[label(t.label),t.matched===true?"已匹配":t.matched===false?"未匹配":"证据不足",label(t.reason)+"<div>"+evidenceRows(refs,t.evidence_ids)+"</div>"+(t.structure?.length?`<details><summary>已观测到的结构</summary><ol>${t.structure.map(x=>`<li>${esc(x)}</li>`).join("")}</ol></details>`:"")]),"暂无模板判断")}
    <h4 id="agent-adaptation">原创改编</h4>${adaptation}<h4>来源证据</h4>${evidence}<p class="minor">算法版本 ${label(report.algorithm_version)} · 快照 ${label(report.snapshot_id)} · 观测 ${at(report.observed_at)}</p>${report.task_id?btn("查看任务日志","task",report.task_id,"link"):""}</div>`;
}
async function openReport(id){
 const seq=++reportEpoch;
 modal("短视频结构报告",ProgressUI.loading("报告"));
 try{const report=await api("structures/reports/"+encodeURIComponent(id));
 if(seq===reportEpoch&&$("#modal").open){modal("短视频结构报告",structureReport(report));
   const section=reportViews[location.hash.slice(1)]?.section;
   if(section)document.getElementById("agent-"+section)?.scrollIntoView({block:"start"});
 }}
 catch(e){if(seq===reportEpoch&&$("#modal").open)modal("短视频结构报告",`<p role="alert">${esc(e.message)}</p>${button("重新读取","report",id)}`);}
}
function courseForm(id){
 const c=topicState.courses.find(x=>x.id===id)||{active:true},active=c.active===true;
 modal(id?"编辑课程方向":"登记课程方向",form(input("课程名","title",c.title||"","text",'required')+input("课程方向","direction",c.direction||"","text",'required')+
   input("匹配关键词（1–40 个，逗号分隔）","keywords",(c.keywords||[]).join("，"),"text","required")+input("可核实的课程资料链接","source_url",c.source_url||"","url",'required')+check("启用此课程方向","active",active)));
 const f=$("#modalBody form");
 f.onsubmit=async e=>{e.preventDefault();const b=e.submitter||f.querySelector("[type=submit]");b.disabled=true;
   const data=Object.fromEntries(new FormData(f));data.keywords=list(data.keywords);data.active=f.elements.active.checked;
   try{await api("production-courses"+(id?"/"+encodeURIComponent(id):""),id?"PUT":"POST",data);$("#modal").close();await show("topicAgent");toast("课程资料已保存");}
   catch(err){let msg=f.querySelector("[role=alert]");if(!msg){msg=document.createElement("p");msg.setAttribute("role","alert");f.append(msg);}msg.textContent=err.message;}
   finally{b.disabled=false;}
 };
}
async function show(page){
 const seq=++epoch,root=$("#workspace");
 if(root.dataset.agentView!==page||!root.querySelector(".agent-tabs"))root.innerHTML=ProgressUI.loading("内容生产数据");
 root.dataset.agentView=page;
 try{const content=await (page==="topicAgent"?topicPage():structurePage());if(seq===epoch&&S.page===page){root.innerHTML=content;}}
 catch(e){if(seq===epoch&&S.page===page)root.innerHTML=blank("读取失败："+e.message)+button("重新读取","reload");}
}
function clear(){epoch++;reportEpoch++;Object.assign(topicState,{tab:"candidates",pool:"eligible",q:"",page:1,courses:[],batch:""});Object.assign(structState,{tab:"workflow",q:"",platform:"",page:1});studio.project=null;studio.id="";studio.dirty=false;}
const pageState=()=>S.page==="topicAgent"?topicState:structState;
function editing(){if(activeWrites.size||studio.busy||studio.dirty)return true;const f=$("#agent-filters");if(!f)return false;const s=pageState();return [...new FormData(f)].some(([k,v])=>String(v)!==String(s[k]??""));}
async function action(a,id){
 if(a.startsWith("yyl-"))return studioAction(a.slice(4),id);
 const s=pageState();
 if(a==="tab"){
   const changed=s.tab!==id;
   s.tab=id;s.page=1;
   if(changed&&location.hash!=="#"+S.page){location.hash=S.page;return;}
   return show(S.page);
 }
 if(a==="next"||a==="prev"){s.page+=a==="next"?1:-1;return show(S.page);}
 if(a==="reset"){s.page=1;s.q="";if(S.page==="topicAgent")s.pool="eligible";else s.platform="";return show(S.page);}
 if(a==="reload")return show(S.page);
 if(a==="priority"){
   try{const r=await api("topic-agent/priority","POST",{});
     topicState.batch=r.eligible_count?`已核对 ${r.eligible_count} 条优先热点，为 ${r.created_events} 个热点新增 ${r.created_topics} 张选题卡，${r.already_generated} 个热点已有选题。`:"本次没有符合优先池自动准入条件的已保存评分热点。";}
   catch(e){topicState.batch="优先池生成失败："+e.message;}
   if(S.page==="topicAgent")return show(S.page);return;
 }
 if(a==="course")return courseForm(id);
 if(a==="report")return openReport(id);
 if(a==="analyze"){
   const report=await api("structures/reports","POST",{content_id:id});
   if(S.page!=="videoStructures")return;
   await show(S.page);return openReport(report.id);
 }
 if(a==="ref"){const el=[...document.querySelectorAll("[data-agent-ref]")].find(r=>r.dataset.agentRef===id);el?.focus();el?.scrollIntoView({block:"center"});}
}
document.addEventListener("click",e=>{
 const b=e.target.closest("[data-agent-action]");if(!b||b.disabled)return;e.preventDefault();
 const key=["priority","analyze"].includes(b.dataset.agentAction)||b.dataset.agentAction.startsWith("yyl-")?b.dataset.agentAction+":"+b.dataset.id:null;
 if(key&&activeWrites.has(key))return;
 if(key)activeWrites.add(key);
 if(b.tagName==="BUTTON")b.disabled=true;
 Promise.resolve(action(b.dataset.agentAction,b.dataset.id)).catch(err=>toast(err.message)).finally(()=>{if(key)activeWrites.delete(key);if(b.tagName==="BUTTON")b.disabled=false;});
});
document.addEventListener("submit",e=>{if(e.target.id!=="agent-filters")return;e.preventDefault();const s=pageState();Object.assign(s,Object.fromEntries(new FormData(e.target)));s.page=1;show(S.page);});
document.addEventListener("production14-saved",()=>{if(S.page==="topicAgent")show("topicAgent");});
const studio={id:"",project:null,data:null,step:1,busy:false,dirty:false,message:"",bindings:1};
const studioProviders={gemini:'Gemini（主用）',chatgpt:'ChatGPT',kimi:'Kimi',deepseek:'DeepSeek'};
const studioSpeeds={fast:'快速',standard:'标准',deep:'深度'};
const studioModel={provider:'gemini',speed:'deep'};
try{
 const provider=localStorage.getItem('yyl_model_provider'),speed=localStorage.getItem('yyl_model_speed');
 if(provider in studioProviders)studioModel.provider=provider;
 if(speed in studioSpeeds)studioModel.speed=speed;
}catch{}
function studioModelControls(){
 return `<div class="yyl-model-controls" aria-label="生成设置"><label for="yyl-model-provider">模型选择<select id="yyl-model-provider" data-yyl-provider aria-label="模型选择" ${studio.busy?'disabled':''}>${select(studioProviders,studioModel.provider)}</select></label><label for="yyl-model-speed">速度选择<select id="yyl-model-speed" data-yyl-speed aria-label="速度选择" ${studio.busy?'disabled':''}>${select(studioSpeeds,studioModel.speed)}</select></label></div>`;
}
function studioRememberModel(){
 try{localStorage.setItem('yyl_model_provider',studioModel.provider);localStorage.setItem('yyl_model_speed',studioModel.speed);}catch{}
}
async function studioChangeModel(target){
 const key=target.matches('[data-yyl-provider]')?'provider':'speed',choices=key==='provider'?studioProviders:studioSpeeds;
 if(studio.busy||!(target.value in choices)){target.value=studioModel[key];return;}
 studioModel[key]=target.value;studioRememberModel();
 document.querySelectorAll(key==='provider'?'[data-yyl-provider]':'[data-yyl-speed]').forEach(e=>{e.value=studioModel[key];});
 if(!canWrite())return;
 studio.busy=true;
 const controls=[...document.querySelectorAll('[data-yyl-provider],[data-yyl-speed]')];controls.forEach(e=>e.disabled=true);
 try{
  if(!studio.data){studio.data=await api('yyl-studio');studio.project=studio.data.project;studio.id=studio.project?.id||'';}
  if(studio.id){
   const result=await api('yyl-studio','POST',{action:'update_project',project_id:studio.id,revision:studio.project.revision,...studioModel});
   studio.project=result.project;
  }
 }finally{studio.busy=false;controls.forEach(e=>e.disabled=false);}
}
const studioSteps=["爆款视频拆解","导演视频提示词","16:9 动态片段","高点击率封面","后期剪辑收口包"];
const studioButton=(text,action,id="",cls="")=>button(text,"yyl-"+action,id,cls);
function studioText(value){
 if(typeof value==="string"||typeof value==="number")return String(value);
 if(Array.isArray(value))return value.map(studioText).filter(Boolean).join("\n");
 if(value&&typeof value==="object")return ["text","summary","description","formula","reason","title","prompt","adapted_script","label"].map(k=>studioText(value[k])).filter(Boolean).join("\n");
 return "";
}
function studioLink(url,title,download=false){
 if(typeof url!=="string"||!url.startsWith("/api/yyl-studio/media/"))return "";
 return `<a href="${esc(url)}" ${download?'download':'target="_blank" rel="noopener"'}>${esc(title)}</a>`;
}
function studioField(title,name,value="",kind="text",extra=""){
 return `<label>${esc(title)}${kind==="textarea"?`<textarea name="${name}" rows="5" ${extra}>${esc(value)}</textarea>`:`<input type="${kind}" name="${name}" value="${esc(value)}" ${extra}>`}</label>`;
}
function studioSelect(title,name,choices,value){return `<label>${esc(title)}<select name="${name}">${select(choices,value)}</select></label>`;}
function studioChoices(name,choices,value){return `<div class="yyl-choices">${Object.entries(choices).map(([key,title])=>`<label class="yyl-choice"><input type="radio" name="${name}" value="${key}" ${key===value?"checked":""}><span>${esc(title)}</span></label>`).join("")}</div>`;}
function studioCard(title,body){return `<article class="yyl-card"><h3>${esc(title)}</h3>${body}</article>`;}
function studioNote(result){const note=result?.note||result?.message||result?.generation?.fallback_reason;return note?`<p class="yyl-notice" role="status">${esc(note)}</p>`:"";}
// Only generated tags enter the DOM. Raw HTML in a Skill document remains text.
function skillInline(text){
 const tokens=[],hold=html=>{tokens.push(html);return `\u0000${tokens.length-1}\u0000`;};
 let value=String(text).replace(/\u0000/g,"�").replace(/`([^`]+)`/g,(_,code)=>hold(`<code>${esc(code)}</code>`));
 value=esc(value).replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,(_,name,url)=>hold(`<a href="${url}" target="_blank" rel="noopener noreferrer">${name}</a>`));
 value=value.replace(/\*\*(.+?)\*\*/g,"<strong>$1</strong>").replace(/(?<!\*)\*([^*]+)\*(?!\*)/g,"<em>$1</em>").replace(/~~(.+?)~~/g,"<del>$1</del>");
 return value.replace(/\u0000(\d+)\u0000/g,(_,i)=>tokens[Number(i)]);
}
function renderSkillMarkdown(md){
 const lines=String(md??"").replace(/\r\n/g,"\n").split("\n"),out=[];
 const cells=line=>line.trim().replace(/^\||\|$/g,"").split(/(?<!\\)\|/).map(s=>s.trim().replace(/\\\|/g,"|"));
 const listMatch=line=>line.match(/^(\s*)([-+*]|\d+[.)])\s+(.*)$/);
 const blockStart=(line,i)=>/^\s*(#{1,4}\s|```|~~~|>|(?:-{3,}|\*{3,}|_{3,})\s*$)/.test(line)||listMatch(line)||(i+1<lines.length&&line.includes('|')&&/^\s*\|?\s*:?-+:?\s*\|/.test(lines[i+1]));
 for(let i=0;i<lines.length;){
  const line=lines[i];if(!line.trim()){i++;continue;}
  const fence=line.match(/^\s*(```+|~~~+)([^\s]*)\s*$/);
  if(fence){const code=[];i++;while(i<lines.length&&!lines[i].trim().startsWith(fence[1]))code.push(lines[i++]);i++;out.push(`<pre><code>${esc(code.join("\n"))}</code></pre>`);continue;}
  const heading=line.match(/^(#{1,4})\s+(.+)$/);if(heading){out.push(`<h${heading[1].length}>${skillInline(heading[2])}</h${heading[1].length}>`);i++;continue;}
  if(/^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/.test(line)){out.push('<hr>');i++;continue;}
  if(/^\s*>/.test(line)){const quote=[];while(i<lines.length&&/^\s*>/.test(lines[i]))quote.push(lines[i++].replace(/^\s*> ?/,""));out.push(`<blockquote>${renderSkillMarkdown(quote.join("\n"))}</blockquote>`);continue;}
  if(line.includes('|')&&i+1<lines.length&&/^\s*\|?\s*:?-+:?\s*\|/.test(lines[i+1])){
   const headers=cells(line),rows=[];i+=2;while(i<lines.length&&lines[i].trim().startsWith('|'))rows.push(cells(lines[i++]));
   out.push(`<div class="yyl-md-table" tabindex="0"><table><thead><tr>${headers.map(c=>`<th>${skillInline(c)}</th>`).join('')}</tr></thead><tbody>${rows.map(row=>`<tr>${headers.map((_,n)=>`<td>${skillInline(row[n]||'')}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`);continue;
  }
  const first=listMatch(line);
  if(first){const indent=first[1].length,ordered=/\d/.test(first[2]),tag=ordered?'ol':'ul',items=[];
   while(i<lines.length){const m=listMatch(lines[i]);if(!m||m[1].length!==indent||/\d/.test(m[2])!==ordered)break;
    const body=[m[3]];i++;
    while(i<lines.length){if(!lines[i].trim()){if(i+1<lines.length&&(lines[i+1].match(/^\s*/)[0].length>indent||listMatch(lines[i+1])?.[1].length===indent)){body.push('');i++;continue;}break;}
     const next=listMatch(lines[i]);if(next&&next[1].length<=indent)break;
     if(lines[i].match(/^\s*/)[0].length<=indent)break;
     body.push(lines[i++].slice(indent+2));}
    items.push(`<li>${renderSkillMarkdown(body.join('\n'))}</li>`);
    while(i<lines.length&&!lines[i].trim())i++;
   }
   out.push(`<${tag}${ordered?` class="yyl-takeaways" start="${parseInt(first[2],10)}"`:''}>${items.join('')}</${tag}>`);continue;
  }
  const paragraph=[line];i++;while(i<lines.length&&lines[i].trim()&&!blockStart(lines[i],i))paragraph.push(lines[i++]);out.push(`<p>${paragraph.map(skillInline).join('\n')}</p>`);
 }
 return out.join('\n');
}
const skillViews={};
function skillDocument(md,key){return `<div class="yyl-actions">${studioButton(skillViews[key]?"原版渲染视图":"原版 .md 源码视图","view",key)}</div>`+(skillViews[key]?`<pre class="yyl-source" data-skill-source="${esc(key)}">${esc(md)}</pre>`:`<article class="yyl-skill-markdown" data-skill-render="${esc(key)}">${renderSkillMarkdown(md)}</article>`);}
function studioNativeFiles(result){
 const files=result?.native_files||{},names=Object.keys(files);if(!names.length)return '';
 const selected=names.includes(studio.nativeFile)?studio.nativeFile:(names.find(n=>n==='outline.md')||names[0]);studio.nativeFile=selected;
 return `<section class="yyl-file-viewer"><h3>Skill 原生文件</h3><div class="yyl-file-tabs" role="tablist">${names.map(n=>`<button type="button" role="tab" aria-selected="${n===selected}" data-agent-action="yyl-file" data-id="${esc(n)}">${esc(n)}</button>`).join('')}</div>${studioButton('复制当前原生文件','copy-file')}<pre class="yyl-source" data-native-file="${esc(selected)}">${esc(files[selected])}</pre></section>`;
}
function studioResult1(r){
 if(!r)return '';
 const sheets=r.contact_sheet_urls||[r.contact_sheet_url].filter(Boolean);
 return studioNote(r)+(r.markdown_report?`<div class="yyl-actions">${studioButton('一键复制整份 Markdown','copy-report')}${studioLink(r.markdown_url,'下载原版 .md',true)}</div><details class="yyl-evidence"><summary>我抓到了什么 · manifest.txt 与全部接触表</summary><pre class="yyl-source">${esc(r.manifest_text||r.evidence_level||'已载入原生存档；未附证据包')}</pre>${sheets.map((url,i)=>`<a href="${esc(url)}" target="_blank" rel="noopener"><img class="yyl-contact" src="${esc(url)}" alt="原生抽帧接触表 ${i+1}"></a>`).join('')}</details><div class="yyl-card">${skillDocument(r.markdown_report,'step1')}</div><p class="minor">存档：${esc(r.archive_path||'')}</p>`:'');
}
function studioResult2(r){
 if(!r)return '';
 const segments=r.segments||[],preps=Array.isArray(r.reference_prep)?r.reference_prep:[];
 const providerNames={...studioProviders,codex:'ChatGPT (Codex)',local_rules:'结构规则引擎'};
 const providerLabel=providerNames[r.generation?.provider]||r.generation?.provider||'';
 const modeLabel=r.reuse_mode==='recreate'?'原片镜头级还原':'同结构换题改编';
 const autoReason=r.auto_matched?.active&&r.auto_matched?.reason?` · ${r.auto_matched.reason}`:'';
 const summaryLine=`${r.validation?.valid?'✓ 已过自检':'待修订：请检查自检输出'} · 共 ${segments.length} 段 · ${modeLabel}${providerLabel?` · ${providerLabel}`:''}${autoReason}`;
 const prepSection=!skillViews.step2&&preps.length?`<section class="yyl-prep-section"><h3>开拍前参考图准备清单 &amp; 跨段尾帧续接方案</h3><div class="yyl-prep-grid">${preps.map((item,idx)=>`<article class="yyl-prep-card"><div class="yyl-prep-head"><strong>${esc(item.slot||'参考图')}</strong><span class="ops-tag">${esc(item.syntax||'')}</span><small>${esc(item.role||'')}</small></div><p class="minor">${esc(item.lock||'')} ｜ ${esc(item.exclude||'')}</p><div class="yyl-prep-prompt"><code>${esc(item.image_prompt||'')}</code>${studioButton('复制生图词','copy-prep',String(idx))}</div></article>`).join('')}</div></section>`:'';
 return studioNote(r)+`<p class="yyl-pass">${esc(summaryLine)}</p><div class="yyl-actions">${studioButton('复制整份完整 Markdown','copy-all')}${studioButton(skillViews.step2?'原版渲染视图':'原版 Markdown 源码','view','step2')}</div>`+
 prepSection+
 (skillViews.step2?`<pre class="yyl-source" data-skill-source="step2">${esc(r.full_markdown||'')}</pre>`:`<article class="yyl-skill-markdown" data-director-notes>${renderSkillMarkdown(r.director_notes||'')}</article>`)+
 `<details ${r.validation?.valid?'':'open'} class="yyl-validator"><summary>prompt_builder.py --validate 原生自检输出（${r.validation?.valid?'已通过，点击展开明细':'待修订'}）</summary><pre class="yyl-source">${esc(r.skill_validator_output||'此历史记录未保存原生校验输出')}</pre></details>`+
 (skillViews.step2?'':segments.map((s,i)=>`<article class="yyl-card yyl-skill-markdown" data-prompt-block="${i}"><div class="yyl-segment-head"><div><strong>${esc(s.title||`段${i+1}`)}</strong><div class="yyl-segment-badges"><span class="ops-tag">${esc(s.generation_mode||'纯文生')}</span>${s.model_params?`<span class="ops-tag">${esc(s.model_params)}</span>`:''}</div></div><div class="yyl-actions">${studioButton('一键复制投喂提示词','copy-text',String(i),'primary')}${studioButton('复制本段完整外壳','copy',String(i))}</div></div>${s.continuity_tip?`<p class="yyl-continuity-tip">${esc(s.continuity_tip)}</p>`:''}${renderSkillMarkdown(s.full_block_markdown||s.prompt_text||'').replace('<pre><code>',`<pre><code id="yyl-prompt-${i}">`)}<details class="yyl-rewrite-box"><summary>仅重写这一段${s.last_rewrite_instruction?`（上次精修：${esc(s.last_rewrite_instruction)}）`:''}</summary><div class="yyl-rewrite-controls">${studioField('本段修改意见（保持前后段衔接状态不变）',`rewrite_instruction_${i}`,'','text','placeholder="例：改成俯拍特写手部动作，节奏加快半拍"')}${studioButton('按意见重写本段','rewrite-segment',String(i))}</div></details></article>`).join(''));
}
function studioBreakdownBridge(p,saved){
 const s1=p.step1,hasBreakdown=!!(s1&&(s1.status==='completed'||s1.status==='ready'||s1.timeline_alignment?.length||s1.formula));
 const useBreakdown=(saved.use_breakdown??true)!==false;
 const archives=studio.data?.benchmark_archives||[],reports=studio.data?.structure_reports||[];
 const sheet=(s1?.contact_sheet_urls||[s1?.contact_sheet_url]).find(u=>typeof u==='string'&&u.startsWith('/api/yyl-studio/media/'));
 const metrics=s1?.metrics_summary||{},formula=s1?.formula||{};
 const tags=[];
 if(hasBreakdown){
  if(s1.platform)tags.push(platformLabels[s1.platform]||s1.platform);
  if(s1.timeline_alignment?.length)tags.push(`${s1.timeline_alignment.length} 段音画时间轴`);
  if(metrics.duration_seconds!=null)tags.push(`时长 ${metrics.duration_seconds}s`);
  if(metrics.cut_count!=null)tags.push(`${metrics.cut_count} 处切镜`);
  if(metrics.avg_shot_sec!=null)tags.push(`平均 ${metrics.avg_shot_sec}s/镜`);
  tags.push(sheet?'含抽帧接触表多模态直传':'结构文本直连');
 }
 const summaryCard=hasBreakdown?`<div class="yyl-bridge-head"><div><strong>已直连拆解：${esc(s1.title||'参考爆款视频')}</strong><div class="yyl-segment-badges">${tags.map(t=>`<span class="ops-tag">${esc(t)}</span>`).join('')}</div></div><label class="yyl-checkbox"><input type="checkbox" name="use_breakdown" ${useBreakdown?'checked':''}>复用拆解结构与接触表</label></div><div class="yyl-bridge-body">${sheet?`<a class="yyl-bridge-thumb" href="${esc(sheet)}" target="_blank" rel="noopener"><img src="${esc(sheet)}" alt="拆解抽帧接触表缩略图"></a>`:''}<ul class="yyl-bridge-formulas">${formula.structure_formula?`<li><b>结构公式：</b>${esc(formula.structure_formula)}</li>`:''}${formula.visual_hook_formula?`<li><b>视觉钩子：</b>${esc(formula.visual_hook_formula)}</li>`:''}${formula.pacing_formula?`<li><b>剪辑节奏：</b>${esc(formula.pacing_formula)}</li>`:''}</ul></div>`:`<p class="minor">当前尚未挂载第 ① 步拆解内容；可直接填写脚本生成，或在下方直接载入已有拆解存档 / 结构库报告。</p>`;
 const picker=`<details class="yyl-bridge-picker" ${hasBreakdown?'':'open'}><summary>${hasBreakdown?'切换拆解来源（benchmarks 存档 / 结构库报告）':'免回第 ① 步：直接载入已有拆解存档或结构库报告'}</summary><div class="yyl-bridge-loaders"><div class="yyl-bridge-loader">${studioSelect('benchmarks/ 拆解存档','step2_archive_relpath',{'':'选择原版拆解报告',...Object.fromEntries(archives.map(a=>[a.archive_relpath,a.title]))},'')}${studioButton('载入存档到本步','load-archive-step2')}</div><div class="yyl-bridge-loader">${studioSelect('结构库已存报告','step2_report_id',{'':'选择结构库拆解报告',...Object.fromEntries(reports.map(r=>[r.id,`${r.title}（${platformLabels[r.platform]||r.platform} · v${r.version}）`]))},'')}${studioButton('载入结构库报告','load-structure-report')}</div></div></details>`;
 return `<section class="yyl-breakdown-bridge">${summaryCard}${picker}</section>`;
}
function studioBody(p){
 const step=studio.step, saved=p.inputs?.[String(step)]||{}, v=(key,def="")=>saved[key]??def;
 const result=p["step"+step], script=v("script",p.script||"");
 const stale=result?.stale?'<p class="yyl-notice">前面内容有更新，本步展示的是上一版结果，建议重新生成。</p>':"";
 let body="";
 if(step===1){
   body=`<details class="yyl-archives"><summary>从已有 benchmarks/ 存档载入</summary>${studioSelect('原生 Skill 报告','archive_relpath',{'':'选择原版报告',...Object.fromEntries((studio.data.benchmark_archives||[]).map(a=>[a.archive_relpath,a.title]))},'')}${studioButton('载入原版报告','load-archive')}</details>`+studioField("竞品视频链接","url",v("url"),"text",'placeholder="粘贴抖音、小红书、B 站链接或 App 分享口令"')+
    studioSelect("从已采库挑选","content_id",{"":"选择一条已入库作品",...Object.fromEntries((studio.data.candidates||[]).map(x=>[x.content_id,x.title||x.content_id]))},v("content_id"))+
    `<label>或上传本地 MP4<input type="file" name="video_upload" accept="video/mp4,.mp4"><small>使用自己有权处理的完整视频，最大 40 MiB。</small></label>`+
    `<details ${result?.status==="needs_paste"?"open":""}><summary>粘贴视频文案 / 字幕继续拆解</summary>${studioField("文案或带时间码字幕","pasted_text",v("pasted_text"),"textarea")}</details>`+
    studioButton("开始深拆","run","1","primary")+studioResult1(result)+`<div class="yyl-next">${studioButton("带入改编脚本 → ② 拆视频提示词","step","2")}</div>`;
 }else if(step===2){
   const references=Array.isArray(saved.references)?saved.references:[];
   studio.bindings=Math.max(studio.bindings,references.length,1);
   const reuseMode=v("reuse_mode","adapt");
   body=studioBreakdownBridge(p,saved)+
    `<div class="yyl-mode-bar">${studioChoices("reuse_mode",{"adapt":"同结构换题改编 · 复用原片切镜与钩子拍新选题","recreate":"原片镜头级还原 · 按拆解时间轴 1:1 反推提示词"},reuseMode)}</div>`+
    studioField("原创口播 / 新主题脚本（原片还原模式下可留空或填微调要求）","script",script,"textarea",'rows="7" placeholder="默认已从第 ① 步带入改编方案；同结构改编可填新主题或口播稿，原片还原模式可留空直接按拆解时间轴反推"')+
    `<div class="yyl-fields yyl-fields-3">${studioSelect("目标工具","tool",{"seedance-2.5":"即梦 Seedance 2.5","seedance-2.0":"Seedance 2.0","libtv":"LibTV","dreamina":"Dreamina","tt_ai":"TT AI"},v("tool","seedance-2.5"))}${studioSelect("画幅","aspect_ratio",{"9:16":"9:16 竖屏","16:9":"16:9 横屏"},v("aspect_ratio","9:16"))}<label>生成模型<select data-yyl-provider aria-label="本步生成模型" ${studio.busy?"disabled":""}>${select(studioProviders,studioModel.provider)}</select></label></div>`+
    `<details class="yyl-director-advanced"><summary>高级导演微调与已有参考图绑定（默认按拆解自动匹配档位/镜头写法/基调，可选展开）</summary><div class="yyl-advanced-grid">${studioChoices("tier",{"auto":"自动匹配档位","short":"短视频档","cinema":"电影精品档"},v("tier","auto"))}${studioChoices("writing",{"auto":"自动匹配写法","A":"写法 A · 一镜到底","B":"写法 B · 多分镜"},v("writing","auto"))}${studioSelect("基调","tone",{"auto":"自动匹配基调","phone":"手机实拍","cinematic":"电影摄影"},v("tone","auto"))}</div><div id="yyl-bindings">${Array.from({length:studio.bindings},(_,i)=>`<div class="yyl-binding"><strong>图片 ${i+1}</strong>${studioField("锁定什么",`lock_${i}`,references[i]?.lock||"")}${studioField("不使用什么",`exclude_${i}`,references[i]?.exclude||"")}</div>`).join("")}</div>${studioButton("添加参考图绑定行","binding")}</details>`+
    studioButton("生成分段导演提示词","run","2","primary")+studioResult2(result)+`<div class="yyl-next">${studioButton("不需要代码动效，直接跳 ④ 做封面 →","step","4")}${studioButton("需要 16:9 动态讲解片段 → ③ Remotion","step","3")}</div>`;
 }else if(step===3){
   body=studioChoices("theme",{"command-film":"command-film · 暗黑命令室","studio-white":"studio-white · 纯白教培室","research-desk":"research-desk · 研报分析台"},v("theme","studio-white"))+
    `<div class="yyl-fields">${studioSelect("布局模板","layout",{"chapter-explainer":"分章节要点递进卡","luxury-perspective-gallery":"3D 透视卡片展示","comparison-split":"左右前后对比","charity-doodle-poster":"手绘公益海报"},v("layout","chapter-explainer"))}${studioSelect("篇幅","strength",{"Quick":"Quick · 60 秒以内","Standard":"Standard · 1–4 分钟","Strict":"Strict · 长篇精修"},v("strength","Quick"))}</div>`+
    studioField("讲解文案","script",script,"textarea",'rows="7"')+
    `<div class="yyl-actions">${studioButton("🖼️ 先生成静帧预览","stills","","primary")}${studioButton("🎬 渲染 16:9 高清动态 MP4","render")}</div><p class="minor">1920×1080 · 30 帧。先检查文字与排版；视频为无声片段，配音在后期汇合。长片渲染需要等待。</p>`+
    (result?.execution_strength_line?`<p class="yyl-execution">Execution Strength<br>${esc(result.execution_strength_line)}</p>`:'')+`<div class="yyl-stills">${(result?.preview_urls||[]).map((url,i)=>`<figure><a href="${esc(url)}" target="_blank" rel="noopener"><img src="${esc(url)}" alt="第 ${i+1} 章静帧预览" loading="lazy"></a><figcaption>第 ${i+1} 章 · 1920×1080</figcaption></figure>`).join("")}</div>`+
    (result?.video_url?`<video class="yyl-video" src="${esc(result.video_url)}" controls preload="metadata"></video>`:"")+
    `<div class="yyl-actions">${studioLink(result?.source_zip_url,"下载可编辑 Remotion 源码",true)}${studioLink(result?.video_url,"下载 16:9 高清 MP4",true)}</div>`+studioNativeFiles(result)+
    `<div class="yyl-next">${studioButton("下一步 → ④ 生成高点击率封面","step","4")}</div>`;
 }else if(step===4){
   body=studioButton('✨ 按 brand-system.md 智能设计封面 brief.json','draft-brief')+studioField("封面标题","title",v("title",p.title==="未命名作品"?"":p.title),"textarea",'rows="3" placeholder="用 [方括号] 圈出关键词，回车控制断行"')+
    `<div class="yyl-fields">${studioField("左上角小标签","kicker",v("kicker","AI 实操 · 爆款拆解"))}${studioField("左下角账号署名（可修改或留空）","brand_name",v("brand_name","@我"))}${studioField("副标题（可选）","subtitle",v("subtitle"))}</div>`+
    studioChoices("template",{"popout":"深色海报","ui":"AI 命令框","paper":"浅色胶片"},v("template","popout"))+
    `<div class="yyl-fields">${studioSelect("人物位置","person_side",{right:"人物靠右",left:"人物靠左"},v("person_side","right"))}${studioSelect("人物色调","person_grade",{color:"全彩",mono:"黑白"},v("person_grade","color"))}</div>`+
    `<label>上传真人环境原图<input type="file" name="photo_upload" accept="image/jpeg,image/png,image/webp"><small>保留房间、桌面等环境。整幅抠图原位叠回，让人物从文字前方跳出。</small></label>`+
    `<details><summary>命令框结果 / 胶片菜单（可选）</summary>${studioField("命令框结果，每行一条","results_text",v("results_text"),"textarea",'rows="3"')}${studioField("胶片浮层菜单，逗号分隔","menu_text",v("menu_text","复制，重写，收藏"))}</details>`+
    `<details class="yyl-brief-editor"><summary>原生 brief.json · 直接编辑后应用重渲</summary>${studioField('brief.json','brief_json',v('brief_json',result?.brief_json||''),'textarea','rows="14"')}${studioButton('复制原版 brief.json','copy-brief')}${studioButton('应用 JSON 并重渲','apply-brief','4')}</details>`+
    studioButton("一键生成 3 比例高点击封面","run","4","primary")+studioNote(result?.cutout)+
    `<div class="yyl-covers">${(result?.images||[]).map(img=>`<figure><a href="${esc(img.url)}" target="_blank" rel="noopener"><img src="${esc(img.url)}" alt="${esc(img.ratio)} 高清封面"></a><figcaption>${esc(img.ratio.replace("x",":"))}${img.ratio==="16x9"?" · B站 / YouTube":img.ratio==="3x4"?" · 抖音 / 视频号":""}<small>${img.width} × ${img.height}</small>${studioLink(img.url,"下载这张封面",true)}</figcaption></figure>`).join("")}</div>`+
    `<section class="yyl-brand-checks"><h3>品牌视觉验收 · brand-system.md 第 9 节</h3><ul>${(result?.brand_checklist||p.step4_brief?.brand_checklist||[]).map(row=>`<li>${esc(row.text)} — ${esc(row.status)}</li>`).join('')}</ul><p>${esc(result?.design_rationale||p.step4_brief?.brief?.design_rationale||'')}</p></section><div class="yyl-next">${studioButton("下一步 → ⑤ 后期剪辑收口包","step","5")}</div>`;
 }else{
   const assets=[["爆款拆解",p.step1?.status==="ready"||p.step1?.status==="completed",p.step1],["原创口播与字幕",!!p.script,null],["分段导演提示词",!!p.step2?.segments?.length,p.step2],["16:9 动态 MP4",!!p.step3?.video_url,p.step3],["三比例封面",p.step4?.images?.length===3,p.step4]];
   body=`<ul class="yyl-checklist">${assets.map(([name,ready,value])=>`<li><span>${esc(name)}</span><strong>${value?.stale?"内容有更新，建议重做":ready?"✓ 已就绪":"可跳过 / 尚未生成"}</strong></li>`).join("")}</ul>`+
    `<label class="yyl-checkbox"><input name="with_voice" type="checkbox" ${v("with_voice",false)?"checked":""}>顺便生成中文参考配音轨</label><p class="minor">字幕按口播分句估时。正式配音、事件音效与音乐，在后期软件内对齐和终混。</p>`+
    studioButton("📦 一键打包下载后期终混 ZIP（含剪映 11.8 草稿 + SRT 字幕 + 封面 + 提示词）","run","5","primary")+
    (result?.url?`<p>${studioLink(result.url,"再次下载后期终混 ZIP",true)}</p><details><summary>查看包内已就绪资产</summary><ul>${(result.assets||[]).map(x=>`<li>${esc(x)}</li>`).join("")}</ul></details>`:"")+
    `<div class="yyl-notice"><strong>剪映导入与混音</strong><p>解压收口包，在剪映 11.8 创建空白草稿，按包内安装指引重连素材。双格式草稿需要在客户端检查兼容性。</p><p>逐句校正字幕，录制正式口播，补充事件音效与配乐；终混参考 −14 LUFS，再完整播放检查。</p></div>`+
    (result?.notes||[]).map(x=>`<p class="minor">${esc(x)}</p>`).join("");
 }
 return `<form id="yyl-form" class="yyl-form"><div class="yyl-step-heading"><span>第 ${step} 步 / 5</span><h2>${studioSteps[step-1]}${step===3?"（可选）":""}</h2></div>${stale}${body}</form>`;
}
async function studioPage(){
 const data=await api("yyl-studio"+(studio.id?"?project_id="+encodeURIComponent(studio.id):""));
 // Older offline fixtures/services keep their original structure library usable.
 if(!data||!Array.isArray(data.projects))return null;
 studio.data=data;studio.project=data.project;studio.id=data.project?.id||"";
 if(!studio.dirty)studio.step=data.project?.current_step||studio.step;
 const p=studio.project||{title:"未命名作品",inputs:{},script:""};
 return intro(Dashboard14.menuTitle("videoStructures","爆款视频结构拆解 Agent"),studioModelControls())+buildTabs({workflow:"五步爆款成片工坊",candidates:"库内高表现候选",reports:"结构库"},"workflow")+
 `<p class="minor">从参考到成片素材，一步步走，也可以直接从需要的那一步开始。</p><div class="yyl-workspace"><aside class="yyl-projects"><h2>我的作品</h2>${canWrite()?studioButton("＋ 新建作品","create"):""}<div class="yyl-project-list">${data.projects.filter(x=>x.status!=="archived").map(x=>`<button type="button" data-agent-action="yyl-project" data-id="${esc(x.id)}" aria-current="${x.id===studio.id}"><strong>${esc(x.title)}</strong><small>第 ${x.current_step} 步 · ${esc(when(x.updated_at))}</small></button>`).join("")||'<p class="minor">还没有作品，填入内容即可开始。</p>'}</div>${studio.id&&canWrite()?studioButton("归档当前作品","archive"):""}${canWrite()&&data.candidates?.length?`<div class="yyl-legacy-entry"><p class="minor">库内作品快捷查看</p>${button("打开原结构报告","analyze",data.candidates[0].content_id)}</div>`:""}</aside><section class="yyl-main"><div class="yyl-project-title">${studioField("作品名称","project_title",p.title)}${canWrite()?studioButton("保存内容","save"):""}</div><nav class="yyl-steps" aria-label="五步创作导航">${studioSteps.map((name,i)=>`<button type="button" data-agent-action="yyl-step" data-id="${i+1}" aria-current="${studio.step===i+1}"><span>${["①","②","③","④","⑤"][i]}</span>${esc(name)}</button>`).join("")}</nav><div id="yyl-progress-slot"></div><p id="yyl-status" class="yyl-status" role="status">${esc(studio.message)}</p>${canWrite()?studioBody(p):'<p class="yyl-notice">当前为只读访问。使用编辑权限即可创建、编辑和生成作品。</p>'}</section></div>`;
}
function studioRead(){
 const form=$("#yyl-form"), values=form?Object.fromEntries([...new FormData(form)].filter(([,v])=>!(v instanceof File))):{};
 if(studio.step===2){
  values.use_breakdown=form?.elements.use_breakdown?!!form.elements.use_breakdown.checked:(studio.project?.inputs?.["2"]?.use_breakdown!==false);
  delete values.step2_archive_relpath;delete values.step2_report_id;
  for(const k of Object.keys(values))if(k.startsWith("rewrite_instruction_"))delete values[k];
  values.references=[];for(let i=0;i<studio.bindings;i++){if(values[`lock_${i}`]?.trim()||values[`exclude_${i}`]?.trim())values.references.push({slot:`图片${i+1}`,lock:values[`lock_${i}`]||"",exclude:values[`exclude_${i}`]||""});delete values[`lock_${i}`];delete values[`exclude_${i}`];}
 }
 if(studio.step===4){values.results=(values.results_text||"").split("\n").filter(Boolean).map((label,i)=>({label,sel:i===0}));values.menu=(values.menu_text||"").split(/[,，]/).filter(Boolean);}
 if(studio.step===5)values.with_voice=!!form?.elements.with_voice?.checked;
 return {...values,...studioModel};
}
async function studioEnsure(request=api){
 if(!studio.id){const result=await request("yyl-studio","POST",{...studioModel,action:"create_project",title:$("[name=project_title]")?.value||"未命名作品"});studio.project=result.project;studio.id=result.project.id;}
}
async function studioSave(request=api){
 if(!canWrite())return;
 await studioEnsure(request);const values=studioRead();
 const payload={...studioModel,action:"update_project",project_id:studio.id,revision:studio.project.revision,title:$("[name=project_title]")?.value||studio.project.title,current_step:studio.step,inputs:{[studio.step]:values}};
 if(values.script!==undefined)payload.script=values.script;
 const response=await request("yyl-studio","POST",payload);studio.project=response.project;studio.dirty=false;
}
async function studioFile(input,progress){
 const file=input?.files?.[0];if(!file)return null;
 if(file.size>40*1024*1024)throw Error("文件最大 40 MiB，请先压缩或粘贴字幕。");
 return {name:file.name,base64:await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onprogress=e=>{if(e.lengthComputable)progress?.clientAdvance({stageIndex:0,pct:15*e.loaded/e.total,detail:"读取本机素材",unitCurrent:e.loaded,unitTotal:e.total,unitLabel:"字节"});};reader.onload=()=>resolve(String(reader.result).split(",")[1]);reader.onerror=()=>reject(Error("文件未能读取"));reader.readAsDataURL(file);})};
}
function studioStatus(text){studio.message=text;const target=$("#yyl-status");if(target)target.textContent=text;}
async function studioAction(action,id){
 if(studio.busy)return ProgressUI.focus();
 if(action==='view'){skillViews[id]=!skillViews[id];const values=studioRead();studio.project.inputs[String(studio.step)]=values;$("#yyl-form").outerHTML=studioBody(studio.project);return;}
 if(action==='file'){studio.nativeFile=id;document.querySelector('.yyl-file-viewer').outerHTML=studioNativeFiles(studio.project.step3);return;}
 if(['copy-report','copy-text','copy-file','copy-brief','copy-prep'].includes(action)){
  const text=action==='copy-report'?studio.project?.step1?.markdown_report:action==='copy-text'?studio.project?.step2?.segments?.[Number(id)]?.prompt_text:action==='copy-prep'?studio.project?.step2?.reference_prep?.[Number(id)]?.image_prompt:action==='copy-file'?studio.project?.step3?.native_files?.[studio.nativeFile]:$("[name=brief_json]")?.value;
  await navigator.clipboard.writeText(text||'');toast(action==='copy-prep'?'参考图提示词已复制':'原文已复制');return;
 }
 if(action==="copy"||action==="copy-all"){
  const result=studio.project?.step2,segments=result?.segments||[];
  const text=action==="copy-all"?(result?.full_markdown||segments.map(x=>x.full_block_markdown||x.prompt_text||x.prompt||"").join("\n\n")):(segments[Number(id)]?.full_block_markdown||document.getElementById("yyl-prompt-"+id)?.textContent||"");
  await navigator.clipboard.writeText(text);toast(action==="copy-all"?"全部段落提示词已复制":"本段提示词已复制");return;
 }
 studio.busy=true;studioStatus("");
 document.querySelectorAll('[data-yyl-provider],[data-yyl-speed]').forEach(e=>e.disabled=true);

 try{
  if(['load-archive','load-archive-step2','load-structure-report','draft-brief','rewrite-segment'].includes(action)){
   const values=studioRead();
   const archive_relpath=action==='load-archive-step2'?$('[name=step2_archive_relpath]')?.value:$('[name=archive_relpath]')?.value;
   const report_id=$('[name=step2_report_id]')?.value;
   const segIndex=Number(id),instruction=action==='rewrite-segment'?$(`[name="rewrite_instruction_${segIndex}"]`)?.value?.trim():'';
   if((action==='load-archive'||action==='load-archive-step2')&&!archive_relpath)throw Error('请选择原版报告');
   if(action==='load-structure-report'&&!report_id)throw Error('请选择结构库拆解报告');
   if(action==='rewrite-segment'&&!instruction)throw Error('请先输入本段的修改意见');
   const command={
    'load-archive':'load_benchmark_archive',
    'load-archive-step2':'load_benchmark_archive',
    'load-structure-report':'load_structure_report',
    'draft-brief':'draft_step4_brief',
    'rewrite-segment':'rewrite_step2_segment'
   }[action];
   await ProgressUI.run({title:ProgressUI.title('yyl-studio',{action:command}),target:'#yyl-progress-slot',task:async ctx=>{
    $('#yyl-progress-slot')?.scrollIntoView({block:'center'});
    const request=(path,method,body)=>ctx.api(path,method,body,[0,15,0,4]);
    if(action==='draft-brief'||action==='rewrite-segment')await studioSave(request);else await studioEnsure(request);
    const extra=action==='load-archive'?{archive_relpath,target_step:1}:action==='load-archive-step2'?{archive_relpath,target_step:2}:action==='load-structure-report'?{report_id,target_step:2}:action==='rewrite-segment'?{segment_index:segIndex,instruction}:{};
    const response=await ctx.api('yyl-studio','POST',{...values,action:command,project_id:studio.id,revision:studio.project.revision,...extra},[15,100,0,4]);
    studio.project=response.project;studio.dirty=false;
    if(action==='load-archive'){studio.step=1;studio.message='原版报告已载入。';}
    else if(action==='load-archive-step2'){studio.step=2;studio.message='拆解存档已挂载至本步，可直接生成导演提示词。';}
    else if(action==='load-structure-report'){studio.step=2;studio.message='结构库报告已挂载至本步，可直接生成导演提示词。';}
    else if(action==='rewrite-segment'){studio.step=2;studio.message=`第 ${segIndex+1} 段提示词已按意见重写。`;}
    else studio.message='封面 brief 已生成，可编辑后渲染。';
   }});
  }else if(action==="candidate"){
   studio.id="";studio.project=null;studio.step=1;await studioEnsure();
   const result=await api("yyl-studio","POST",{action:"update_project",project_id:studio.id,current_step:1,inputs:{"1":{content_id:id}}});studio.project=result.project;structState.tab="workflow";
  }else if(action==="create"){
   if(studio.id&&studio.dirty)await studioSave();
   const r=await api("yyl-studio","POST",{...studioModel,action:"create_project",title:"未命名作品"});studio.project=r.project;studio.id=r.project.id;studio.step=1;
  }else if(action==="project"){
   if(studio.dirty)await studioSave();studio.id=id;studio.dirty=false;
  }else if(action==="archive"){
   await api("yyl-studio","POST",{action:"archive_project",project_id:studio.id,revision:studio.project.revision});studio.id="";studio.project=null;studio.step=1;studio.dirty=false;
  }else if(action==="step"){
   await studioSave();studio.step=Number(id);
   if(studio.id){const r=await api("yyl-studio","POST",{action:"update_project",project_id:studio.id,revision:studio.project.revision,current_step:studio.step});studio.project=r.project;}
   studio.message="";
  }else if(action==="binding"){
   await studioSave();studio.bindings=Math.min(8,studio.bindings+1);
  }else if(action==="save"){
   await studioSave();studio.message="内容已保存。";
  }else{
   const values=studioRead();
   await ProgressUI.run({title:studioSteps[Number(id||studio.step)-1]||"生成动态素材",target:"#yyl-progress-slot",task:async ctx=>{
   $('#yyl-progress-slot')?.scrollIntoView({block:'center'});
   const file=await studioFile($(action==="run"&&id==="1"?'[name=video_upload]':'[name=photo_upload]'),ctx);
   await studioSave((path,method,body)=>ctx.api(path,method,body,[0,15,0,4]));
   const step=action==="stills"||action==="render"?3:Number(id||studio.step);
   const commands={1:"run_step1_breakdown",2:"run_step2_prompts",3:"run_step3_remotion",4:"run_step4_thumbnail",5:"run_step5_bundle"};
   const payload={...values,action:commands[step],project_id:studio.id,revision:studio.project.revision};
   if(step===4&&action!=='apply-brief')payload.brief_json='';
   if(step===3){payload.mode=action==="render"?"render":"stills";payload.title=studio.project.title;}
   if(file){if(step===1){payload.video_base64=file.base64;payload.video_ext=file.name.split('.').pop().toLowerCase();payload.filename=file.name;}else{payload.photo_base64=file.base64;payload.photo_ext=file.name.split('.').pop();}}

   const response=await ctx.api("yyl-studio","POST",payload,[15,100,0,4]);studio.project=response.project;
   if(step===1&&response.project.step1?.status==="needs_paste")studio.message=response.project.step1.message||"暂未直接取到原片音轨，请粘贴文案/字幕或上传本机 MP4 继续拆解。";
   else if(step===1&&response.project.step1?.status==="completed")studio.message="原版拆解报告已生成并存档。";
   else studio.message="本步内容已保存。";
   if(step===4&&response.project.step4?.brief_json)studio.project.inputs['4'].brief_json=response.project.step4.brief_json;
   if(step===5&&response.project.step5?.url){const anchor=document.createElement("a");anchor.href=response.project.step5.url;anchor.download="";document.body.append(anchor);anchor.click();anchor.remove();}
   }});
  }
  await show("videoStructures");
  if(studio.step===1&&studio.project?.step1?.status==="needs_paste"){
   const paste=$('[name=pasted_text]')?.closest('details');
   if(paste){paste.open=true;paste.scrollIntoView({block:'center'});}
  }
 }catch(error){studioStatus(error.message);throw error;}finally{studio.busy=false;document.querySelectorAll('[data-yyl-provider],[data-yyl-speed]').forEach(e=>e.disabled=false);}
}
document.addEventListener("input",e=>{if(e.target.closest("#yyl-form,.yyl-project-title"))studio.dirty=true;});
document.addEventListener("change",e=>{
 if(e.target.matches('[data-yyl-provider],[data-yyl-speed]'))studioChangeModel(e.target).catch(error=>toast(error.message));
 if(e.target.closest("#yyl-form"))studio.dirty=true;
});
document.addEventListener("submit",e=>{if(e.target.id==="yyl-form"){e.preventDefault();studioAction("save");}});
function inputEvidence(input){
 if(!input)return blank("这份记录没有保存额外的业务输入。");
 const s=input.score,score=s?`<p>综合分 ${numeric(s.total_score)} · ${label(pools[s.pool]||s.pool)} · 置信度 ${numeric(s.confidence)} · 计算于 ${at(s.computed_at)}${s.policy_current===false?" · 历史策略":""}</p>`:blank("当前没有对应的热点评分记录。");
 return `<div class="agent-inputs"><h4>热点评分</h4>${score}<h4>真实学习需求</h4>${optionalList(input.questions,"尚无可核验的用户提问。",q=>label(q.question)+" · "+linkTo(q.url||q.source_url,"提问来源")+" · "+at(q.observed_at))}
   <h4>同行样本</h4>${optionalList(input.competitors,"尚无已匹配的同行样本。",x=>label(x.name)+" · "+linkTo(x.url,x.title||"作品原文")+(x.title_format?" · "+esc(x.title_format):""))}
   <h4>公司课程方向</h4>${optionalList(input.courses,"尚无匹配的已登记公司课程。",x=>label(x.title)+" · "+label(x.direction)+" · "+linkTo(x.source_url,"课程资料")+(x.matched_terms?.length?" · "+chips(x.matched_terms):""))}</div>`;
}
function stateInputs(s){
 return `<details id="agent-input-evidence"><summary>查看本次选题输入</summary>${inputEvidence(s.input_evidence)}
   ${s.input_evidence?`<h4>来源中可核实的事实</h4>${frozenFacts(s.input_evidence.facts,"尚无已记录的事实。")}<h4>原作者观点</h4>${frozenFacts(s.input_evidence.author_views,"尚无可归属到原作者的观点。")}<h4>企业应用案例</h4>${frozenFacts(s.input_evidence.enterprise_cases,"尚无已核实的企业应用案例。")}`:""}</details>`;
}
function frozenFacts(items,empty){
 return optionalList(items,empty,x=>typeof x==="string"?esc(x):`${x.author?esc(x.author)+" · ":""}${label(x.text)} · ${linkTo(x.url||x.source_url,"原始来源")}${x.source_id?` <small>${esc(x.source_id)}</small>`:""}`);
}
function composition(s,row){
 const courseOptions=row.input_evidence?.courses||[],ids=row.course_ids||[];
 const values=Object.entries(fields).map(([key,name])=>{
   let v;
   if(key==="course_ids")v=ids.length?ids.map(id=>courseOptions.find(c=>c.id===id)?.title||id).join("、"):"尚无已匹配课程";
   else if(key==="recommended_platforms")v=(row[key]||[]).map(p=>platformLabels[p]||p).join("、");
   else if(key==="recommended_duration")v=Number.isFinite(row[key])?row[key]+" 秒":"";
   else v=summaryText(row[key]);
   return `<dt>${esc(name)}</dt><dd>${label(v,"未取得")}</dd>`;
 }).join("");
 const sources=(s.inputs?.[row.source_version]?.sources||s.sources||[]).filter(src=>(row.source_ids||[]).includes(src.content_id));
 const orig=sources.length?sources:row.source?[row.source]:[];
 return `<div class="agent-card"><p>${label(row.direction)} · ${row.favorite?"已收藏":"未收藏"}</p><dl class="ops-facts">${values}</dl>
   <h4>热点来源</h4>${optionalList(orig,"尚无保存的来源链接。",src=>`${linkTo(src.url||src.original_url,src.title||src.platform||"原始内容")} · ${at(src.observed_at)}`)}
   <h4>热点事实</h4>${frozenFacts(row.hotspot_facts,"未取得可核实的事实摘录。")}
   <h4>原作者观点</h4>${frozenFacts(row.author_views,"未取得可直接归属原作者的观点。")}
   <details><summary>本卡生成时的业务输入</summary>${inputEvidence(row.input_evidence)}</details></div>`;
}
function fieldEditor(s,row){
 const inputs=Object.entries(fields).map(([key,name])=>{
   const v=row[key], field=`data-agent-field="${key}"`;
   if(key==="recommended_platforms"||key==="course_ids"){
     const choices=key==="course_ids"?(row.input_evidence?.courses||[]).map(c=>[c.id,c.title]):Object.entries(platformLabels).filter(([k])=>k!=="webintel");
     return `<fieldset ${field}><legend>${esc(name)}</legend>${choices.length?choices.map(([id,title])=>`<label class="check"><input type="checkbox" value="${esc(id)}" ${(v||[]).includes(id)?"checked":""}>${esc(title)}</label>`).join(""):"尚无可核实的课程可供选择"}</fieldset>`;
   }
   if(key==="difficulty")return `<label>${esc(name)}<select ${field}>${select({"":"待定",低:"低",中:"中",高:"高"},v||"")}</select></label>`;
   if(key==="recommended_duration")return `<label>${esc(name)}<select ${field}>${(s.durations||[]).map(n=>`<option value="${n}" ${n===v?"selected":""}>${n}</option>`).join("")}</select></label>`;
   const multi=arrays.has(key);
   return `<label>${esc(name)}${multi?"（每行一项）":""}<textarea rows="${multi?3:2}" ${field}>${esc(multi?(v||[]).join("\n"):v)}</textarea></label>`;
 }).join("");
 return `<details class="agent-extra-edit"><summary>编辑完整选题卡</summary><div class="agent-card-fields">${inputs}</div></details>`;
}
function editedFields(row){
 const changes={};
 for(const el of document.querySelectorAll("#prod-panel [data-agent-field]")){
   const key=el.dataset.agentField,old=row[key];
   let v;
   if(el.tagName==="FIELDSET")v=[...el.querySelectorAll(":checked")].map(x=>x.value);
   else if(arrays.has(key))v=el.value.split(/\r?\n/u).map(x=>x.trim()).filter(Boolean);
   else if(key==="recommended_duration")v=Number(el.value);
   else v=el.value.trim();
   if(Array.isArray(v)&&Array.isArray(old)&&v.length===old.length&&v.every(x=>old.includes(x)))continue;
   if(JSON.stringify(v)!==JSON.stringify(old??(Array.isArray(v)?[]:"")))changes[key]=v;
 }
 return changes;
}
function generator(s){
 const all=s.directions||directions,available=s.available_directions||[];
 return `<fieldset id="agent-generator"><legend>生成原创选题</legend><label>本次选题数量<select id="agent-count">${[3,4,5].map(n=>`<option ${n===4?"selected":""}>${n}</option>`).join("")}</select></label>
   <details><summary>优先创作方向</summary><div class="agent-direction-choices">${all.map(d=>`<label class="check"><input type="checkbox" value="${esc(d)}" ${available.includes(d)?"":"disabled"}>${esc(d)}${available.includes(d)?"":"（资料不足）"}</label>`).join("")}</div></details>
   <button type="button" class="primary" data-prod-action="generate_topics">生成差异化选题</button></fieldset>`;
}
function genArgs(){const box=$("#agent-generator");return box?{count:Number($("#agent-count").value),directions:[...box.querySelectorAll("input:checked")].map(el=>el.value)}:{};}

return {renderSkillMarkdown,show,clear,selectTab,editing,stateInputs,composition,fieldEditor,editedFields,generator,genArgs};
})();
