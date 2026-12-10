"use strict";
window.Studio1820 = (() => {
  const platformNames = {douyin:"抖音",xiaohongshu:"小红书",bilibili:"哔哩哔哩",weibo:"微博"};
  const scriptTypes = ["AI 知识科普","工具演示","教学口播","行业新闻","创意短片","剧情短片","课程宣传","品牌宣传","获客短视频"];
  const modeNames = {text_to_video:"文生视频",image_to_video:"图生视频",multimodal:"多模态参考",first_last_frame:"首尾帧",extend:"视频延长"};
  const purposeNames = {subject:"主体",scene:"场景",prop:"道具",motion:"动作",voice:"声音",first_frame:"首帧",last_frame:"尾帧",screen_recording:"真实录屏",music:"后期配乐",sound_effect:"后期音效"};
  const audioNames = {auto:"自动适配",postproduction:"后期配音",native:"原生音频",mixed:"原生与后期混合"};
  const continuityNames = {subject:"主体与人物",wardrobe:"服装与道具",scene:"场景",lighting:"光线与色彩",direction:"运动方向"};
  const shotNames = {role:"镜头功能",visual:"画面描述",action:"主体动作",narration:"台词 / 旁白",subtitle:"后期字幕",sound:"音效",transition:"转场",material_source:"素材来源"};
  const methodNames = {seedance:"Seedance 生成",screen_recording:"真实录屏",postproduction:"后期制作",mixed:"混合制作"};
  let registry = null;
  const options = (items,current) => Object.entries(items).map(([value,label])=>`<option value="${esc(value)}" ${value===String(current)?"selected":""}>${esc(label)}</option>`).join("");
  const choices = values => Object.fromEntries(values.map(x=>[x,x]));
  const field = (label,key,value,area=false) => `<label>${esc(label)}${area?`<textarea data-key="${key}" rows="2">${esc(value)}</textarea>`:`<input data-key="${key}" value="${esc(value)}">`}</label>`;
  const action = (name,key,extra="",primary=false) => `<button type="button" data-prod-action="${key}" ${extra}${primary?' class="primary"':""}>${esc(name)}</button>`;
  const read = (scope,key) => scope.querySelector(`[data-key="${key}"]`)?.value?.trim()||"";
  const lines = value => Array.isArray(value)?value.filter(Boolean).join("、"):value;
  const fact = (label,value) => `<div><dt>${esc(label)}</dt><dd>${esc(lines(value)||"—")}</dd></div>`;
  const sec = ms=>Number.isFinite(ms)?(ms/1000).toLocaleString("zh-CN",{maximumFractionDigits:3}):"—";
  const span = s=>`${sec(s.start_ms)}–${sec(s.end_ms)} 秒`;
  const ix = n=>`data-index="${n}"`;
  const empty = msg=>`<p class="minor">${esc(msg)}</p>`;
  const grid = body=>`<dl class="studio-facts">${body}</dl>`;
  const list = values=>values.length?`<ul class="studio-list">${values.map(v=>`<li>${v}</li>`).join("")}</ul>`:"";
  const duration = (id,n) => `<div class="studio-duration"><label>目标时长（秒）<input id="${id}" type="number" step="1" min="5" max="30" value="${esc(n)}"></label><div class="studio-presets" role="group" aria-label="快捷时长">${[5,10,15,20,25,30].map(d=>`<button type="button" data-duration-for="${id}" value="${d}" aria-pressed="${d===n}">${d} 秒</button>`).join("")}</div></div>`;

  function generator(topic) {
    const n=topic.recommended_duration||15;
    const current=topic.recommended_platforms?.find(p=>platformNames[p])||"douyin";
    return `<fieldset class="studio-block" id="studio-brief"><legend>编写短视频脚本</legend>
      ${duration("prod-duration",n)}
      <div class="studio-grid"><label>目标平台<select data-key="target_platform">${options(platformNames,current)}</select></label>
      <label>脚本类型<select data-key="script_type">${options(choices(scriptTypes),({"工具教学":"工具演示","实操教程":"教学口播","行业新闻解读":"行业新闻","课程获客":"课程宣传","创意展示":"创意短片"})[topic.direction]||"AI 知识科普")}</select></label>
      ${field("目标受众","target_audience",lines(topic.audience)||"")}${field("创意与表现方式","creative_brief",topic.original_expression||topic.exercise||topic.content_angle||"",true)}</div>
      ${action("生成指定时长脚本","generate_script","",true)}</fieldset>`;
  }
  function scriptOptions() {
    const form=document.getElementById("studio-brief");
    if(!form)return {};
    return Object.fromEntries(["target_platform","script_type","creative_brief","target_audience"].map(k=>[k,read(form,k)]).filter(([,v])=>v));
  }
  function checks(issues) {
    return list((issues||[]).map(e=>`<strong>${esc(e.field)}</strong> ${esc(e.message)}${e.fix?`<div>修复建议 · ${esc(e.fix)}</div>`:""}`));
  }
  function timingFor(script,shot) {
    const stamps = Array.isArray(script.timings)?script.timings:Object.values(script.timings||{});
    return stamps.find(item=>item.shot_id===shot.shot_id);
  }
  function shotDetail(script,s,i,editable) {
    const timing=timingFor(script,s), index=ix(i);
    const stamp=timing?`${sec(timing.duration_ms)} 秒`:(s.narration?"待实测":"无口播");
    const label=`镜头 ${i+1} · ${span(s)}`;
    const estimate=s.speech_estimate;
    const method={local_tts:"本机中文试读",human_recording:"真人录音"}[timing?.method];
    const budget=estimate?fact("初稿语速估算",sec(estimate.fast_ms)+"–"+sec(estimate.comfortable_ms)+" 秒"):"";
    const facts=grid(fact("实测口播",[stamp,method].filter(Boolean).join(" · "))+budget+fact("素材 ID",s.asset_ids)+fact("来源 ID",s.source_ids));
    const timingInput=(k,label)=>`<label>${label}<input type="number" data-key="${k}" step="1" value="${esc(s[k])}"></label>`;
    const editableShots=Object.entries(shotNames).filter(([k])=>k!=="role");
    const form=editable?`<div class="studio-grid">${timingInput("start_ms","开始（毫秒）")}${timingInput("end_ms","结束（毫秒）")}
      ${editableShots.map(([k,l])=>field(l,k,s[k],true)).join("")}
      ${assetSelector(s.asset_ids)}
      <label>可独立生成<select data-key="independent_generation">${options({true:"可以",false:"需要其他素材或后期"},String(s.independent_generation))}</select></label></div>
      <div class="studio-button-row">${action("保存这一镜","save_script_shot",index)}${action("重新生成这一镜","regenerate_shot",index)}</div>`:
      grid(editableShots.map(([k,l])=>fact(l,s[k])).join("")+fact("可独立生成",s.independent_generation?"可以":"需要其他素材或后期"));
    return `<details class="studio-shot" data-script-shot="${i}" ${i===0?"open":""}><summary><b>${esc(label)}</b> <span>${esc(s.role||"")}</span></summary>
      <div class="studio-shot-body">${facts}${form}</div></details>`;
  }
  function scriptDetail(script,editable) {
    const v=script.validation||{}, scriptAudit=editable && script.state==="review" && admin();
    const draftEdit=editable && script.state!=="review";
    const summary=grid(fact("目标平台",platformNames[script.target_platform]||script.target_platform)+fact("类型",script.script_type)+
      fact("目标受众",script.target_audience)+fact("视频目标",script.video_goal)+fact("唯一核心知识点",script.core_point)+fact("开场钩子",script.opening_hook)+
      fact("创意",script.creative_brief)+fact("行动引导",script.cta)+fact("风险提示",script.risks||script.risk_notes)+fact("来源 ID",script.source_ids));
    const audit=scriptAudit?`<label>审核意见<textarea id="prod-note" rows="2"></textarea></label>
        ${action("已对照原文核对知识点、画面、字幕及口播，通过审核","approve",v.can_submit?"":"disabled",true)}${action("退回修改","return")}`:"";
    const fields=script.shots.map((s,i)=>shotDetail(script,s,i,draftEdit)).join("");
    const speech=script.shots.filter(s=>s.narration?.trim());
    const microphone=speech.length?`<details class="studio-block"><summary>使用真人试读录音</summary>
      <p class="minor">按当前台词为每个有声镜头提供一段真实 PCM WAV 录音。</p>
      ${speech.map(s=>`<label>镜头 ${script.shots.indexOf(s)+1} · ${esc(s.narration)}<input type="file" accept=".wav,audio/wav" data-recording="${esc(s.shot_id)}"></label>`).join("")}
      ${action("校验试读录音","measure_recordings")}</details>`:"";
    const ready=v.timeline_ok&&v.measured_ok&&v.can_submit;
    return `<section class="studio-block"><h4>${esc(script.duration_seconds)} 秒 · 脚本简报</h4>${summary}</section>
      <section class="studio-block" data-script-validation><h4>制作前校验</h4>${grid(fact("镜头时间轴",v.timeline_ok?"通过":"待修订")+fact("口播实测",v.measured_ok?"通过":"待实测或调整")+fact("审核准入",ready?"可以送审":"草稿"))}
      ${checks(v.issues)}${checks(v.warnings)}</section><section><h4>逐镜头时间轴</h4>${fields}</section>
      <details><summary>查看全片口播</summary><textarea readonly id="prod-text" aria-label="全片口播">${esc(script.shots.map(s=>s.narration).filter(Boolean).join("\n"))}</textarea></details>
      ${draftEdit?`<section class="studio-block"><h4>调整与试读</h4><div class="studio-button-row">${action("保存全部镜头","save_script_shots")}${action("重新生成全稿","regenerate_script")}</div>
      ${duration("studio-resize",script.duration_seconds)}${action("按新时长改编","resize_script")}
      <div class="studio-button-row">${action("本机中文试读并测时","measure_script","",true)}</div>${microphone}</section>`:""}
      <div class="studio-button-row">${editable&&script.state==="draft"?action("提交脚本审核","submit_script",ready?"":"disabled",true):""}${audit}
      ${editable&&script.state==="approved"?action("生成分镜","generate_storyboard","",true):""}</div>`;
  }
  function editedShot(index) {
    const el=document.querySelector(`[data-script-shot="${index}"]`);
    const patch={};
    for(const input of el.querySelectorAll("[data-key]")){
      const key=input.dataset.key;
      if(key==="asset_ids"){patch.asset_ids=[...input.selectedOptions].map(o=>o.value);continue;}
      patch[key]=key==="independent_generation"?input.value==="true":key.endsWith("_ms")?Number(input.value):input.value.trim();
    }
    return patch;
  }
  function ensureSaved(action,row,index) {
    if(row?.format_version && row.shots && !["save_script_shots","edit_script"].includes(action)){
      const changed=[...document.querySelectorAll("[data-script-shot]")].filter(el=>el.querySelector("[data-key]")).map(el=>Number(el.dataset.scriptShot))
        .filter(i=>Object.entries(editedShot(i)).some(([k,v])=>JSON.stringify(v)!==JSON.stringify(row.shots[i][k])));
      if(changed.some(i=>action!=="save_script_shot"||i!==Number(index)))throw new Error("镜头有未保存修改，请先保存全部镜头。");
    }
    if(["approve_board","return_board","generate_prompt"].includes(action) && document.querySelector("[data-board-shot] [data-key]")){
      const changes=boardChanges(row);
      if(changes.some((s,i)=>Object.entries(s).some(([k,v])=>JSON.stringify(v)!==JSON.stringify(row.shots[i][k]))))
        throw new Error("分镜有未保存修改，请先保存分镜并审核当前版本。");
    }
  }
  async function recordings(script) {
    const fields=document.querySelectorAll("[data-recording]");
    const result=[];
    let total=0;
    for(const input of fields){
      const shot=script.shots.find(s=>s.shot_id===input.dataset.recording), f=input.files[0];
      if(!f)throw new Error("请选择镜头 "+(script.shots.indexOf(shot)+1)+" 的试读录音");
      total+=f.size;
      if(f.size>2*1024*1024||total>5*1024*1024)throw new Error("每段录音最多 2 MiB，合计最多 5 MiB。请使用单声道 PCM WAV。");
      const audio=await new Promise((resolve,reject)=>{
        const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(",")[1]);
        reader.onerror=()=>reject(new Error("无法读取录音文件"));reader.readAsDataURL(f);
      });
      result.push({shot_id:shot.shot_id,narration_sha256:shot.narration_sha256,audio_base64:audio});
    }
    return result;
  }
  async function loadRegistry() {
    try{
      const data=await api("seedance/studio");
      registry={...data,models:data.models||[],assets:data.assets||[]};
    }catch(err){
      registry={models:[],assets:[],loadError:err.message};
    }
    return registry;
  }
  function modelPanel(r=registry) {
    if(!r)return ProgressUI.loading("本机模型注册信息");
    if(r.loadError)return `<p role="alert" class="prod-warning">模型与素材读取失败 · ${esc(r.loadError)}</p>`;
    if(!r.models.length)return empty("本机尚无可用的已验证模型档位。登记接入平台的能力验证记录后可重新检查。");
    return r.models.map(m=>`<details><summary>${esc(m.label||m.model_id)} · ${esc(m.model_id)}</summary>
      <p class="minor">验证时间 ${esc(when(m.verified_at))} · 到期时间 ${esc(when(m.expires_at))}</p>
      ${table(["模式","时长","比例","分辨率","原生音频","实测多镜头","实测参考数","实测参考类型","首尾帧","验证回执"],(m.capabilities||[]).map(c=>[
        esc(modeNames[c.mode]||c.mode),esc(sec(c.duration_ms))+" 秒",esc(c.ratio),esc(c.resolution),c.native_audio?"支持":"—",c.multi_shot?"支持":"—",esc(c.max_references??"—"),esc((c.reference_types||[]).join("、")||"—"),esc([c.first_frame?"首帧":"",c.last_frame?"尾帧":""].filter(Boolean).join("、")||"—"),esc(c.evidence_id||"—")
      ]),"尚无可使用的能力记录")}</details>`).join("");
  }
  function menus(saved) {
    const r=registry||{models:[],assets:[]};
    return `<label>已验证模型档位<select id="studio-model">${r.models.length?options(Object.fromEntries(r.models.map(m=>[m.model_id,m.label||m.model_id])),saved.model_id||r.models[0].model_id):'<option value="">暂无已验证档位</option>'}</select></label>
      <label>生成模式<select id="studio-mode"></select></label>
      <label>画面比例<select id="studio-ratio"></select></label>
      <label>分辨率<select id="studio-resolution"></select></label>
      <label>声音策略<select id="studio-audio"></select></label>`;
  }
  function refreshMenus(saved={}) {
    const el = id=>document.getElementById("studio-"+id);
    if(!el("model"))return;
    const caps=registry?.models.find(m=>m.model_id===el("model").value)?.capabilities||[];
    const populate=(id,values,labels,fallback)=>{
      const select=el(id);
      const current=saved[id==="audio"?"audio_strategy":id]||select.value||fallback;
      select.innerHTML=options(labels,values.includes(current)?current:values.includes(fallback)?fallback:values[0]);
    };
    const unique=(rows,key)=>Array.from(new Set(rows.map(r=>r[key]).filter(Boolean)));
    const modes=unique(caps,"mode");populate("mode",modes,{"":"按模型适配",...Object.fromEntries(modes.map(k=>[k,modeNames[k]||k]))},"");
    const forMode=caps.filter(c=>!el("mode").value||c.mode===el("mode").value);
    const ratios=unique(forMode,"ratio");
    populate("ratio",ratios.length?ratios:["9:16"],choices(ratios.length?ratios:["9:16"]),"9:16");
    const forRatio=forMode.filter(c=>c.ratio===el("ratio").value);
    const resolutions=unique(forRatio,"resolution");populate("resolution",resolutions,{"":"按模型适配",...choices(resolutions)},"");
    const audio=forRatio.some(c=>(!el("resolution").value||c.resolution===el("resolution").value)&&c.native_audio)?audioNames:{auto:audioNames.auto,postproduction:audioNames.postproduction};
    populate("audio",Object.keys(audio),audio,"auto");
  }
  function bindingRow(board,existing={}) {
    const assets=registry?.assets||[];
    return `<div class="studio-binding" data-binding>
      <label>镜头<select data-key="shot_index">${options(Object.fromEntries(board.shots.map((_,i)=>[i,"镜头 "+(i+1)])),existing.shot_index??0)}</select></label>
      <label>素材文件<select data-key="asset_id"><option value="">选择已登记文件</option>${options(Object.fromEntries(assets.map(a=>[a.asset_id,a.filename+" · "+a.type])),existing.asset_id)}</select></label>
      <label>使用方式<select data-key="purpose"></select></label><button type="button" data-remove-binding>移除</button></div>`;
  }
  function refreshPurpose(row,preferred) {
    const choice=row.querySelector('[data-key="purpose"]');
    const asset=registry?.assets.find(a=>a.asset_id===read(row,"asset_id"));
    const uses=Array.isArray(asset?.uses)?asset.uses.filter(u=>Object.hasOwn(purposeNames,u)):[];
    choice.innerHTML=options(uses.length?Object.fromEntries(uses.map(k=>[k,purposeNames[k]])):{"":"选择获授权用途"},preferred);
  }
  function boardComposer(board,saved={}) {
    const binds=saved.bindings||[];
    return `<fieldset class="studio-block" id="studio-options"><legend>Seedance 导演设置</legend>
      <div class="studio-grid">${menus(saved)}</div>${modelPanel()}
      <details><summary>人物与场景一致性</summary><div class="studio-grid">${Object.entries(continuityNames).map(([key,label])=>field(label,key,saved.consistency?.[key]||"")).join("")}</div></details>
      <details ${binds.length?"open":""}><summary>参考素材与首尾帧</summary>
      <div id="studio-bindings">${binds.map(b=>bindingRow(board,b)).join("")}</div>
      ${registry?.assets.length?'<button type="button" data-add-binding>绑定已登记素材</button>':empty("尚无已获授权的本机素材。如需引用文件，请先登记实际文件与用途。")}</details>
      ${action("生成提示词并检查可行性","generate_prompt","",true)}</fieldset>`;
  }
  function bindBoard(board,saved={}) {
    const form=document.getElementById("studio-options");
    if(!form)return;
    refreshMenus(saved);
    for(const [i,row] of [...form.querySelectorAll("[data-binding]")].entries())refreshPurpose(row,saved.bindings?.[i]?.purpose);
    form.addEventListener("change",event=>{
      if(["studio-model","studio-mode","studio-ratio","studio-resolution"].includes(event.target.id))refreshMenus();
      if(event.target.matches('[data-key="asset_id"]'))refreshPurpose(event.target.closest("[data-binding]"));
    });
    form.addEventListener("click",event=>{
      if(event.target.closest("[data-add-binding]")){
        const rows=form.querySelector("#studio-bindings");rows.insertAdjacentHTML("beforeend",bindingRow(board));refreshPurpose(rows.lastElementChild);
      }
      if(event.target.closest("[data-remove-binding]"))event.target.closest("[data-binding]").remove();
    });
  }
  function promptOptions() {
    const form=document.getElementById("studio-options");
    const result={};
    for(const [id,key] of Object.entries({model:"model_id",mode:"mode",ratio:"ratio",resolution:"resolution",audio:"audio_strategy"})){
      const v=document.getElementById("studio-"+id).value;if(v)result[key]=v;
    }
    const bindings=[...form.querySelectorAll("[data-binding]")].map(row=>({asset_id:read(row,"asset_id"),purpose:read(row,"purpose"),shot_index:Number(read(row,"shot_index"))}));
    if(bindings.some(b=>!b.asset_id||!b.purpose))throw new Error("每条素材绑定均需选择实际文件和获授权的用途");
    result.bindings=bindings;
    result.consistency=Object.fromEntries(Object.keys(continuityNames).map(k=>[k,read(form,k)]).filter(([,v])=>v));
    return result;
  }
  function assetSelector(bound=[]) {
    const assets=registry?.assets||[];
    if(!assets.length&&!bound.length)return "";
    const all=new Map(assets.map(a=>[a.asset_id,a.filename]));
    for(const id of bound)if(!all.has(id))all.set(id,id+"（需重新核验）");
    return `<label>镜头使用的素材文件<select multiple data-key="asset_ids" size="${Math.min(4,all.size)}">
      ${[...all].map(([id,label])=>`<option value="${esc(id)}" ${bound.includes(id)?"selected":""}>${esc(label)}</option>`).join("")}</select></label>`;
  }
  function boardChanges(board) {
    return [...document.querySelectorAll("[data-board-shot]")].map((el,i)=>{
      const shot={...board.shots[i]};
      for(const f of el.querySelectorAll("[data-key]")){
        const k=f.dataset.key;
        if(k==="asset_ids")shot[k]=[...f.selectedOptions].map(o=>o.value);
        else shot[k]=k==="independent_generation"?f.value==="true":f.value.trim();
      }
      return shot;
    });
  }
  function boardDetail(state,board,editable) {
    const parent=state.scripts.find(s=>s.id===board.script_id);
    const approved=board.state==="approved";
    const currentPackage=[...state.prompts].reverse().find(p=>p.storyboard_id===board.id&&p.package)?.package;
    const body=board.shots.map((s,i)=>{
      const shot=parent.shots.find(ss=>ss.shot_id===s.shot_id)||parent.shots[i]||{};
      const locked=grid(fact("已审口播",s.narration)+fact("后期字幕",s.subtitle||shot.subtitle));
      const visualKeys=["visual","action","sound","transition","material_source"];
      const direction=editable?`<div class="studio-grid">${visualKeys.map(k=>field(shotNames[k],k,s[k]||shot[k],true)).join("")}
        ${assetSelector(s.asset_ids||[])}
        <label>可独立生成<select data-key="independent_generation">${options({true:"可以",false:"需要其他素材或后期"},String(s.independent_generation))}</select></label></div>`:
        grid(visualKeys.map(k=>fact(shotNames[k],s[k]||shot[k])).join(""));
      return `<details class="studio-shot" data-board-shot="${i}" ${i===0?"open":""}><summary>镜头 ${i+1} · ${esc(span(shot))}</summary>
        <div class="studio-shot-body">${locked}${direction}</div></details>`;
    }).join("");
    const audit=editable&&admin()&&!approved?`<div class="studio-button-row"><label>分镜审核意见<textarea id="prod-note" rows="2"></textarea></label>${action("审核通过分镜","approve_board","",true)}${action("退回分镜","return_board")}</div>`:"";
    return `<section class="studio-block"><h4>分镜审核</h4>${grid(fact("脚本版本","v"+board.script_version)+fact("分镜版本","v"+board.version)+fact("审核状态",approved?"已通过":board.state==="rejected"?"已退回":"待审核")+fact("审核意见",board.note))}
      ${body}${editable?action("保存分镜修改","edit_storyboard"):""}${audit}<div>${backToScript(state,board)}</div></section>${editable&&approved?boardComposer(board,currentPackage?.options||{}):""}`;
  }
  function backToScript(state,board) {
    return `<button class="link" data-prod-open="${esc(state.event_id)}" data-stage="scripts" data-item="${esc(board.script_id)}">返回脚本查看或修改</button>`;
  }
  function timedRows(rows) {
    if(!Array.isArray(rows))return esc(rows||"—");
    return list(rows.map(r=>typeof r==="string"?esc(r):`${esc(r.at_ms!=null?sec(r.at_ms)+" 秒":span(r))} · ${esc(r.text||"—")}${r.delivery?" · "+esc(audioNames[r.delivery]||r.delivery):""}`))||empty("无");
  }
  function packageDetail(state,row,editable) {
    const pack=row.package,post=pack.postproduction||{};
    const order=state.plans.find(p=>p.prompt_id===row.id&&p.prompt_version===row.version);
    const manifest=table(["文件名","类型","授权用途","引用镜头","素材 ID"],(pack.assets||[]).map(a=>[
      esc(a.filename),esc(a.type),esc((a.uses||[]).map(k=>purposeNames[k]||k).join("、")),esc((a.bindings||[]).map(b=>"第 "+(b.shot_index+1)+" 镜 · "+(purposeNames[b.purpose]||b.purpose)).join("；")||"—"),esc(a.asset_id)
    ]),"本片没有已绑定的参考素材");
    const plan=editable&&pack.ready?`<fieldset class="studio-block"><legend>制作排期</legend>
      <div class="studio-grid"><label>负责人<input id="prod-owner" value="${esc(order?.owner)}"></label><label>截止日期<input type="date" id="prod-due" value="${esc(order?.due_date)}"></label></div>
      ${action(order?"更新排期":"加入制作计划","plan")}</fieldset>`:"";
    const params=pack.model_parameters||{};
    const output=pack.ready&&row.current?`<div class="studio-button-row">${action("复制完整提示词与素材清单","copy_prompt","",true)}${action("导出提示词包","export_prompt")}</div>`:"";
    return `<section class="studio-block" data-prompt-check><h4>${pack.ready&&row.current?"可复制制作提示词":"提示词草稿 · 待修复"}</h4>
      ${checks(pack.checks)}${output}
      <button class="link" data-prod-open="${esc(state.event_id)}" data-stage="storyboards" data-item="${esc(row.storyboard_id)}">返回分镜设置</button></section>
      <section class="studio-block"><h4>全片提示词</h4><pre>${esc(pack.global_prompt)}</pre>
      ${grid(Object.entries(pack.consistency||{}).map(([k,v])=>fact(continuityNames[k]||k,v)).join(""))}</section>
      <section><h4>逐镜头提示词</h4>${(pack.shot_prompts||[]).map((s,i)=>`<details class="studio-shot" ${i===0?"open":""}><summary>镜头 ${i+1} · ${esc(span(s))}</summary>
      <div class="studio-shot-body"><p>${esc(methodNames[s.production_method]||s.production_method)} · ${s.independently_renderable?"已验证可单镜生成":"按可行分段或后期执行"}</p><pre>${esc(s.prompt)}</pre>${grid(fact("素材 ID",s.asset_ids))}</div></details>`).join("")}</section>
      <section class="studio-block"><h4>生成参数与分段</h4>
      ${grid(fact("模型",params.model_id||pack.options?.model_id)+fact("时长",row.duration_seconds+" 秒")+fact("画面比例",params.ratio||pack.options?.ratio)+fact("分辨率",params.resolution)+fact("生成模式",modeNames[pack.options?.mode]||pack.options?.mode||"按各段实测组合")+fact("声音策略",audioNames[post.audio_strategy]||post.audio_strategy))}
      ${(pack.segments||[]).map((s,i)=>`<details><summary>片段 ${i+1} · ${esc(span(s))} · 镜头 ${esc((s.shot_indices||[]).map(k=>k+1).join("、"))}</summary>
        ${s.model_parameters?grid(fact("档位",s.model_parameters.model_id)+fact("模式",modeNames[s.model_parameters.mode]||s.model_parameters.mode)+fact("画幅与分辨率",[s.model_parameters.ratio,s.model_parameters.resolution])+fact("验证回执",s.model_parameters.capability_receipt)):empty("此段使用实录与后期")}
        <pre>${esc(s.prompt)}</pre></details>`).join("")||empty("当前没有通过校验的生成分段")}</section>
      <section class="studio-block"><h4>后期执行单</h4>${grid(fact("剪辑与录屏",post.editing))}<details><summary>逐镜音效与转场</summary><h5>音效</h5>${timedRows(post.sound)}<h5>转场</h5>${timedRows(post.transitions)}</details>
      <details><summary>字幕与配音文本</summary><h5>字幕</h5>${timedRows(post.subtitles)}<h5>配音</h5>${timedRows(post.voiceover)}</details></section>
      <section class="studio-block"><h4>素材清单</h4>${manifest}${pack.frame_references?.length?`<h5>首尾帧参考</h5>${list(pack.frame_references.map(f=>"镜头 "+(f.shot_index+1)+" · "+esc(purposeNames[f.purpose]||f.purpose)+" · "+esc(f.filename)))}`:""}</section>${plan}`;
  }
  function summary(row) {
    if(row.package)return JSON.stringify({global_prompt:row.package.global_prompt,shot_prompts:row.package.shot_prompts,postproduction:row.package.postproduction,options:row.package.options},null,2);
    if(row.shots?.some(s=>s.shot_id))return row.shots.map((s,i)=>[
      "镜头 "+(i+1)+" · "+span(s),...Object.entries(shotNames).map(([k,l])=>l+" · "+(s[k]||"—")),
      "可独立生成 · "+(s.independent_generation?"是":"否"),"素材 ID · "+(lines(s.asset_ids)||"—")
    ].join("\n")).join("\n\n");
    return "";
  }
  function download(payload,name) {
    const url=URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)],{type:"application/json"}));
    const el=document.createElement("a");el.href=url;el.download=name;el.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  async function exportPrompt(state,row,copy) {
    const path=`dashboard/events/${encodeURIComponent(state.event_id)}/prompts/${encodeURIComponent(row.id)}/export?version=${encodeURIComponent(row.version)}`;
    let pack;
    try{
      pack=await api(path);
      if(!pack.ready||!pack.full_prompt)throw new Error("当前版本尚未通过导出校验，请重新读取最新制作记录");
    }catch(err){
      err.exportVerificationFailed=true;throw err;
    }
    if(copy){
      await navigator.clipboard.writeText([pack.full_prompt,"\n模型与参数",JSON.stringify(pack.model_parameters,null,2),"\n分段与剪辑",JSON.stringify(pack.segments,null,2),JSON.stringify(pack.postproduction,null,2),"\n素材清单",JSON.stringify(pack.assets,null,2),"\n首尾帧",JSON.stringify(pack.frame_references,null,2)].join("\n"));
    }else download(pack,"Seedance-"+row.id+"-v"+row.version+".json");
  }
  function entryPanel(kind,data,r) {
    if(!["production","seedance"].includes(kind))return "";
    const isScript=kind==="production", stage=isScript?"topics":"storyboards";
    const rows=(data[stage]||[]).filter(x=>x.current&&(isScript?x.state==="accepted":true));
    const chooser=rows.length?`<label>${isScript?"已采纳选题":"已保存分镜"}<select id="studio-entry">${rows.map((x,i)=>`<option value="${i}">${esc(x.title||x.event_title||x.id)} · v${esc(x.version)}</option>`).join("")}</select></label>
      <button type="button" class="primary" data-studio-launch>${isScript?"打开选题编写脚本":"打开分镜准备提示词"}</button>`:
      (isScript?empty("暂无已采纳选题。")+ '<a href="#fusion">前往原创视频项目工作区</a>':empty("暂无可进入工作台的分镜。")+'<a href="#production">前往生产排期管理</a>');
    return panel(isScript?"短视频编剧 Agent":"Seedance 提示词 Agent",`<div class="studio-entry"><div class="studio-button-row">${chooser}</div>
      ${!isScript?`<details ${r?.models?.length?"":"open"}><summary>已验证模型档位</summary>${modelPanel(r)}</details>`:""}</div>`);
  }
  function bindEntry(kind,data,open) {
    const el=document.querySelector("[data-studio-launch]");if(!el)return;
    const isScript=kind==="production",stage=isScript?"topics":"storyboards";
    const rows=(data[stage]||[]).filter(x=>x.current&&(isScript?x.state==="accepted":true));
    el.onclick=()=>{const row=rows[Number(document.getElementById("studio-entry").value)];if(row)open(row.event_id,stage,row.id);};
  }
  document.addEventListener("click",event=>{
    const button=event.target.closest("[data-duration-for]");
    if(!button)return;
    const input=document.getElementById(button.dataset.durationFor);
    input.value=button.value;input.dispatchEvent(new Event("input",{bubbles:true}));
  });
  document.addEventListener("input",event=>{
    const box=event.target.closest(".studio-duration");
    if(box)box.querySelectorAll("[data-duration-for]").forEach(b=>b.setAttribute("aria-pressed",String(b.value===event.target.value)));
  });
  return {generator,scriptOptions,scriptDetail,editedShot,recordings,loadRegistry,boardDetail,bindBoard,promptOptions,
    packageDetail,summary,exportPrompt,entryPanel,bindEntry,boardChanges,ensureSaved};
})();
