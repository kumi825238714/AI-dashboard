// Dashboard-owned Chrome only. No cookies, network interception, media downloads or site APIs.
import {spawn} from "node:child_process";
import {createInterface} from "node:readline";
import {pathToFileURL} from "node:url";
import {setTimeout as sleep} from "node:timers/promises";

import {sites,cards,observe,searchURL} from "../chrome-reference/page.mjs";
export {cards,observe,searchURL};

export class Browser{
  constructor(profile,testing=false){this.profile=profile;this.testing=testing;this.pages=new Map();}
  async init(){
    if(this.child&&this.child.exitCode===null&&!this.dead)return;
    this.dead=false;this.pages.clear();
    const exe=process.env.CHROME_BIN||(process.platform==="darwin"?"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome":"chromium");
    const args=["--remote-debugging-pipe","--mute-audio","--no-first-run","--no-default-browser-check","--disable-sync","--disable-background-networking",
      "--disable-background-timer-throttling","--disable-renderer-backgrounding","--disable-backgrounding-occluded-windows",
      "--autoplay-policy=user-gesture-required","--user-data-dir="+this.profile,"about:blank"];
    if(this.testing)args.unshift("--headless=new","--host-resolver-rules=MAP * ~NOTFOUND");
    const child=this.child=spawn(exe,args,{stdio:["ignore","ignore","ignore","pipe","pipe"]});
    let buffer="",seq=0;
    const pending=new Map();
    const disconnect=()=>{
      if(this.child===child)this.dead=true;
      for(const item of pending.values()){clearTimeout(item.timer);item.reject(Error("closed"));}
      pending.clear();
    };
    child.on("error",disconnect);child.on("close",disconnect);child.stdio[3].on("error",disconnect);
    child.stdio[4].setEncoding("utf8");
    child.stdio[4].on("data",chunk=>{
      buffer+=chunk;let end;
      while((end=buffer.indexOf("\0"))!==-1){
        const msg=JSON.parse(buffer.slice(0,end));buffer=buffer.slice(end+1);
        const entry=pending.get(msg.id);
        if(!entry)continue;
        clearTimeout(entry.timer);pending.delete(msg.id);
        if(msg.error)entry.reject(Error("protocol"));else entry.resolve(msg.result);
      }
    });
    this.send=(method,params={},sessionId,timeout=15000)=>new Promise((resolve,reject)=>{
      const id=++seq;
      if(this.dead)return reject(Error("closed"));
      const timer=setTimeout(()=>{pending.delete(id);reject(Error("timeout"));},timeout);
      pending.set(id,{resolve,reject,timer});
      child.stdio[3].write(JSON.stringify({id,method,params,sessionId})+"\0");
    });
    await this.send("Browser.getVersion");
  }
  async tab(key){
    await this.init();
    const previous=this.pages.get(key);
    if(previous){
      try{await this.send("Target.activateTarget",{targetId:previous.targetId});return previous;}catch{this.pages.delete(key);}
    }
    const {targetId}=await this.send("Target.createTarget",{url:"about:blank"});
    const {sessionId}=await this.send("Target.attachToTarget",{targetId,flatten:true});
    const call=(method,params,timeout)=>this.send(method,params,sessionId,timeout);
    await call("Page.enable");
    const evaluate=async(fn,args=[],timeout=15000)=>{
      const {frameTree}=await call("Page.getFrameTree");
      const {executionContextId}=await call("Page.createIsolatedWorld",{frameId:frameTree.frame.id,worldName:"localReference"});
      const result=await call("Runtime.evaluate",{expression:"("+fn.toString()+")(..."+JSON.stringify(args)+")",contextId:executionContextId,awaitPromise:true,returnByValue:true,userGesture:true},timeout);
      if(result.exceptionDetails)throw Error("page");
      return result.result.value;
    };
    const page={targetId,call,evaluate};this.pages.set(key,page);return page;
  }
  async run(job,onProgress=null){
    const {platform,action}=job;
    if(!Object.hasOwn(sites,platform)||!["search","open","watch"].includes(action))throw Error("unsupported");
    let url=sites[platform],ext;
    if(action==="search")url=searchURL(platform,job.query);
    if(action==="watch"){
      const link=new URL(job.url);
      const pattern={douyin:/^\/video\/([1-9]\d{0,19})\/?$/,bilibili:/^\/video\/(BV\w{10}|av\d+)\/?$/,xiaohongshu:/^\/(?:explore|discovery\/item)\/([a-f0-9]{24})\/?$/i};
      ext=link.pathname.match(pattern[platform])?.[1];
      if(!ext||link.origin!==new URL(url).origin||link.username||link.password)throw Error("link");
      url=link.href;
    }
    const tab=await this.tab((action==="open"?"login-":"work-")+platform);
    const nav=await tab.call("Page.navigate",{url});
    if(nav.errorText)return {state:"blocked",message:"网页未连接，请检查网络和 Chrome 窗口"};
    if(action==="open")return {state:"success",message:"已打开专用 Chrome，请在平台官网完成登录，再返回看板采集。"};
    await sleep(1400);
    if(action==="watch"){
      let running=true,timer;
      const poll=async()=>{
        try{
          const value=await tab.evaluate(()=>globalThis.__referenceProgress||null);
          if(running&&value?.type==="progress"&&onProgress)onProgress(value);
        }catch{}
        if(running&&onProgress)timer=setTimeout(poll,1200);
      };
      if(onProgress)timer=setTimeout(poll,1200);
      try{return await tab.evaluate(observe,[platform,ext,job.step,job.max_seconds],(job.max_seconds+60)*1000);}
      finally{running=false;clearTimeout(timer);}
    }
    const found=new Map();
    for(let i=0;i<18;i++){
      await sleep(800);
      let view;
      try{
        const valid=await tab.evaluate(site=>location.hostname===site+".com"||location.hostname.endsWith("."+site+".com"),[platform]);
        if(!valid)continue;
        view=await tab.evaluate(cards,[platform,job.limit]);
      }catch{continue;}
      if(view.blocked)return {state:"blocked",message:"网页要求登录或验证，请在专用 Chrome 中处理",source_url:url};
      for(const item of view.items)found.set(item.external_id,item);
      if(found.size>=job.limit||found.size&&i>=8)break;
      if(i>=2&&i%2===0)await tab.evaluate(()=>window.scrollBy(0,innerHeight*.8));
    }
    const items=[...found.values()].slice(0,job.limit);
    return {state:items.length?"success":"blocked",source_url:url,items,message:items.length?"已读取网页视频卡片":"未找到视频卡片，请检查登录、验证提示或网页布局"};
  }
  async close(){
    if(this.send&&!this.dead)await this.send("Browser.close",{},undefined,2500).catch(()=>{});
  }
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
  if(process.argv[2]!=="--profile"||!process.argv[3])process.exit(2);
  const bridge=new Browser(process.argv[3]);
  const lines=createInterface({input:process.stdin,crlfDelay:Infinity});
  for await(const line of lines){
    let reply;
    try{reply=await bridge.run(JSON.parse(line),value=>process.stdout.write(JSON.stringify(value)+"\n"));}
    catch{reply={state:"blocked",message:"专用 Chrome 未能完成此操作，请检查登录状态、网络或视频限制"};}
    process.stdout.write(JSON.stringify(reply)+"\n");
  }
  await bridge.close();
}
