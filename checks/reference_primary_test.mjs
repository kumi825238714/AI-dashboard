// Verify the MV3 worker in a simulated extension environment. No network or profiles.
import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
const manifest=JSON.parse(await readFile(new URL("../chrome-reference/manifest.json",import.meta.url)));
assert.deepEqual(manifest.permissions,["scripting","storage"]);
assert.equal(manifest.host_permissions.length,4);
const operations=[];
let url,callback,isBlocked=false,streaming=false;
globalThis.chrome={
  runtime:{id:"self",onMessage:{addListener(fn){callback=fn;}}},
  tabs:{
    async create(req){operations.push(req);assert.equal(req.url,"about:blank");return {id:42};},
    async update(id,changes){assert.equal(id,42);operations.push(changes);if(changes.url)url=new URL(changes.url);},
    async remove(id){assert.equal(id,42);operations.push("close");},
  },
  scripting:{async executeScript({func,target,args}){
    assert.deepEqual(target,{tabId:42});
    if(func.name==="cards"){
      assert.equal(args[1],20);
      return [{result:{blocked:isBlocked,items:Array.from({length:20},(_,i)=>({external_id:String(i+100)}))}}];
    }
    if(func.name==="observe"){
      assert.equal(args[1],"12345");
      if(streaming)await new Promise(resolve=>setTimeout(resolve,1400));
      return [{result:{state:"success",frames:[]}}];
    }
    if(func.toString().includes('__referenceProgress'))return [{result:{type:'progress',current_sec:1.2,duration:240,frames:3}}];
    return [{result:[url.origin,url.pathname,"complete"]}];
  }}
};
const {run}=await import("../chrome-reference/worker.js");
assert.equal(callback({job:{}},{id:"self",frameId:0,origin:"https://example.org"},()=>{}),false);
for(const platform of ["douyin","bilibili","xiaohongshu"]){
  operations.length=0;
  const result=await run({platform,action:"search",query:"科普"});
  assert.equal(result.items.length,20);
  assert.equal(operations[1].muted,true);
  assert.equal(operations.at(-1),"close");
  assert.ok(new URL(result.source_url).hostname.endsWith("."+platform+".com"));
}
const watch={platform:"douyin",action:"watch",url:"https://www.douyin.com/video/12345",step:1,max_seconds:180};
assert.equal((await run(watch)).state,"success");
streaming=true;
const ticks=[];
assert.equal((await run({...watch,max_seconds:600},tick=>ticks.push(tick))).state,'success');
assert.deepEqual(ticks,[{type:'progress',current_sec:1.2,duration:240,frames:3}]);
streaming=false;
const count=operations.length;
for(const target of ["http://www.douyin.com/video/12345","https://www.douyin.com.example/video/12345",
                      "https://www.douyin.com/user/12345","https://www.bilibili.com/video/12345"]){
  await assert.rejects(run({...watch,url:target}));
}
assert.equal(operations.length,count);
isBlocked=true;
assert.equal((await run({platform:"xiaohongshu",action:"search",query:"动效"})).state,"blocked");
console.log("PASS: three-site search, streamed progress with unchanged final reply, separate muted task tabs, origin and URL checks, login gate");
