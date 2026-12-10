import {sites,cards,observe,searchURL} from "./page.mjs";

const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const blocked=message=>({state:"blocked",message});
export async function run({platform,action,query,url,step,max_seconds},onProgress=null){
  if(!Object.hasOwn(sites,platform)||!["open","search","watch"].includes(action))throw Error();
  let target=sites[platform],id;
  if(action==="search"){
    if(!query||typeof query!=="string"||query.length>100)throw Error();
    target=searchURL(platform,query);
  }
  if(action==="watch"){
    const u=new URL(url);
    const rx={douyin:/^\/video\/([1-9]\d{0,19})\/?$/,bilibili:/^\/video\/(BV[\da-zA-Z]{10}|av[1-9]\d*)\/?$/,xiaohongshu:/^\/(?:explore|discovery\/item)\/([a-f\d]{24})\/?$/i};
    id=u.pathname.match(rx[platform])?.[1];
    if(!id||u.origin!==new URL(target).origin||u.username||u.password||![1,2].includes(step)||!(max_seconds>0&&max_seconds<=1800))throw Error();
    target=u.href;
  }
  // Only newly created task tabs are touched. Mute them before loading the site.
  const tab=await chrome.tabs.create({url:"about:blank",active:action!=="search"});
  const tabId=tab.id;
  const execute=async(func,args=[])=>{
    const [reply]=await chrome.scripting.executeScript({target:{tabId},func,args});
    return reply.result;
  };
  let keep=action==="open";
  try{
    await chrome.tabs.update(tabId,{muted:true});
    await chrome.tabs.update(tabId,{url:target});
    if(keep)return {state:"success",message:"已在AI教培专用窗口打开官网，请核对登录状态。"};
    const found=new Map();
    for(let i=0;i<30;i++){
      await pause(750);
      let where;
      try{where=await execute(()=>[location.origin,location.pathname,document.readyState]);}catch{continue;}
      if(!where||where[0]!==new URL(target).origin||where[2]==="loading")continue;
      if(action==="watch"){
        if(!where[1].split("/").includes(id))continue;
        let active=true,timer;
        const poll=async()=>{
          try{const tick=await execute(()=>globalThis.__referenceProgress||null);if(active&&tick?.type==="progress")await onProgress(tick);}catch{}
          if(active&&onProgress)timer=setTimeout(poll,1200);
        };
        if(onProgress)timer=setTimeout(poll,1200);
        try{return await execute(observe,[platform,id,step,max_seconds])||blocked("网页播放器未返回观片结果，请刷新后重试");}
        finally{active=false;clearTimeout(timer);}
      }
      if(!where[1].startsWith(platform==="douyin"?"/search/":platform==="xiaohongshu"?"/search_result":"/all"))continue;
      const view=await execute(cards,[platform,20]);
      if(view.blocked)return blocked("请在AI教培专用核对平台登录和网页验证");
      for(const item of view.items)found.set(item.external_id,item);
      if(found.size>=20||found.size&&i>=13)break;
      if(i>=3&&i%3===0)await execute(()=>window.scrollBy(0,innerHeight*.75));
    }
    if(!found.size)return blocked("AI教培专用未找到对应视频，请检查平台登录、链接或网页限制");
    return {state:"success",source_url:target,items:[...found.values()].slice(0,20),message:"AI教培专用搜索页已读取"};
  }finally{
    if(!keep)await chrome.tabs.remove(tabId).catch(()=>{});
  }
}
chrome.runtime.onMessage.addListener((message,sender,respond)=>{
  if(sender.id!==chrome.runtime.id||sender.origin!=="http://127.0.0.1:18746"||sender.frameId!==0)return false;
  const progress=sender.tab?.id&&typeof message.id==="string"?tick=>chrome.tabs.sendMessage(sender.tab.id,{type:"reference-progress",id:message.id,progress:tick}):null;
  run(message.job,progress).then(respond,()=>respond(blocked("无法核实AI教培专用页面或画面，未使用其他账号。")));
  return true;
});
