"use strict";
window.ReferenceShelves=(()=>{
  const shelves={hotspotReference:["hotspot","热点"],motionRef:["motion","动效"],
    structureReference:["structure","视频结构"],styleReference:["style","视觉风格"]};
  async function render(root,key){
    if(!Object.hasOwn(shelves,key))return;
    const [box,label]=shelves[key];
    const shelf=document.createElement("section");
    shelf.dataset.referenceShelf=box;
    shelf.className="ops-panel ref-shelf";
    const header=root.querySelector(".ops-intro,.intro,h1");
    if(header)header.after(shelf);else root.prepend(shelf);
    async function load(){
      try{
        const rows=(await api("references/boxes"))[box];
        if(!shelf.isConnected||location.hash!=="#"+key)return;
        shelf.innerHTML=`<div class="ops-panel-head"><h2>已保存的${label}参考 · ${rows.length}</h2>
          <div class="actions"><a href="#videoSearch">寻找视频</a><a href="#fusion">前往融合创作</a></div></div>`+
          table(["视频与来源","推荐理由","保存时的拆解","保存时间",...(canWrite()?["管理"]:[])],
            rows.map((r,i)=>[
              `${link(r.title||"查看原视频",r.original_url)}<div class="muted">${esc(names[r.platform]||r.platform)} · ${esc(r.author||"未知账号")}</div>`,
              esc(r.reason||r.query||"暂无备注"),
              `<details><summary>${r.status==="observed"?"有证据":"待核验"} · 快照 ${esc(r.snapshot_id)}</summary>
              <p>${esc(r.summary||"暂无对应证据")}</p><p>${esc(r.advice)}</p>
              <small>${esc(r.evidence?.join("、"))}</small></details>`,
              esc(when(r.saved_at)),
              ...(canWrite()?[`<button type="button" data-unsave="${i}">移除</button>`]:[])
            ]),"在「智能寻找视频」中选好视频并保存后，即可在这里查看。");
        shelf.onclick=async e=>{
          const b=e.target.closest("[data-unsave]");
          if(!b||b.disabled)return;
          const item=rows[Number(b.dataset.unsave)];
          if(!confirm("从"+label+"参考中移除《"+(item.title||"此视频")+"》？"))return;
          b.disabled=true;
          try{
            await api("references/boxes","POST",{action:"remove",box,content_id:item.content_id,snapshot_id:item.snapshot_id});
            await load();
          }catch(err){b.disabled=false;toast(err.message);}
        };
      }catch(err){shelf.textContent="读取已保存的参考失败 · "+err.message;}
    }
    return load();
  }
  return {render};
})();
