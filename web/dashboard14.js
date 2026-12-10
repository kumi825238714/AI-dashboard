(function dashboard14(){
"use strict";
// Route identities and page titles stay independent of the compact sidebar.
const titles={overview:"数据总览",all:"全网",education:"AI教培",ai_all:"AI全网",models:"AI 模型动态",tools:"AI 工具热点",
  rising:"飙升榜",potential:"潜力爆款",low_followers:"低粉爆款",cross:"跨平台趋势",competitors:"同行监控",demand:"用户需求",courses:"课程机会",
  topicAgent:"热点转原创选题 Agent",videoStructures:"爆款视频结构拆解 Agent",topics:"原创选题",scripts:"短视频脚本库",
  seedance:"Seedance 工作台",production:"视频生产管理",retrospective:"内容复盘",tasks:"Agent 运行中心"};
const shortcuts=new Map([
    ["tokenUsage","Token 消耗","tasks","按任务"],["aiSpend","AI 使用成本","tasks","按任务"],
    ["videoCost","视频生成成本","localOps"],["adCost","投流成本","localOps"],["roi","投入产出分析","localOps"],
    ["centerAll","全网","all"],["centerAIAll","AI全网","ai_all"],["centerAI","AI教培","education"],
    ["industries","其他行业分类","localOps"],["videoDetails","热点视频详情","content"],
    ["videoSearch","智能寻找视频","referenceSearch"],
    ["manualLibrary","手动保存库","localOps"],
    ["motion","动效分析","localOps"],["lighting","光影分析","localOps"],["frameAnalysis","画面分析","videoStructures","结构库","reports"],
    ["scriptAnalysis","脚本分析","videoStructures","结构库","reports"],["voiceAnalysis","配音分析","localOps"],["musicAnalysis","热门音乐分析","localOps"],
    ["structureTemplates","爆款结构模板","localOps"],
    ["originalScripts","原创脚本","localOps"],["scriptHistory","历史脚本","localOps"],["scriptFavorites","优质脚本收藏","localOps"],
    ["hotspotReference","热点参考","topicAgent","","candidates"],["motionRef","动效参考","localOps"],
    ["structureReference","视频结构参考","videoStructures","结构库","reports"],
    ["styleReference","视觉风格参考","videoStructures","封面与反差","reports"],["fusion","AI 融合创作","localOps"],
    ["videoGeneration","AI 视频生成","seedance","仅提示词"],["editPlan","剪映制作方案","localOps"],["shootPlan","真人拍摄方案","localOps"],["takes","音频与配音管理","localOps"],
    ["ownAccounts","账号数据监测","localOps"],["videoMetrics","视频数据分析","retrospective","发布表现"],["accountForecast","AI 趋势预测","localOps"],["review","内容复盘","retrospective"],
    ["adPotential","投流潜力分析","localOps"],["adBudget","投流预算预测","localOps"],["adStrategy","投流策略生成","localOps"],["adExecution","投流执行","localOps"],["adReview","投流效果复盘","localOps"]
].map(([id,label,target,,tab])=>[id,{label,target,tab}]));
shortcuts.set("scripts",{label:"短视频脚本库",target:"localOps"});
shortcuts.set("retrospective",{label:"内容复盘",target:"localOps"});
const overviewItem=["overview","数据总览",[
  ["overview","数据总览"],["rising","飙升榜"],["potential","潜力爆款"],["low_followers","低粉爆款"],["cross","跨平台趋势"],
  ["models","AI 模型动态"],["tools","AI 工具热点"],["demand","用户需求"],["courses","课程机会"]]];
const sections=[
  ["热点与同行情报",[
    ["centerAI","各平台热点榜",[["centerAI","AI教培"],["centerAIAll","AI全网"],["centerAll","全网"],["videoDetails","热点视频详情"]]],
    ["competitors","同行账号监控"],
    ["news","行业与官方资讯",[["news","官方与行业资讯"],["industries","其他行业分类"]]]]],
  ["视频搜索与拆解",[
    ["videoSearch","智能寻找参考视频"],
    ["videoStructures","爆款结构拆解库",[["videoStructures","结构拆解报告"],["motion","动效实测"],["lighting","光影实测"],
      ["voiceAnalysis","配音分析"],["musicAnalysis","热门音乐分析"],["frameAnalysis","画面分析",true],["scriptAnalysis","脚本分析",true]]]]],
  ["短视频脚本库",[
    ["scripts","脚本与结构母版",[["scripts","全部脚本"],["structureTemplates","爆款结构模板"],["originalScripts","原创脚本"],["scriptHistory","历史脚本"]]],
    ["scriptFavorites","优质脚本收藏"]]],
  ["热点转原创",[
    ["manualLibrary","手动保存库"],
    ["fusion","原创视频项目工作区"],
    ["topicAgent","热点选题与公司课程",[["topicAgent","热点选题与公司课程"],["topics","原创选题记录"]]],
    ["hotspotReference","四维参考素材池",[["hotspotReference","热点参考"],["structureReference","视频结构参考"],["motionRef","动效参考"],["styleReference","视觉风格参考"]]]]],
  ["视频生产交付",[
    ["seedance","Seedance 导演工作台",[["seedance","Seedance 工作台"],["production","生产排期管理"]]],
    ["editPlan","剪映与真人拍摄方案",[["editPlan","剪映制作方案"],["shootPlan","真人拍摄方案"]]],
    ["takes","配音与音频管理"]]],
  ["账号复盘与投流",[
    ["ownAccounts","自有账号与趋势预测",[["ownAccounts","账号数据监测"],["accountForecast","AI 趋势预测"]]],
    ["retrospective","发布表现与内容复盘"],
    ["adPotential","智能投流与经营 ROI",[["adPotential","投流潜力"],["adBudget","预算预测"],["adStrategy","策略生成"],["adExecution","投流执行"],
      ["adReview","效果复盘"],["videoCost","视频成本"],["adCost","投流成本"],["roi","投入产出 ROI"]]]]]
];
const adminSection=["后台与采集配置",[
  ["tasks","任务与算力账单",[["tasks","任务调度审批"],["tokenUsage","Token 消耗"],["aiSpend","AI 使用成本"],["collectionOverview","采集状态与每日行动"]]],
  ["keywords","关键词与采集设置",[["keywords","关键词中心"],["settings","调度与预算设置"]]],
  ["governance","数据治理与评分评估",[["governance","数据治理"],["hotspots","教培热点盲标"],["valueScores","热点价值评分"],["content","平台原始记录"]]]]];
const navItems=[overviewItem,...sections.flatMap(([,items])=>items),...adminSection[1]];
const aliases={home:"overview",education:"centerAI",ai_all:"centerAIAll",all:"centerAll",videoGeneration:"seedance",review:"retrospective",videoMetrics:"retrospective"};
const owners=new Map(navItems.flatMap(item=>(item[2]||[item]).map(([id])=>[id,item])));
for(const [id,target] of Object.entries(aliases))owners.set(id,owners.get(target));
const videoDescriptions={all:"所有行业的热点视频",ai_all:"AI 技术、产品、应用与教学视频",education:"AI 课程、教程与培训视频"};
const videoViews=new Set(Object.keys(videoDescriptions));
const agentPages=new Set(["topicAgent","videoStructures"]);
const productionPages=new Set(["topics","scripts","seedance","production","retrospective"]);
const intelligencePages=new Set(Object.keys(titles).filter(id=>!agentPages.has(id)&&!productionPages.has(id)&&!["competitors","tasks"].includes(id)));
const legacy=new Set(["collectionOverview","content","keywords","settings","news","governance","hotspots","valueScores"]);
const platformNames={douyin:"抖音",bilibili:"哔哩哔哩",xiaohongshu:"小红书",weibo:"微博",webintel:"行业资讯"};
const categories={A:"A · 直接教培",B:"B · 模型与工具",C:"C · 技术与行业",D:"D · 教学关联",E:"E · 仅监控"};
const periods={all:"所有时间",today:"今日", "1d":"近 24 小时","7d":"近 7 天","30d":"近 30 天"};
const qualities={fresh:"新鲜",stale:"待更新",partial:"部分可用",failed:"失败"};
const sortNames={score:"综合分",growth:"增长百分位",relevance:"教培相关度",demand:"学习需求",newest:"最近观测",confidence:"置信度"};
const videoSortNames={heat:"综合热度",likes:"点赞量",shares:"转发量",comments:"评论量",favorites:"收藏量",growth:"热度增长"};
const batchNames={douyin_hot_top20:"抖音热榜前20",kw_ai_top20:"AI 关键词前20",kw_ai_edu_top20:"AI教培 关键词前20"};
const metricNames={views:"播放",likes:"点赞",favorites:"收藏",shares:"分享",comments:"评论",coins:"投币",danmaku:"弹幕",followers:"粉丝",reposts:"转发"};
const defaultFilters={platform:"",window:"all",q:"",category:"",lifecycle:"",min_score:"",quality:"",sort:"score",content_type:"",search_batch:""};
const preferredSort={all:"heat",ai_all:"heat",rising:"growth",education:"heat",demand:"demand"};
const state={filters:{...defaultFilters},page:1,view:"",active:"",tab:"detail",data:null,detail:null,presets:[],epoch:0,detailEpoch:0,drawerWindow:"7d"};
let chartObserver;
const root=()=>document.getElementById("workspace");
const html=x=>String(x??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const num=x=>Number.isFinite(x)?x.toLocaleString("zh-CN",{maximumFractionDigits:2}):"—";
const clockTime=x=>Number.isFinite(x)?when(x):"—";
const txt=(x,fallback="—")=>typeof x==="string"&&x.trim()?html(x):fallback;
const metricName=k=>metricNames[k]||k||"指标";
const plainList=v=>Array.isArray(v)?v.map(x=>typeof x==="string"?x:x?.question||x?.text).filter(Boolean):typeof v==="string"&&v?[v]:[];
const listText=x=>plainList(x).map(html).join("、")||"—";
const info=(s,cls="")=>`<p class="ops-empty ${cls}">${html(s)}</p>`;
const tag=(s,cls="")=>`<span class="ops-tag ${cls}">${html(s)}</span>`;
const button=(label,act,arg="",cls="")=>`<button type="button" class="${cls}" data-ops="${act}" data-id="${html(arg)}">${html(label)}</button>`;
function safeLink(url,title){
  try{const u=new URL(url);if(!["https:","http:"].includes(u.protocol)||u.username||u.password)return "—";
    return `<a href="${html(u.href)}" target="_blank" rel="noopener noreferrer">${html(title)}</a>`;
  }catch{return "—";}
}
function params(obj){const query=new URLSearchParams();for(const [k,v] of Object.entries(obj))if(v!==""&&v!=null)query.set(k,String(v));return query.toString();}
function menuKey(page,id=location.hash.slice(1)){
  return owners.has(id)&&(route(id)===page||(["scripts","retrospective"].includes(page)&&window.LocalOps?.legacy(id)))?id:page;
}
function menuTitle(page,fallback){return shortcuts.get(menuKey(page))?.label||fallback;}
function ownerKey(id){return (owners.get(id)||overviewItem)[0];}
function route(id){if(shortcuts.has(id))return shortcuts.get(id).target;if(!id||id==="home")return "overview";return Object.hasOwn(titles,id)||legacy.has(id)?id:"overview";}
function handles(id){return id==="news"||id==="referenceSearch"||id==="localOps"||agentPages.has(id)||intelligencePages.has(id)||productionPages.has(id)||id==="collectionOverview";}
function isCurrent(epoch){return epoch===state.epoch&&S.page===state.view&&!$("#layout").hidden;}
function theme(){
  const current=document.documentElement.dataset.theme||"light";
  const control=document.getElementById("ops-theme");control.hidden=false;
  control.textContent=current==="dark"?"浅色模式":"深色模式";
  control.setAttribute("aria-label",current==="dark"?"切换到浅色模式":"切换到深色模式");
}
function setup(){
  let mode;try{mode=localStorage.getItem("edu-dashboard-theme");}catch{}
  document.documentElement.dataset.theme=["light","dark"].includes(mode)?mode:"light";theme();
  $("#ops-theme").onclick=()=>{
    const next=document.documentElement.dataset.theme==="dark"?"light":"dark";
    document.documentElement.dataset.theme=next;
    try{localStorage.setItem("edu-dashboard-theme",next);}catch{}
    theme();
    const chart=$("#ops-trend-chart");if(chart&&state.data?.trend)plotTrend(chart,state.data.trend);
  };
  $("#ops-menu").onclick=()=>toggleRail(!document.body.classList.contains("rail-open"));
  $("#nav").addEventListener("click",e=>{if(e.target.closest("a[href]"))toggleRail(false);});
  document.addEventListener("keydown",e=>{
    if(e.key==="Escape"&&document.body.classList.contains("rail-open")&&!$("#modal").open){
      toggleRail(false);$("#ops-menu").focus();
    }
  });
}
function toggleRail(open){
  document.body.classList.toggle("rail-open",open);
  $("#ops-menu").setAttribute("aria-expanded",String(open));
}
function navItem([id,label]){
  return `<a class="navbtn" href="#${html(id)}"><span class="ops-nav-text">${html(label)}</span></a>`;
}
function navGroup([name,items],index){
  const badge=index<sections.length?`<span class="ops-nav-number">${String(index+1).padStart(2,"0")}</span>`:
    '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 7h4m4 0h10M3 17h10m4 0h4 M7 5h4v4H7z M13 15h4v4h-4z"/></svg>';
  const divider=index===0?" ops-nav-start":index===sections.length?" ops-nav-tail":"";
  return `<details class="ops-nav-group${divider}"><summary>${badge}<span class="ops-nav-label">${html(name)}</span></summary>
    <div class="ops-nav-children">${items.map(navItem).join("")}</div></details>`;
}
function navigation(page){
  const nav=$("#nav"),key=menuKey(page);
  $("#ops-menu").hidden=false;
  if(!nav.firstElementChild){
    nav.innerHTML=navItem(overviewItem)+[...sections,adminSection].map(navGroup).join("");
  }
  if(nav.dataset.active===key){
    const currentGroup=nav.querySelector('[aria-current="page"]')?.closest("details");
    if(currentGroup)currentGroup.open=true;
    return;
  }
  chartObserver?.disconnect();
  const previous=nav.querySelector('[aria-current="page"]');
  previous?.removeAttribute("aria-current");
  previous?.closest("details")?.classList.remove("is-current");
  const item=owners.get(key)||overviewItem;
  const active=nav.querySelector(`a[href="#${item[0]}"]`),group=active.closest("details");
  active.setAttribute("aria-current","page");
  group?.classList.add("is-current");
  if(group)group.open=true;
  nav.querySelector(".ops-nav-tail").open=group===nav.querySelector(".ops-nav-tail");
  const tabs=$("#ops-subviews"),selected=aliases[key]||key;
  tabs.setAttribute("aria-label",item[1]+"子视图");
  tabs.innerHTML=(item[2]||[item]).filter(([id,,context])=>!context||id===selected).map(([id,label])=>
    `<a href="#${html(id)}"${id===selected?' aria-current="page"':""}>${html(label)}</a>`).join("");
  nav.dataset.active=key;
  toggleRail(false);
  if(agentPages.has(page))window.Agents1516?.selectTab?.(page,shortcuts.get(key)?.tab);
  // Keep deep links visible inside the rail without moving the page.
  const rail=nav.parentElement,rect=active.getBoundingClientRect(),bounds=rail.getBoundingClientRect();
  if(rect.bottom>bounds.bottom)rail.scrollTop+=rect.bottom-bounds.bottom+8;
  else if(rect.top<bounds.top)rail.scrollTop+=rect.top-bounds.top-8;
}
function optionTags(keys,labels,selected,all){
  return (all!=null?`<option value="">${html(all)}</option>`:"")+keys.map(key=>`<option value="${html(key)}" ${String(selected)===String(key)?"selected":""}>${html(labels[key]||key)}</option>`).join("");
}
function filterForm(data){
  const f=state.filters,o=data.options||{};
  const field=(label,key,values,map,all)=>`<label>${label}<select name="${key}">${optionTags(values,map,f[key],all)}</select></label>`;
  const saved=state.presets.length?`<label class="ops-inline-label">已存筛选<select name="preset"><option value="">选择方案</option>${state.presets.map(x=>`<option value="${html(x.id)}">${html(x.name)}</option>`).join("")}</select></label>`:"";
  return `<form class="ops-filter-box" id="ops-filters"><div class="ops-filter-head"><h2>筛选条件</h2><div class="ops-actions">${saved}${canWrite()?button("保存筛选","preset-save"):""}${button("重置","reset")}${button("导出结果","export")}</div></div><div class="ops-fields">
  ${field("平台","platform",o.platforms||Object.keys(platformNames),platformNames,"全部平台")}${field("时间窗口","window",o.windows||Object.keys(periods),periods,null)}
  <label>关键词<input name="q" type="search" maxlength="200" value="${html(f.q)}" placeholder="标题或关键词"></label>
  ${field("教培分类","category",o.categories||Object.keys(categories),categories,"全部分类")}${field("生命周期","lifecycle",o.lifecycles||[],{},"全部阶段")}
  <label>最低综合分<input name="min_score" type="number" min="0" max="100" step="any" value="${html(f.min_score)}" placeholder="0–100"></label>
  ${field("数据质量","quality",o.qualities||Object.keys(qualities),qualities,"全部质量")}<button type="submit" class="primary">应用筛选</button></div></form>`;
}
function kpis(data){
  const k=data.kpis||{};
  const items=[["今日热点",k.today],["今日教培热点",k.today_education],["高价值选题",k.high_value],["用户需求",k.demand],["潜力爆款",k.potential],["待制作脚本",k.pending_scripts],["待审核内容",k.pending_reviews],["已生成提示词",k.generated_prompts]];
  return `<div class="ops-stats">${items.map(([label,count])=>`<div><span>${label}</span><strong>${num(count)}</strong></div>`).join("")}</div>`;
}
function section(title,body,action=""){return `<section class="ops-panel"><div class="ops-panel-head"><h2>${html(title)}</h2>${action}</div>${body}</section>`;}
function trendChart(data){
  const pts=(data.trend||[]).filter(p=>Number.isFinite(p.count));
  const maxCount=Math.max(1,...pts.map(p=>p.count));
  const bars=pts.length?`<canvas id="ops-trend-chart" role="img" aria-label="各日首次发现的热点数量"></canvas><details class="ops-trend-data"><summary>查看逐日数量</summary><div class="ops-trend" role="group" aria-label="按首次发现日统计的事件数">${pts.map(p=>`<label title="${html(p.date)} · ${num(p.count)} 个事件"><span>${html(p.date)}</span><meter min="0" max="${maxCount}" value="${p.count}"></meter><b>${num(p.count)}</b></label>`).join("")}</div></details>`:info("当前筛选尚无可核验的首次发现记录。");
  const platforms=data.distribution?.platform||[];
  const maxPlatform=Math.max(1,...platforms.map(p=>p.count));
  const dist=platforms.length?`<div class="ops-distribution">${platforms.map(({label,count})=>`<div><span>${html(platformNames[label]||label)}</span><meter aria-label="平台事件数" min="0" max="${maxPlatform}" value="${count}"></meter><strong>${num(count)}</strong></div>`).join("")}</div>`:info("当前筛选尚无平台分布。");
  return `<div class="ops-analytics">${section("热点新增趋势",bars)}${section("平台分布",dist)}</div>`;
}
function plotTrend(canvas,trend){
  const points=trend.filter(p=>Number.isFinite(p.count)&&Number.isFinite(Date.parse(p.date+"T00:00:00Z")));
  if(!points.length)return;
  const width=Math.max(100,canvas.clientWidth),height=132,scale=Math.min(2,devicePixelRatio||1);
  canvas.width=Math.round(width*scale);canvas.height=Math.round(height*scale);
  const ctx=canvas.getContext("2d"),style=getComputedStyle(canvas);
  if(!ctx)return;
  ctx.scale(scale,scale);
  const left=34,right=14,top=14,bottom=23,w=width-left-right,h=height-top-bottom;
  const dates=points.map(p=>Date.parse(p.date+"T00:00:00Z"));
  const from=dates[0],to=dates[dates.length-1],max=Math.max(1,...points.map(p=>p.count));
  const x=i=>to===from?left+w/2:left+w*(dates[i]-from)/(to-from);
  const y=n=>top+h*(1-n/max);
  const color=variable=>style.getPropertyValue(variable).trim();
  ctx.font='10px system-ui, sans-serif';ctx.fillStyle=color("--muted");
  ctx.textAlign="right";ctx.strokeStyle=color("--ops-line");ctx.lineWidth=1;
  for(const tick of new Set([0,Math.round(max/2),max])){
    ctx.beginPath();ctx.moveTo(left,y(tick));ctx.lineTo(width-right,y(tick));ctx.stroke();ctx.fillText(String(tick),left-6,y(tick)+3);
  }
  ctx.beginPath();ctx.moveTo(x(0),y(0));points.forEach((p,i)=>ctx.lineTo(x(i),y(p.count)));ctx.lineTo(x(points.length-1),y(0));ctx.closePath();ctx.fillStyle=color("--ops-accent-bg");ctx.fill();
  ctx.beginPath();points.forEach((p,i)=>i===0?ctx.moveTo(x(i),y(p.count)):ctx.lineTo(x(i),y(p.count)));
  ctx.strokeStyle=color("--ops-accent");ctx.lineWidth=2;ctx.stroke();
  if(points.length<40){ctx.fillStyle=color("--ops-accent");points.forEach((p,i)=>{ctx.beginPath();ctx.arc(x(i),y(p.count),2.5,0,Math.PI*2);ctx.fill();});}
  ctx.fillStyle=color("--muted");ctx.textAlign=points.length>1?"left":"center";ctx.fillText(points[0].date,x(0),height-5);
  if(points.length>1){ctx.textAlign="right";ctx.fillText(points[points.length-1].date,x(points.length-1),height-5);}
}

function scoreTag(value){return Number.isFinite(value)?`<b class="ops-score">${num(value)}</b>`:"—";}
function rowHTML(row,index){
  const title=button(row.title||(row.videos?.length?"视频标题暂无数据":row.id),"detail",row.video_id||row.id,"ops-row-title");
  const platforms=[...new Set(row.platforms||[])];
  const sources=platforms.length?platforms.length+" 个平台 · "+platforms.map(p=>platformNames[p]||p).join(" · "):"平台待核实";
  const rank=(state.data.page-1)*(state.data.page_size||25)+index+1;
  const marks=[row.favorite?"已收藏":null,row.note?"有备注":null].filter(Boolean).join(" · ");
  if(videoViews.has(state.view)){
    const videos=(row.videos||[]).map(video=>videoCard(video,{heading:row.title})+(window.ReferenceShelves?.button({...video,carrier_type:"video"})||"")).join("");
    const r=row.ranking,partial=r&&["heat","growth"].includes(r.sort)&&r.fields.length<4;
    const value=r?`${videoSortNames[r.sort]} ${scoreTag(r.value)}${r.sort==="growth"?" / 小时":""}${partial?"（部分指标）":""}`:"";
    return `<tr data-event="${html(row.id)}" data-work="${html(row.video_id||row.id)}"><td class="ops-rank-number">${r?.rank??rank}</td><td>
      <div class="hot-heading">${title}<span>${value}</span></div>
      ${videos}
      <details class="hot-event-info"><summary>${html(sources)}${marks?" · "+html(marks):""} ${quality(row.quality)}</summary>
        ${r?.sort==="growth"?`<div>${clockTime(r.start_at)} 至 ${clockTime(row.last_seen)} · ${r.fields.map(metricName).join("、")}共增加 ${num(r.change)}</div>`:""}
        <div>生命周期 ${txt(row.lifecycle)} · 选题综合分 ${num(row.total_score)}</div>
        <div>增长百分位 ${num(row.growth_percentile)} · 教培相关度 ${num(row.relevance)} · 学习需求 ${num(row.demand)} · 置信度 ${num(row.confidence)}</div>
        <div>制作状态 ${txt(row.production_state)} · 负责人 ${txt(row.owner)} · 风险 ${listText(row.risks)}</div>
        <div>首次发现 ${clockTime(row.first_seen)} · 最近观测 ${clockTime(row.last_seen)}</div>
      </details></td></tr>`;
  }
  return `<tr data-event="${html(row.id)}" ${state.active===row.id?'aria-selected="true"':""}><td class="ops-rank-number">${rank}</td><td>${title}<small>${html(sources)}${marks?" · "+html(marks):""}</small>${window.ReferenceShelves?.button({event_id:row.id,title:row.title})||""}</td><td>${scoreTag(row.total_score)}</td><td>${num(row.growth_percentile)}</td><td>${num(row.relevance)}</td><td>${num(row.demand)}</td><td>${txt(row.lifecycle)}</td><td>${quality(row.quality)}</td><td>${num(row.confidence)}</td><td>${txt(row.production_state)}</td><td>${txt(row.owner)}</td><td>${clockTime(row.first_seen)}</td><td>${clockTime(row.last_seen)}</td><td>${listText(row.risks)}</td></tr>`;
}
function quality(q){return q?tag(qualities[q]||q,["fresh","partial","stale","failed"].includes(q)?"ops-"+q:""):"—";}
function ranking(data){
  const rows=data.items||[];
  if(videoViews.has(state.view)){
    const names=Object.fromEntries(Object.entries(videoSortNames).map(([k,n])=>[k,n+"前20"]));
    const sort=`<label class="ops-inline-label">排序<select id="ops-sort">${optionTags(data.options.sorts,names,data.sort,null)}</select></label>`;
    const rule=data.sort==="growth"?"按最近两次可比快照的每小时新增互动量排名。仅统计两次都有数据的指标。":
      data.sort==="heat"?"综合热度为已提供的点赞、转发、评论和收藏数之和。":"按最近一次观测的"+videoSortNames[data.sort]+"从高到低排名。";
    const jumps=data.boards.map(b=>`<button data-ops="board" data-id="${html(b.platform)}">${html(platformNames[b.platform])} <b>${b.count} / ${b.limit}</b></button>`).join("");
    const boards=data.boards.map(b=>{
      const videos=rows.filter(r=>r.ranking.platform===b.platform);
      const empty=b.candidates?(data.sort==="growth"?"暂无两次可比的互动快照":"暂无可排名的"+videoSortNames[data.sort]+"数据"):"没有符合当前条件的视频";
      return `<section data-board="${html(b.platform)}"><div class="hot-board-heading"><strong>${html(platformNames[b.platform])}</strong><span>${b.candidates} 条候选 · ${b.eligible} 条可排名 · 展示 ${b.count} 条</span></div>
       ${videos.length?`<table aria-label="${html(platformNames[b.platform]+names[data.sort])}" class="ops-rank"><tbody>${videos.map(rowHTML).join("")}</tbody></table>`:info(empty)}</section>`;
    }).join("");
    return section(titles[state.view]+" · 各平台前20",`<div class="hot-board-guide"><div class="ops-actions">${jumps}</div>
      <p>${rule}各平台在已采集的视频中单独排名，数据不足时按实显示。</p></div>
      <div class="tablewrap ops-scroller hot-list" data-ranking="${html(data.sort)}">${boards}</div>`,sort);
  }
  const sort=`<label class="ops-inline-label">排序<select id="ops-sort">${optionTags(data.options?.sorts||Object.keys(sortNames),sortNames,state.filters.sort,null)}</select></label>`;
  const cols=["排名","热点 / 平台","综合分","增长百分位","教培相关度","学习需求","生命周期","质量","置信度","制作状态","负责人","首次发现","最近观测","风险"];
  const body=rows.length?`<div class="tablewrap ops-scroller"><table class="ops-rank"><thead><tr>${cols.map(c=>`<th scope="col">${c}</th>`).join("")}</tr></thead><tbody>${rows.map(rowHTML).join("")}</tbody></table></div>`:info("当前条件下没有热点。可以调整筛选或等待下一次成功采集。");
  const pager=`<div class="ops-pages"><span>${num(data.total)} 条 · 第 ${num(data.page)} / ${num(Math.max(1,data.pages||0))} 页</span><button data-ops="prev" ${data.page<=1?"disabled":""}>上一页</button><button data-ops="next" ${data.page>=data.pages||!data.total?"disabled":""}>下一页</button></div>`;
  return section(state.view==="overview"?"热点主榜":titles[state.view],body+pager,sort);
}
function actionHelp(card){
  const note=[card.action,card.teaching_angle].filter(Boolean);
  return note.length?note.map(s=>`<p>${html(s)}</p>`).join(""):info("尚无带依据的推荐动作。");
}
function sourceDetail(source){
  const verified=state.detail?.meta||{};
  const isVerified=verified.verified_content_id===source.content_id && verified.verified_snapshot_id===source.snapshot_id && verified.verified_evidence_id===source.evidence_id;
  const canVerify=canWrite()&&source.content_id&&source.snapshot_id!=null&&source.evidence_id;
  const idx=(state.detail.sources||state.detail.card.sources||[]).indexOf(source);
  const video=state.detail.card.videos?.find(v=>v.content_id===source.content_id);
  const content=video?videoCard(video):safeLink(source.original_url||source.url,source.title||"打开原文");
  return `<article class="ops-source"><div>${content} ${quality(source.quality)}</div>
    <small>${txt(platformNames[source.platform]||source.platform)} · 观测 ${clockTime(source.observed_at)}</small><small>上次成功 ${clockTime(source.last_success_at)}</small>
    <div class="ops-actions">${window.ReferenceShelves?.button(source)||""}${source.evidence_id?btn("查看采集证据","evidence",source.evidence_id,"link"):""}${isVerified?tag("已核验","ops-fresh"):canVerify?button("核验这次观测","verify",String(idx),"link"):""}</div></article>`;
}
function scoreEvidence(refs){
 if(!Array.isArray(refs)||!refs.length)return '<span class="minor">暂无可核实的分项证据</span>';
 return `<details class="ops-score-evidence"><summary>查看证据（${refs.length}）</summary>${refs.map(ref=>{
   const original=safeLink(ref.original_url||ref.url,"原始内容");
   const source=ref.source_url&&ref.source_url!==(ref.original_url||ref.url)?safeLink(ref.source_url,"采集来源"):null;
   const inspect=ref.evidence_id?btn("查看采集证据","evidence",ref.evidence_id,"link"):null;
   const links=[original,source,inspect].filter(v=>v&&v!=="—").join(" · ");
   const metadata=[platformNames[ref.platform]||ref.platform,ref.field?("字段 "+ref.field):null,
     ref.snapshot_id!=null?("快照 "+ref.snapshot_id):null,Number.isFinite(ref.observed_at)?clockTime(ref.observed_at):null];
   if(ref.metric)metadata.push(metricName(ref.metric)+(Number.isFinite(ref.raw_value)?" "+num(ref.raw_value):""));
   if(Number.isFinite(ref.sample_size))metadata.push(num(ref.sample_size)+" 个样本");
   return `<div class="ops-score-proof"><small>${metadata.filter(Boolean).map(html).join(" · ")||"来源记录"}</small>${ref.quote||ref.question?`<blockquote>${html(ref.quote||ref.question)}</blockquote>`:""}${links?`<div>${links}</div>`:""}</div>`;
 }).join("")}</details>`;
}
function detailScores(score){
 if(!score)return info("该事件尚无匹配当前版本的评分。");
 const weight=n=>Number.isFinite(n)?num(n)+"%":"—";
 const factors=Object.entries(score.factors||{}).map(([key,f])=>[html(valueFactorNames[key]||key),num(f.value),weight(f.weight),weight(f.effective_weight),txt(f.reason)+scoreEvidence(f.evidence)]);
 const indicators=Object.entries(score.indicators||{}).map(([key,v])=>[html(valueIndicatorNames[key]||key),num(v.value),txt(v.reason)+scoreEvidence(v.evidence)]);
 const provenance={preview:"实时预览，尚未保存为评分运行",recorded:"已保存的评分运行"}[score.mode]||"来源待核验";
 const missing=(score.missing||[]).map(k=>valueFactorNames[k]||k);
 return `<p>综合分 ${scoreTag(score.total_score)} · 置信度 ${num(score.confidence)}</p><dl class="ops-facts">
   <dt>评分来源</dt><dd>${html(provenance)}</dd><dt>计算时间</dt><dd>${clockTime(score.computed_at)}</dd>
   <dt>算法版本</dt><dd>${txt(score.algorithm_version)}</dd><dt>策略版本</dt><dd>${txt(score.policy_id)}</dd>
   <dt>热点版本</dt><dd>${txt(score.card_version)}</dd>${score.run_id?`<dt>运行 ID</dt><dd>${txt(score.run_id)}</dd>`:""}
   <dt>完整性</dt><dd>${txt(valueStatuses[score.status])}</dd><dt>缺失项</dt><dd>${score.missing?missing.map(html).join("、")||"无":"—"}</dd></dl>`+
   table(["评分项","分数","配置权重","有效权重","依据与证据"],factors,"暂无分项")+`<h4>独立指标</h4>`+
   table(["指标","分数","依据与证据"],indicators,"暂无独立指标")+`<h4>门禁依据</h4><p>${listText(score.gate_reasons)}</p>`;
}
function courseMatch(d){
 const signal=d.score?.factors?.acquisition;
 return `<h4>课程匹配</h4><p>暂无已登记、可核实的自有课程映射。</p>${signal?`<p>课程获客潜力 ${num(signal.value)} · ${txt(signal.reason)}</p>${scoreEvidence(signal.evidence)}`:""}`;
}
function observedTrend(d){
  const series=d.trend||[];
  const opts=optionTags(["1d","7d","30d","all"],periods,state.drawerWindow,null);
  const controls=`<label class="ops-inline-label">观察窗口<select id="ops-window">${opts}</select></label>`;
  return controls+(series.length?series.map(s=>`<article class="ops-source"><h4>${html(platformNames[s.platform]||s.platform)} · ${html(metricName(s.metric))}</h4><p>${safeLink(s.url,"查看原文")} · 平台内百分位 ${num(s.native_percentile)}（${num(s.native_sample_size)} 个样本） · 增长百分位 ${num(s.growth_percentile)}（${num(s.sample_size)} 个样本）</p>${table(["采集时间",metricName(s.metric),"依据"],s.points.map(p=>[clockTime(p.at),num(p.value),p.evidence_id?btn("采集证据","evidence",p.evidence_id,"link"):"—"]),"此窗口暂无观测")}</article>`).join(""):info("这个窗口没有可核对的指标快照。"));
}
function summaryTab(d){
  const c=d.card,m=d.meta||c,questions=d.real_questions||c.real_questions||[];
  return `<dl class="ops-facts"><dt>目标学习者</dt><dd>${listText(c.audience)}</dd><dt>可讲知识点</dt><dd>${listText(c.knowledge_points)}</dd>
    <dt>教培分类</dt><dd>${txt(categories[c.category]||c.category)}</dd><dt>分类依据</dt><dd>${txt(c.reason)}</dd><dt>生命周期</dt><dd>${txt(c.lifecycle)}</dd>
    <dt>首次发现</dt><dd>${clockTime(c.first_seen)}</dd><dt>最近观测</dt><dd>${clockTime(c.last_seen)}</dd>
    <dt>上次成功</dt><dd>${clockTime(c.last_success_at)}</dd><dt>风险</dt><dd>${listText(c.risks)}</dd></dl>
    <h4>事件摘要</h4><p>${txt(c.summary,"尚无可核实的摘要。")}</p><h4>推荐动作</h4>${actionHelp(c)}
    <h4>用户真实问题</h4>${questions.length?questions.map(q=>`<p>${html(q.question)} · ${safeLink(q.url||q.source_url,"查看来源")}</p>`).join(""):info("尚无可核实的公开提问。")}
    ${courseMatch(d)}<h4>制作进度</h4><p>${txt(c.production_state)} · 负责人 ${txt(c.owner)}</p><h4>运营备注</h4><p class="ops-note">${txt(m.note,"暂无备注")}</p>`;
}
function detailBody(){
  const d=state.detail,c=d?.card;
  if(!c)return info(state.active?"正在读取事件详情…":"选择热点以查看评分和证据。");
  const sources=d.sources||c.sources||[],m=d.meta||c;
  const tabs={detail:"概览",sources:"来源",trend:"历史趋势",score:"评分"};
  const body=state.tab==="sources"?(sources.length?sources.map(sourceDetail).join(""):info("暂无原始来源。")):state.tab==="trend"?observedTrend(d):state.tab==="score"?detailScores(d.score):summaryTab(d);
  return `<div class="ops-inspector"><div class="ops-tags">${quality(c.quality)}${c.category?tag(categories[c.category]||c.category):""}</div><h3>${txt(c.title)}</h3>
    <div class="ops-actions">${window.ReferenceShelves?.button(sources[0]||{event_id:c.id,title:c.title})||""}${canWrite()?button(m.favorite?"取消收藏":"收藏","favorite")+button("编辑备注","note"):""}${admin()?button("合并事件","merge"):""}${button(canWrite()?"建立选题 / 查看制作":"查看制作","produce",c.id,"ops-accent")}</div>
    <div class="ops-tabs" aria-label="详情内容">${Object.entries(tabs).map(([id,label])=>`<button type="button" data-ops="tab" data-id="${id}" aria-pressed="${state.tab===id}">${label}</button>`).join("")}</div>
    <div class="ops-detail-scroll">${body}</div></div>`;
}
function drawDetail(){
 const slot=root().querySelector("#ops-detail");if(slot)slot.innerHTML=detailBody();
 for(const row of root().querySelectorAll("[data-event]"))row.setAttribute("aria-selected",String((row.dataset.work||row.dataset.event)===state.active));
}
async function choose(id,changeTab=true){
 const version=++state.detailEpoch,epoch=state.epoch;
 state.active=id;state.detail=null;if(changeTab)state.tab="detail";drawDetail();
 try{
   const target=state.data.items.find(item=>(item.video_id||item.id)===id);
   const scope=videoViews.has(state.view)?{view:state.view,platform:state.filters.platform,listing_window:state.filters.window,video_id:target?.video_id}:{};
   const d=await api("dashboard/events/"+encodeURIComponent(target?.id||id)+"?"+params({window:state.drawerWindow,...scope}));
   if(version!==state.detailEpoch||!isCurrent(epoch))return;
   state.detail=d;drawDetail();
   if(changeTab&&matchMedia("(max-width:970px)").matches){
     const title=$("#ops-detail h3");title.tabIndex=-1;title.focus({preventScroll:true});title.scrollIntoView({block:"start"});
   }
 }catch(e){
   if(version===state.detailEpoch&&isCurrent(epoch))$("#ops-detail").innerHTML=info("未能读取详情："+e.message)+button("重试详情","detail",id);
 }
}
function applyBody(data,queue,errorQueue){
 const oldList=root().querySelector(".hot-list");
 const anchor=oldList?.querySelector("tr[data-work]")?.dataset.work;
 const oldScroll=oldList?.scrollTop;
 const title=menuTitle(state.view,titles[state.view]);
 const parent=$("#nav .is-current .ops-nav-label")?.textContent||"数据总览";
 const videos=videoViews.has(state.view);
 const collect=videos?button("DataX 抖音三路检索","collect-three-way")+(canWrite()?button("采集"+(platformNames[state.filters.platform]||"各平台")+"前20","collect-videos"):"")+`<label class="ops-inline-label">检索来源<select id="ops-search-batch">${optionTags(["",...Object.keys(batchNames)],{"":"全部来源",...batchNames},state.filters.search_batch,null)}</select></label>`:"";
 const scope=videos?`<div class="ops-breadcrumb" data-video-total="${num(data.video_total)}">${videoDescriptions[state.view]} · 共 ${num(data.video_total)} 条视频${canWrite()?" · 抖音、小红书采集需审批费用":""}</div>`:"";
 const intro=`<div class="ops-intro"><div class="ops-breadcrumb">${html(parent)} <span>/</span> ${html(titles[state.view])}</div><div class="ops-intro-line"><h1>${html(title)}</h1><div class="ops-actions">${collect}${button("刷新数据","reload")}</div></div>${scope}</div>`;
 const queueHTML=state.view==="overview"?(errorQueue?section("生产队列",info("生产队列读取失败："+errorQueue)+button("重试","reload")):window.Production14?.queueHTML(queue)||section("生产队列",info("暂无生产记录。"))):"";
 const report=state.view==="overview"?trendChart(data)+ranking(data):ranking(data)+trendChart(data);
 const container=`<div class="ops-grid"><div>${report}</div><div class="ops-detail-panel">${section("热点详情",'<div id="ops-detail"></div>')}</div></div>`;
 root().innerHTML=intro+filterForm(data)+(state.view==="overview"?kpis(data):"")+container+queueHTML;
 if(oldScroll&&oldList.dataset.ranking===data.sort&&anchor===data.items[0]?.video_id){
   const list=root().querySelector(".hot-list");
   if(list)list.scrollTop=oldScroll;
 }
 if(queueHTML&&!errorQueue)window.Production14?.bind(root());
 drawDetail();
 chartObserver?.disconnect();
 const chart=$("#ops-trend-chart");
 if(chart){const plot=()=>plotTrend(chart,data.trend);plot();chartObserver=new ResizeObserver(()=>{if(chart.isConnected)plot();});chartObserver.observe(chart); }
}
async function show(view){
 if(view==="news"||(view==="localOps"&&menuKey(view)==="industries")){state.epoch++;state.view=view;return NewsWorkspace.show(view==="news"?"news":"industries");}
 if(view==="referenceSearch"){state.epoch++;state.view=view;return window.ReferenceSearch.show();}
 window.ReferenceSearch?.clear();
 if(view==="localOps"){state.epoch++;state.view=view;return LocalOps.show(menuKey(view),menuTitle(view));}
 if(agentPages.has(view)){state.epoch++;state.view=view;return window.Agents1516.show(view);}
 if(view==="collectionOverview"){
   state.epoch++;state.view=view;
   try{await loadLegacyData();if(S.page===view)root().innerHTML=home();}
   catch(e){if(S.page===view)root().innerHTML=info("采集状态读取失败："+e.message,"error")+button("重试","reload");}
   return;
 }
 if(productionPages.has(view)){
   state.epoch++;state.view=view;
   try{return await window.Production14.section(view);}catch(e){if(S.page===view)root().innerHTML=info("制作工作台读取失败："+e.message,"error")+button("重试","reload");return;}
 }
 if(state.view!==view){
    const keepSort=videoViews.has(state.view)&&videoViews.has(view);
    state.view=view;state.page=1;state.active="";state.tab="detail";state.detail=null;
    if(!videoViews.has(view))state.filters.content_type="";
    if(!keepSort)state.filters.sort=preferredSort[view]||"score";
 }
 const epoch=++state.epoch;
 if(!root().querySelector("#ops-filters")||root().dataset.dashboardView!==view)root().innerHTML=`<h1>${titles[view]}</h1>`+info("正在读取看板…");
 root().dataset.dashboardView=view;
 try{
   const f={...state.filters,view,page:state.page};
   const out=await Promise.allSettled([api("dashboard?"+params(f)),api("dashboard/presets"),view==="overview"?api("dashboard/production"):Promise.resolve(null)]);
   if(!isCurrent(epoch))return;
   if(out[0].status!=="fulfilled")throw out[0].reason;
   const data=out[0].value;
   state.data=data;state.page=data.page;state.presets=out[1].status==="fulfilled"?out[1].value.items:[];
   if(data.sort)state.filters.sort=data.sort;
   if(!data.items.some(x=>(x.video_id||x.id)===state.active)){state.active=data.items[0]?.video_id||data.items[0]?.id||"";state.tab="detail";state.detail=null;}
   applyBody(data,out[2].value,out[2].reason?.message);
   if(out[1].status==="rejected")toast("读取已保存筛选失败："+out[1].reason.message);
   if(state.active)await choose(state.active,false);
 }catch(e){if(isCurrent(epoch))root().innerHTML=`<h1>${html(titles[view])}</h1>`+info("看板读取失败："+e.message,"error")+button("重试","reload");}
}
function formFilters(){
 const f=root().querySelector("#ops-filters");
 const d=Object.fromEntries(new FormData(f));
 return Object.fromEntries(Object.keys(defaultFilters).map(k=>[k,k==="sort"?state.filters.sort:d[k]??defaultFilters[k]]));
}
function editable(title,body,submit){
 modal(title,body);
 const f=$("#modalBody form");
 f.onsubmit=async e=>{e.preventDefault();const ctl=e.submitter;if(ctl)ctl.disabled=true;
   try{await submit(Object.fromEntries(new FormData(f)));$("#modal").close();await show(S.page);}
   catch(err){let p=f.querySelector("[role=alert]");if(!p){p=document.createElement("p");p.setAttribute("role","alert");f.append(p);}p.textContent=err.message;}
   finally{if(ctl)ctl.disabled=false;}
 };
}
function savePreset(){
 const filters=formFilters();
 if(!root().querySelector("#ops-filters").reportValidity())return;
 const rows=state.presets.map(x=>`<li>${html(x.name)} ${button("删除","delete-preset",x.id,"link")}</li>`).join("");
 editable("保存筛选方案",form(input("方案名称","name","","text",'maxlength="60" required'),"保存方案")+(rows?`<h3>已保存方案</h3><ul>${rows}</ul>`:""),
   d=>api("dashboard/presets","POST",{name:d.name,filters}));
}
async function exportRows(){
 const data=await api("dashboard/export?"+params({...state.filters,view:state.view}));
 const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
 const a=document.createElement("a");a.href=url;a.download="热点数据-"+state.view+".json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
async function openThreeWay(view){
 const batch=await api("dashboard/collect-douyin-three-way","POST",{view});
 function draw(b){
   modal("DataX 抖音三路检索",`<div class="ref-save-form"><p>固定按下列顺序检索，每路最多 20 条有效视频；最多 ${b.max_pages} 页 / 路。</p><ol>${b.routes.map(r=>`<li>${html(r.label)} · 单页上限 $${r.unit_usd.toFixed(3)} · 已保存 ${r.count}/20</li>`).join("")}</ol><p>热榜缺失互动指标逐条补全：$${b.hydration_unit_usd.toFixed(3)} / 条，最多 20 条。</p><div class="local-stats"><div><span>本批次费用上限</span><strong>$${b.cap_usd.toFixed(3)}</strong></div><div><span>当日预算剩余</span><strong>$${b.remaining_daily_usd.toFixed(3)}</strong></div></div><p>已预留 / 结算 $${b.spent_usd.toFixed(3)} · ${html(b.message)} · ${b.budget_ready?"预算充足":"预算不足，请在调度设置中调整"}</p><p role="status" id="three-way-status"></p><button type="button" id="three-way-run" class="primary" ${["success","partial","running"].includes(b.state)?"disabled":""}>${admin()?b.approved_at?"继续原批次（复用计费请求）":"一键批准并顺序执行":"切换管理员以批准执行"}</button><a href="#tasks">任务与账单</a></div>`);
   document.querySelector("#three-way-run").onclick=()=>window.ReferenceShelves.requireRole(async()=>{
     const button=document.querySelector("#three-way-run");if(button)button.disabled=true;
     document.querySelector("#three-way-status").textContent="正在顺序检索与补全，请稍候。每次调用遵循供应商间隔和回执核对。";
     try{const result=await api("dashboard/collect-douyin-three-way","POST",{action:"approve_run",id:b.id});await show(view);draw(result);}
     catch(err){document.querySelector("#three-way-status").textContent=err.message;if(button)button.disabled=false;}
   },"admin");
 }
 draw(batch);
}
document.addEventListener("manual-library-saved",()=>{if(videoViews.has(state.view))show(state.view);});
async function doAction(act,arg){
 if(act==="collect-three-way")return window.ReferenceShelves.requireRole(()=>openThreeWay(state.view));
 if(act==="reset"){state.filters={...defaultFilters,sort:preferredSort[state.view]||"score"};state.page=1;return show(state.view);}
 if(act==="reload")return show(S.page);
 if(act==="board"){
   const list=root().querySelector(".hot-list"),board=list.querySelector('[data-board="'+arg+'"]');
   list.scrollTop+=board.getBoundingClientRect().top-list.getBoundingClientRect().top-1;
   const first=board.querySelector("tr[data-work]");if(first)await choose(first.dataset.work,false);
   return;
 }
 if(act==="collect-videos"&&videoViews.has(state.view)&&canWrite()){
   const view=state.view;
   const platform=state.filters.platform||"all",sort=state.filters.sort;
   toast("正在按「"+titles[view]+"」和"+videoSortNames[sort]+"创建采集任务…");
   const result=await api("dashboard/collect-videos","POST",{view,platform,sort});
   if(state.view===view){state.page=1;await show(view);}
   if(result.results) return modal("前20采集结果",result.results.map(r=>`<p><strong>${html(platformNames[r.platform])}</strong>　${html(r.message)} ${r.task?btn("查看任务","task",r.task,"link"):""}</p>`).join(""));
   return toast(titles[view]+" · "+result.message);
 }
 if(act==="next"||act==="prev"){state.page+=act==="next"?1:-1;return show(state.view);}
 if(act==="preset-save")return savePreset();
 if(act==="delete-preset"){await api("dashboard/presets/"+encodeURIComponent(arg),"DELETE");$("#modal").close();return show(state.view);}
 if(act==="export")return exportRows();
 if(act==="detail")return choose(arg);
 if(act==="tab"){state.tab=arg;drawDetail();$("#ops-detail [aria-pressed=true]")?.focus();return;}
 if(act==="produce")return window.Production14.open(arg);
 const id=state.detail?.card?.id||state.active,base="dashboard/events/"+encodeURIComponent(id)+"/",meta=state.detail?.meta||state.detail?.card||{};
 if(act==="favorite"){await api(base+"favorite","POST",{enabled:!meta.favorite});return show(state.view);}
 if(act==="note")return editable("编辑运营备注",form(`<label>备注<textarea name="note" maxlength="4000">${html(meta.note||"")}</textarea></label>`),d=>api(base+"note","POST",{note:d.note}));
 if(act==="verify"){
   const source=(state.detail.sources||state.detail.card.sources)[Number(arg)];
   await api(base+"verify","POST",{content_id:source.content_id,snapshot_id:source.snapshot_id,evidence_id:source.evidence_id});return choose(id,false);
 }
 if(act==="merge")return editable("合并热点事件",form(`<p>将另一条已核实为同一事件的记录与当前热点合并。当前事件 ID 为 <code>${html(id)}</code>。</p>`+input("另一事件 ID","other_event_id","","text",'required'),"确认合并"),async d=>{
   const result=await api(base+"merge","POST",d);state.active=result.event_id||"";state.page=1;
 });
}
function clear(){window.ReferenceSearch?.clear();window.Agents1516?.clear();state.epoch++;state.detailEpoch++;state.active="";state.view="";state.detail=null;state.data=null;state.presets=[];state.filters={...defaultFilters};state.page=1;$("#ops-menu").hidden=true;toggleRail(false);delete $("#nav").dataset.active;}
document.addEventListener("click",e=>{
 const b=e.target.closest("[data-ops]");if(!b||b.disabled)return;
 b.disabled=true;Promise.resolve(doAction(b.dataset.ops,b.dataset.id)).catch(err=>toast(err.message)).finally(()=>{b.disabled=false;});
});
document.addEventListener("production14-saved",()=>{
 if(intelligencePages.has(S.page) && !$("#layout").hidden)show(S.page);
});
document.addEventListener("submit",e=>{
 if(e.target.id!=="ops-filters")return;e.preventDefault();state.filters=formFilters();state.page=1;show(state.view);
});
document.addEventListener("change",e=>{
 if(e.target.id==="ops-sort"){state.filters.sort=e.target.value;state.page=1;show(state.view);}
 if(e.target.id==="ops-search-batch"){state.filters.search_batch=e.target.value;state.page=1;show(state.view);}
 if(e.target.id==="ops-window"){state.drawerWindow=e.target.value;choose(state.active,false);}
 if(e.target.matches('#ops-filters [name=preset]')){
   const preset=state.presets.find(x=>x.id===e.target.value);if(!preset)return;
   state.filters={...defaultFilters,...Object.fromEntries(Object.entries(preset.filters||{}).filter(([k])=>Object.hasOwn(defaultFilters,k)))};if(!videoViews.has(state.view)&&!Object.hasOwn(sortNames,state.filters.sort))state.filters.sort=preferredSort[state.view]||"score";
   state.page=1;show(state.view);
 }
});
const editing=()=>!!window.NewsWorkspace?.editing()||!!window.ReferenceSearch?.editing()||!!window.LocalOps?.editing()||!!root().querySelector("[data-script-history] details[open]")||!!window.Agents1516?.editing()||!!root().querySelector("#ops-filters")&&Object.entries(formFilters()).some(([k,v])=>String(v)!==String(state.filters[k]));
window.Dashboard14={handles,route,menuKey,menuTitle,ownerKey,navigation,show,clear,editing};
document.addEventListener("DOMContentLoaded",setup,{once:true});
})();
