export const sites={douyin:"https://www.douyin.com/",xiaohongshu:"https://www.xiaohongshu.com/",bilibili:"https://www.bilibili.com/"};
export function searchURL(site,q){
  const word=encodeURIComponent(q);
  if(site==="douyin")return sites.douyin+"search/"+word+"?type=video";
  if(site==="xiaohongshu")return sites.xiaohongshu+"search_result?keyword="+word+"&source=web_search_result_notes";
  if(site==="bilibili")return "https://search.bilibili.com/all?keyword="+word;
  throw Error("platform");
}

// These functions run in a Chrome isolated world. Only rendered cards are considered.
export function cards(site,limit){
  const visible=e=>e&&e.getClientRects().length&&getComputedStyle(e).visibility!=="hidden";
  const text=e=>(e?.innerText||"").trim().replace(/\s+/g," ");
  const gate=document.querySelector('[class*="captcha"],[id*="captcha"],[class*="verify-container"],.login-container,.login-mask,[data-e2e="login-modal"]');
  if(visible(gate)||/请完成安全验证|访问频次过高|滑动滑块|请先登录后|登录后查看搜索结果|登录后查看更多搜索结果|登录后可查看搜索结果|异常访问|验证后继续/.test(document.body?.innerText?.slice(0,2000)||""))
    return {blocked:true,items:[]};
  const items=[],seen=new Set();
  const selectors={douyin:'a[href*="/video/"]',xiaohongshu:'a[href*="/explore/"],a[href*="/search_result/"]',bilibili:'a[href*="/video/BV"],a[href*="/video/av"]'};
  for(const a of document.querySelectorAll(selectors[site])){
    if(!visible(a)||items.length>=limit)continue;
    const u=new URL(a.href,location.href);
    if(!["www."+site+".com",site+".com"].includes(u.hostname)||u.protocol!=="https:")continue;
    const rx={douyin:/^\/video\/([1-9]\d{0,19})\/?$/,xiaohongshu:/^\/(?:explore|search_result)\/([a-f0-9]{24})\/?$/i,bilibili:/^\/video\/(BV[\da-zA-Z]{10}|av[1-9]\d*)\/?$/};
    const id=u.pathname.match(rx[site])?.[1];
    if(!id||seen.has(id))continue;
    const wrap=a.closest(site==="bilibili"?".bili-video-card,.video-list-item,.bili-video-card__wrap":
      site==="xiaohongshu"?"section.note-item,.note-item":'.search-result-card,li,[data-e2e="search-card-item"],[data-e2e="video-card"],[class*="video-card"]')||a.parentElement;
    if(!wrap||!visible(wrap))continue;
    const pick=sel=>wrap.querySelector(sel);
    if(site==="xiaohongshu"&&!pick('video,.play-icon,[class*="play-icon"],[class*="video-icon"],use[href*="play"],use[*|href*="play"],[data-type="video"]'))continue;
    const heading=pick('h3,.title,.bili-video-card__info--tit,[data-e2e="video-desc"],[class*="video-title"],[class*="VideoTitle"]');
    const img=pick(".cover img, .bili-video-card__image img")||pick("img:not(.author-avatar)");
    const lines=site==="douyin"?wrap.innerText.split("\n").map(s=>s.trim()).filter(Boolean):[];
    const durationIndex=lines.findIndex(v=>/^(?:\d+:)?\d{1,2}:\d{2}$/.test(v));
    const authorIndex=lines.findIndex(v=>v.startsWith("@"));
    const start=durationIndex+1+Number(/^[\d,.]+[万亿]?$/.test(lines[durationIndex+1]||""));
    const caption=durationIndex>=0&&authorIndex>start?lines.slice(start,authorIndex).join(" "):"";
    const title=heading?.title||text(heading)||caption||a.title||img?.alt||text(a);
    if(!title||title.length>500||/^\d+[:：]\d+$/.test(title))continue;
    let link="https://www."+site+".com/"+(site==="xiaohongshu"?"explore/":"video/")+id;
    if(site==="xiaohongshu"){
      const q=new URLSearchParams();
      for(const key of ["xsec_token","xsec_source"])if(u.searchParams.has(key))q.set(key,u.searchParams.get(key));
      if(q.size)link+="?"+q;
    }
    const author=text(pick('.bili-video-card__info--author,.author .name,.author-wrapper .name,[data-e2e="video-author"],a[href*="/user/"]'))||lines[authorIndex]?.slice(1);
    const metrics={};
    const count=(key,el)=>{
      const value=text(el).replace(/,/g,"");
      if(/^\d{1,15}$/.test(value))metrics[key]=Number(value);
    };
    count("likes",pick('.like-wrapper .count,[data-e2e="video-like-count"],[data-e2e="like-count"]'));
    if(site==="bilibili")count("views",pick('.bili-video-card__stats--item:first-child span,.bili-video-card__stats--item:first-child'));
    const time=pick("time[datetime]")?.getAttribute("datetime");
    const dur=text(pick('.bili-video-card__stats__duration,[data-e2e="video-duration"],.duration'))||lines[durationIndex]||"";
    const seconds=/^(?:\d+:)?\d{1,2}:\d{2}$/.test(dur)?dur.split(":").reduce((sum,n)=>sum*60+Number(n),0):null;
    items.push({external_id:id,title,author:author||null,original_url:link,cover:img?.currentSrc||img?.src||null,
      metrics,duration_seconds:seconds,published_at:time&&/T.*(?:Z|[+-]\d\d:\d\d)$/.test(time)?time:null});
    seen.add(id);
  }
  return {items,blocked:false};
}

export async function observe(site,ext,step,maxSeconds){
  const fail=message=>({state:"blocked",message});
  const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  const identity=()=>location.hostname.endsWith("."+site+".com")&&location.pathname.split("/").includes(ext);
  const pick=()=>[...document.querySelectorAll("video")].filter(v=>{
    const box=v.getBoundingClientRect();
    return v.readyState>=2&&v.videoWidth&&box.width>70&&box.height>70&&box.bottom>0&&box.top<innerHeight&&box.right>0&&box.left<innerWidth;
  }).sort((a,b)=>b.clientWidth*b.clientHeight-a.clientWidth*a.clientHeight)[0];
  let v;
  for(let i=0;i<55&&!v;i++){v=pick();if(!v)await delay(250);}
  if(!v||!identity())return fail("未找到对应视频，请先登录，或检查作品链接和网页验证提示");
  if(v.mediaKeys||v.srcObject)return fail("此视频无法安全取得画面");
  const duration=v.duration;
  if(!Number.isFinite(duration)||duration<=0||duration>maxSeconds)return fail("无法核对片长或超出全片时长上限");
  const canvas=document.createElement("canvas");
  const ratio=Math.min(1,576/Math.max(v.videoWidth,v.videoHeight));
  canvas.width=Math.round(v.videoWidth*ratio);canvas.height=Math.round(v.videoHeight*ratio);
  const ctx=canvas.getContext("2d",{alpha:false});
  const frames=[];
  const add=()=>{
    const at=Math.round(Math.min(duration,v.currentTime)*1000)/1000;
    if(frames.length&&at<=frames.at(-1).at)return;
    ctx.drawImage(v,0,0,canvas.width,canvas.height);
    frames.push({at,jpeg:canvas.toDataURL("image/jpeg",0.8).split(",")[1]});
  };
  try{
    v.muted=true;v.pause();v.loop=false;v.playbackRate=1;v.currentTime=0;
    for(let i=0;i<80&&(v.seeking||v.readyState<2);i++)await delay(80);
    if(v.seeking||v.currentTime>0.25||v.readyState<2)return fail("无法从片头开始，未提交分析");
    const src=v.currentSrc;
    add();
    await Promise.race([v.play(),delay(8000).then(()=>{throw Error("play");})]);
    const start=performance.now();
    let last=0,advanced=start;
    while(true){
      const now=v.currentTime,wall=performance.now();
      if(!identity()||!v.isConnected||v.currentSrc!==src||v.seeking||v.mediaKeys||Math.abs(v.duration-duration)>.15||
         now<last-0.04||now-last>0.65||v.playbackRate!==1||!v.muted||(!v.ended&&v.paused))return fail("检测到切换作品、暂停或跳播，已停止观片");
      if(now>last+0.005)advanced=wall;
      if(wall-advanced>12000||wall-start>duration*1000+30000)return fail("视频缓冲超时，无法确认连续覆盖");
      const previous=frames.at(-1).at;
      if(now-previous>=(previous<3?.5:step)||now>=duration-.17&&previous<duration-.2)add();
      if(v.ended){
        if(duration-now>.25||wall-start<(duration-.35)*900||frames.length<2||duration-frames.at(-1).at>.4)
          return fail("无法核实片尾或连续播放时间");
        return {state:"success",duration,frames,message:"浏览器已观察至片尾"};
      }
      last=now;await delay(45);
    }
  }catch(err){
    return fail(err.name==="SecurityError"?"网页禁止读取视频画面，未绕过限制，未提交模型":"页面不允许静音连续观看或采样，未提交模型");
  }finally{v.pause();v.muted=true;}
}
