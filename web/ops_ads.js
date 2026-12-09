"use strict";
(()=>{
 const {define,button,pick,field,hint,filters,pager,dialog,post,stats}=LocalOps;
 const pages={adPotential:"投流潜力分析",adBudget:"投流预算预测",adStrategy:"投流策略生成",adExecution:"投流执行",adReview:"投流效果复盘"};
 const stages={measured:"待测算",budgeted:"已有预算",draft:"策略草稿",submitted:"待审核",approved:"内部已通过",rejected:"已退回",prepared:"执行单已备好",reviewed:"回执已登记"};
 const verbs={observe:"登记作品",estimate:"测算预算",draft:"生成策略",submit:"提交审核",approve:"内部通过",reject:"退回",prepare:"生成执行单",review:"登记平台回执",correctReview:"更正回执"};
 const explanation={
   adPotential:"使用发布后相同时段、同一自有账号的其他作品作比较。自然线索转化表现不代表付费投放结果。",
   adBudget:"预算以用户输入的单条线索成本假设测算。预测不是报价。没有假设时只列出预算上限与目标。",
   adStrategy:"根据目标人群、成本假设、总预算和测试周期生成内部草稿。提交后由管理员核对。",
   adExecution:"仅供内部审核和导出。未连接广告平台，不创建广告、不发送、不扣费。实际投放必须另行审批。",
   adReview:"按实际平台回执复盘。仅管理员可登记，支出与可核实的归因收入会同步到经营总览。"
 };
 const fmt=(v,s="")=>v==null?"—":v+s;
 const count=(label,name,required=false)=>field(label,name,"",'type="number" min="0" step="1" '+(required?"required":""));
 const amount=(label,name,required=true)=>field(label,name,"",'type="number" min="0" step="0.01" '+(required?"required":""));
 const accounts=d=>Object.fromEntries(d.accounts.map(a=>[a.id,(names[a.platform]||"微博")+" · "+a.name+" · "+a.external_id]));
 function body(key,r,i){
   const a=r.potential,b=r.budget,m=r.result,stage=r.state;
   const act=k=>button(verbs[k],k,i);
   const editable=["budgeted","draft","rejected"].includes(stage);
   const budget=stats([["目标线索数",r.goal],["预算上限 · "+r.currency,r.cap],["每条成本假设",r.assumption],
      ["假设下建议预算",b?.recommended_budget],["预计可覆盖线索",b?.feasible_leads],["达标成本上限",b?.ceiling_cpl]]);
   if(key==="adPotential")return stats([["窗口天数",r.window],["自然播放",r.views],["自然线索",r.leads],["线索转化率",fmt(a.conversion_pct,"%")],["参照作品",a.samples],["转化分位",fmt(a.percentile,"%")]])+
     hint([a.method,a.reason,r.source].filter(Boolean).join(" · "))+'<a href="#adBudget">查看预算测算</a>';
   if(key==="adBudget")return budget+hint([r.assumption_source,b?.reason].filter(Boolean).join(" · "))+
     (editable||stage==="measured"?act("estimate"):"");
   const strategy=(r.strategy?"<p>"+esc(r.strategy)+"</p>":hint("请先完成预算测算与策略生成。"))+(r.decision?hint("审核意见 · "+r.decision):"");
   if(key==="adStrategy")return budget+strategy+(editable?act("draft"):"")+(stage==="draft"?act("submit"):"");
   if(key==="adExecution")return strategy+
     (admin()&&stage==="submitted"?act("approve")+act("reject"):"")+
     (admin()&&stage==="approved"?act("prepare"):"")+
     (r.sheet?"<pre>"+esc(r.sheet)+"</pre>"+button("导出执行单","export",i):"");
   if(!m)return stage==="prepared"&&admin()?act("review"):hint("待完成内部审批、生成执行单并取得平台实际回执。");
   return stats([["实际支出 · "+r.currency,m.spend],["归因收入",m.revenue],["曝光",m.impressions],["点击",m.clicks],["线索",m.leads],
     ["点击率",fmt(m.ctr_pct,"%")],["点击转化率",fmt(m.conversion_pct,"%")],["单条成本",m.cpl],["广告支出回报倍数",m.roas]])+
     hint([m.date,m.receipt,m.over_cap?"实际支出超出预算上限，请核查":null,m.reason,m.correction].filter(Boolean).join(" · "))+(admin()?act("correctReview"):"");
 }
 function render({key,data:d,query:q}){
   if(d.private)return ["",panel("投流工作区",hint(explanation[key]+" 请切换至内容运营或管理员查看内部方案。"))];
   const nav='<div class="actions">'+Object.entries(pages).map(([k,l])=>k===key?"<b>"+l+"</b>":'<a href="#'+k+'">'+l+"</a>").join("")+"</div>";
   const bar=filters(pick("账号","account",{"":"全部自有账号",...accounts(d)},q.account)+field("作品或项目","q",q.q));
   const list=d.items.map((r,i)=>`<article><h3>${esc(r.project)} · ${link(r.title,r.url)}</h3>
      ${esc(r.name)} · ${esc(names[r.platform]||"微博")} · ${stages[r.state]} · v${r.version}${body(key,r,i)}
      <details><summary>流程记录</summary>${r.changes.map(c=>hint("v"+c.version+" · "+verbs[c.action]+" · "+roles[c.role]+" · "+when(c.at))).join("")}</details></article>`).join("");
   return [key==="adPotential"&&d.accounts.length?button("登记自有作品","observe","","primary"):'<a href="#ownAccounts">自有账号</a>',
     nav+hint(explanation[key])+bar+panel("内部投流方案",(list||hint(d.accounts.length?"请在投流潜力分析中登记作品，或重置筛选。":"先登记具有管理权限的自有账号。"))+pager(d))];
 }
 function act({key,data:d},action,i){
   if(action==="observe")return dialog(verbs[action],pick("账号","account_id",accounts(d))+field("项目（与经营台账一致）","project","","required maxlength=80")+
     field("作品标题","title","","required")+field("原生作品 ID","work_id","","required")+field("平台原始链接","url","","type=url required")+
     pick("自然数据窗口","window",{"1":"发布后 1 天","7":"发布后 7 天","30":"发布后 30 天"})+count("自然播放","views")+count("自然归因线索","leads")+
     field("数据依据","source","","required")+pick("币种","currency",{CNY:"人民币",USD:"美元"})+count("目标线索数","goal",true)+amount("计划预算上限","cap")+
     '<label><input type="checkbox" name="consent" required>我确认账号与作品归属，并已获内部分析和投放规划授权</label>',f=>post(key,{...f,action,authorized:f.consent==="on"}));
   const r=d.items[i];
   if(action==="export"){
     const a=document.createElement("a");a.href=URL.createObjectURL(new Blob([r.sheet],{type:"text/plain;charset=utf-8"}));
     a.download="内部执行单-"+r.id.slice(0,12)+".txt";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);return;
   }
   const fields={
     estimate:amount("单条线索成本假设 · "+r.currency,"assumption")+field("假设依据","basis","","required"),
     draft:field("目标受众","audience","","required maxlength=90")+count("计划测试天数（1–30）","days",true),
     approve:field("审核意见","note","","required"),reject:field("退回原因","note","","required"),
     submit:hint("提交后锁定草稿，等待管理员审核。"),prepare:hint("只生成本地执行单。不会启动投放。"),
     review:field("回执编号","receipt","","required")+field("回执日期","date","","type=date required")+
       amount("实际支出 · "+r.currency,"spend")+amount("可核实的归因收入（可空）","revenue",false)+count("曝光","impressions")+
       count("点击","clicks")+count("线索","leads")+hint("确认后同步写入经营台账。请勿重复登记。")
   };
   if(action==="correctReview"){
     fields.correctReview=fields.review+field("更正原因","reason","","required maxlength=150");
   }
   dialog(verbs[action],hint(r.project+" · "+r.title+" · "+r.currency+" "+r.cap)+fields[action],
     f=>post(key,{action,id:r.id,version:r.version,...f}),"确认"+verbs[action]);
   if(action==="correctReview"){
     for(const name of ["receipt","date","spend","revenue","impressions","clicks","leads"])
       $("#modal form").elements[name].value=r.result[name]??"";
   }
 }
 define(Object.keys(pages),render,act);
})();
