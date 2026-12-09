"use strict";
(()=>{
 const {define,button,dialog,post,pick,field,filters,stats,hint,pager}=LocalOps;
 const types={video:"视频生成成本",ad:"投流成本",revenue:"归因收入"};
 const kinds={videoCost:"video",adCost:"ad",roi:"revenue"};
 const currencies={CNY:"人民币 · CNY",USD:"美元 · USD"};
 function render({key,data:d,query:q}){
   if(d.private)return ["",panel("内部经营台账",hint("收支金额与项目名仅供运营人员和管理员查看。请切换角色后访问。"))];
   const type=kinds[key],income=key==="roi";
   const bar=filters(field("项目全名","project",q.project,'maxlength="80" list="cost-projects"')+
     '<datalist id="cost-projects">'+d.projects.map(x=>`<option value="${esc(x)}"></option>`).join("")+'</datalist>'+
     field("月份","month",q.month,'type="month"')+pick("币种","currency",{"":"全部币种",...currencies},q.currency));
   const summary=d.summary.map(s=>{
     const unit=s.currency+" · ";
     return income?stats([[unit+"视频生成",s.video],[unit+"投流",s.ad],["归因收入",s.revenue],["已核算成本",s.cost],["收入减成本",s.profit],["投入产出率",s.roi_pct==null?null:s.roi_pct+"%"]])+
       (s.missing.length?hint(s.currency+" 有项目缺少"+s.missing.map(k=>types[k]).join("、")):""):
       stats([[unit+types[type],s[type]]]);
   }).join("");
   const note=income?"投入产出率 =（归因收入 − 视频生成成本 − 投流成本）÷ 两项成本之和。按筛选期间和项目核算，币种分开。各项目三项齐全且合计成本大于零才计算，确无支出请登记 0。":
     "只汇总已登记的实际账单，作废记录不计入。各币种独立核算，不自动换汇。";
   const list=table(["日期","项目","类别","币种","金额","状态",...(admin()?["凭据与更正","操作"]:[])],d.items.map(r=>[
     esc(r.date),esc(r.project),types[r.kind],r.currency,esc(r.amount),r.voided?"已作废":r.corrects?"已更正":"有效",
     ...(admin()?[esc(r.source)+(r.void_reason?hint(r.void_reason):""),r.voided?"—":r.source.startsWith("AD#")?'<a href="#adReview">在投流复盘更正</a>':button("更正","correct",r.id)+button("作废","void",r.id)]:[])
   ]),"尚无匹配的账单。管理员可按原始凭据登记，不会触发扣费。");
   return [admin()?button("登记"+types[type],"add","","primary"):"",bar+hint(note)+summary+panel("本地台账",list+pager(d))];
 }
 function act({key,data,query},action,id){
   const r=data.items.find(x=>x.id===id)||{},kind=r.kind||kinds[key];
   const reason=field("原因","reason","","required maxlength=200");
   const body=action==="void"?hint("作废 "+r.project+" 的 "+r.currency+" "+r.amount+"，原始记录仍会保留。"):
     field("项目","project",r.project||query.project,"required maxlength=80")+field("账单日期","date",r.date,'type="date" required')+
     pick("币种","currency",currencies,r.currency||query.currency)+field("实际金额","amount",r.amount,'type="number" min="0" step="0.000001" required')+
     field("凭据编号或来源（仅管理员可见）","source",r.source,"required maxlength=200")+hint("每笔使用唯一凭据编号，请勿填写密钥或账户密码。");
   dialog(({add:"登记",correct:"更正",void:"作废"})[action]+types[kind],body+(action==="add"?"":reason),
     f=>post(key,{action,...(id?{id}:{}),...(action==="void"?{}:{kind}),...f}),action==="void"?"确认作废":"保存");
 }
 define(Object.keys(kinds),render,act);
})();
