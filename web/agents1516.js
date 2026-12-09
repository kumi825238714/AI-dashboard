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
const structState={tab:"candidates",platform:"",q:"",page:1};
const reportViews={
 frameAnalysis:{keys:["cover","visual_frequency","visual_contrast","people","emotion"]},
 scriptAnalysis:{keys:["opening","knowledge","narrative","ending","interaction","acquisition","follow"]},
 styleReference:{keys:["cover","visual_contrast"]},
 structureTemplates:{section:"templates"},structureReference:{section:"adaptation"}
};
function selectTab(page,tab){
 if(!tab)return;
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
 return [linkTo(item.url,item.title||item.external_id)+(window.ReferenceShelves?.button(reportList?{report_id:item.id,title:item.title}:{...item,carrier_type:"video"})||""),label(platformLabels[item.platform]||item.platform),performanceText(item.performance),
   at(item.observed_at),reportId?button("查看报告","report",reportId,"link"):"—",
   ...(reportList?[numeric(item.version),at(item.created_at)]:canWrite()?[button(reportId?"按当前证据拆解":"创建拆解报告","analyze",item.content_id)]:[])];
}
async function structurePage(){
 const s=structState, reportList=s.tab==="reports";
 const endpoint="structures/"+(reportList?"reports":"candidates")+"?"+urlParams({page:s.page,q:s.q,platform:s.platform});
 const list=await api(endpoint);
 s.page=list.page;
 const selector=`<label>平台<select name="platform">${select({"":"全部平台",douyin:"抖音",xiaohongshu:"小红书",bilibili:"哔哩哔哩"},s.platform)}</select></label>`;
 return intro(Dashboard14.menuTitle("videoStructures","爆款视频结构拆解 Agent"))+buildTabs({candidates:"高表现候选",reports:"结构库"},s.tab)+filters(s,selector)+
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
 return `<div class="agent-report"><h3>${label(report.title)}</h3>${window.ReferenceShelves?.button({report_id:report.id,title:report.title})||""}<p>${linkTo(report.url,"作品原文")} · ${label(platformLabels[report.platform]||report.platform)} · 报告 v${numeric(report.version)} · ${at(report.created_at)}</p>
    <p>${performanceText(report.performance)}</p><h4>已取得的分析范围</h4>${chips(scope.levels)}
    ${scope.missing?.length?`<details><summary>范围限制（${scope.missing.length} 项）</summary>${optionalList(scope.missing,"",msg=>esc(msg))}</details>`:""}
    <h4>${keys?esc(Dashboard14.menuTitle("videoStructures","结构维度")):"结构维度"}</h4>${table(["维度","可核实观察","判断与限制","出处"],dimensions.map(d=>[label(d.label),label(summaryText(d.value),"未取得"),label(d.reason),evidenceRows(refs,d.evidence_ids)]),"暂无维度记录")}
    <h4 id="agent-templates">七类结构模板</h4>${table(["模板","匹配","依据"],(report.templates||[]).map(t=>[label(t.label),t.matched===true?"已匹配":t.matched===false?"未匹配":"证据不足",label(t.reason)+"<div>"+evidenceRows(refs,t.evidence_ids)+"</div>"+(t.structure?.length?`<details><summary>已观测到的结构</summary><ol>${t.structure.map(x=>`<li>${esc(x)}</li>`).join("")}</ol></details>`:"")]),"暂无模板判断")}
    <h4 id="agent-adaptation">原创改编</h4>${adaptation}<h4>来源证据</h4>${evidence}<p class="minor">算法版本 ${label(report.algorithm_version)} · 快照 ${label(report.snapshot_id)} · 观测 ${at(report.observed_at)}</p>${report.task_id?btn("查看任务日志","task",report.task_id,"link"):""}</div>`;
}
async function openReport(id){
 const seq=++reportEpoch;
 modal("短视频结构报告",blank("正在读取报告…"));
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
 if(root.dataset.agentView!==page||!root.querySelector(".agent-tabs"))root.innerHTML=blank("正在读取内容生产数据…");
 root.dataset.agentView=page;
 try{const content=await (page==="topicAgent"?topicPage():structurePage());if(seq===epoch&&S.page===page){root.innerHTML=content;await window.ReferenceShelves?.render(root,location.hash.slice(1));}}
 catch(e){if(seq===epoch&&S.page===page)root.innerHTML=blank("读取失败："+e.message)+button("重新读取","reload");}
}
function clear(){epoch++;reportEpoch++;Object.assign(topicState,{tab:"candidates",pool:"eligible",q:"",page:1,courses:[],batch:""});Object.assign(structState,{tab:"candidates",q:"",platform:"",page:1});}
const pageState=()=>S.page==="topicAgent"?topicState:structState;
function editing(){if(activeWrites.size)return true;const f=$("#agent-filters");if(!f)return false;const s=pageState();return [...new FormData(f)].some(([k,v])=>String(v)!==String(s[k]??""));}
async function action(a,id){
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
 const key=["priority","analyze"].includes(b.dataset.agentAction)?b.dataset.agentAction+":"+b.dataset.id:null;
 if(key&&activeWrites.has(key))return;
 if(key)activeWrites.add(key);
 if(b.tagName==="BUTTON")b.disabled=true;
 Promise.resolve(action(b.dataset.agentAction,b.dataset.id)).catch(err=>toast(err.message)).finally(()=>{if(key)activeWrites.delete(key);if(b.tagName==="BUTTON")b.disabled=false;});
});
document.addEventListener("submit",e=>{if(e.target.id!=="agent-filters")return;e.preventDefault();const s=pageState();Object.assign(s,Object.fromEntries(new FormData(e.target)));s.page=1;show(S.page);});
document.addEventListener("production14-saved",()=>{if(S.page==="topicAgent")show("topicAgent");});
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

return {show,clear,selectTab,editing,stateInputs,composition,fieldEditor,editedFields,generator,genArgs};
})();
