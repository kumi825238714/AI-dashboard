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
  globalThis.__referenceProgress=null;
  const fail=message=>({state:"blocked",message});
  const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  const identity=()=>location.hostname.endsWith("."+site+".com")&&location.pathname.split("/").includes(ext);
  const visibleVideos=()=>[...document.querySelectorAll("video")].filter(v=>{
    const box=v.getBoundingClientRect();
    return v.readyState>=2&&v.videoWidth&&box.width>70&&box.height>70&&box.bottom>0&&box.top<innerHeight&&box.right>0&&box.left<innerWidth;
  }).sort((a,b)=>b.clientWidth*b.clientHeight-a.clientWidth*a.clientHeight);
  // Some XHS on-demand players display a generated surface. Their native media
  // clock runs indefinitely. Only use a visible, finite note's own UI timeline.
  function noteClock(el){
    if(site!=="xiaohongshu"||!/^\/(?:explore|discovery\/item)\/[a-f\d]{24}\/?$/i.test(location.pathname))return;
    const root=el.closest(".xhs-pip-player-el.xgplayer");
    const time=root?.querySelector(".xgplayer-time");
    const bar=root?.querySelector(".xgplayer-progress-played");
    if(!time?.getClientRects().length||!bar?.getClientRects().length)return;
    const pair=time.innerText.replace(/\s/g,"").match(/^(\d{2}):([0-5]\d)\/?(\d{2}):([0-5]\d)$/);
    const width=bar.style.width;
    if(!pair||!/^(\d+(\.\d+)?)%$/.test(width))return;
    const duration=Number(pair[3])*60+Number(pair[4]);
    const at=duration*parseFloat(width)/100;
    const shown=Number(pair[1])*60+Number(pair[2]);
    if(!duration||at>duration)return;
    const synchronized=Math.abs(shown-at)<=1.5;
    if(!synchronized&&!(shown>=duration-1&&at<=.4))return;
    return {duration,at,synchronized};
  }
  // A placeholder may briefly occupy the player while the actual work loads.
  // Never sample it or substitute a different, smaller player on the page.
  let v;
  for(let i=0;i<55;i++){
    const candidates=visibleVideos();
    v=candidates[0];
    // If two layers in the same player overlap, choose the actual, finite
    // video instead of a temporary stream surface of the same dimensions.
    if(v?.srcObject&&site==="xiaohongshu"){
      const player=v.closest(".xgplayer,.player-container,.video-player");
      const box=v.getBoundingClientRect();
      v=candidates.find(el=>{
        const b=el.getBoundingClientRect();
        return player?.contains(el)&&!el.srcObject&&Number.isFinite(el.duration)&&
          ["width","height","x","y"].every(k=>Math.abs(b[k]-box[k])<2);
      })||v;
    }
    if(v&&Number.isFinite(v.duration)&&v.duration>0&&Object.prototype.toString.call(v.srcObject)!=="[object MediaStream]")break;
    if(v?.srcObject&&noteClock(v))break;
    await delay(250);
  }
  if(!v||!identity())return fail("未找到对应视频，请先登录，或检查作品链接和网页验证提示");
  if(v.mediaKeys)return fail("作品使用受保护的媒体，未读取画面");
  // Modern players can attach an ordinary, finite MediaSource from a worker.
  // Reject camera/live streams and unknown objects. Canvas and key checks still apply.
  const mediaSource=v.srcObject;
  // The constructor for a worker's handle may not be exposed in the isolated world.
  const kind=Object.prototype.toString.call(mediaSource);
  const clock=kind==="[object MediaStream]"&&noteClock(v);
  if(mediaSource&&!clock&&!["[object MediaSourceHandle]","[object MediaSource]"].includes(kind))
    return fail(kind==="[object MediaStream]"?"当前播放器只能看到流媒体，未读取画面":"当前播放器使用无法核验的媒体对象，未读取画面");
  const duration=clock?clock.duration:v.duration;
  if(!Number.isFinite(duration)||duration<=0||duration>maxSeconds)return fail("无法核对片长或超出全片时长上限");
  step=duration>180?2:1;
  const canvas=document.createElement("canvas");
  const ratio=Math.min(1,576/Math.max(v.videoWidth,v.videoHeight));
  canvas.width=Math.round(v.videoWidth*ratio);canvas.height=Math.round(v.videoHeight*ratio);
  const ctx=canvas.getContext("2d",{alpha:false});
  const frames=[];
  const progress=position=>{globalThis.__referenceProgress={type:"progress",current_sec:Math.round(Math.max(0,Math.min(duration,position))*1000)/1000,duration,frames:frames.length};};
  progress(0);
  const add=(position=v.currentTime)=>{
    const at=Math.round(Math.min(duration,position)*1000)/1000;
    if(frames.length&&at<=frames.at(-1).at)return;
    ctx.drawImage(v,0,0,canvas.width,canvas.height);
    frames.push({at,jpeg:canvas.toDataURL("image/jpeg",0.8).split(",")[1]});
    progress(at);
  };
  // Read only visible platform credits and existing text cues. No audio access.
  function credit(){
    const selectors=['[data-e2e="video-music"]','[data-e2e="music-info"]','[data-e2e="music-name"]',
      '.music-info .music-name','.music-bar .music-title','.music-container .music-title',
      '.note-detail-mask .music-info','a[href*="/music/"]'];
    const scope=v.closest('[data-e2e="feed-active-video"],.note-detail-mask,.note-container,.video-detail')||document;
    const labels=new Set();
    for(const node of scope.querySelectorAll(selectors.join(","))){
      if(!node.getClientRects().length||node.closest('aside,.recommend-list,.comments-container,[data-e2e="comment-list"]'))continue;
      const el=node.closest('a[href]');
      if(el&&!el.pathname.includes("/music/"))continue;
      const label=(node.innerText||node.title||"").trim().replace(/\s+/g," ");
      if(label&&label.length<=120&&!/(?:https?:|www\.|扫码|下载|登录|举报)/i.test(label))labels.add(label);
    }
    return labels.size===1?[...labels][0]:null;
  }
  function captionCounts(){
    for(const track of v.textTracks||[]){
      if(!["captions","subtitles"].includes(track.kind)||track.mode!=="showing"||!track.cues?.length)continue;
      const rows=[...track.cues].filter(c=>c.startTime>=0&&c.endTime<=duration+.25&&c.endTime>c.startTime&&typeof c.text==="string");
      if(!rows.length)continue;
      const counts=[0,0];
      let end=0,gaps=0;
      for(const c of rows){
        const text=c.text.replace(/<[^>]*>|\[[^\]]*\]|【[^】]*】/g,"");
        if(/[♫♪]/.test(text))continue;
        counts[0]+=(text.match(/[\u3400-\u9fff]/g)||[]).length;
        counts[1]+=(text.match(/[A-Za-z]+(?:['’][a-zA-Z]+)*/g)||[]).length;
        if(end&&c.startTime-end>=.35)gaps++;
        end=Math.max(end,c.endTime);
      }
      if(counts[0]+counts[1]>0)return {han:counts[0],words:counts[1],gaps};
    }
    return null;
  }
  const annotations={version:1,credit:credit()};
  // Some players restore a saved volume setting after the page finishes loading.
  // The dedicated task tab is muted independently before navigation.
  const keepMuted=()=>{if(!v.muted)v.muted=true;};
  v.addEventListener("volumechange",keepMuted);
  async function watchNote(){
    // Never open a device or read a track. Check that this is the same page-
    // generated video surface throughout, excluding camera and screen capture.
    const surfaces=mediaSource.getVideoTracks();
    if(surfaces.length!==1)return fail("无法确定当前笔记的视频画面");
    const surface=surfaces[0],settings=surface.getSettings(),caps=surface.getCapabilities();
    // Generated tracks also have a browser-assigned deviceId. A device group,
    // screen source or camera capability excludes the surface. For an opaque
    // track, additionally require that the site has no camera permission.
    const generated=["[object CanvasCaptureMediaStreamTrack]","[object MediaStreamTrackGenerator]"].includes(Object.prototype.toString.call(surface));
    if(settings.displaySurface||settings.facingMode||settings.groupId||caps.groupId||
        caps.facingMode?.length||caps.torch||caps.zoom||caps.focusMode||
        (!generated&&(await navigator.permissions.query({name:"camera"})).state==="granted"))
      return fail("无法确认是笔记内的非设备画面，已停止观片");
    const deadline=performance.now()+Math.min(45000,(duration+4)*1000);
    let start,prev=clock.at,invalidSince,minimum=clock.at,maximum=clock.at,confirmed=false;
    while(true){
      keepMuted();
      if(!identity()||!v.isConnected||v.mediaKeys||!v.muted||v.srcObject!==mediaSource||
          mediaSource.getVideoTracks()[0]!==surface||visibleVideos()[0]!==v)
        return fail("笔记已切换或无法持续核对同一画面");
      const tick=noteClock(v),wall=performance.now();
      // Current time and progress width are updated by different UI events.
      // At replay, keep the first progress sample provisionally. Require the
      // text clock to confirm the new cycle within the first 450 milliseconds.
      if(!tick){
        invalidSince??=wall;
        if(wall-invalidSince>.45*1000)return fail("第 "+Math.round(prev*10)/10+" 秒无法核对笔记进度和片长");
        await delay(16);
        continue;
      }
      invalidSince=undefined;
      if(tick.duration!==duration)return fail("笔记总时长发生变化，未提交画面");
      minimum=Math.min(minimum,tick.at);maximum=Math.max(maximum,tick.at);
      const reset=tick.at<=.45&&prev>=duration-.45;
      if(start===undefined){
        if(wall>deadline)return fail("未等到笔记片头，进度范围 "+minimum.toFixed(2)+"–"+maximum.toFixed(2)+" 秒，未提交模型");
        if(tick.at<=.25){
          start=wall-tick.at*1000;
          confirmed=tick.synchronized;
          add(tick.at);
        }
      }else{
        const elapsed=(wall-start)/1000;
        confirmed||=tick.synchronized;
        if(!confirmed&&elapsed>.45)return fail("笔记片头时间未同步，未提交画面");
        if(reset||tick.at===duration&&v.paused){
          if(!confirmed||Math.abs(duration-elapsed)>1.1||duration-frames.at(-1).at>.4)
            return fail("笔记片尾画面或实际观看时间不完整");
          annotations.clock="player";
          annotations.credit=annotations.credit||credit();
          return {state:"success",duration,frames,annotations,message:"已按作品页时间轴观察至片尾"};
        }
        if(tick.at<prev-.04||tick.at-prev>.7||Math.abs(tick.at-elapsed)>1.05||v.paused||v.playbackRate!==1)
          return fail("第 "+Math.round(prev*10)/10+" 秒笔记进度中断、变速或跳播");
        // Public progress is rounded to whole seconds in the time label.
        // Record its percentage-derived timestamps, never synthetic frames.
        const last=frames.at(-1).at;
        if(tick.at-last>=(last<3?.42:step-.12)||tick.at>duration-.32&&last<duration-.35)add(tick.at);
      }
      prev=tick.at;
      if(start!==undefined)progress(tick.at);
      await delay(32);
    }
  }
  try{
    if(clock)return await watchNote();
    v.muted=true;v.pause();v.loop=false;v.playbackRate=1;v.currentTime=0;
    for(let i=0;i<80&&(v.seeking||v.readyState<2);i++)await delay(80);
    if(v.seeking||v.currentTime>0.25||v.readyState<2)return fail("无法从片头开始，未提交分析");
    const src=v.currentSrc;
    add();
    await Promise.race([v.play(),delay(8000).then(()=>{throw Error("play");})]);
    const start=performance.now();
    let last=0,advanced=start;
    while(true){
      if(v.loop)v.loop=false;
      const now=v.currentTime,wall=performance.now();
      const at=Math.round(last*10)/10;
      if(!identity()||!v.isConnected||v.currentSrc!==src||v.srcObject!==mediaSource)
        return fail("第 "+at+" 秒页面已切换作品或视频源，已停止观片");
      if(v.mediaKeys)return fail("作品使用受保护的媒体，未提交画面");
      if(Math.abs(v.duration-duration)>.15)return fail("第 "+at+" 秒播放器更新了片长，请重新核对作品");
      // A looping site can reset currentTime before the next poll. Only accept
      // the first pass when the browser records a continuous played range to
      // the end, the last frame is present and the elapsed wall time agrees.
      const replay=now<.25&&last>duration-.2&&v.played.length===1&&
        v.played.start(0)<=.05&&v.played.end(0)>=duration-.05;
      if(!replay&&(v.seeking||now<last-0.04||now-last>(last<3?.65:1.15)||v.playbackRate!==1))
        return fail("第 "+at+" 秒发生跳播、变速或取帧间隔过长");
      keepMuted();
      if(!v.muted)return fail("第 "+at+" 秒无法维持静音，已停止观片");
      if(!v.ended&&!replay&&v.paused)return fail("第 "+at+" 秒网页暂停播放，未提交模型");
      if(now>last+0.005)advanced=wall;
      if(wall-advanced>12000||wall-start>duration*1000+30000)return fail("视频缓冲超时，无法确认连续覆盖");
      const previous=frames.at(-1).at;
      if(!replay&&(now-previous>=(previous<3?.5:step)||now>=duration-.17&&previous<duration-.2))add();
      if(v.ended||replay){
        if(duration-(replay?last:now)>.25||wall-start<(duration-.35)*900||frames.length<2||duration-frames.at(-1).at>.4)
          return fail("无法核实片尾或连续播放时间");
        annotations.credit=annotations.credit||credit();
        try{annotations.captions=captionCounts();}catch{}
        return {state:"success",duration,frames,annotations,message:"浏览器已观察至片尾"};
      }
      last=now;progress(now);await delay(45);
    }
  }catch(err){
    return fail(err.name==="SecurityError"?"网页禁止读取视频画面，未绕过限制，未提交模型":"页面不允许静音连续观看或采样，未提交模型");
  }finally{v.pause();v.muted=true;v.removeEventListener("volumechange",keepMuted);globalThis.__referenceProgress=null;}
}
