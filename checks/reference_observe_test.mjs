// Deterministic media-clock fixtures only; never attach to a platform or submit
// these simulated frames to a model. The browser check separately decodes video.
import assert from "node:assert/strict";
import {runInNewContext} from "node:vm";
import {pathToFileURL} from "node:url";
import {observe} from "../chrome-reference/page.mjs";

async function fixture(options={}){
  const duration=options.duration??101.734,end=options.end??101.038;
  let wall=0,draws=[],timers=[],gate=false,clicks=0,plays=0,changed=false,jittered=false,finished=false;
  let ranges=[],pauseIndex=0,active;
  const location={hostname:"www.douyin.com",pathname:"/video/1234"};
  const visible={getClientRects:()=>[{}]};
  const control={...visible,innerText:options.controlLabel??"连播",parentElement:null,
    getAttribute:key=>key==="aria-checked"?options.autoplay===false?"false":"true":null,
    classList:{contains:()=>false},click(){clicks++;}};
  const player={matches:()=>true,contains:el=>el===active,
    querySelector:()=>null,querySelectorAll:()=>options.ambiguous?[control,{...control}]:options.autoplay===undefined?[]:[control]};
  function video(){
    return {readyState:4,videoWidth:360,videoHeight:240,clientWidth:360,clientHeight:240,
      isConnected:true,duration,currentTime:0,currentSrc:"blob:first",srcObject:null,mediaKeys:null,
      muted:true,loop:false,playbackRate:1,paused:true,seeking:false,ended:false,textTracks:[],
      getBoundingClientRect:()=>({width:360,height:240,bottom:240,top:0,right:360,left:0}),
      closest:selector=>selector.startsWith(".xgplayer")?player:null,
      addEventListener(){},removeEventListener(){},pause(){this.paused=true;},
      async play(){plays++;if(options.stuck&&plays>1)return;this.paused=false;},
      get played(){return {length:ranges.length,start:i=>ranges[i][0],end:i=>ranges[i][1]};}};
  }
  active=video();
  const document={body:{innerText:""},querySelectorAll:selector=>selector==="video"?[active]:gate?[visible]:[],
    createElement:()=>({getContext:()=>({drawImage(v){draws.push(v.currentTime);}}),toDataURL:()=>"data:image/jpeg;base64,fixture"+draws.length})};
  function advance(ms){
    if(ms<0)throw Error("negative timer");
    wall+=ms;
    if(active.paused||active.ended||finished)return;
    const before=active.currentTime;
    active.currentTime=Math.min(end,before+ms/1000);
    if(ranges.length)ranges.at(-1)[1]=active.currentTime;else ranges=[[0,active.currentTime]];
    if(options.gap&&before<10&&active.currentTime>=10){
      ranges[0][1]=10;active.currentTime=options.gap;ranges.push([options.gap,options.gap]);
    }
    if(options.microgap&&before<10&&active.currentTime>=10){ranges[0][1]=10;ranges.push([10.1,active.currentTime]);}
    if(options.change&&active.currentTime>=35.9&&!changed){
      changed=true;
      if(options.change==="url")location.pathname="/video/999";
      else if(options.change==="duration")active.duration+=.6;
      else{
        if(options.change==="element"||options.change==="element-unloaded"){
          const old=active;active=Object.assign(video(),{currentTime:old.currentTime,paused:false});old.isConnected=false;
          if(options.change==="element-unloaded")old.duration=NaN;
          ranges=[[active.currentTime,active.currentTime]];
        }
        active.currentSrc="blob:abr";
        active.duration+=options.drift??.2;
        if(options.change==="stream")active.srcObject={[Symbol.toStringTag]:"MediaStream"};
        if(options.change==="handle")active.srcObject={[Symbol.toStringTag]:"MediaSourceHandle"};
        if(options.change==="protected")active.mediaKeys={};
        if(options.change==="rollback")active.currentTime-=.3;
        if(options.change==="jump")active.currentTime+=10;
      }
    }
    const pauseAt=options.pauses?.[pauseIndex];
    if(pauseAt!==undefined&&active.currentTime>=pauseAt){active.paused=true;pauseIndex++;gate=!!options.gate;}
    if(active.currentTime>=end){
      if(before<end)return; // One poll observes the final video-track position.
      finished=true;
      if(options.finish==="navigate"){location.pathname="/video/999";ranges=[];active.currentTime=0;}
      else if(options.finish==="ended"){active.ended=true;active.paused=true;}
      else if(options.finish==="paused")active.paused=true;
      else {active.currentTime=options.replayAt??.08;active.seeking=true;}
    }
  }
  const context={document,location,innerWidth:1200,innerHeight:900,CSS:{escape:s=>s},
    getComputedStyle:()=>({visibility:"visible"}),performance:{now:()=>wall*(options.wallRate??1)},
    setTimeout(callback,ms){
      if(options.jitter&&!jittered&&active.currentTime>=10&&ms===45){ms=options.jitter*1000;jittered=true;}
      timers.push({callback,at:wall+ms});
    }};
  let result,error,settled=false;
  runInNewContext("("+observe.toString()+")('douyin','1234',1,600)",context).then(r=>{result=r;settled=true;},e=>{error=e;settled=true;});
  for(let count=0;!settled&&count<30000;count++){
    // Drain cross-realm async continuations before advancing the next timer.
    for(let i=0;i<12;i++)await Promise.resolve();
    if(settled)break;
    timers.sort((a,b)=>a.at-b.at);
    const timer=timers.shift();assert(timer,"fixture must have a pending timer");
    advance(timer.at-wall);timer.callback();
  }
  if(error)throw error;
  assert(settled,"fixture did not settle");
  return {result,draws,clicks,plays,wall};
}

export async function observeRegressions(){
  let cases=0;
  const success=async options=>{cases++;const r=await fixture(options);assert.equal(r.result.state,"success",JSON.stringify({options,message:r.result.message}));return r;};
  const blocked=async(options,message)=>{cases++;const r=await fixture(options);assert.equal(r.result.state,"blocked",JSON.stringify(options));assert.match(r.result.message,message);return r;};
  const replay=await success();
  assert(replay.result.frames.length>70);
  assert(replay.result.frames.at(-1).at>=100.4);
  assert.equal(replay.draws.filter(t=>t<.1).length,1,"never draw the replayed opening as a tail frame");
  assert(replay.result.frames.every((f,i,a)=>!i||f.at>a[i-1].at));
  const dense=replay.result.frames.filter(f=>f.at>=100);
  assert(dense.length>=2&&dense.at(-1).at-dense.at(-2).at<.41,"capture real dense tail samples");
  await success({end:101.484});
  await success({replayAt:1.2});
  await success({finish:"ended"});
  await success({finish:"paused"});
  await success({finish:"navigate"});
  await success({jitter:1.8});
  await success({microgap:true});
  await blocked({jitter:2.8},/跳播/);
  await blocked({gap:25},/跳播/);
  await blocked({gap:11.8},/跳播/);
  await blocked({end:99},/跳播/);
  await blocked({wallRate:.5},/连续播放时间/);
  for(const change of ["blob","handle","element","element-unloaded","rollback"])await success({duration:236,end:235.3,change});
  await blocked({change:"url"},/页面已切换作品或视频源/);
  await blocked({change:"stream"},/页面已切换作品或视频源/);
  await blocked({change:"protected"},/受保护|视频源/);
  await blocked({change:"duration"},/片长/);
  await blocked({change:"blob",drift:.46},/视频源/);
  await blocked({change:"jump"},/视频源/);
  await success({change:"blob",drift:.4});
  assert.equal((await success({autoplay:true})).clicks,1);
  assert.equal((await success({autoplay:false})).clicks,0);
  assert.equal((await success({autoplay:true,ambiguous:true})).clicks,0);
  assert.equal((await success({autoplay:true,controlLabel:"自动播放广告"})).clicks,0);
  assert.equal((await success({pauses:[12,20,30]})).plays,4);
  assert.equal((await blocked({pauses:[12,20,30,40]},/网页暂停播放/)).plays,4);
  assert.equal((await blocked({pauses:[12],gate:true},/所选 Chrome 窗口完成验证/)).plays,1);
  const stuck=await blocked({pauses:[12],stuck:true},/网页暂停播放/);
  assert(stuck.wall<13700,"pause recovery must finish within 1500ms");
  await success({duration:3,end:2.8});
  await blocked({duration:3,end:2.3},/跳播/);
  console.log(`PASS: ${cases} deterministic observe regressions (tail replay, jitter, gaps, ABR, gates, pause recovery)`);
}

if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href)await observeRegressions();
