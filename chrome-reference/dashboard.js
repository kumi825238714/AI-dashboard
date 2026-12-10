// Isolated world. Only a one-way fingerprint is displayed by the local dashboard.
(async()=>{
  if(location.origin!=="http://127.0.0.1:18746"||!["/","/index.html"].includes(location.pathname))return;
  const hex=bytes=>[...bytes].map(x=>x.toString(16).padStart(2,"0")).join("");
  const root=document.documentElement;
  let {client}=await chrome.storage.local.get("client");
  if(!client){
    client=hex(crypto.getRandomValues(new Uint8Array(32)));
    await chrome.storage.local.set({client});
  }
  const digest=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(client));
  root.dataset.referenceFingerprint=hex(new Uint8Array(digest));
  root.dataset.referenceExtension="ready";
  function notice(text){
    if(root.dataset.referenceNotice===text)return;
    root.dataset.referenceNotice=text;
    document.dispatchEvent(new Event("reference-connected"));
  }
  async function post(path,body){
    const res=await fetch("/api/references/"+path,{method:"POST",credentials:"omit",redirect:"error",
      headers:{"Content-Type":"application/json","X-Reference-Client":client},body:JSON.stringify(body)});
    if(!res.ok)throw Error();
    return res.json();
  }
  let activeTask=null;
  chrome.runtime.onMessage.addListener((message,sender)=>{
    if(sender.id===chrome.runtime.id&&message.type==='reference-progress'&&activeTask&&message.id===activeTask){
      post('progress',{id:activeTask,progress:message.progress}).catch(()=>{});
    }
  });
  notice("已检测到扩展，正在核对配对状态。");
  while(chrome.runtime?.id){
    try{
      const {offer}=await post("next",{preview:true});
      if(!chrome.runtime?.id)return;
      notice("已连接 AI教培专用，请保留此看板标签页。");
      if(!offer)continue;
      const {id,job}=await post("next",{accept:offer});
      if(!id)continue;
      let result;
      activeTask=id;
      try{
        result=await chrome.runtime.sendMessage({job,id});
        if(!result?.state)throw Error();
      }catch{result={state:"blocked",message:"任务页意外关闭或结果过大，请重新检查。"};}
      activeTask=null;
      try{
        await post("reply",{id,result});
      }catch{
        // Never replay a capture or model request. If an oversized reply was
        // rejected, let the server stop instead of waiting out its full lease.
        if(result?.state!=="success")throw Error();
        await post("reply",{id,result:{state:"blocked",message:"看板未接收完整结果，请核对连接与数据大小。"}});
      }
    }catch{
      notice("尚未连接，请核对本机服务或使用管理员绑定此账号。");
      await new Promise(resolve=>setTimeout(resolve,5000));
    }
  }
})();
