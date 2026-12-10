"""Real local media, temporary SQLite/API, and Chrome workflow acceptance tests."""
import base64
import http.client
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile
import zlib

from intelligence import materials, service, yyl_remotion, yyl_studio, yyl_thumbnail
from intelligence.store import Store


def foreground_png(path, width=480, height=320):
    """A generated environment with a person-shaped foreground, no external image."""
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff)
    rows = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            head = ((x-330)/36)**2 + ((y-90)/45)**2 < 1
            body = ((x-330)/75)**2 + ((y-260)/130)**2 < 1
            rgb = (221, 173, 137) if head else (46, 84, 126) if body else (182, 184, 190) if y < 250 else (100, 75, 50)
            row.extend(rgb)
        rows.append(bytes(row))
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB',width,height,8,2,0,0,0)) + chunk(b'IDAT',zlib.compress(b''.join(rows))) + chunk(b'IEND', b''))


class StudioStateAndSecurity(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='yyl-api-')
        self.folder = Path(self.temp.name)
        self.store = Store(self.folder / 'studio.sqlite')
        self.server = service.LocalServer(('127.0.0.1',0),self.store,{r:r+'-test-key' for r in service.ROLES})
        self.thread = threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()

    def request(self,path,method='GET',body=None,headers=None):
        client=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=60)
        raw=json.dumps(body).encode() if body is not None else None
        client.request(method,path,raw,headers or {})
        response=client.getresponse()
        status,values,data=response.status,dict(response.getheaders()),response.read()
        client.close()
        return status,values,data

    def test_state_revision_role_range_origin_and_path_guards(self):
        headers={'Authorization':'Bearer editor-test-key','Content-Type':'application/json'}
        status,_,raw=self.request('/api/yyl-studio','POST',{'action':'create_project','title':'隔离测试作品'},headers)
        self.assertEqual(status,200,raw)
        project=json.loads(raw)['project'];pid=project['id']
        self.assertEqual(self.request('/api/yyl-studio')[0],401)
        self.assertEqual(self.request('/api/yyl-studio','POST',{'action':'create_project'},{'Authorization':'Bearer viewer-test-key','Content-Type':'application/json'})[0],403)
        self.assertEqual(self.request('/api/yyl-studio?project_id='+pid,headers=headers)[0],200)
        updated=yyl_studio.write(self.store,{'action':'update_project','project_id':pid,'revision':1,'script':'保存脚本。','current_step':4})['project']
        self.assertEqual(updated['revision'],2)
        with self.assertRaisesRegex(ValueError,'更新'):
            yyl_studio.write(self.store,{'action':'update_project','project_id':pid,'revision':1,'title':'旧窗口'})
        folder=yyl_studio.root(self.store,pid);folder.mkdir(parents=True)
        (folder/'clip.mp4').write_bytes(b'0123456789')
        url=yyl_studio.media_url(pid,'clip.mp4')
        self.assertEqual(self.request(url)[0],401)
        status,h,raw=self.request(url,headers={**headers,'Range':'bytes=2-5'})
        self.assertEqual((status,raw,h['Content-Range']),(206,b'2345','bytes 2-5/10'))
        self.assertEqual(self.request(url,headers={**headers,'Range':'bytes=90-'})[0],416)
        self.assertEqual(self.request(url,headers={**headers,'Origin':'https://evil.example'})[0],403)
        for name in ('../studio.sqlite','%2e%2e/studio.sqlite','a/../../clip.mp4','/clip.mp4','a\\clip.mp4'):
            with self.assertRaises((ValueError,LookupError)):
                yyl_studio.safe_file(self.store,pid,name)
        outside=self.folder/'outside.png';foreground_png(outside)
        (folder/'escape.png').symlink_to(outside)
        self.assertEqual(self.request(yyl_studio.media_url(pid,'escape.png'),headers=headers)[0],400)
        (folder/'escape-dir').symlink_to(self.folder,target_is_directory=True)
        self.assertEqual(self.request(yyl_studio.media_url(pid,'escape-dir/outside.png'),headers=headers)[0],400)
        self.assertEqual(self.request('/api/yyl-studio/media/'+pid+'/%2e%2e/outside.png',headers=headers)[0],400)

    def test_long_work_is_outside_write_lock_and_upstream_invalidation(self):
        p=yyl_studio.write(self.store,{'action':'create_project'})['project']
        def render(folder, params, **kwargs):
            # A second connection can begin a write transaction inside the renderer.
            with self.store.tx() as con:
                con.execute('INSERT INTO audit(at,role,action,resource) VALUES(0,?,?,?)',('editor','test','render'))
            folder.mkdir(parents=True,exist_ok=True)
            (folder/'remotion-source.zip').write_bytes(b'preserved-success')
            return dict(status='ready',stills=[],video=None,source_zip='remotion-source.zip',script=params['script'])
        payload={'action':'run_step3_remotion','project_id':p['id'],'script':'原始脚本'}
        with patch.object(yyl_remotion,'generate',side_effect=render) as generation:
            p=yyl_studio.write(self.store,payload)['project']
            self.assertTrue(yyl_studio.write(self.store,{**payload,'revision':p['revision']})['cached'])
            self.assertEqual(generation.call_count,1)
        previous=yyl_studio.root(self.store,p['id'])/p['step3']['artifact_dir']/'remotion-source.zip'
        with patch.object(yyl_remotion,'generate',side_effect=ValueError('render failed')):
            with self.assertRaises(ValueError):
                yyl_studio.write(self.store,{**payload,'script':'失败的新版'})
        self.assertEqual(previous.read_bytes(),b'preserved-success')
        p=yyl_studio.write(self.store,{'action':'update_project','project_id':p['id'],'script':'更新脚本'})['project']
        self.assertTrue(p['step3']['stale'])
        self.assertEqual(p['script'],'更新脚本')


@unittest.skipUnless(yyl_thumbnail.chrome_binary(), '需要本机 Chrome')
class RealMediaStudio(unittest.TestCase):
    def test_real_stills_video_covers_and_five_directory_bundle(self):
        try:
            ffmpeg=materials.ffmpeg()
        except ValueError:
            self.skipTest('需要 FFmpeg')
        with tempfile.TemporaryDirectory(prefix='yyl-real-') as tmp:
            store=Store(Path(tmp)/'media.sqlite')
            project=yyl_studio.write(store,{'action':'create_project','title':'真实媒体验收'})['project']
            pid=project['id'];folder=yyl_studio.root(store,pid)
            project=yyl_studio.write(store,{'action':'run_step3_remotion','project_id':pid,'script':'先看清楚步骤。再把想法变成作品。','theme':'studio-white','mode':'render'})['project']
            result=project['step3']
            remotion=folder/result['artifact_dir']
            for filename in ('article.md','script.md','outline.md','notes.md','remotion/package.json','remotion/tsconfig.json','remotion/src/index.ts','remotion/src/Root.tsx','remotion/src/Composition.tsx','remotion/src/chapters/01-main/Chapter.tsx','remotion/src/chapters/01-main/narrations.ts','remotion/src/chapters/01-main/timing.ts'):
                self.assertTrue((remotion/filename).is_file(),filename)
            chapter=(remotion/'remotion/src/chapters/01-main/Chapter.tsx').read_text()
            for token in ('useCurrentFrame','interpolate','spring'):
                self.assertIn(token,chapter)
            self.assertNotIn('transition:',chapter)
            for still in result['stills']:
                self.assertEqual(yyl_thumbnail.png_size(remotion/still),(1920,1080))
            video=remotion/'explainer-16x9.mp4'
            probe=subprocess.run([ffmpeg,'-hide_banner','-i',str(video)],capture_output=True,text=True)
            self.assertIn('1920x1080',probe.stderr)
            self.assertIn('h264',probe.stderr)
            self.assertIn('30 fps',probe.stderr)
            self.assertNotIn('Audio:',probe.stderr)
            self.assertGreater(result['duration_seconds'],0)
            decoded=subprocess.run([ffmpeg,'-v','error','-i',str(video),'-frames:v','1','-f','null','-'],capture_output=True)
            self.assertEqual(decoded.returncode,0,decoded.stderr)
            for name in ('command-film','research-desk'):
                info=yyl_remotion.plan({'script':'一个清晰要点。','theme':name,'layout':'comparison-split' if name=='research-desk' else 'luxury-perspective-gallery'})
                self.assertEqual(info['theme']['id'],name)
                self.assertIn(info['theme']['preview']['shell'],yyl_remotion.still_html(info,0))
            photo=Path(tmp)/'foreground.png';foreground_png(photo)
            cut=Path(tmp)/'cut.png'
            cutout=yyl_thumbnail.cutout_person(photo,cut)
            self.assertEqual(yyl_thumbnail.png_size(cut),(480,320))
            self.assertIn(cutout['status'],('ready','no_person','unavailable'))
            encoded=base64.b64encode(photo.read_bytes()).decode()
            for template in ('popout','ui','paper'):
                project=yyl_studio.write(store,{'action':'run_step4_thumbnail','project_id':pid,'template':template,'title':'把 [AI]\n变成作品','brand_name':'@自己的账号','photo_base64':encoded,'photo_ext':'png','menu':['复制','收藏'],'results':[{'label':'拆解变成新作品','sel':True}]})['project']
                covers=folder/project['step4']['artifact_dir']
                for image in project['step4']['images']:
                    self.assertEqual(yyl_thumbnail.png_size(covers/image['file']),(image['width'],image['height']))
                brief=json.loads((covers/'brief.json').read_text())
                self.assertEqual(brief['brand_name'],'@自己的账号')
                source=(covers/'cover-3x4.html').read_text()
                self.assertIn('src-wide',source)
                self.assertNotIn('{{',source)
            project=yyl_studio.write(store,{'action':'run_step5_bundle','project_id':pid,'with_voice':False})['project']
            archive_path=folder/project['step5']['file']
            with zipfile.ZipFile(archive_path) as archive:
                self.assertIsNone(archive.testzip())
                names=archive.namelist()
                self.assertEqual(len({name.split('/')[0] for name in names}),5)
                for suffix in ('subtitles.srt','draft_content.json','draft_info.json','install_draft.py','cover-16x9.png','cover-4x3.png','cover-3x4.png','explainer-16x9.mp4'):
                    self.assertTrue(any(n.endswith('/'+suffix) for n in names),suffix)
                draft=json.loads(archive.read(next(n for n in names if n.endswith('/draft_content.json'))))
                self.assertEqual(draft['platform']['app_version'],'11.8.0')
                self.assertEqual({t['type'] for t in draft['tracks']},{'video','text'})
                for material in draft['materials']['videos']:
                    self.assertTrue(any(n.endswith('/'+material['path']) for n in names))
                srt=archive.read(next(n for n in names if n.endswith('/subtitles.srt'))).decode()
                self.assertIn('00:00:00,000 -->',srt)

    @unittest.skipUnless(yyl_thumbnail.node_binary(), '需要 Node 内置 WebSocket')
    def test_real_browser_five_steps_old_routes_csp_and_mobile(self):
        with tempfile.TemporaryDirectory(prefix='yyl-ui-') as tmp:
            store=Store(Path(tmp)/'ui.sqlite')
            server=service.LocalServer(('127.0.0.1',0),store,{r:r+'-test' for r in service.ROLES},local_role='admin')
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                project=yyl_studio.write(store,{'action':'create_project','title':'浏览器五步验收'})['project']
                yyl_studio.write(store,{'action':'update_project','project_id':project['id'],'script':'这是隔离测试口播。'})
                run=subprocess.run([yyl_thumbnail.node_binary(),'-e',BROWSER_TEST,yyl_thumbnail.chrome_binary(),str(Path(tmp)/'profile'),f'http://127.0.0.1:{server.server_port}'],capture_output=True,text=True,timeout=90)
                self.assertEqual(run.returncode,0,run.stderr+'\n'+run.stdout)
                self.assertIn('"passed":true',run.stdout)
            finally:
                server.shutdown();server.server_close();thread.join()


BROWSER_TEST = r'''
const cp=require('child_process');
(async()=>{
 const proc=cp.spawn(process.argv[1],['--headless=new','--disable-gpu','--no-first-run','--disable-background-networking','--remote-debugging-port=0','--user-data-dir='+process.argv[2],'about:blank'],{stdio:['ignore','ignore','pipe']});let ws;
 try {
  const endpoint=await new Promise((r,j)=>{let b='';proc.stderr.on('data',d=>{b+=d;let m=b.match(/DevTools listening on (ws:\/\/[^\s]+)/);if(m)r(m[1]);});proc.on('error',j);});
  ws=new WebSocket(endpoint);await new Promise((r,j)=>{ws.onopen=r;ws.onerror=j});let seq=0;const pending=new Map(),errors=[];
  ws.onmessage=e=>{const m=JSON.parse(e.data);if(pending.has(m.id)){const [r,j]=pending.get(m.id);pending.delete(m.id);m.error?j(Error(m.error.message)):r(m.result);}else if(m.method==='Runtime.exceptionThrown')errors.push(m.params.exceptionDetails.text);else if(m.method==='Log.entryAdded'&&/content security|inline style|violat/i.test(m.params.entry.text))errors.push(m.params.entry.text);};
  const call=(method,params={},sessionId)=>new Promise((r,j)=>{const id=++seq;pending.set(id,[r,j]);ws.send(JSON.stringify({id,method,params,sessionId}));});
  const {targetId}=await call('Target.createTarget',{url:'about:blank'}),{sessionId:s}=await call('Target.attachToTarget',{targetId,flatten:true});
  await call('Runtime.enable',{},s);await call('Log.enable',{},s);await call('Page.enable',{},s);
  const evaluate=async expression=>{const r=await call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true},s);if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);return r.result.value;};
  const wait=async expression=>{for(let i=0;i<150;i++){if(await evaluate(expression))return;await new Promise(r=>setTimeout(r,40));}throw Error('Timed out: '+expression+' '+await evaluate('document.body.innerText.slice(-1600)'));};
  for(const width of [1440,390]){
   await call('Emulation.setDeviceMetricsOverride',{width,height:1000,deviceScaleFactor:1,mobile:false},s);
   await call('Page.navigate',{url:process.argv[3]+'/#videoStructures'},s);
   await wait('!!document.querySelector("#yyl-form")');
   for(const step of [2,4,3,5,1]){
    await evaluate('document.querySelector(\'[data-agent-action="yyl-step"][data-id="'+step+'"]\').click()');
    await wait('document.querySelector(\'[data-agent-action="yyl-step"][data-id="'+step+'"]\')?.getAttribute("aria-current")==="true"');
    if(await evaluate('document.documentElement.scrollWidth>innerWidth'))throw Error('Horizontal overflow '+width+' step '+step);
    if(await evaluate('document.querySelectorAll("#workspace [style]").length'))throw Error('Inline style');
   }
   await evaluate('document.querySelector(\'[data-agent-action="tab"][data-id="reports"]\').click()');
   await wait('!!document.querySelector("#agent-filters")');
   for(const route of ['frameAnalysis','scriptAnalysis','structureReference','styleReference']){
    await evaluate('location.hash='+JSON.stringify(route));
    await wait('document.querySelector(\'[data-agent-action="tab"][data-id="reports"]\')?.getAttribute("aria-pressed")==="true"');
   }
  }
  if(errors.length)throw Error(errors.join('\n'));console.log(JSON.stringify({passed:true,widths:[1440,390],csp_errors:0,js_errors:0}));
 } finally {if(ws)ws.close();proc.kill();}
})().catch(e=>{console.error(e.stack);process.exitCode=1});
'''
