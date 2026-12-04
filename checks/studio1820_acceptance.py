"""Exercise the local HTTP API against a new isolated backup; never start a collector or a worker."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import secrets
import sqlite3
import sys
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from intelligence import service
from intelligence.store import Store


def run(source, destination):
    if not source.is_file() or destination.exists():
        raise ValueError('请指定现有来源数据库及一个新的验收文件路径')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(source.resolve().as_uri()+'?mode=ro', uri=True)) as original:
        with closing(sqlite3.connect(destination)) as clone:
            original.backup(clone)
    store = Store(destination)
    keys = {role: secrets.token_urlsafe(32) for role in service.ROLES}
    server = service.LocalServer(('127.0.0.1', 0), store, keys)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def api(path, body=None, role='viewer', expected=200):
        headers = {'Content-Type':'application/json'}
        if role == 'viewer':
            headers['X-Local-Dashboard'] = 'view'
        else:
            headers['Authorization'] = 'Bearer '+keys[role]
        req = Request(f'http://127.0.0.1:{server.server_port}/api/'+path, headers=headers,
                      data=json.dumps(body,ensure_ascii=False).encode() if body is not None else None)
        try:
            with urlopen(req, timeout=70) as response:
                code, result = response.status, json.load(response)
        except HTTPError as error:
            with error:
                code, result = error.code, json.load(error)
        assert code == expected, (path, (body or {}).get('action'), code, result.get('error'))
        return result

    def counts():
        with store.connect() as c:
            return {t:c.execute('SELECT COUNT(*) FROM '+t).fetchone()[0] for t in
                    ('raw_content','metric_snapshot','cost_ledger','datax_calls','publish_metric')}

    try:
        before = counts()
        candidates = api('dashboard/production')['topics']
        topic = next(t for t in candidates if t['current'] and t['state'] in ('pending','accepted'))
        event = topic['event_id']
        url = 'dashboard/events/'+event+'/production'
        state = api(url)
        def action(name, role='editor', expected=200, **kwargs):
            nonlocal state
            result = api(url, {'action':name,'revision':state['revision'],**kwargs}, role, expected)
            if expected==200:
                state = result
            return result
        if topic['state'] != 'accepted':
            action('set_topic', topic_id=topic['id'], decision='accepted')
        durations = []
        # Finish the sweep on 17s for the edit, review and downstream handoff.
        for duration in [n for n in range(5,31) if n!=17] + [17]:
            action('generate_script',topic_id=topic['id'],duration_seconds=duration)
            script = next(s for s in state['scripts'] if s['topic_id']==topic['id'] and s['duration_seconds']==duration)
            sid = script['id']
            action('submit_script', expected=400, script_id=sid)
            action('measure_script', script_id=sid)
            script = next(s for s in state['scripts'] if s['id']==sid)
            measured = {t['shot_id']:t for t in script['timings']}
            previous = 0
            observations = []
            for shot in script['shots']:
                assert shot['start_ms']==previous and shot['end_ms']>previous
                room = shot['end_ms'] - previous
                bench = measured.get(shot['shot_id'])
                if shot['narration']:
                    assert bench and bench['method']=='local_tts' and bench['duration_ms']<=room, (duration,shot,bench)
                observations.append({'window_ms':room, 'line':shot['narration'],
                                     'audio_ms':bench['duration_ms'] if bench else None,
                                     'sha256':bench['evidence']['audio_sha256'] if bench else None})
                previous = shot['end_ms']
            assert previous==duration*1000 and script['validation']['can_submit'], (duration,script['validation'])
            durations.append({'seconds':duration,'voice_ms':sum(t['duration_ms'] for t in measured.values()),
                              'shots':observations,'script_id':sid,'version':script['version']})
        action('edit_script',script_id=sid,shot_index=0,patch={'start_ms':1})
        broken = next(s for s in state['scripts'] if s['id']==sid)
        assert broken['state']=='draft' and not broken['validation']['timeline_ok']
        action('submit_script', expected=400, script_id=sid)
        action('edit_script',script_id=sid,shot_index=0,patch={'start_ms':0})
        action('measure_script',script_id=sid)
        reading=api('tasks/'+sid)['output']['speech_reading']
        assert reading['validation']['can_submit'] and reading['timings']==next(s for s in state['scripts'] if s['id']==sid)['timings']
        action('submit_script',script_id=sid)
        action('review_script', expected=403, script_id=sid, approve=True)
        action('review_script',role='admin',script_id=sid,approve=True,note='隔离验收，核对来源、核心点与各镜头读时')
        action('generate_storyboard',script_id=sid)
        board = next(b for b in state['storyboards'] if b['script_id']==sid)
        bid = board['id']
        action('generate_prompt',expected=400,storyboard_id=bid)
        action('review_storyboard',expected=403,storyboard_id=bid,approve=True)
        action('review_storyboard',role='admin',storyboard_id=bid,approve=True,note='隔离验收，核对当前分镜版本')
        action('generate_prompt',storyboard_id=bid)
        prompt = next(p for p in state['prompts'] if p['storyboard_id']==bid)
        action('generate_prompt',storyboard_id=bid)
        saved = api(url)
        assert len([p for p in saved['prompts'] if p['storyboard_id']==bid])==1
        package = prompt['package']
        assert package['global_prompt'] and package['postproduction'] and len(package['shot_prompts'])==len(board['shots'])
        studio = api('seedance/studio')
        export_path = 'dashboard/events/'+event+'/prompts/'+prompt['id']+'/export?version='+str(prompt['version'])
        if not package['ready']:
            export_result = api(export_path,expected=400)['error']
            plan_result = action('plan',expected=400,prompt_id=prompt['id'],owner='验收',due_date='2027-01-01')['error']
        else:
            export_result = api(export_path)['schema_version']
            plan_result = action('plan',prompt_id=prompt['id'],owner='验收',due_date='2027-01-01')['plans'][-1]['id']
        after = counts()
        assert after==before
        return {'source':state['sources'][0]['url'],'topic':topic['title'],'topic_id':topic['id'],'event_id':event,
                'script_tests':durations,'invalid_timeline_saved_as':broken['state'],
                'prompt':{'id':prompt['id'],'script_version':prompt['script_version'],'board_version':prompt['storyboard_version'],
                          'verified_models':len(studio['models']),'asset_count':len(studio['assets']),
                          'ready':package['ready'],'checks':package['checks'], 'shots':len(package['shot_prompts']),
                          'export':export_result,'plan':plan_result},'before':before,'after':after}
    finally:
        server.shutdown()
        server.server_close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('destination',type=Path)
    args=parser.parse_args()
    print(json.dumps(run(args.source,args.destination),ensure_ascii=False,indent=2))
