"""Local operator access and hostile request rejection on disposable loopback servers."""
import http.client
import json
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import app
from intelligence import jobs, service
from intelligence.store import Store, stamp


class LocalWorkbenchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir='/tmp', prefix='local-workbench-')
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name) / 'intelligence.sqlite')
        self.keys = {role: 'test-only-' + role for role in service.ROLES}
        self.server = service.LocalServer(('127.0.0.1', 0), self.store, self.keys, local_role='admin')
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.origin = f'http://127.0.0.1:{self.server.server_port}'
        self.marker = {'X-Local-Dashboard': 'view', 'Sec-Fetch-Site': 'same-origin'}

    def call(self, path='overview', method='GET', body=None, headers=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=10)
        try:
            connection.request(method, '/api/' + path, json.dumps(body) if body is not None else None,
                               {'Content-Type': 'application/json', **(headers or {})})
            response = connection.getresponse()
            return response.status, json.loads(response.read()), dict(response.getheaders())
        finally:
            connection.close()

    def test_anonymous_operator_saves_manual_library_and_audit(self):
        status, overview, _ = self.call(headers=self.marker)
        self.assertEqual((status, overview['role'], overview['local_workbench']), (200, 'admin', True))
        with self.store.tx() as c:
            jobs.create(c, 'import', {'platform': 'bilibili', 'source_url': 'https://www.bilibili.com/video/BV1fmKc6DEWk/',
                                    'observed_at': stamp(), 'provenance': 'isolated local workbench unit test',
                                    'records': [{'bvid': 'BV1fmKc6DEWk', 'title': '隔离测试 AI 实操', 'duration': 30,
                                                 'stat': {'like': 12, 'reply': 3, 'favorite': 4, 'share': 5}}]})
        while jobs.run_one(self.store):
            pass
        with self.store.connect() as c:
            cid = c.execute('SELECT id FROM raw_content').fetchone()[0]
        status, saved, headers = self.call('references/manual', 'POST', {'action': 'save', 'content_id': cid}, self.marker)
        self.assertEqual(status, 200, saved)
        self.assertNotIn('Set-Cookie', headers)
        self.assertEqual(self.server.sessions, {})
        with self.store.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM manual_reference_library').fetchone()[0], 1)
            row = c.execute("SELECT role,action FROM audit WHERE resource='/api/references/manual'").fetchone()
            self.assertEqual(tuple(row), ('admin', 'POST'))

    def test_write_requires_marker_or_exact_same_origin(self):
        payload = {'kind': 'daily'}
        self.assertEqual(self.call()[1]['role'], 'admin')
        self.assertEqual(self.call('tasks', 'POST', payload)[0], 401)
        for headers in (self.marker, {'Origin': self.origin}, {'Origin': f'http://localhost:{self.server.server_port}'}):
            self.assertEqual(self.call('tasks', 'POST', payload, headers)[0], 200)

    def test_hostile_origins_fetch_metadata_and_proxy_headers_rejected_for_reads_and_writes(self):
        hostile = [{'Origin': 'http://evil.example'}, {'Origin': 'null'}, {'Origin': self.origin + '.evil.example'},
                   {'Origin': 'http://127.0.0.1:1'}, {'Sec-Fetch-Site': 'cross-site'}, {'Sec-Fetch-Site': 'same-site'},
                   {'Sec-Fetch-Site': 'none'}, {'X-Forwarded-For': '127.0.0.1'}, {'X-Forwarded-Host': 'localhost'},
                   {'X-Forwarded-Proto': 'http'}, {'X-Forwarded-Custom': ''}, {'Forwarded': 'for=127.0.0.1'},
                   {'X-Real-IP': '127.0.0.1'}]
        for bad in hostile:
            for explicit in ({}, {'Authorization': 'Bearer ' + self.keys['admin']}):
                for path, method, body in [('overview', 'GET', None), ('references/manual', 'POST', {'action': 'save'})]:
                    with self.subTest(headers=bad, explicit=bool(explicit), method=method):
                        status, _, _ = self.call(path, method, body, {**self.marker, **explicit, **bad})
                        self.assertIn(status, (401, 403))
        with self.store.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM manual_reference_library').fetchone()[0], 0)

    def test_explicit_keys_and_sessions_keep_their_roles(self):
        for role in service.ROLES:
            status, overview, _ = self.call(headers={**self.marker, 'Authorization': 'Bearer ' + self.keys[role]})
            self.assertEqual((status, overview['role'], overview['local_workbench']), (200, role, False))
        for authorization in ('', 'Basic invalid', 'Bearer invalid'):
            self.assertEqual(self.call(headers={**self.marker, 'Authorization': authorization})[0], 401)
        status, _, headers = self.call('login', 'POST', {'token': self.keys['viewer']}, self.marker)
        self.assertEqual(status, 200)
        cookie = headers['Set-Cookie'].split(';')[0]
        self.assertEqual(self.call(headers={**self.marker, 'Cookie': cookie})[1]['role'], 'viewer')
        self.assertEqual(self.call('tasks', 'POST', {'kind': 'daily'}, {**self.marker, 'Cookie': cookie})[0], 403)

    def test_auto_role_requires_loopback_peer_and_bind(self):
        handler = object.__new__(service.Handler)
        handler.command = 'POST'
        handler.headers = self.marker
        for bind, peer, expected in [('127.0.0.1', '127.0.0.1', True), ('0.0.0.0', '127.0.0.1', False),
                                     ('127.0.0.1', '192.0.2.1', False), ('::1', '::1', False)]:
            handler.server = SimpleNamespace(server_address=(bind, 80), server_port=80, local_role='admin')
            handler.client_address = (peer, 1234)
            self.assertEqual(handler.local_view_request(), expected)

    def test_duplicate_origin_cannot_bypass_validation(self):
        connection = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=10)
        try:
            connection.putrequest('GET', '/api/overview')
            connection.putheader('Origin', self.origin)
            connection.putheader('Origin', 'http://evil.example')
            connection.endheaders()
            response = connection.getresponse()
            self.assertIn(response.status, (401, 403))
            response.read()
        finally:
            connection.close()

    def test_batch_creation_only_estimates_cost(self):
        status, batch, _ = self.call('dashboard/collect-douyin-three-way', 'POST', {'view': 'all'}, self.marker)
        self.assertEqual(status, 200, batch)
        with self.store.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM datax_calls').fetchone()[0], 0)
        self.assertEqual(batch['state'], 'approval')


class LocalServeConfigurationTests(unittest.TestCase):
    def test_cli_defaults_admin_and_supports_explicit_readonly(self):
        with tempfile.TemporaryDirectory(dir='/tmp', prefix='local-cli-') as directory:
            for flags, role in [([], 'admin'), (['--require-role-login'], 'viewer')]:
                with self.subTest(flags=flags), patch('sys.argv', ['app.py', '--db', str(Path(directory)/'db'),
                                                                  'serve', '--no-worker', *flags]), \
                        patch.object(app, 'LocalServer') as server, redirect_stdout(StringIO()):
                    app.main()
                    self.assertEqual(server.call_args.kwargs['local_role'], role)
                    server.return_value.serve_forever.assert_called_once()

    def test_cli_no_schedule_keeps_queue_worker_and_no_worker_still_disables_it(self):
        with tempfile.TemporaryDirectory(dir='/tmp',prefix='queue-cli-') as directory:
            for flags,expected in (([],True),(['--no-schedule'],False),(['--no-worker','--no-schedule'],None)):
                with self.subTest(flags=flags),patch('sys.argv',['app.py','--db',str(Path(directory)/'db'),'serve',*flags]), \
                        patch.object(app,'LocalServer'),patch.object(app.threading,'Thread') as thread,redirect_stdout(StringIO()):
                    app.main()
                    queues=[call for call in thread.call_args_list if call.kwargs.get('target') is app.queue_loop]
                    self.assertEqual(len(queues),0 if expected is None else 1)
                    if expected is not None:
                        self.assertEqual(queues[0].kwargs['kwargs'],{'schedule':expected})

    def test_queue_only_consumes_free_jobs_without_scheduling_or_paid_approval(self):
        with tempfile.TemporaryDirectory(dir='/tmp',prefix='queue-only-') as directory:
            store=Store(Path(directory)/'db')
            with store.tx() as c:
                ready=[jobs.create(c,kind,{}) for kind in ('classify','score')]
                paid=jobs.create(c,'collect',{'platform':'douyin','scope':'hot'})
            event=threading.Event()
            original=jobs.run_one
            def consume(db):
                result=original(db)
                if result is None:event.set()
                return result
            with patch.object(jobs,'tick') as tick,patch.object(jobs,'run_one',side_effect=consume), \
                    patch('intelligence.provider.collect',side_effect=AssertionError('unapproved paid request')):
                app.queue_loop(store,event,schedule=False)
            tick.assert_not_called()
            with store.connect() as c:
                states=dict(c.execute('SELECT id,state FROM tasks'))
                self.assertTrue(all(states[k]=='success' for k in ready),states)
                self.assertEqual(states[paid],'approval')
                self.assertEqual(len(states),3)
                self.assertEqual(c.execute('SELECT count(*) FROM datax_calls').fetchone()[0],0)

    def test_default_worker_still_calls_periodic_scheduler(self):
        event=threading.Event()
        def consume(_):event.set()
        with patch.object(jobs,'tick') as tick,patch.object(jobs,'run_one',side_effect=consume) as run:
            app.queue_loop('isolated-test-store',event)
        tick.assert_called_once_with('isolated-test-store')
        run.assert_called_once_with('isolated-test-store')


if __name__ == '__main__':
    unittest.main()
