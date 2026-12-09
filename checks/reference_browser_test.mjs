// Offline browser verification. Only original geometric shapes; no network or audio.
import {Browser,cards,observe,searchURL} from "../intelligence/reference_browser.mjs";
import assert from "node:assert/strict";
import {mkdtemp,rm,writeFile} from "node:fs/promises";
import {tmpdir} from "node:os";
import {join} from "node:path";
const dir=await mkdtemp(join(tmpdir(),"ref-chrome-"));
const b=new Browser(dir,true);
try{
  const tab=await b.tab("fixture");
  const siteCases=[
    ["douyin",'<li><a href="https://www.douyin.com/video/1234"><h3>有原始链接</h3><span data-e2e="like-count">23</span></a></li>'],
    ["bilibili",'<div class="bili-video-card"><a href="https://www.bilibili.com/video/BV1234567890/"><h3>字幕案例</h3><span class="bili-video-card__stats__duration">01:13</span></a></div>'],
    ["xiaohongshu",'<section class="note-item"><a href="https://www.xiaohongshu.com/search_result/0123456789abcdeffedcba98?xsec_token=example&amp;noise=1"><i class="play-icon"></i><span class="title">动效案例</span><span class="like-wrapper"><span class="count">1.3万</span></span></a></section><section class="note-item"><a href="https://www.xiaohongshu.com/explore/100000000000000000000000">图文</a></section>']
  ];
  for(const [site,html] of siteCases){
    await tab.evaluate(html=>{document.body.innerHTML=html+html;},[html]);
    const result=await tab.evaluate(cards,[site,20]);
    assert.equal(result.items.length,1,site);
    assert(!result.items[0].original_url.includes("noise"));
    if(site==="douyin")assert.equal(result.items[0].metrics.likes,23);
    if(site==="xiaohongshu")assert.equal(result.items[0].metrics.likes,undefined);
    if(site==="bilibili")assert.equal(result.items[0].duration_seconds,73);
    assert(searchURL(site,"a&b").includes("a%26b"));
  }
  await tab.evaluate(()=>{document.body.innerHTML="<div>请完成安全验证</div>";});
  assert((await tab.evaluate(cards,["douyin",20])).blocked);
  await tab.evaluate(async()=>{
    document.body.innerHTML='<video width="360" height="240" muted playsinline></video>';
    const canvas=document.createElement("canvas");canvas.width=360;canvas.height=240;
    const ctx=canvas.getContext("2d"),stream=canvas.captureStream(24),rec=new MediaRecorder(stream,{mimeType:"video/webm"});
    const chunks=[];
    const done=new Promise(resolve=>{rec.onstop=resolve;});
    rec.ondataavailable=e=>chunks.push(e.data);rec.start();
    for(let i=0;i<48;i++){
      ctx.fillStyle="#112638";ctx.fillRect(0,0,360,240);
      ctx.fillStyle="#e88c42";ctx.fillRect(20+5*i,70,80,80);
      await new Promise(r=>setTimeout(r,46));
    }
    rec.stop();await done;stream.getTracks().forEach(t=>t.stop());
    const v=document.querySelector("video");v.src=URL.createObjectURL(new Blob(chunks,{type:"video/webm"}));
    await new Promise(r=>{v.onloadeddata=r;});
    if(!Number.isFinite(v.duration)){v.currentTime=99999;await new Promise(r=>{v.onseeked=r;});}
  });
  // Isolated fixture has no real site. Only stub the page location, retaining the identity check.
  const fn=Function("location","return "+observe.toString())({hostname:"www.douyin.com",pathname:"/video/1234"});
  const wrapped=Function("return async function(){const location={hostname:'www.douyin.com',pathname:'/video/1234'};return ("+fn.toString()+")('douyin','1234',1,10)}")();
  const res=await tab.evaluate(wrapped,[],25000);
  assert.equal(res.state,"success",res.message);
  assert(res.frames.length>=4&&res.frames[0].at<0.25&&res.duration-res.frames.at(-1).at<=.4);
  if(process.argv[2])await writeFile(process.argv[2],JSON.stringify(res),{mode:0o600});
  console.log(JSON.stringify({platforms:3,loginGate:true,duration:res.duration,times:res.frames.map(f=>f.at)}));
}finally{
  await b.close();
  await new Promise(resolve=>setTimeout(resolve,400));
  await rm(dir,{recursive:true,force:true,maxRetries:3});
}
