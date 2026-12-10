"use strict";
(()=>{
  const L=window.LocalOps;
  const batches={"":"全部来源",douyin_hot_top20:"抖音热榜 Top20",kw_ai_top20:"AI 关键词 Top20",kw_ai_edu_top20:"AI教培 Top20",other:"其他"};
  const boxes={hotspot:"热点参考",motion:"动效参考",structure:"视频结构参考",style:"视觉风格参考"};
  let registration=null;
  const post=data=>api("references/manual","POST",data);
  const tag=text=>`<span class="ops-tag">${esc(text)}</span>`;
  function render(s){
    const {items,summary}=s.data;
    return [L.button("+ 通过链接/ID添加视频","add","","primary"),
      (registration?.task?`<div class="local-hint" role="status">${esc(registration.message)} ${btn("查看采集任务","task",registration.task)}</div>`:"")+
      L.stats([["库内总数",summary.total],["抖音热榜",summary.douyin_hot_top20],["AI 关键词",summary.kw_ai_top20],["AI教培关键词",summary.kw_ai_edu_top20]])+
      L.filters(L.pick("来源批次","batch",batches,s.query.batch||"")+L.pick("平台","platform",{"":"全部平台",douyin:"抖音",xiaohongshu:"小红书",bilibili:"B 站"},s.query.platform||"")+
        L.field("关键词","q",s.query.q||"")+L.field("人工标签","tag",s.query.tag||"")+L.pick("排序","sort",{saved_at:"最新保存",heat:"综合热度",likes:"点赞数",comments:"评论数",favorites:"收藏数",shares:"转发数"},s.query.sort||"saved_at"))+
      `<div class="manual-grid">${items.map(r=>`<section class="manual-card" data-manual-content="${esc(r.content_id)}">${videoCard(r,{history:false})}
        <div class="manual-tags">${r.boxes.map(b=>tag(boxes[b])).join("")}${r.tags.map(tag).join("")}</div>
        <p class="manual-note">${esc(r.note||"暂无借鉴备注")}</p><div class="manual-projects">${r.projects.map(p=>`<a href="#fusion" data-project-id="${esc(p.id)}">${esc(p.title)} ↗</a>`).join(" · ")}</div>
        <div class="manual-meta">保存于 ${esc(when(r.saved_at))} · 指标观测于 ${esc(when(r.observed_at))}</div>
        <div class="manual-actions">${L.button("以此启动原创项目","start-project",r.content_id,"primary")}${L.button("分配到四维参考框","assign",r.content_id)}${L.button("创建/加入原创项目","project",r.content_id)}${L.button("编辑备注","edit",r.content_id)}${L.button("同步最新指标","sync",r.content_id)}${L.button("移除","remove",r.content_id)}</div></section>`).join("")||'<div class="ops-empty">还没有保存的作品。可从各平台热点榜保存，或通过已采集链接 / ID 添加。</div>'}</div>`];
  }
  async function act(s,action,id){
    return ReferenceShelves.requireRole(async()=>{
      const row=s.data.items.find(r=>r.content_id===id);
      if(action==="add")return L.dialog("通过链接 / ID 添加视频",L.field("已采集作品链接或内容 ID","target","",'required placeholder="https://www.douyin.com/video/…"')+
        L.hint("尚未采集的作品会创建快照任务；抖音 / 小红书待管理员费用审批，B 站免费直采。采集完成后可用同一链接入库。"),async d=>{
          const result=await post({action:"register_existing",target:d.target});
          registration=result.task?result:null;
        },"检索并添加");
      if(!row)return;
      if(action==="start-project")return ReferenceShelves.openSaveModal({...row,boxes:["hotspot"],destination:"new_project"});
      if(action==="assign")return ReferenceShelves.openSaveModal(row);
      if(action==="project"){
        const data=await api("ops/fusion"),projects=data.projects||data.data?.projects||[];
        return L.dialog("创建 / 加入原创项目",L.pick("项目","project",{"":"创建新项目",...Object.fromEntries(projects.filter(p=>p.status!=="archived").map(p=>[p.id,p.title]))},"")+
          L.field("新项目名称","title",row.title||"原创视频项目"),async d=>{
            const project=d.project||(await api("ops/fusion","POST",{action:"create_project",title:d.title,idea:row.note||"参考已保存来源，自行创作"})).id;
            await post({action:"save",content_id:id,project_id:project,boxes:["hotspot"]});
            location.hash="fusion";
          },"绑定并前往项目");
      }
      if(action==="edit")return L.dialog("编辑标签与借鉴备注",L.field("人工标签（逗号分隔）","tags",row.tags.join(", "))+
        `<label>借鉴备注<textarea name="note" rows="4" maxlength="1000">${esc(row.note)}</textarea></label>`,d=>post({action:"update",content_id:id,tags:d.tags.split(/[,，、\n]/).map(s=>s.trim()).filter(Boolean),note:d.note}));
      if(action==="remove"&&!confirm("从手动库移除此视频？已冻结进原创项目的参考仍会保留。"))return;
      await post({action:action==="sync"?"update":"remove",content_id:id,...(action==="sync"?{sync:true}:{})});
      await L.update(s.query);toast(action==="sync"?"已同步最近一次有效快照":"已从手动库移除");
    });
  }
  L.define(["manualLibrary"],render,act);
  document.addEventListener("manual-library-saved",()=>{if(location.hash==="#manualLibrary")refresh();});
})();
