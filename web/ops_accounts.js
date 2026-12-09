"use strict";
(()=>{
 const {define,button,field,pick,filters,hint,pager,dialog,post,stats}=LocalOps;
 const platforms={douyin:"抖音",xiaohongshu:"小红书",bilibili:"哔哩哔哩",weibo:"微博"};
 const metrics={followers:"期末粉丝",views:"当日播放",likes:"当日点赞",leads:"当日线索"};
 const options=accounts=>Object.fromEntries(accounts.map(a=>[a.id,platforms[a.platform]+" · "+a.name+" · "+a.external_id]));
 function render({key,data:d,query:q}){
   if(d.private)return ["",panel("自有账号数据",hint("仅内容运营和管理员可查看自有账号数据。请在右上角切换角色。"))];
   const forecast=key==="accountForecast";
   const selected=d.selected;
   const controls=forecast?'<a href="#ownAccounts">登记账号及数据</a>':button("添加账号","add")+(selected?button("批量导入","import")+button("登记快照","record","","primary"):"");
   if(!selected)return [controls,panel("自有账号",hint("请先添加有管理授权的自有账号。当前未连接平台后台，不会自动读取或付费抓取数据。"))];
   const bar=filters(pick("自有账号","account",options(d.accounts),selected.id)+(forecast?
     pick("向后预测","horizon",{"1":"1 天","3":"3 天","7":"7 天"},q.horizon)+pick("历史窗口","window",{"7":"7 天","30":"30 天","90":"90 天"},q.window||"30"):""));
   const meta='<p>'+link("打开账号主页",selected.url)+" · "+(d.latest?"最后记录 "+esc(d.latest.date)+" · 距今 "+d.days_old+" 天":"暂无快照")+'</p>';
   const summary=forecast?Object.entries(d.forecast).map(([k,r])=>panel(metrics[k]+" · "+(r.status==="ready"?"历史外推":"证据不足"),
     stats([["截至 "+(r.as_of||"—"),r.last],["有效样本",r.samples],["每日变化",r.daily_change],[(r.target_date||"—")+" 估算",r.prediction],["回测平均绝对误差",r.backtest_mae],["回测次数",r.backtest_n]])+
     hint([r.method,r.reason,"目标日相对于最后快照，不是相对于今天。过期的结果仅供历史参考。"].filter(Boolean).join(" ")))) .join(""):
     stats(Object.entries(metrics).map(([k,v])=>[v,d.latest?.[k]]));
   const rows=table(["日期",...Object.values(metrics),"版本与依据",...(forecast?[]:["操作"])],d.items.map((r,i)=>[
     r.date,...Object.keys(metrics).map(k=>val(r[k])),"v"+r.version+" · "+esc(r.source),...(forecast?[]:[button("更正","correct",i)])
   ]),"请登记实际数据。未填写的指标保留为空。");
   return [controls,bar+meta+summary+panel("历史快照",rows+pager(d))];
 }
 function act({key,data:d,query},action,index){
   if(action==="add")return dialog("登记自有账号",pick("平台","platform",platforms)+field("账号名称","name","","required")+
     field("平台原生 ID","external_id","","required")+'<label><input type="checkbox" name="consent" required>我拥有或获授权管理该账号及其数据</label>',async f=>{
       const saved=await post(key,{action,platform:f.platform,external_id:f.external_id,name:f.name,authorized:f.consent==="on"});
       query.account=saved.id;delete query.page;
     });
   const batch=action==="import",correct=action==="correct",row=correct?d.items[index]:{};
   const inputs=batch?'<label>选择 UTF-8 JSON 数组<input type="file" name="file" accept=".json" required></label>'+
     hint("每行包含 date（YYYY-MM-DD）以及 followers（期末粉丝）、views（当日播放）、likes（当日点赞）、leads（当日线索）中至少一项。最多 366 行。"):
     field("数据日期","date",row.date||d.as_of,'type="date" required '+(correct?"readonly":""))+Object.entries(metrics).map(([k,label])=>field(label,k,row[k],'type="number" min=0 step=1')).join("");
   dialog(d.selected.name+" · "+(batch?"批量导入":correct?"更正数据":"记录数据"),inputs+field("平台导出或观测依据","source",row.source,"required maxlength=200"),async f=>{
     const {source,file,...record}=f;
     if(file?.size>1024*1024)throw Error("导入文件不能大于 1 MiB");
     const rows=batch?JSON.parse(await file.text()):[record];
     await post(key,{action:correct?"correct":"record",version:row.version,account_id:d.selected.id,source,rows});
     delete query.page;
   });
 }
 define(["ownAccounts","accountForecast"],render,act);
})();
