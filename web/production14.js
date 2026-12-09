"use strict";
window.Production14 = (() => {
  const labels={topics:"原创选题",scripts:"短视频脚本库",storyboards:"分镜",prompts:"Seedance 提示词",plans:"制作计划",
    seedance:"Seedance 工作台",production:"视频生产管理",retrospective:"内容复盘"};
  const statuses={pending:"待确认",accepted:"已采纳",rejected:"已驳回",draft:"草稿",review:"待审核",approved:"已通过",planned:"已排期"};
  const verbs={generate_topics:"生成选题",edit_topic:"修改选题",favorite_topic:"更新选题收藏",set_topic:"处理选题",generate_script:"生成脚本",
    regenerate_script:"重新生成脚本",resize_script:"调整脚本时长",measure_script:"实测口播",review_storyboard:"审核分镜",edit_script:"修改脚本",submit_script:"提交审核",review_script:"审核脚本",generate_storyboard:"生成分镜",
    edit_storyboard:"修改分镜",generate_prompt:"生成提示词",edit_prompt:"修改提示词",plan:"加入生产计划"};
  let state, activeStage="topics", selected={}, loadId=0, sectionId=0, lastRequest=null, working=false;
  const byId = id => document.getElementById(id);
  const endpoint = id => "dashboard/events/"+encodeURIComponent(id)+"/production";
  const btnP = (name,action,primary=false,attributes="") =>
    '<button type="button" data-prod-action="'+esc(action)+'" '+attributes+(primary?' class="primary"':'')+'>'+esc(name)+'</button>';
  const textField = (label,id,value="",multi=false) => '<label>'+esc(label)+(multi?
    '<textarea id="'+id+'" rows="4">'+esc(value)+'</textarea>':'<input id="'+id+'" value="'+esc(value)+'">')+'</label>';
  const display = row => row.title || (row.text || "").split("\n")[0] || labels[activeStage];
  const status = row => statuses[row.state] || row.state || "已保存";
  const ref = row => (row.current===false?"历史 · ":"")+status(row)+" · v"+row.version;
  const plain = row => Studio1820.summary(row) || row.text || row.title || (row.shots || []).map((s,i)=>[i+1,s.duration_seconds+"秒",s.visual,s.narration].join(" · ")).join("\n") || "";
  function history(row){
    const entries=[...(row.history||[]), row];
    const options = ix=>entries.map((r,i)=>'<option value="'+i+'" '+(ix===i?'selected':'')+'>'+esc('v'+r.version+' · '+status(r)+' · '+when(r.saved_at))+'</option>').join('');
    const compare = entries.length<2?'':'<details class="prod-compare"><summary>比较两次保存</summary><div>'+
      ['较早记录','较新记录'].map((label,i)=>'<label>'+label+'<select data-prod-compare>'+options(entries.length-2+i)+'</select></label>').join('')+
      '</div><div data-prod-diff></div></details>';
    return compare+'<details class="prod-history"><summary>版本与处理记录（'+entries.length+'）</summary>'+
      entries.slice().reverse().map((r,i)=>'<article><strong>'+esc(ref(r))+'</strong> <small>'+esc(when(r.saved_at))+
        '</small><pre>'+esc(plain(r))+'</pre>'+(r.note?'<p>'+esc(r.note)+'</p>':'')+
        (i+1<entries.length?'<small>上一记录 · v'+esc(entries[entries.length-i-2].version)+'</small>':'')+'</article>').join('')+'</details>';
  }
  function detail(stage,row){
    const editable=canWrite() && state.allow_script && row.current;
    let body='';
    if(stage==="topics"){
      body=row.topic_agent_version&&window.Agents1516?Agents1516.composition(state,row):'<p>'+esc([row.angle,row.audience].filter(Boolean).join(" · "))+'</p><p>'+esc(row.exercise)+'</p>';
      if(editable) body+=textField("选题标题","prod-title",row.title)+(row.topic_agent_version&&window.Agents1516?Agents1516.fieldEditor(state,row):"")+btnP("保存选题修改","edit_topic")+
        (state.topic_agent_version?btnP(row.favorite?"取消选题收藏":"收藏选题","favorite_topic"):"")+
        textField("处理意见（选填）","prod-note")+btnP("采纳选题","accept")+btnP("驳回选题","reject")+
        (row.state==="accepted"?Studio1820.generator(row):'');
    }
    if(stage==="scripts"){
      body=row.format_version&&row.validation?Studio1820.scriptDetail(row,editable):
        '<p>历史脚本 · '+esc(row.duration_seconds)+' 秒。可从已采纳的选题生成带实测时间轴的新版脚本。</p>'+
        '<textarea id="prod-text" aria-label="历史脚本" readonly>'+esc(row.text)+'</textarea>'+
        openButton("打开来源选题",state.event_id,"topics",row.topic_id);
    }
    if(stage==="storyboards"){
      const parent=state.scripts.find(s=>s.id===row.script_id);
      body=parent?.format_version?Studio1820.boardDetail(state,row,editable):
        '<p>历史分镜</p><pre>'+esc(plain(row))+'</pre>'+openButton("打开来源脚本",state.event_id,"scripts",row.script_id);
    }
    if(stage==="prompts"){
      body='<p>关联脚本 v'+esc(row.script_version)+' · 分镜 v'+esc(row.storyboard_version)+' · '+esc(row.duration_seconds)+' 秒</p>'+
        (row.package?Studio1820.packageDetail(state,row,editable):'<p>历史提示词</p><pre>'+esc(row.text)+'</pre>');
    }
    if(stage==="plans") body='<p>负责人 '+esc(row.owner)+' · 截止 '+esc(row.due_date)+'</p><p>脚本 v'+esc(row.script_version)+' · 分镜 v'+esc(row.storyboard_version)+' · 提示词 v'+esc(row.prompt_version)+'</p>';
    return '<h3>'+esc(stage==="topics"||stage==="plans"?row.title:labels[stage]+' · v'+row.version)+'</h3>'+body+history(row);
  }
  function retryStage(action){
    if(["generate_topics","edit_topic","set_topic","generate_script"].includes(action))return "topics";
    if(["edit_script","regenerate_script","resize_script","measure_script","submit_script","review_script","generate_storyboard"].includes(action))return "scripts";
    if(["edit_storyboard","review_storyboard","generate_prompt"].includes(action))return "storyboards";
    return "prompts";
  }
  function render(){
    const list=state[activeStage]||[];
    const row=list.find(r=>r.id===selected[activeStage])||list.find(r=>r.current)||list[0];
    if(row) selected[activeStage]=row.id;
    const choices=list.length?'<label>选择记录<select id="prod-select">'+list.map((r,i)=>'<option value="'+esc(r.id)+'" '+(r.id===row.id?'selected':'')+'>'+esc((i+1)+'. '+display(r).slice(0,54)+' · '+ref(r))+'</option>').join('')+'</select></label>':'';
    const tabs=Object.entries(labels).slice(0,5).map(([k,v])=>'<button data-prod-stage="'+k+'" aria-pressed="'+(k===activeStage)+'">'+esc(v)+' <small>'+state[k].length+'</small></button>').join('');
    const gate=state.allow_script?'':'<p class="prod-warning" role="status">'+esc(state.gate_reason || "当前热点需要核验")+'</p>';
    const failure=state.failures?.length?'<details><summary>失败记录（最近 '+state.failures.length+' 次）</summary>'+state.failures.map(f=>'<p>'+esc(when(f.at))+' · '+esc(verbs[f.action])+' · '+esc(f.message)+' '+(canWrite()?openButton('返回该环节重试',state.event_id,retryStage(f.action),f.target_id):'')+'</p>').join('')+'</details>':'';
    modal("热点制作工作台",'<div id="prod-panel"><h3>'+esc(state.title)+'</h3><p class="prod-caption">'+esc(state.method)+' · 工作记录 v'+state.revision+'</p>'+gate+
      '<details><summary>选题来源（'+state.sources.length+'）</summary>'+state.sources.map(s=>'<p>'+link(s.title||s.platform,s.url)+' · '+esc(when(s.observed_at))+'</p>').join('')+'</details>'+
      (activeStage==="topics"&&state.topic_agent_version&&window.Agents1516?Agents1516.stateInputs(state):"")+
      '<nav class="prod-tabs" aria-label="制作环节">'+tabs+'</nav>'+choices+
      (row?detail(activeStage,row):'<p class="prod-empty">'+esc({topics:"尚未创建原创选题",scripts:"采纳选题并选择时长后可生成脚本",storyboards:"审核通过的脚本可进入分镜",prompts:"在分镜中生成 Seedance 提示词",plans:"选择已保存的提示词并填写负责人和截止日期"}[activeStage])+'</p>')+
      (activeStage==="topics"&&canWrite()&&state.allow_script?(state.topic_agent_version&&window.Agents1516?Agents1516.generator(state):
        !state.topics.some(r=>r.current)?btnP("生成差异化选题","generate_topics",true):""):"")+
      '<div class="prod-foot">'+btnP("导出流程记录","export")+btnP("重新读取","reload")+'</div>'+
      '<p id="prod-error" role="alert"></p>'+failure+'</div>');
    if(activeStage==="storyboards"&&row){
      const saved=state.prompts.find(p=>p.storyboard_id===row.id&&p.package)?.package.options;
      Studio1820.bindBoard(row,saved);
    }
    const compare=byId("prod-panel").querySelector(".prod-compare");
    if(compare && row){
      const entries=[...row.history,row];
      const draw=()=>{
        const revision=r=>[ref(r),plain(r),r.owner,r.due_date,r.note].filter(Boolean).join("\n");
        const both=Array.from(compare.querySelectorAll("select"),el=>revision(entries[Number(el.value)]));
        const content=compare.querySelector("[data-prod-diff]");
        content.innerHTML=both.map((v,i)=>'<pre aria-label="'+(i?'较新记录':'较早记录')+'">'+esc(v)+'</pre>').join('')+
          '<small>'+(both[0]===both[1]?'两次记录的正文和状态相同':'两次记录的正文或状态有变化')+'</small>';
      };
      compare.addEventListener("change",draw);draw();
    }
    byId("prod-select")?.addEventListener("change",e=>{selected[activeStage]=e.target.value;render()});
  }
  async function open(eventId,stage="topics",itemId=null){
    const seq=++loadId;
    activeStage=stage;selected={}; if(itemId)selected[stage]=itemId;
    lastRequest=null;working=false;state=null;
    modal("热点制作工作台",'<p role="status">正在读取制作记录…</p>');
    try{
      const [data]=await Promise.all([api(endpoint(eventId)),Studio1820.loadRegistry()]);
      if(seq===loadId&&byId("modal").open){state=data;render()}
    }catch(err){
      if(seq===loadId&&byId("modal").open)modal("热点制作工作台",'<p role="alert">'+esc(err.message)+'</p>'+openButton("重新读取",eventId,stage,itemId));
    }
  }
  function get(id){return byId(id)?.value||""}
  async function payload(a,target){
    const id=selected[activeStage], args={action:a,revision:state.revision}, script=state.scripts.find(s=>s.id===id);
    switch(a){
      case "generate_topics":return {...args,...(window.Agents1516?.genArgs()||{})};
      case "edit_topic":return {...args,topic_id:id,title:get("prod-title"),...(window.Agents1516?.editedFields(state.topics.find(t=>t.id===id))||{})};
      case "favorite_topic":return {...args,topic_id:id,enabled:!state.topics.find(t=>t.id===id)?.favorite};
      case "accept":case "reject":return {...args,action:"set_topic",topic_id:id,decision:a==="accept"?"accepted":"rejected",note:get("prod-note")};
      case "generate_script":return {...args,topic_id:id,duration_seconds:Number(get("prod-duration")),...Studio1820.scriptOptions()};
      case "save_script_shot":return {...args,action:"edit_script",script_id:id,shot_index:Number(target.dataset.index),patch:Studio1820.editedShot(target.dataset.index)};
      case "save_script_shots":return {...args,action:"edit_script",script_id:id,shots:script.shots.map((s,i)=>({...s,...Studio1820.editedShot(i)}))};
      case "regenerate_shot":return {...args,action:"regenerate_script",script_id:id,shot_index:Number(target.dataset.index)};
      case "regenerate_script":case "measure_script":return {...args,script_id:id};
      case "resize_script":return {...args,script_id:id,duration_seconds:Number(get("studio-resize"))};
      case "measure_recordings":return {...args,action:"measure_script",script_id:id,recordings:await Studio1820.recordings(script)};
      case "submit_script":case "generate_storyboard":return {...args,script_id:id};
      case "edit_script":return {...args,script_id:id,text:get("prod-text")};
      case "approve":case "return":return {...args,action:"review_script",script_id:id,approve:a==="approve",note:get("prod-note")};
      case "edit_storyboard":return {...args,storyboard_id:id,shots:Studio1820.boardChanges(state.storyboards.find(b=>b.id===id))};
      case "approve_board":case "return_board":return {...args,action:"review_storyboard",storyboard_id:id,approve:a==="approve_board",note:get("prod-note")};
      case "generate_prompt":return {...args,storyboard_id:id,options:Studio1820.promptOptions()};
      case "plan":return {...args,prompt_id:id,owner:get("prod-owner"),due_date:get("prod-due")};
      default:return args;
    }
  }
  async function command(a,target){
    if(!state || working)return;
    if(a==="reload"){await open(state.event_id,activeStage,selected[activeStage]);return}
    if(a==="export"){
      // Production history exports omit prompt payloads. Each prompt has its own verified version export.
      const {prompts,...record}=state;
      const blob=new Blob([JSON.stringify({...record,prompt_index:prompts.map(({id,version,state})=>({id,version,state}))},null,2)],{type:"application/json"}),url=URL.createObjectURL(blob),el=document.createElement("a");
      el.href=url;el.download="热点制作记录-"+state.event_id+".json";el.click();setTimeout(()=>URL.revokeObjectURL(url),1000);return;
    }
    const seq=loadId;working=true;
    const panel=byId("prod-panel");panel.setAttribute("aria-busy","true");
    const controls=[...panel.querySelectorAll("button,select,input,textarea")].map(el=>[el,el.disabled]);
    controls.forEach(([el])=>{el.disabled=true;});
    try{
      if(a==="copy_prompt"||a==="export_prompt"){
        await Studio1820.exportPrompt(state,state.prompts.find(p=>p.id===selected.prompts),a==="copy_prompt");
        if(seq===loadId){byId("prod-error").textContent="";toast(a==="copy_prompt"?"已复制完整提示词与素材清单":"已导出当前提示词包");}
        return;
      }
      Studio1820.ensureSaved(a,state[activeStage]?.find(r=>r.id===selected[activeStage]),target.dataset.index);
      const args=await payload(a,target);
      const fingerprint=JSON.stringify(args);
      if(lastRequest?.fingerprint!==fingerprint)lastRequest={fingerprint,key:crypto.randomUUID()};
      const next=await api(endpoint(state.event_id),"POST",{...args,request_id:lastRequest.key});
      if(seq!==loadId||!byId("modal").open)return;
      lastRequest=null; const oldId=selected[activeStage];
      if(a==="generate_topics"){
        const previous=new Set(state.topics.map(r=>r.id)),created=next.topics.find(r=>r.current&&!previous.has(r.id));
        if(created)selected.topics=created.id;
      }
      state=next;
      const transfer={generate_script:["scripts","topic_id"],generate_storyboard:["storyboards","script_id"],
          generate_prompt:["prompts","storyboard_id"],plan:["plans","prompt_id"]}[a];
      if(transfer){
        activeStage=transfer[0];
        const matches=state[activeStage].filter(r=>{
          if(r[transfer[1]]!==oldId||!r.current)return false;
          if(a!=="generate_script")return true;
          return r.duration_seconds===args.duration_seconds&&["target_platform","script_type","creative_brief","target_audience"].every(k=>!args[k]||r[k]===args[k]);
        });
        selected[activeStage]=matches.at(-1)?.id;
      }
      render();toast("已保存 · 工作记录 v"+state.revision);
      document.dispatchEvent(new CustomEvent("production14-saved",{detail:{event_id:state.event_id}}));
      if(["topics","scripts","seedance","production","retrospective"].includes(S.page))section(S.page);
    }catch(err){
      if(seq===loadId&&byId("prod-error")){
        if(err.exportVerificationFailed){
          const row=state.prompts.find(p=>p.id===selected.prompts);
          if(row?.package){
            row.package={...row.package,ready:false,checks:[{field:"当前版本导出复验",message:err.message,fix:"修复后重新读取当前版本。"}]};
            render();
          }
          byId("prod-error").textContent=err.message;
        }else{
          byId("prod-error").innerHTML=esc(err.message)+" "+btnP("重试本次操作",a,false,'data-index="'+esc(target.dataset.index||"")+'"');
        }
      }
    }finally{
      if(seq===loadId){working=false;panel.removeAttribute("aria-busy");controls.forEach(([el,disabled])=>{el.disabled=disabled;})}
    }
  }
  function openButton(label,event,stage,id){
    return '<button class="link" data-prod-open="'+esc(event)+'" data-stage="'+esc(stage)+'" data-item="'+esc(id||"")+'">'+esc(label)+'</button>';
  }
  function queueHTML(data){
    const blocks=[["待确认选题","pending_topics","topics"],["待审核脚本","pending_reviews","scripts"],["待制作提示词","pending_prompts","scripts"]];
    return '<section class="ops-panel"><div class="ops-panel-head"><h2>生产队列</h2></div><div class="prod-queue">'+blocks.map(([label,key,stage])=>{
      const rows=data?.[key]||[];
      return '<section><h3>'+esc(label)+' <span>'+rows.length+'</span></h3>'+(rows.slice(0,3).map(r=>openButton(r.title||r.event_title,r.event_id,stage,r.id)).join('')||'<p>暂无待办</p>')+'</section>';
    }).join('')+'</div></section>';
  }
  async function section(kind,page){
    const seq=++sectionId;
    try{
      const isReport=kind==="retrospective";
      const archive=kind==="scripts"&&location.hash==="#scriptHistory";
      const heading=Dashboard14.menuTitle(kind,labels[kind]);
      if(page==null)page=archive?Number(byId("workspace").querySelector("[data-script-history]")?.dataset.scriptHistory||1):1;
      const legacyKind={topics:"topic",scripts:"script",seedance:"prompt"}[kind];
      const [data,previous,studio]=await Promise.all([
        archive?Promise.resolve({}):api(isReport?"governance/records/publish_metric":"dashboard/production"),
        legacyKind?api("governance/records/"+legacyKind):Promise.resolve([]),
        kind==="seedance"?Studio1820.loadRegistry():Promise.resolve(null)
      ]);
      if(seq!==sectionId||S.page!==kind)return;
      const group={topics:"topics",scripts:"scripts",seedance:"prompts",production:"items"}[kind];
      const managed=data[group]||[];
      const ids=new Set(managed.map(r=>r.id));
      const historical=previous.filter(r=>!ids.has(r.id)).map(r=>({...r,legacy:true}));
      const rows=archive?previous:isReport?data:[...managed,...historical].sort((a,b)=>(b.saved_at||0)-(a.saved_at||0));
      const pages=Math.max(1,Math.ceil(rows.length/25));page=Math.min(pages,Math.max(1,page));
      const slice=rows.slice((page-1)*25,page*25);
      const tableMarkup=archive?table(["脚本原文","版本","时长","保存时间","来源"],slice.map(r=>[
          '<details><summary>'+esc(r.text?.slice(0,48)||r.id)+'</summary><pre>'+esc(r.text??"暂无文本")+'</pre></details>',
          "v"+esc(r.version),r.duration_seconds==null?"—":esc(r.duration_seconds)+" 秒",esc(when(r.saved_at)),link("查看原文",r.source_url)
        ]),"尚无已保存的脚本版本"):isReport?table(["发布内容","平台","观测时间","原始表现"],slice.map(r=>[link(r.external_id,r.published_url),esc(names[r.platform]||r.platform),esc(when(r.observed_at)),esc(JSON.stringify(r.metrics))]),"尚无已记录的发布表现"):
        table(["热点 / 产物","状态与版本",...(kind==="production"?["负责人","截止日期"]:["保存时间"])],slice.map(r=>[
          r.legacy?btn(r.idea||r.text?.slice(0,65)||"查看已保存记录","task",r.task_id||r.id,"link"):openButton((r.title||r.event_title)+(r.duration_seconds?" · "+r.duration_seconds+" 秒":""),r.event_id,group==="items"?"plans":group,r.id),
          r.legacy?esc("历史任务 · v"+r.version):esc(ref(r)),...(kind==="production"?[esc(r.owner),esc(r.due_date)]:[esc(when(r.saved_at))])]),"当前没有已保存的"+labels[kind]);
      const content=archive?'<div data-script-history="'+page+'">'+tableMarkup+'</div>':tableMarkup;
      byId("workspace").innerHTML=intro(heading)+(archive?"":Studio1820.entryPanel(kind,data,studio))+panel("共 "+rows.length+" 条",content+
        '<div class="prod-foot"><a href="#education">前往 AI 教培热榜</a>'+
        (page>1?'<button data-prod-page="'+(page-1)+'">上一页</button>':'')+'<span>'+page+' / '+pages+'</span>'+
        (page<pages?'<button data-prod-page="'+(page+1)+'">下一页</button>':'')+'</div>');
      if(!archive)Studio1820.bindEntry(kind,data,open);
    }catch(err){if(seq===sectionId&&S.page===kind)byId("workspace").innerHTML=intro(labels[kind])+panel("读取失败",'<p role="alert">'+esc(err.message)+'</p><button data-prod-page="'+page+'">重试</button>')}
  }
  function bind(){/* Production buttons are delegated so that table and drawer refreshes retain navigation. */}
  document.addEventListener("click",e=>{
    const target=e.target.closest("[data-prod-open],[data-prod-action],[data-prod-page],[data-prod-stage]");
    if(!target)return;
    if(target.hasAttribute("data-prod-open"))open(target.dataset.prodOpen,target.dataset.stage||"topics",target.dataset.item);
    else if(target.hasAttribute("data-prod-page"))section(S.page,Number(target.dataset.prodPage));
    else if(target.hasAttribute("data-prod-stage")&&!working&&state){activeStage=target.dataset.prodStage;render()}
    else if(target.hasAttribute("data-prod-action"))command(target.dataset.prodAction,target);
  });
  return {open,section,queueHTML,bind};
})();
