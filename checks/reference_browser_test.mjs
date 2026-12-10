// Offline browser verification. Only original geometric shapes; no network or audio.
import {Browser,cards,observe,searchURL} from "../intelligence/reference_browser.mjs";
import assert from "node:assert/strict";
import {mkdtemp,rm,writeFile} from "node:fs/promises";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {observeRegressions} from "./reference_observe_test.mjs";
await observeRegressions();
const dir=await mkdtemp(join(tmpdir(),"ref-chrome-"));
const b=new Browser(dir,true);
try{
  const tab=await b.tab("fixture");
  for(const flag of ["--disable-background-timer-throttling","--disable-renderer-backgrounding","--disable-backgrounding-occluded-windows"])
    assert(b.child.spawnargs.includes(flag),flag);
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
    document.body.innerHTML='<video width="360" height="240" muted playsinline></video><a href="https://www.douyin.com/music/123">测试署名</a>';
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
    const track=v.addTextTrack("subtitles","公开字幕","zh");
    track.mode="showing";
    track.addCue(new VTTCue(0,.5,"示例"));
    track.addCue(new VTTCue(1,1.5,"Two words"));
    v.addEventListener("playing",()=>{v.muted=false;},{once:true});
  });
  // Isolated fixture has no real site. Only stub the page location, retaining the identity check.
  const fn=Function("location","return "+observe.toString())({hostname:"www.douyin.com",pathname:"/video/1234"});
  const wrapped=Function("return async function(){const location={hostname:'www.douyin.com',pathname:'/video/1234'};return ("+fn.toString()+")('douyin','1234',1,10)}")();
  const ticks=[];
  const watching=tab.evaluate(wrapped,[],25000);
  // Poll the same isolated world while observe is awaiting video playback.
  let done=false;watching.finally(()=>{done=true;});
  while(!done){
    await new Promise(r=>setTimeout(r,300));
    const tick=await tab.evaluate(()=>globalThis.__referenceProgress||null);
    if(tick)ticks.push(tick);
  }
  const res=await watching;
  assert.equal(res.state,"success",res.message);
  assert.equal(res.annotations.credit,"测试署名");
  assert.deepEqual(res.annotations.captions,{han:2,words:2,gaps:1});
  assert(res.frames.length>=4&&res.frames[0].at<0.25&&res.duration-res.frames.at(-1).at<=.4);
  assert(ticks.length>=2&&ticks.some(t=>t.current_sec>1&&t.frames>=3),'真实播放器须在结束前输出秒数和帧数');
  assert(ticks.every((t,i)=>t.type==='progress'&&t.duration===res.duration&&(!i||t.current_sec>=ticks[i-1].current_sec)));
  assert.equal(await tab.evaluate(()=>globalThis.__referenceProgress),null,'结束必须清理旧进度');
  // A rendered, silent canvas with a looping on-page clock and no device input.
  await tab.evaluate(async()=>{
    document.body.innerHTML='<div class="xhs-pip-player-el xgplayer"><video width="320" height="200" muted playsinline></video><span class="xgplayer-time"></span><div class="xgplayer-progress-played" style="height:4px"></div></div>';
    const v=document.querySelector("video"),canvas=document.createElement("canvas");
    const ctx=canvas.getContext("2d"),start=performance.now();
    function paint(){
      const t=((performance.now()-start)/1000+.75)%3;
      ctx.fillStyle="navy";ctx.fillRect(0,0,300,150);
      ctx.fillStyle="white";ctx.fillRect(10+70*t,20,40,40);
      document.querySelector(".xgplayer-time").innerText="00:0"+Math.floor(t)+"00:03";
      document.querySelector(".xgplayer-progress-played").style.width=(t*100/3)+"%";
      requestAnimationFrame(paint);
    }
    paint();v.srcObject=canvas.captureStream(25);await v.play();
  });
  const xhs=Function("return async function(){const location={hostname:'www.xiaohongshu.com',pathname:'/explore/0123456789abcdeffedcba98'};return ("+fn.toString()+")('xiaohongshu','0123456789abcdeffedcba98',1,10)}")();
  const note=await tab.evaluate(xhs,[],15000);
  assert.equal(note.state,"success",note.message);
  assert.equal(note.annotations.clock,"player");
  assert(note.frames[0].at<=.25&&note.frames.at(-1).at>=2.6&&note.frames.length>=6);
  if(process.argv[2])await writeFile(process.argv[2],JSON.stringify(res),{mode:0o600});
  console.log(JSON.stringify({platforms:3,loginGate:true,duration:res.duration,times:res.frames.map(f=>f.at)}));
}finally{
  await b.close();
  await new Promise(resolve=>setTimeout(resolve,400));
  await rm(dir,{recursive:true,force:true,maxRetries:3});
}
