"use strict";
window.NewsWorkspace=(()=>{
 const state={data:null,view:"news",group:"yunnan_policy",scenario:"",filter:"",relevant:false,query:"云南 人工智能",selected:null,busy:false,message:"",epoch:0};
 const root=()=>document.querySelector("#workspace");
 const active=()=>["#news","#industries"].includes(location.hash);
 const action=(label,key,id="",extra="")=>`<button type="button" data-news-action="${key}" data-id="${esc(id)}" ${extra}>${esc(label)}</button>`;
 const tags=a=>a.scenario_tags.map(t=>`<span class="news-tag">${esc(t)}</span>`).join("");
 const saved=a=>a.in_manual_library?'<span class="news-saved">已入手动库</span>':"";
 const save=a=>ReferenceShelves.button({content_id:a.content_id,title:a.title,carrier_type:"article",quick_save:true});
 const selected=()=>state.data.items.find(a=>a.content_id===state.selected);
 const date=a=>a.published_at?new Date(a.published_at).toLocaleString("zh-CN",{timeZone:"Asia/Shanghai",hour12:false}):a.published_date||"未披露发布时间";
 function reader(){
   const a=selected();
   if(!a)return '<aside class="news-detail"><div class="news-detail-head"><span>阅读与选题预览</span><span>↗</span></div><div class="news-reader-empty"><div>▤</div><h2>让资讯成为创作起点</h2><p>点击左侧标题，在这里阅读来源、摘要与口播建议。</p><small>原始出处 · 场景识别 · 一键归集</small></div></aside>';
   const excerpt=a.excerpt;
   return `<aside class="news-detail" aria-label="资讯详情与选题预览"><div class="news-detail-head"><span>阅读与选题预览</span>${action("关闭","close","",'aria-label="关闭资讯详情"')}</div><div class="news-reader-body"><span class="news-tag news-group-tag">${esc(a.group_label)}</span>${saved(a)}<h2>${esc(a.title)}</h2><dl class="news-meta"><dt>发布机构</dt><dd>${esc(a.publisher_label||"未披露")}</dd><dt>发布时间</dt><dd>${esc(date(a))}</dd><dt>首次发现</dt><dd>${esc(when(a.discovered_at))}</dd></dl><div class="news-tags">${tags(a)}</div><section class="news-idea"><h3>口播选题切入</h3><p>${esc(a.teaching_idea)}</p><small>规则建议，创作前请核对原文适用条件</small></section><h3>正文摘要</h3><p class="news-excerpt">${esc(excerpt?.text||a.description||"此栏目仅提供标题与链接，可按需读取官网原文摘要。")}</p>${excerpt?`<p class="news-read-status" role="status">${esc(excerpt.message)}${excerpt.text?" · 已缓存":""}</p>`:""}<div class="news-reader-actions">${canWrite()?action("读取官网原文摘要","excerpt",a.content_id,state.busy?'disabled':""):""}${link("打开官网原文 ↗",a.original_url)}</div><div class="news-save-zone">${save(a)}<small>存入手动保存库及热点参考</small></div></div></aside>`;
 }
 function render(){
   if(!active()||!state.data)return;
   const d=state.data, panorama=state.view==="industries";
   const items=d.items.filter(a=>(!state.group||a.channel_group===state.group)&&(!state.scenario||a.scenario_tags.includes(state.scenario))&&(!state.relevant||a.relevant)&&(!state.filter||[a.title,a.description,a.publisher_label,...a.scenario_tags].join(" ").toLowerCase().includes(state.filter.toLowerCase())));
   const sources=Object.entries(d.source_details).filter(([,s])=>s.channel_group===state.group);
   const disabled=state.busy||!canWrite()?"disabled":"";
   root().innerHTML=`<div class="news-workspace ${panorama?"local-page":""}" aria-busy="${state.busy}"><div class="ops-intro"><div class="ops-breadcrumb">热点与同行情报 / 行业与官方资讯</div><div class="news-heading"><div><h1>${panorama?"资讯分类全景":"官方与行业资讯"}</h1><p>${panorama?"按来源与教培场景，发现值得讲的内容。":"从官方动向到实操选题，一站阅读与归集。"}</p></div><span class="news-total">${d.items.length} 条已归集资讯</span></div></div>
     <div class="news-groups" aria-label="一级来源分类">${d.groups.map(g=>action(g.label+" · "+g.count,"group",g.id,`aria-pressed="${state.group===g.id}"`)).join("")}${panorama?action("全部来源","group","",`aria-pressed="${!state.group}"`):""}</div>
     ${panorama?`<div class="news-scene-cards" aria-label="业务场景统计">${d.categories_summary.map(c=>action(c.label+"\n"+c.count+" 条","scenario",c.label,`aria-pressed="${state.scenario===c.label}"`)).join("")}</div>`:`<section class="news-search-box"><form id="news-search-form"><label for="news-query">全网 AI 新闻搜索</label><div class="news-search-line"><input id="news-query" name="query" maxlength="120" value="${esc(state.query)}" placeholder="输入政策、模型或教学关键词" required><button class="primary" type="submit" ${disabled}>${state.busy?"采集执行中":"搜索 Google/Bing 新闻"}</button><a id="news-baidu" href="${esc(baidu())}" target="_blank" rel="noreferrer">百度资讯直搜 ↗</a>${action("+ 粘贴链接入库","import","",disabled)}</div></form><div class="news-presets">${d.search_presets.map(p=>action(p,"preset",p,disabled)).join("")}</div></section>`}
     ${sources.length?`<section class="news-sources"><div class="news-source-head"><h2>来源快捷采集 <small>${sources.length} 个公开来源</small></h2>${action("刷新当前分类资讯","collect-group",state.group,disabled)}</div><div class="news-source-list">${sources.map(([id,s])=>`<div class="news-source"><div><strong>${esc(s.label)}</strong><span title="${esc(s.last_status?.message||"尚未采集")}">${s.last_status?badge(s.last_status.status):'<span class="muted">尚未采集</span>'}${s.last_status?' · '+esc(when(s.last_status.at)):""}</span></div>${action("采集","collect",id,disabled)}${link("官网 ↗",s.url)}</div>`).join("")}</div></section>`:""}
     <form id="news-filter-form" class="news-filters"><label>业务场景<select name="scenario"><option value="">全部场景</option>${d.categories_summary.map(c=>`<option ${state.scenario===c.label?"selected":""}>${esc(c.label)}</option>`).join("")}</select></label><label>筛选已入库资讯<input name="filter" value="${esc(state.filter)}" placeholder="标题、机构或关键词"></label><label>内容范围<select name="relevant"><option value="">全部政务动态</option><option value="1" ${state.relevant?"selected":""}>仅看 AI·教育·数字化相关</option></select></label><button type="submit">筛选</button>${action("重置","reset")}</form>
     <div id="news-progress-slot" class="news-progress-slot"></div><p class="news-feedback" role="status">${esc(state.message)}</p><div class="news-columns ${selected()?"has-selection":""}"><section class="news-list"><div class="news-list-head"><h2>资讯清单 <span>${items.length}</span></h2><small>点击标题页内阅读</small></div>${items.length?items.slice(0,200).map(a=>`<article class="news-row ${state.selected===a.content_id?"is-selected":""}"><div class="news-row-meta"><span>${esc(a.publisher_label)}</span><time>${esc(a.published_date||a.published_at?.slice(0,10)||"日期未披露")}</time></div>${action(a.title,"detail",a.content_id,'class="news-title" aria-expanded="'+(state.selected===a.content_id)+'"')}<div class="news-row-footer"><div class="news-tags">${tags(a)}${saved(a)}</div>${save(a)}</div></article>`).join(""):'<div class="news-list-empty"><h3>等待新的资讯线索</h3><p>采集上方官网来源，或搜索关键词、粘贴公开新闻链接。</p></div>'}${items.length>200?'<div id="news-progress-slot" class="news-progress-slot"></div><p class="news-feedback">当前显示前 200 条，请通过关键词进一步筛选。</p>':""}</section>${reader()}</div></div>`;
 }
 function baidu(){return "https://www.baidu.com/s?rtt=1&bsst=1&cl=2&tn=news&word="+encodeURIComponent(state.query);}
 async function reload(){const data=await api("web-intelligence");state.data=data;if(active())render();}
 async function show(view="news"){
   state.view=view;const epoch=++state.epoch;
   root().innerHTML=ProgressUI.loading("行业资讯");
   try{const data=await api("web-intelligence");if(epoch!==state.epoch||!active())return;state.data=data;render();}
   catch(e){if(epoch===state.epoch&&active())root().innerHTML=`<p role="alert">${esc(e.message)}</p>${action("重试","retry")}`;}
 }
 async function mutate(path,payload){
   if(state.busy||!canWrite())return;
   state.busy=true;state.message="";render();
   try{
     const result=await ProgressUI.run({title:{collect:"采集公开来源",search:"搜索 Google / Bing 新闻",excerpt:"读取官网原文摘要","import-url":"链接入库"}[path],target:"#news-progress-slot",task:ctx=>ctx.api("web-intelligence/"+path,"POST",payload)});
     state.message=path==="excerpt"?result.message:result.results.map(r=>`${state.data.sources[r.source]||({google_news:"Google News",bing_news:"Bing News",import_url:"链接入库"})[r.source]}：${states[r.state]||r.state}，获取 ${r.count} 条 / 新增 ${r.added} 条${["blocked","failed"].includes(r.state)?" · "+r.message:""}`).join("；");
     if(path==="search")state.group="news_search";
     await reload();toast(state.message);
     return result;
   }catch(e){state.message=e.message;toast(e.message);}
   finally{state.busy=false;render();}
 }
 function importDialog(){
   modal("粘贴公文 / 新闻链接入库",`<form id="news-import-form"><label>公开原文链接（教育部官网支持 HTTP）<input type="url" name="url" required pattern="https://.*|http://www[.]moe[.]gov[.]cn/.*" maxlength="4096" placeholder="https://…"></label><p>读取标题和正文前段，保留来源。访问受限时会停止读取，可直接在浏览器查看。</p><p role="alert" class="error"></p><button type="submit" class="primary">读取并入库</button></form>`);
 }
 document.addEventListener("input",e=>{if(e.target.id==="news-query"){state.query=e.target.value;document.querySelector("#news-baidu").href=baidu();}});
 document.addEventListener("submit",async e=>{
   if(e.target.id==="news-search-form"){e.preventDefault();state.query=e.target.elements.query.value;await mutate("search",{query:state.query});}
   if(e.target.id==="news-filter-form"){e.preventDefault();const f=e.target.elements;state.filter=f.filter.value;state.scenario=f.scenario.value;state.relevant=f.relevant.value==="1";render();}
   if(e.target.id==="news-import-form"){
     e.preventDefault();const form=e.target,submit=form.querySelector('[type="submit"]');submit.disabled=true;
     const result=await mutate("import-url",{url:form.elements.url.value});
     if(result?.results.some(r=>r.count>0)){document.querySelector("#modal").close();state.group="";render();}
     else{form.querySelector(".error").textContent=state.message;submit.disabled=false;}
   }
 });
 document.addEventListener("click",async e=>{
   const b=e.target.closest("[data-news-action]");if(!b||b.disabled)return;
   const a=b.dataset.newsAction,id=b.dataset.id;
   if(a==="group"){state.group=id;state.selected=null;render();}
   if(a==="scenario"){state.scenario=state.scenario===id?"":id;render();}
   if(a==="detail"){state.selected=id;render();if(innerWidth<900)root().querySelector(".news-detail").scrollIntoView({behavior:"smooth",block:"start"});}
   if(a==="close"){state.selected=null;render();}
   if(a==="reset"){state.scenario="";state.filter="";state.relevant=false;render();}
   if(a==="collect")await mutate("collect",{source:id});
   if(a==="collect-group")await mutate("collect",{group:id});
   if(a==="excerpt")await mutate("excerpt",{content_id:id});
   if(a==="preset"){state.query=id;await mutate("search",{query:id});}
   if(a==="import")importDialog();
   if(a==="retry")await show(state.view);
 });
 document.addEventListener("manual-library-saved",e=>{
   const item=state.data?.items.find(a=>a.content_id===e.detail?.content_id);
   if(item){item.in_manual_library=e.detail.manual!==false;render();}
 });
 return {show,collect:id=>mutate("collect",{source:id}),editing:()=>active()&&state.busy};
})();
