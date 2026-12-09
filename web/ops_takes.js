"use strict";
(()=>{
 const {define,button,field,pick,filters,hint,pager,dialog,post,update}=LocalOps;
 const types={speech:"独立人声",effect:"非音乐音效"};
 const label=s=>(s.title||s.script_id.slice(0,8))+" · v"+s.version+" · "+s.shot_id;
 function render({data:d,query:q}){
   const list=table(["录音","类别","时长","绑定的脚本与镜头","授权状态",...(canWrite()?["操作"]:[])],d.items.map((r,i)=>[
     esc(r.filename)+hint(when(r.created_at)),types[r.kind],r.duration_ms+" ms",
     r.bindings.map((b,j)=>esc(label(b))+(canWrite()&&!r.revoked_at?button("解绑","unbind",i+"-"+j):"")).join("<br>")||"—",
     (r.revoked_at?"已停用":"已登记")+(r.source?hint(r.source):""),...(canWrite()?[r.revoked_at?"—":
       button("试听","listen",i)+(d.shots.length?button("绑定","bind",i):"")+(admin()?button("停用","revoke",i):"")]:[])
   ]),"尚无符合条件的录音。上传时请提供本地保存与试听授权。");
   return [canWrite()?button("登记录音","upload","","primary"):"",filters(pick("类别","kind",{"":"全部",...types},q.kind)+field("文件名","q",q.q))+
     hint("录音只存本机。可关联已保存的脚本镜头，超出镜头时长时禁止绑定。绑定不代表已经试读审核，也不会自动发送给视频模型。")+panel("录音库",list+pager(d))];
 }
 async function act({key,data:d,query},action,index){
   const [i,j]=index.split("-"),r=d.items[i];
   if(action==="upload")return dialog("登记本地录音",pick("用途","kind",types)+field("来源和许可依据","source","","required maxlength=250")+
     '<label>PCM WAV，最多 2 MiB、60 秒<input type="file" name="file" accept=".wav" required></label><label><input type="checkbox" name="consent" required>仅含独立人声或非音乐音效，已获本地存储和团队试听授权</label>',async f=>{
       if(f.file.size>2097152)throw Error("录音超过 2 MiB");
       const wav=await new Promise((ok,err)=>{const reader=new FileReader();reader.onerror=()=>err(Error("无法读取文件"));
         reader.onload=()=>ok(reader.result.split(",")[1]);reader.readAsDataURL(f.file);});
       return post(key,{action,kind:f.kind,filename:f.file.name,source:f.source,authorized:f.consent==="on",wav});
     });
   const id=r.id;
   if(action==="listen"){
     const {wav}=await api("ops/takes?listen="+encodeURIComponent(id));
     if(location.hash!=="#takes"||!canWrite())return;
     const url=URL.createObjectURL(new Blob([Uint8Array.from(atob(wav),c=>c.charCodeAt(0))],{type:"audio/wav"}));
     modal(r.filename,'<audio controls></audio>');
     const player=$("#modal audio");player.src=url;
     $("#modal").addEventListener("close",()=>{player.pause();player.removeAttribute("src");URL.revokeObjectURL(url);},{once:true});
   }
   if(action==="revoke")return dialog("停用录音",hint("停止「"+r.filename+"」的试听与新绑定。保留原始记录供核查。"),()=>post(key,{action,id}),"确认停用");
   if(action==="bind")return dialog("绑定镜头",pick("脚本版本和镜头","index",Object.fromEntries(d.shots.map((s,n)=>[n,label(s)+" · "+s.duration_ms+" ms"]))),f=>{
     const {script_id,version,shot_id}=d.shots[f.index];return post(key,{action,id,script_id,version,shot_id});
   });
   if(action==="unbind"){await post(key,{action,id,...r.bindings[j]});if(location.hash==="#takes")await update(query);}
 }
 define(["takes"],render,act);
})();
