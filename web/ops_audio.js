"use strict";
(()=>{
 const {define,button,field,pick,filters,hint,pager,dialog,post}=LocalOps;
 const source=r=>btn(r.title||r.id,"item",r.id,"link")+" "+link("原文",r.url)+(r.source?hint(r.source):"");
 function render({key,data:d,query:q}){
   const voice=key==="voiceAnalysis";
   const rows=voice?table(["视频与依据","时长 · 秒","峰值 / RMS · dBFS","低电平占比","满幅采样点","分析时间"],d.items.map(r=>[
     source(r),r.duration,(r.peak_dbfs??"—")+" / "+(r.rms_dbfs??"—"),r.quiet_pct+"%",r.clipped,when(r.created_at)
   ]),"尚无授权的人声测量。仅保存统计值，不留存音频。"):
   table(["曲名与署名","使用视频数","可核对样本"],d.items.map(r=>[
     esc(r.track)+" · "+esc(r.artist),r.count,'<details><summary>查看视频</summary>'+r.examples.map(x=>source(x)+" · "+when(x.created_at)).join("<br>")+"</details>"
   ]),"尚未登记可核验的曲目信息。没有授权榜单时，不推断全网排名。");
   return [canWrite()&&d.videos.length?button(voice?"测量人声":"登记曲目信息","add","","primary"):"",
     filters(pick("视频平台","platform",{"":"全部平台",douyin:"抖音",bilibili:"哔哩哔哩",xiaohongshu:"小红书"},q.platform))+
     hint(voice?"每 100 毫秒计算均方根电平，低于 −40 dBFS 记为低电平，不等于实际停顿。满幅采样可能提示削波。静音不显示分贝值。":
     "按已核对的曲名和署名统计本地样本，按使用视频数排序。每条视频仅保留最新一条主曲目归属参与统计。仅研究元数据，不提供播放或使用许可。")+
     panel(voice?"独立配音测量":"样本内使用频次",rows+pager(d))];
 }
 function act({key,data}){
   const voice=key==="voiceAnalysis";
   const inputs=pick("关联原视频","content_id",Object.fromEntries(data.videos.map(r=>[r.id,(names[r.platform]||"")+" · "+(r.title||r.id)])))+
     (voice?'<label>独立人声 · 单声道 16 位 PCM WAV，最多 5 MB<input type="file" name="file" accept=".wav" required></label><label><input type="checkbox" name="consent" required>我确认仅含人声且已获本次分析授权</label>':
       field("曲名","track","","required")+field("署名","artist","","required"))+field(voice?"人声授权依据":"原视频标注或授权清单依据","source","","required maxlength=200");
   dialog(voice?"测量独立人声":"登记视频主曲目",inputs,async f=>{
     if(!voice)return post(key,{action:"attribute",...f});
     if(f.file.size>5*1024*1024)throw Error("请使用 5 MB 以内的文件");
     const wav=await new Promise((resolve,reject)=>{
       const reader=new FileReader();reader.onload=()=>resolve(reader.result.split(",")[1]);reader.onerror=()=>reject(Error("读取失败"));reader.readAsDataURL(f.file);
     });
     return post(key,{action:"measure",source:f.source,content_id:f.content_id,wav,authorized_speech_only:f.consent==="on"});
   });
 }
 define(["voiceAnalysis","musicAnalysis"],render,act);
})();
