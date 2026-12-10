"use strict";
(()=>{
 const {define,button,field,pick,filters,hint,pager,dialog,post}=LocalOps;
 const source=r=>btn(r.title||r.id,"item",r.id,"link")+" "+link("原文",r.url)+(r.source?hint(r.source):"");
 const value=v=>esc(v??"—");
 function pauses(r){
   const summary=value(r.pause_seconds)+(r.pause_seconds==null?"":" 秒");
   if(!r.pause_intervals?.length)return summary;
   return "<details><summary>"+summary+" · "+r.pause_intervals.length+" 段</summary>"+
     r.pause_intervals.map(x=>value(x.start_sec)+"–"+value(x.end_sec)+" 秒").join("<br>")+"</details>";
 }
 function example(r){
   return "<article>"+source(r)+" · "+esc(names[r.platform]||r.platform)+" · "+when(r.created_at)+
     hint("平台使用量 "+(r.user_count??"—")+" · 热度 "+(r.hotness??"—"))+
     hint("情绪 "+(r.mood??"—")+" · 适用场景 "+(r.applicable_scenes??"—")+" · 授权说明 "+(r.license_scope??"—"))+"</article>";
 }
 function render({key,data:d,query:q}){
   const voice=key==="voiceAnalysis";
   const rows=voice?table(["视频与依据","时长 · 秒","语速 · 字/分","音色与情绪","人工停顿","低电平占比","峰值 / RMS · dBFS","满幅采样点","登记时间"],d.items.map(r=>[
     source(r)+hint(r.mode==="manual"?"人工核对":"人声测量"),value(r.duration),value(r.characters_per_minute),
     value(r.timbre)+hint(r.mood??"—"),pauses(r),r.quiet_pct==null?"—":value(r.quiet_pct)+"%",
     value(r.peak_dbfs)+" / "+value(r.rms_dbfs),value(r.clipped),when(r.created_at)
   ]),"尚无已核对的人声资料。"):
   table(["曲名与署名","样本视频数","最近登记平台","平台使用量 / 热度","情绪与适用场景","授权说明","可核对样本"],d.items.map(r=>[
     value(r.track)+" · "+value(r.artist),r.count,value(names[r.examples[0].platform]||r.examples[0].platform)+hint(when(r.examples[0].created_at)),
     value(r.user_count)+" / "+value(r.hotness),value(r.mood)+hint(r.applicable_scenes??"—"),value(r.license_scope),
     '<details><summary>查看视频</summary>'+r.examples.map(example).join("")+"</details>"
   ]),"尚未登记可核验的曲目信息。没有授权榜单时，不推断全网排名。");
   return [canWrite()&&d.videos.length?(voice?button("登记配音资料","annotate","","primary")+button("测量人声","add"):button("登记曲目信息","add","","primary")):"",
     filters(pick("视频平台","platform",{"":"全部平台",douyin:"抖音",bilibili:"哔哩哔哩",xiaohongshu:"小红书"},q.platform))+
     hint(voice?"每条视频展示最近一次登记。语速、音色、情绪与停顿由人工核对。独立人声测量每 100 毫秒计算均方根电平，低于 −40 dBFS 记为低电平，不能直接视为停顿。满幅采样可能提示削波。":
     "按本地样本视频数排序，每条视频只统计最新登记的主曲目。平台指标和授权说明取最近一条登记，展开可核对各视频记录。登记信息不代表已获使用许可。")+
     panel(voice?"配音资料与测量":"样本内使用频次",rows+pager(d))];
 }
 function act({key,data},action,id){
   const voice=key==="voiceAnalysis";
   if(id&&!data.videos.some(r=>String(r.id)===id))throw Error("原视频不在当前列表，请先核实作品。");
   const video=pick("关联原视频","content_id",Object.fromEntries(data.videos.map(r=>[r.id,(names[r.platform]||"")+" · "+(r.title||r.id)])),id);
   if(voice&&action==="annotate"){
     const fields=video+field("核对片段时长（秒）","duration","","required type=number min=0.001 max=86400 step=any")+
       field("语速（字/分）","characters_per_minute","","type=number min=0 max=10000 step=any")+
       field("音色","timbre","","maxlength=120")+field("情绪","mood","","maxlength=60")+
       field("停顿区间（秒）","pause_intervals","",'placeholder="0.5-1.2，3-3.8"')+
       field("停顿总时长（秒，填区间可自动计算）","pause_seconds","","type=number min=0 step=any")+
       field("核对依据","source","","required maxlength=200")+hint("仅登记人工核实的资料，未知项留空。提交后该视频展示本次登记。");
     return dialog("登记配音资料",fields,f=>{
       const raw=f.pause_intervals.trim();
       f.pause_intervals=raw?raw.split(/[,，]/).map(pair=>{
         const match=pair.match(/^\s*(\d+(?:\.\d+)?)\s*[-–—]\s*(\d+(?:\.\d+)?)\s*$/);
         if(!match)throw Error("请按 0.5-1.2，3-3.8 的格式填写停顿区间");
         return {start_sec:Number(match[1]),end_sec:Number(match[2])};
       }):null;
       return post(key,{action:"annotate",...f});
     });
   }
   const inputs=video+
     (voice?'<label>独立人声 · 单声道 16 位 PCM WAV，最多 5 MB<input type="file" name="file" accept=".wav" required></label><label><input type="checkbox" name="consent" required>我确认仅含人声且已获本次分析授权</label>':
       field("曲名","track","","required maxlength=120")+field("署名","artist","","required maxlength=120")+
       field("平台使用量（选填）","user_count","","type=number min=0 max=1000000000000 step=1")+
       field("平台热度（选填）","hotness","","type=number min=0 max=1000000000000 step=any")+
       field("情绪（选填）","mood","","maxlength=60")+field("适用场景（选填）","applicable_scenes","","maxlength=200")+
       field("授权范围或限制（选填）","license_scope","","maxlength=300"))+
     field(voice?"人声授权依据":"原视频标注、平台数据或授权清单依据","source","","required maxlength=200");
   dialog(voice?"测量独立人声":"登记视频主曲目",inputs,async f=>{
     if(!voice)return post(key,{action:"attribute",...f});
     if(f.file.size>5*1024*1024)throw Error("请使用 5 MB 以内的文件");
     return ProgressUI.run({title:"测量独立人声",stages:["读取 WAV","100ms 电平与削波检测","保存测量报告"],task:async ctx=>{
     const wav=await new Promise((resolve,reject)=>{
       const reader=new FileReader();reader.onprogress=e=>{if(e.lengthComputable)ctx.clientAdvance({stageIndex:0,pct:20*e.loaded/e.total,detail:"读取 WAV"});};reader.onload=()=>resolve(reader.result.split(",")[1]);reader.onerror=()=>reject(Error("读取失败"));reader.readAsDataURL(f.file);
     });
     return ctx.api("ops/"+key,"POST",{action:"measure",source:f.source,content_id:f.content_id,wav,authorized_speech_only:f.consent==="on"},[20,100,0,3]);
     }});
   });
 }
 define(["voiceAnalysis","musicAnalysis"],render,act);
})();
