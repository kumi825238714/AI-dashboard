"use strict";
window.ScriptLibrary=(()=>{
 const {define,button,field,pick,filters,hint,pager,dialog,post}=LocalOps;
 const pages=["scripts","originalScripts","structureTemplates","scriptHistory","scriptFavorites","retrospective"];
 const labels={track:"教培赛道",genre:"呈现体裁",narrative:"叙事结构",goal:"业务目标",duration:"时长档位",delivery:"交付方式",performance:"实测表现"};
 const states={draft:"储备草稿",published:"已发布实战稿",gold_template:"金标母版"};
 const platform={douyin:"抖音",xiaohongshu:"小红书",bilibili:"B 站",weibo:"微博",weixin:"视频号"};
 const option=(rows)=>Object.fromEntries(rows.map(r=>[r.id,r.title||r.name]));
 const choices=(values)=>Object.fromEntries(values.map(v=>[v,v]));
 const area=(label,name,value,attrs="")=>`<label>${esc(label)}<textarea name="${esc(name)}" ${attrs}>${esc(value||"")}</textarea></label>`;
 const request=(data)=>post("scriptLibrary",{...data,request_id:crypto.randomUUID()});
 const nav=()=>'<div class="library-links"><a href="#scripts">全部脚本</a><a href="#structureTemplates">结构母版</a><a href="#originalScripts">原创脚本</a><a href="#scriptHistory">冻结历史</a><a href="#scriptFavorites">优质收藏</a><a href="#retrospective">发布与复盘</a><a href="#fusion">AI 融合创作</a></div>';
 let current, opened;
 function insight(d,q){
   const x=d.insights;
   if(x.private)return hint("登录内容运营或管理员可查看自有账号的表现与结构推荐。");
   return panel("账号结构洞察 · Top 3",pick("目标账号","account",{"":"选择自有账号",...option(d.accounts)},q.account)+
     hint(x.message)+x.top.map(r=>`<article><h3>${esc(r.structure.join(" × "))}</h3><p>${r.samples} 条可比作品</p>${Object.entries(r.metrics).map(([k,v])=>`<p>${esc(k)}：${v.value.toFixed(3)} / 基线 ${v.baseline.toFixed(3)} · ${v.samples} 条</p>`).join("")}<details><summary>证据作品</summary>${r.evidence_ids.map(id=>{const p=x.publications.find(p=>p.id===id);return p?`<p>${link(p.external_id,p.published_url)} · ${esc(p.provenance)} · ${when(p.observed_at)}</p>`:"";}).join("")}</details></article>`).join("")+
     x.warnings.map(w=>hint(w.structure.join(" × ")+" · "+w.message)).join(""));
 }
 function render(s){
   current=s;const {key,data:d,query:q}=s;
   const search=filters(field("标题 / 台词 / 钩子关键词","q",q.q)+field("开头钩子快查","hook_q",q.hook_q)+
    pick("开场类型","hook_type",{"":"全部",...choices(d.hooks)},q.hook_type)+
    Object.entries(labels).map(([k,label])=>pick(label,k,{"":"全部",...choices(d.taxonomy[k])},q[k])).join("")+
    pick("入库来源","source",{"":"全部",...d.sources},q.source)+pick("资产等级","state",{"":"全部",...states},q.state)+
    pick("收藏","favorite",{"":"全部","1":"已收藏","0":"未收藏"},q.favorite)+field("适用受众","audience",q.audience)+
    pick("公司课程","course",{"":"全部",...option(d.courses)},q.course)+pick("归档","archived",{"0":"使用中","1":"已归档"},q.archived)+
    (!d.insights.private?pick("洞察账号","account",{"":"选择账号",...option(d.accounts)},q.account):""));
   const cards=d.items.map((r,i)=>`<article class="library-card"><div class="library-card-title"><h3>${esc(r.title)}</h3><span>${esc(states[r.state])} · v${r.version}${r.is_template?" · 通用母版":""}</span></div>
     <p class="library-hook">${esc(r.hook.line)}</p><p>${esc(r.tags.track)} · ${esc(r.tags.narrative)} · ${r.duration_seconds} 秒</p>
     <p>${esc(d.sources[r.source.type])} · ${esc(r.audience)} · ${esc(r.performance.join(" / ")||"暂无高表现证据")}</p>
     <div class="library-actions">${button("查看 / 复制 / 版本","open",i)}${canWrite()?button(r.favorite?"取消收藏":"收藏此版",r.favorite?"unstar":"star",i):""}${canWrite()&&!r.archived?button("套用热点","apply",i):""}${r.source?.source_ids?.length?(window.ReferenceShelves?.button({script_id:r.id,script_version:r.version,title:r.title,duration_seconds:r.duration_seconds})||""):""}</div></article>`).join("");
   const old=d.legacy.items.map((r,i)=>`<article><details><summary>${esc(r.text?.slice(0,70)||r.id)} · v${r.version}</summary><pre>${esc(r.text)}</pre></details><div class="library-actions">${canWrite()?button("从生产稿入库","importLegacy",i):""}${window.ReferenceShelves?.button({script_id:r.id,script_version:r.version,title:r.text?.slice(0,80),duration_seconds:r.duration_seconds})||""}</div></article>`).join("");
   const publications=key==="retrospective"?panel("已登记发布表现",(d.insights.publications||[]).map(r=>`<article>${link(r.external_id,r.published_url)} · v${r.version} · ${when(r.observed_at)}<pre>${esc(JSON.stringify(r.metrics,null,2))}</pre><p>${esc(r.provenance)}</p>${button("查看冻结脚本","publication",r.script_id+":"+r.version)}</article>`).join("")||hint("选择账号查看发布观测；打开具体脚本可登记作品与回执。"))+
      (d.legacy_publications.length?panel("历史生产发布观测",d.legacy_publications.map(r=>`<p>${link(r.external_id,r.published_url)} · ${esc(JSON.stringify(r.metrics))}</p>`).join("")):""):"";
   return [canWrite()?button("新增脚本","new","","primary")+button("导入来源","import")+button("批量导入","batch")+button("登记自有账号","account")+(S.overview.role==="admin"?button("基线规则","policy"):""):"",
    nav()+(key!=="scriptHistory"?Studio1820.entryPanel("scripts",d.production,null):"")+hint("结构、逐镜台词与每次修改独立冻结；高表现标签来自真实发布观测。热点套用当前使用本地规则，生成后须人工核稿。")+
    '<details class="library-filters" '+(Object.keys(q).length?'open':'')+'><summary>检索与分类 · 七维标签 / 钩子快查 / 来源 / 课程</summary>'+search+'</details>'+
    panel(key==="scriptHistory"?"冻结版本历史":"脚本资产 · "+d.total,`<div class="library-grid" data-script-history="${d.page}">${cards||hint("暂无匹配脚本。可从结构报告、原创生产稿或团队手稿入库。")}</div>`+pager(d))+
    insight(d,q)+publications+(old?panel("既有生产脚本 · "+d.legacy.total,old+hint("历史脚本保留原有 API；带热点与逐镜结构的生产稿可一键入库。")):"")+
    '<a href="#topicAgent">前往已采纳选题与原生产审核工作台</a>'];
 }
 function editor(r,draft){
   const d=current.data;
   const input=structuredClone(draft||r||d.starter);
   const html=field("标题","title",draft?.title||r?.title||"","required maxlength=160")+field("适用受众","audience",input.audience,"required maxlength=160")+
    area("来源说明 / provenance","provenance",draft?.provenance||r?.provenance||"","required maxlength=2000")+
    Object.keys(labels).filter(k=>!["performance","duration"].includes(k)).map(k=>pick(labels[k],"tag_"+k,choices(d.taxonomy[k]),input.tags[k])).join("")+
    `<fieldset><legend>关联课程</legend>${d.courses.filter(c=>c.active).map(c=>`<label><input type="checkbox" name="course_ids" value="${esc(c.id)}" ${input.course_ids.includes(c.id)?"checked":""}>${esc(c.title)}</label>`).join("")||hint("尚无登记课程")}</fieldset>`+
    '<h3>前 3 秒黄金钩子</h3>'+pick("开场类型","hook_type",choices(d.hooks),input.hook.type)+field("可复用钩子句式","hook_formula",input.hook.formula,"required")+
    area("首帧画面要求","hook_first_frame",input.hook.first_frame,"required")+area("开场台词（同时更新首镜）","hook_line",input.hook.line,"required")+
    area("中段叙事槽位（每行一个）","slots",input.slots.join("\n"),"required")+
    '<h3>逐镜执行参数</h3>'+input.shots.map((shot,i)=>`<fieldset class="library-shot"><legend>第 ${i+1} 镜</legend>${field("开始 ms","s"+i+"_start_ms",shot.start_ms,"type=number min=0 required")}${field("结束 ms","s"+i+"_end_ms",shot.end_ms,"type=number min=1 required")}${field("槽位用途","s"+i+"_role",shot.role,"required")}${["visual","action","narration","subtitle","sound","transition","material_source"].map((k,j)=>area(["画面 / 录屏","主体动作","口播","花字字幕","音效","转场","素材来源"][j],"s"+i+"_"+k,shot[k],j<2?"required":"")).join("")}</fieldset>`).join("")+
    '<div class="library-actions"><button type="button" data-shot-change="add">追加镜头</button><button type="button" data-shot-change="remove">移除末镜</button></div>'+hint("调整时间码须连续，总时长为整秒。开场台词以钩子区输入为准。")+
    '<h3>结尾互动与转化</h3>'+area("互动引导","ending_interaction",input.ending.interaction)+area("转化话术","ending_conversion",input.ending.conversion)+area("登记课程锚点","ending_course_anchor",input.ending.course_anchor);
   function collect(f,form){
     const script={title:f.title,audience:f.audience,provenance:f.provenance,course_ids:new FormData(form).getAll("course_ids"),
       tags:Object.fromEntries(Object.keys(input.tags).filter(k=>k!=="duration").map(k=>[k,f["tag_"+k]])),
       hook:{type:f.hook_type,formula:f.hook_formula,first_frame:f.hook_first_frame,line:f.hook_line},
       slots:f.slots.split("\n").filter(s=>s.trim()),ending:{interaction:f.ending_interaction,conversion:f.ending_conversion,course_anchor:f.ending_course_anchor},
       shots:input.shots.map((s,i)=>({...s,...Object.fromEntries(["role","visual","action","narration","subtitle","sound","transition","material_source"].map(k=>[k,f["s"+i+"_"+k]])),start_ms:Number(f["s"+i+"_start_ms"]),end_ms:Number(f["s"+i+"_end_ms"])}))};
     script.shots[0].narration=f.hook_line;
     return script;
   }
   dialog(r?"修改并冻结新版本":"新增团队脚本",html,(f,form)=>{
     const script=collect(f,form);return request(r?{action:"edit",id:r.id,version:r.version,script}:{action:"create",source_type:"manual",script});
   });
   $("#modal form").addEventListener("click",e=>{
     const control=e.target.closest("[data-shot-change]");if(!control)return;
     const form=control.form,script=collect(Object.fromEntries(new FormData(form)),form);
     if(control.dataset.shotChange==="remove"){
       if(script.shots.length<2){toast("至少保留一个镜头");return;}script.shots.pop();
     }else{
       if(script.shots.length>=120){toast("最多 120 镜");return;}
       const last=script.shots.at(-1);script.shots.push({...last,role:"补充演示",start_ms:last.end_ms,end_ms:last.end_ms+5000,narration:"",subtitle:""});
     }
     editor(r,script);
   });
 }
 const libButton=(label,action,value="")=>`<button type="button" data-library="${action}" data-value="${esc(value)}">${esc(label)}</button>`;
 async function open(id,version){
   const data=await api("ops/scriptLibrary?"+new URLSearchParams({id,version}));const r=data.item;opened=r;
   modal(r.title+" · v"+r.version,`<div class="library-detail"><p>${esc(states[r.state])} · ${esc(r.provenance)}</p>
    <div class="library-actions">${libButton("复制提词器版","copyText")}${libButton("复制分镜表","copyBoard")}${canWrite()?libButton("修改新版本","edit")+libButton("抽离通用母版","extract")+libButton("套用热点 / 融合","apply")+libButton("登记发布表现","publish")+libButton("制作执行单","handoff")+libButton("真实试读测时","measure")+libButton(r.archived?"恢复使用":"停用归档","archive")+libButton("删除未引用草稿","delete"):""}${S.overview.role==="admin"?libButton("核准金标","promote"):""}</div>
    <h3>冻结版本与差异</h3><div class="library-actions">${data.history.map(v=>libButton("v"+v.version,"version",v.version)).join("")}${r.version>1?libButton("与上一版对比","diff"):""}</div><pre id="library-diff"></pre>
    <h3>前 3 秒 · ${esc(r.hook.type)}</h3><p>${esc(r.hook.formula)}</p><p>${esc(r.hook.first_frame)}</p>
    <h3>中段槽位</h3><p>${r.slots.map(esc).join(" → ")}</p><h3>逐镜执行</h3>${LocalOps.shotTimeline(r.shots)}${LocalOps.shotCards(r.shots,"library-shot",r.timing_policy)}<details><summary>完整分镜文本</summary><pre>${esc(data.storyboard)}</pre></details>
    <h3>结尾互动与教培转化</h3><p>${Object.values(r.ending).map(esc).join(" · ")}</p>
    <h3>试读与时长校验</h3>${hint(r.validation.measured_ok?"本版口播实测通过":"尚需本版真实试读；估算不等于实测")}${r.validation.warnings.map(w=>hint(w.message)).join("")}
    <h3>来源与生产关联</h3><details><summary>查看冻结来源</summary><pre>${esc(JSON.stringify(r.source,null,2))}</pre></details>${data.links.map(l=>l.body.document?`<details><summary>查看执行单</summary><pre>${esc(l.body.document)}</pre></details>`:l.body.production_id?`<button data-prod-open="${esc(l.body.event_id)}" data-stage="scripts" data-item="${esc(l.body.production_id)}">进入生产审核工作台</button>`:hint("已生成热点草稿："+l.target_id)).join("")}
    <h3>发布观测</h3>${data.publications.map(p=>`<article>${link(p.external_id,p.published_url)} · ${when(p.observed_at)}<p>${esc(p.provenance)}</p><pre>${esc(JSON.stringify(p.metrics,null,2))}</pre><small>回执 ID：${esc(p.id)}</small></article>`).join("")||hint("尚无可见的发布记录")}</div>`);
 }
 function apply(r){
   const d=current.data;
   if(!d.topics.length){toast("请先在热点转原创中采纳当前选题");return;}
   const recommendations=x=>hint(x.message||"请选择自有账号查看可比样本")+(x.top||[]).map(t=>`<p><strong>${esc(t.structure.join(" × "))}</strong> · ${t.samples} 条样本</p>${Object.entries(t.metrics).map(([k,v])=>hint(k+"："+v.value.toFixed(3)+" / 基线 "+v.baseline.toFixed(3))).join("")}`).join("");
   dialog("按冻结结构套用新热点",hint("保留镜头时长和结构槽位，以选题证据生成原创草稿；5–30 秒进入原生产审核流程，长稿留在脚本库排产。")+
     pick("已采纳选题","topic_id",option(d.topics))+pick("目标账号结构建议","recommend_account",{"":"选择自有账号",...option(d.accounts)},current.query.account)+
     '<div id="library-apply-insights">'+recommendations(d.insights)+'</div>',async f=>{
       const t=d.topics.find(t=>t.id===f.topic_id);
       const result=await request({action:"apply",id:r.id,version:r.version,event_id:t.event_id,topic_id:t.id,topic_version:t.version});
       toast(result.production_id?"草稿已进入生产工作台，打开模板来源可查看关联":"长脚本草稿已入库，可生成制作执行单");return result;
     },"生成原创草稿");
   $("#modal form").elements.recommend_account.addEventListener("change",async e=>{
     try{const data=await api("ops/scriptLibrary?"+new URLSearchParams({account:e.target.value}));const el=$("#library-apply-insights");if(el)el.innerHTML=recommendations(data.insights);}catch(error){toast(error.message);}
   });
 }
 function publish(r){
   const d=current.data;if(!d.accounts.length){toast("请先登记已授权自有账号");return;}
   dialog("登记实际发布作品与数据",pick("自有账号","account_id",option(d.accounts))+field("平台作品 ID","external_id","","required")+field("完整作品链接","published_url","","type=url required")+
    field("实际发布时间","published_at","","type=datetime-local required")+field("观测时间","observed_at","","type=datetime-local required")+
    ["views","retention_3s","completion_rate","likes","comments","favorites","shares","leads","conversions"].map((k,i)=>field(["播放","前 3 秒留存率（0–1）","完播率（0–1）","赞","评","藏","转","留资线索","转化"][i],k,"",`type=number min=0 ${i===1||i===2?"max=1 step=0.001":"step=1"}`)).join("")+
    field("数据来源链接","source_url","","type=url required")+area("回执 / 导出出处说明","provenance","","required")+hint("留空保存 null，真实零值填 0；短链请先解析为可核验作品 ID 的完整链接。"),f=>{
      const a=d.accounts.find(a=>a.id===f.account_id),metrics={};
      for(const k of ["views","retention_3s","completion_rate","likes","comments","favorites","shares","leads","conversions"])metrics[k]=f[k]===""?null:Number(f[k]);
      return request({action:"publish",publication:{script_id:r.id,version:r.version,account_id:a.id,platform:a.platform,external_id:f.external_id,published_url:f.published_url,
        published_at:Date.parse(f.published_at)/1000,observed_at:Date.parse(f.observed_at)/1000,metrics,source_url:f.source_url,provenance:f.provenance}});
    });
 }
 async function act(s,action,index){
   current=s;const d=s.data,r=d.items[Number(index)];
   if(action==="new")return editor();
   if(action==="open")return open(r.id,r.version);
   if(action==="publication"){const [id,v]=index.split(":");return open(id,v);}
   if(action==="apply")return apply(r);
   if(action==="star"||action==="unstar"){await request({action,id:r.id,version:r.version});return LocalOps.update(s.query);}
   if(action==="importLegacy"){
     const old=d.legacy.items[Number(index)];await request({action:"import",source_type:"ai_original",production_id:old.id,production_version:old.version});return LocalOps.update(s.query);
   }
   if(action==="import")return dialog("导入结构报告或原创生产版本",pick("来源","source_type",{external:"外部爆款结构报告",ai_original:"热点原创生产稿"})+
     pick("结构报告","report_id",{"":"选择报告",...option(d.reports)})+field("生产脚本 ID","production_id")+field("冻结生产版本","production_version","1","type=number min=1"),f=>request({action:"import",...f,production_version:Number(f.production_version)}));
   if(action==="batch")return dialog("批量导入团队历史脚本",hint("UTF-8 JSON 数组，每批最多 25 条；全部校验通过才保存。格式示例可复制后填写。")+
     area("结构化导入 JSON","items",JSON.stringify([{source_type:"manual",script:d.starter}],null,2),"required rows=18"),f=>request({action:"batch_import",items:JSON.parse(f.items)}));
   if(action==="account")return dialog("登记自有账号",pick("平台","platform",platform)+field("平台账号 ID","external_id","","required")+field("账号名称","name","","required")+
      '<label><input type="checkbox" name="authorized" required>我有权登记此账号及其发布数据</label>',f=>request({action:"account",...f,authorized:f.authorized==="on"}));
   if(action==="policy")return dialog("配置可比样本规则",field("每项指标 / 每种结构最低样本数","min_samples",d.insights.policy.min_samples,"type=number min=3 max=100 required")+
      field("自动晋升分位","percentile",d.insights.policy.percentile,"type=number min=50 max=100 required")+field("连续低表现告警条数","low_streak",d.insights.policy.low_streak,"type=number min=2 max=30 required")+
      field("观测年龄窗口（小时）","window_hours",d.insights.policy.window_hours,"type=number min=1 max=720 required"),f=>request({action:"policy",...Object.fromEntries(Object.entries(f).map(([k,v])=>[k,Number(v)]))}));
 }
 document.addEventListener("click",async e=>{
   const b=e.target.closest("[data-library]");if(!b||!opened)return;
   const a=b.dataset.library,r=opened;b.disabled=true;
   try{
     if(a==="version")return await open(r.id,Number(b.dataset.value));
     if(a==="diff"){const d=await api("ops/scriptLibrary?"+new URLSearchParams({id:r.id,version:r.version,compare:r.version-1}));$("#library-diff").textContent=d.diff;return;}
     if(a==="copyText"||a==="copyBoard"){
       const d=await api("ops/scriptLibrary?"+new URLSearchParams({id:r.id,version:r.version}));await navigator.clipboard.writeText(d[a==="copyText"?"teleprompter":"storyboard"]);toast("已复制冻结版本");return;
     }
     if(a==="edit")return editor(r);
     if(a==="apply")return apply(r);
     if(a==="publish")return publish(r);
     if(a==="promote")return dialog("基于回执核准金标",field("本版发布回执 ID","publication_id","","required")+area("真实高表现核准依据","reason","","required"),f=>request({action:a,id:r.id,version:r.version,...f}));
     if(a==="handoff")return dialog("生成制作执行单",pick("交付方式","kind",{editPlan:"剪映剪辑执行单",shootPlan:"真人拍摄通告",seedance:"Seedance（需生产审核门禁）"})+field("负责人","owner","","required")+field("截止日期","due_date","","type=date required"),f=>request({action:a,id:r.id,version:r.version,...f}));
     if(a==="measure"){
       const spoken=r.shots.filter(s=>s.narration.trim());
       return dialog("本机真实试读",hint("不上传文件时使用本机语音合成。也可为每个有台词的镜头上传真人 PCM WAV，每份不超过 2 MiB、单镜最多 60 秒。")+
         spoken.map((s,i)=>field("第 "+(r.shots.indexOf(s)+1)+" 镜真人录音","audio_"+i,"","type=file accept=.wav")).join(""),async (f,form)=>{
           const files=spoken.map((s,i)=>form.elements["audio_"+i].files[0]);
           if(files.some(Boolean)){
             if(files.some(x=>!x))throw Error("请为每个有台词的镜头选择录音");
             if(files.some(x=>x.size>2*1024*1024)||files.reduce((sum,x)=>sum+x.size,0)>5*1024*1024)throw Error("录音超过大小限制");
             const recordings=await Promise.all(files.map(async(file,i)=>{const bytes=new Uint8Array(await file.arrayBuffer());let raw="";for(const b of bytes)raw+=String.fromCharCode(b);return {shot_id:spoken[i].shot_id,narration_sha256:spoken[i].narration_sha256,audio_base64:btoa(raw)};}));
             return request({action:a,id:r.id,version:r.version,recordings});
           }
           return request({action:a,id:r.id,version:r.version});
         },"测时并冻结新版本");
     }
     return dialog({extract:"抽离通用结构母版",archive:r.archived?"恢复资产":"停用归档",delete:"删除未引用草稿"}[a],hint(a==="extract"?"保留镜头时长与结构用途，具体热点台词改为填空槽位。":a==="delete"?"仅未发布且没有收藏或生产引用的草稿可删除。":"版本及审计记录永久保留。"),()=>request({action:a,id:r.id,version:r.version,...(a==="archive"?{archived:!r.archived}:{})}));
   }catch(err){toast(err.message);}finally{b.disabled=false;}
 });
 document.addEventListener("change",e=>{if(e.target.name==="account"&&!e.target.closest("form")&&current)LocalOps.update({...current.query,account:e.target.value});});
 define(pages,render,act);
 return {pages,open};
})();
