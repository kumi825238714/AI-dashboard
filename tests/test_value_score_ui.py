"""Exercise admin scoring interactions against an isolated, simulated HTTP contract."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tests.test_guest_lists import CHROME, ROOT


@unittest.skipUnless(Path(CHROME).is_file(), "需要 Chrome 或 Chromium")
class ValueScoreBrowserTest(unittest.TestCase):
    def test_details_roles_and_replay(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            page = (ROOT / "web/index.html").read_text().replace(
                'defer src="/app.js"', 'src="./fixture.js"></script><script defer src="./app.js"'
            ).replace('href="/style.css"', 'href="./style.css"')
            (folder / "index.html").write_text(page)
            shutil.copyfile(ROOT / "web/app.js", folder / "app.js")
            shutil.copyfile(ROOT / "web/style.css", folder / "style.css")
            (folder / "fixture.js").write_text(FIXTURE)
            proc = subprocess.run(
                [CHROME, "--headless", "--disable-background-networking", "--no-first-run",
                 "--disable-gpu", f"--user-data-dir={folder}/profile", "--virtual-time-budget=4000",
                 "--window-size=420,840", "--dump-dom", (folder / "index.html").as_uri()],
                capture_output=True, text=True, check=True, timeout=30,
            )
            self.assertIn('data-value-test="passed"', proc.stdout, proc.stdout[-2000:])


FIXTURE = """
let testRole = 'admin', saved, submitted;
const cfg = {id:'policy1', version:1, created_at:200, required:['relevance'],
  weights:{relevance:25, growth:20, conversion:15, demand:15, acquisition:15, freshness:10},
  priority_threshold:85, observe_threshold:70, min_confidence:.75};
const run = {id:'run1',policy_id:'policy1',computed_at:300};
function sample(replay) {
  const signal = {value:0, weight:25, effective_weight:40, reason:'冻结样本 <script>', evidence:[]};
  return {run_id:'run1',computed_at:300, backtested_at:replay ? 400 : null,policy:cfg,
    items:Array.from({length:26},(_,i)=>({event_id:String(i),title:'教学样本 '+i,
      total_score:i===25?null:0,status:i===25?'unscorable':'partial',missing:['growth'],
      pool:i===25?'unscored':'low',confidence_level:'low',confidence:.15,auto_eligible:false,
      computed_at:300,gate_reasons:['数据不足'],factors:Object.fromEntries(Object.keys(cfg.weights).map(k=>
      [k,k==='growth'?{...signal,value:null,effective_weight:null}:signal])),
      indicators:Object.fromEntries(Object.keys(valueIndicatorNames).map(k=>[k,signal])),
      original_total_score:replay ? 78 : null,score_delta:replay ? -78 : null}))};
}
window.fetch = async (path,opt={}) => {
  const u=new URL(path,'http://localhost'), k=u.pathname.replace('/api/','');
  let result=[];
  if(k==='overview')result={role:testRole,sources:[],budget:{},settings:{}};
  if(k==='value-scores')result=sample(false);
  if(k==='value-scores/backtest'){
    if (u.searchParams.get('run')!=='run1'||u.searchParams.get('policy')!=='policy2') throw Error('回测参数缺失');
    result=sample(true);
  }
  if(k==='value-scores/history')result={runs:[run],policies:[cfg,{...cfg,id:'policy2',version:2,created_at:350}]};
  if(k==='value-scores/policy'){if(opt.method==='PUT')saved=JSON.parse(opt.body);result=cfg;}
  if(k==='tasks'&&opt.method==='POST'){submitted=JSON.parse(opt.body);result={id:'task11'};}
  return {ok:true,status:200,json:async()=>result};
};
window.addEventListener('load',async()=>{
  const one=s=>document.querySelector(s);
  const verify=(ok,label)=>{if(!ok)throw Error(label)};
  const button=name=>[...document.querySelectorAll('#workspace button, #modal button')].find(n=>n.textContent===name);
  const tick=()=>new Promise(res=>setTimeout(res,0));
  try{
    await action('nav','valueScores');
    verify(document.querySelectorAll('#workspace tbody tr').length===25,'分页');
    verify(one('#workspace tbody tr').children[1].textContent==='0','零分');
    await action('valueNext');verify(one('#workspace tbody tr').children[1].textContent==='—','空分值');
    await action('valueDetail','25');
    verify(one('#modal').textContent.includes('热度增长速度')&&one('#modal').textContent.includes('视频生成可行性'),'分项和独立指标');
    verify(one('#modal').textContent.includes('冻结样本 <script>')&&!one('#modal script'),'证据转义');
    one('#close').click(); await action('valuePolicy');
    const policy=one('#modal form');policy.elements.relevance.value='24';policy.elements.growth.value='21';
    policy.requestSubmit();await tick();
    verify(saved.id==='policy1'&&saved.weights.growth===21&&saved.required.includes('relevance'),'配置保存');
    await action('valueHistory');const historyForm=one('#modal form');
    historyForm.elements.policy.value='policy2';historyForm.requestSubmit();await tick();
    verify(one('#workspace').textContent.includes('历史证据回测')&&one('#workspace').textContent.includes('-78'),'历史证据回测');
    await action('valueLatest');await action('valueRecalculate');
    verify(submitted.kind==='score'&&Object.keys(submitted.input).length===0,'重算任务');
    testRole='viewer';await refresh();await action('nav','valueScores');
    verify(!button('配置权重与阈值')&&!button('重新评分')&&button('历史与回测'),'只读权限');
    document.body.dataset.valueTest='passed';
  }catch(error){document.body.append(error.message);}
});
"""
