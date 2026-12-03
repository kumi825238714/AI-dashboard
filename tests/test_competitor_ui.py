"""Exercise competitor monitoring interactions against an isolated, simulated HTTP contract."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tests.test_guest_lists import CHROME, ROOT


@unittest.skipUnless(Path(CHROME).is_file(), "需要 Chrome 或 Chromium")
class CompetitorBrowserTest(unittest.TestCase):
    def test_monitoring_directory_and_history(self):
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
            self.assertIn('data-peer-test="passed"', proc.stdout, proc.stdout[-2000:])


FIXTURE = """
let peerTestRole='admin', writes=[];
const testGroup={id:'g1',name:'课程号'};
const testAccount={id:'a1',platform:'weibo',kind:'institution',group_id:'g1',group_name:'课程号',
  external_id:'10086',name:'测试教学账号',enabled:true,min_samples:5,interval_minutes:120,
  outlier_ratio:3,profile_url:'https://weibo.com/u/10086'};
const testObservation={external_id:'p1',title:'隔离示例作品', metrics:{likes:0}, price:{amount:0,currency:'CNY',unit:'次'},
  category:null,real_questions:null, observed_at:220, published_at:null, evidence:{id:'e1',url:'https://weibo.com/10086/p1'}};
window.fetch = async(path,options={})=>{
  const key=new URL(path,'http://localhost').pathname.slice(5);
  let result=[];
  if(options.method!=='GET'){writes.push([key,options.method,JSON.parse(options.body)]);result={id:'new1'};}
  else if(key==='overview')result={role:peerTestRole,sources:[],settings:{},budget:{}};
  else if(key==='competitors')result={accounts:[testAccount],groups:[testGroup]};
  else if(key==='competitors/accounts/a1')result={account:testAccount,items:[{...testObservation,history:[testObservation]}],
    follower_history:[],frequency:{sample_count:0,posts_per_week:null},summary:{categories:[],questions:[],competition:null,
    unmet_demand:null,performance:[]},anomalies:[],research_tasks:[{id:'researchid',state:'queued',created:221}]};
  return {ok:true,status:200,json:async()=>result};
};
window.addEventListener('load',async()=>{
  const one=s=>document.querySelector(s), tick=()=>new Promise(r=>setTimeout(r,0));
  const hasAction=(act)=>!!document.querySelector('[data-action="'+act+'"]');
  const check=(ok,why)=>{if(!ok)throw Error(why);};
  try{
    await action('nav','competitors');check(hasAction('peerOpen'),'账号入口');
    let filter=one('#peer-group-filter');filter.value='-';filter.dispatchEvent(new Event('change'));
    check(!hasAction('peerOpen'),'按组筛选');filter=one('#peer-group-filter');filter.value='g1';filter.dispatchEvent(new Event('change'));
    await action('peerOpen','a1');
    check(one('#workspace').textContent.includes('隔离示例作品')&&!hasAction('peerCollect')&&hasAction('peerScan'),'授权来源能力');
    await action('peerItem','p1');check(one('#modalBody').textContent.includes('0 CNY')&&one('#modalBody').textContent.includes('点赞 0'),'真实零和历史观测');
    one('#close').click();await action('peerImport','a1');
    const f=one('#modal form');f.elements.record.value='[]';f.requestSubmit();await tick();
    check(one('#modal').open&&!writes.some(w=>w[0].endsWith('/observations')),'拒绝非对象');
    f.elements.record.value=JSON.stringify({external_id:'p1',author_id:'10086',title:'测试',provenance:'隔离输入'});
    f.requestSubmit();await tick();check(writes.some(w=>w[0].endsWith('/observations')),'授权导入');
    await action('peerList');await action('peerGroupEdit','g1');
    one('#modal form').elements.name.value='研究组';one('#modal form').requestSubmit();await tick();
    check(writes.some(w=>w[0]==='competitors/groups/g1'&&w[1]==='PUT'&&w[2].name==='研究组'),'分组管理');
    await action('peerEdit','');const add=one('#modal form');
    add.elements.platform.value='bilibili';add.elements.external_id.value='123';add.elements.name.value='账号';
    add.requestSubmit();await tick();
    check(writes.some(w=>w[0]==='competitors/accounts'&&w[2].enabled===true&&w[2].interval_minutes===120),'账号创建');
    await action('peerScan','a1');check(writes.some(w=>w[0]==='tasks'&&w[2].kind==='competitor_scan'),'库存扫描');
    peerTestRole='viewer';await refresh();await action('nav','competitors');await action('peerOpen','a1');
    check(!hasAction('peerImport')&&!hasAction('peerEdit')&&!hasAction('peerScan')&&hasAction('peerItem'),'只读权限');
    document.body.dataset.peerTest='passed';
  }catch(e){document.body.append(e.message);}
});
"""
