"use strict";
(()=>{
 const {define,button,field,pick,filters,hint,pager,dialog,post,stats}=LocalOps;
 function ready(video,event){
   return new Promise((resolve,reject)=>{
     const end=()=>{
       clearTimeout(timer);video.removeEventListener(event,ok);video.removeEventListener("error",bad);
     };
     const ok=()=>{end();resolve();};
     const bad=()=>{end();reject(Error("无法解码视频。请使用浏览器支持的、已授权的无声 MP4 或 WebM。"));};
     const timer=setTimeout(bad,10000);
     video.addEventListener(event,ok);video.addEventListener("error",bad);
   });
 }
 async function sample(file,form,progress){
   const video=document.createElement("video"),url=URL.createObjectURL(file);
   video.muted=true;video.preload="auto";
   const canvas=document.createElement("canvas");
   canvas.width=32;canvas.height=18;
   const ctx=canvas.getContext("2d",{willReadFrequently:true});
   try{
     const loaded=ready(video,"loadeddata");
     video.src=url;await loaded;
     if(!Number.isFinite(video.duration)||video.duration<=.5||!video.videoWidth)throw Error("视频时长或画面无效");
     const frames=[];
     for(let ms=0;ms<Math.min(60000,video.duration*1000);ms+=500){
       if(!form.isConnected||!$("#modal").open)throw Error("已取消");
       if(ms){const next=ready(video,"seeked");video.currentTime=ms/1000;await next;}
       ctx.drawImage(video,0,0,32,18);
       const rgb=ctx.getImageData(0,0,32,18).data;
       let gray="";
       for(let i=0;i<rgb.length;i+=4)gray+=String.fromCharCode(Math.round(.299*rgb[i]+.587*rgb[i+1]+.114*rgb[i+2]));
       frames.push({ms,gray:btoa(gray)});
       const total=Math.ceil(Math.min(60000,video.duration*1000)/500);
       progress.clientAdvance({stageIndex:1,pct:10+72*frames.length/total,detail:"逐帧抽取灰度样本",unitCurrent:frames.length,unitTotal:total,unitLabel:"帧"});
     }
     return frames;
   }finally{video.removeAttribute("src");video.load();URL.revokeObjectURL(url);}
 }
 function render({key,data:d,query:q}){
   const motion=key==="motion";
   const reports=d.items.map(r=>`<article><h3>${esc(r.title)}</h3>${link("原视频",r.url)} · ${when(r.created_at)}
     ${stats(r.metrics.map(m=>[m.label,(m.value??"—")+(m.unit||"")]))}
     ${r.insights.map(hint).join("")}${r.source?hint("授权依据 · "+r.source):""}
     <details><summary>抽样序列 · ${r.timeline.length} 个观测点</summary>${table(["时间 · 秒",motion?"帧间变化":"画面亮度"],r.timeline.map(t=>[t.ms/1000,t.value??"—"]))}</details></article>`).join("");
   return [canWrite()&&d.videos.length?button("分析本地画面","measure","","primary"):"",
     filters(field("视频标题","q",q.q))+hint("按 0.5 秒间隔取前 60 秒画面。"+(motion?"帧间变化可能来自转场、镜头移动或主体运动，不能据此认定具体特效。":"亮度和反差依据灰度样本计算，无法确定实际灯具或布光。"))+
     panel(motion?"画面变化记录":"亮度与明暗对比",(reports||hint(d.videos.length?"待提供授权画面。仅凭标题、封面无法测量。":"尚无可核对的视频快照。"))+pager(d))];
 }
 function act({key,data}){
   dialog("授权视频抽样",pick("对应的原视频","content_id",Object.fromEntries(data.videos.map(r=>[r.id,r.title||r.id])))+
     '<label>对应视频的无声画面文件<input type="file" name="file" accept="video/mp4,video/webm" required></label>'+
     field("画面授权与来源依据","source","","maxlength=160 required")+
     '<label><input name="confirm" type="checkbox" required>确认画面与所选视频对应，且有权进行本地分析</label>'+
     hint("浏览器抽取 32 × 18 灰度样本，仅发送到本机。一次保存动效和光影两份测量结果。")+'<div id="optics-progress-slot" data-progress-slot></div>',
     async(f,form)=>{
       return ProgressUI.run({title:"授权视频抽样分析",target:"#optics-progress-slot",stages:["读取视频","逐帧灰度抽样","计算曲线并入库"],task:async ctx=>{
       const frames=await sample(f.file,form,ctx);
       if(!form.isConnected||!$("#modal").open)throw Error("已取消");
       return ctx.api("ops/"+key,"POST",{action:"measure",content_id:f.content_id,source:f.source,frames},[82,100,2,3]);
       }});
     },"开始分析");
 }
 define(["motion","lighting"],render,act);
})();
