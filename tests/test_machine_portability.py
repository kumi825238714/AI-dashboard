"""Offline regressions for the workspace-specific runtime and routing paths."""
import json
import os
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import Mock, patch

from intelligence import jobs, model, public_dns, reference_local, yyl_teardown
from intelligence.store import Store


class MachinePortabilityTests(unittest.TestCase):
    def test_mapped_and_translated_tun_answers(self):
        dns = [(socket.AF_INET6, 1, 6, '', (addr, 443, 0, 0))
               for addr in ('::ffff:198.18.0.7', '::ffff:0:c612:7')]
        for proxy in (None, 'http://127.0.0.1:8123'):
            settings = {'https': proxy} if proxy else {}
            with patch.object(socket, 'getaddrinfo', return_value=dns), patch.object(
                    public_dns.request, 'getproxies', return_value=settings), patch.object(
                    public_dns, 'connect_proxy'), patch.object(public_dns.http.client, 'HTTPSConnection') as connect:
                response = connect.return_value.getresponse.return_value
                response.status = 200
                response.read.side_effect = [b'{"Status":0,"Answer":[{"type":1,"data":"8.8.4.4"}]}',
                                             b'{"Status":0,"Answer":[{"type":28,"data":"2606:4700:4700::1111"}]}']
                with patch('ssl.create_default_context'):
                    self.assertEqual(public_dns.addresses('example.org', 443), ['8.8.4.4', '2606:4700:4700::1111'])
                self.assertEqual(connect.call_args.args[0], '223.5.5.5')

    def test_reject_mixed_private_and_doh_private(self):
        def rows(*ips):
            return [(0, 1, 6, '', (ip, 443)) for ip in ips]
        with patch.object(socket, 'getaddrinfo', return_value=rows('198.18.0.9', '::ffff:169.254.169.254')), \
                patch.object(public_dns, '_resolve') as resolve, self.assertRaises(ValueError):
            public_dns.addresses('example.org', 443)
        resolve.assert_not_called()
        with patch.object(socket, 'getaddrinfo', return_value=rows('198.18.0.9')), patch.object(
                public_dns, '_resolve', return_value=list(map(public_dns.normalized, ['1.1.1.1','::ffff:0:7f00:1']))), self.assertRaises(ValueError):
            public_dns.addresses('example.org', 443)

    def test_repository_skill_assets(self):
        for name, asset in [('yyl-video-prompt', 'scripts/prompt_builder.py'), ('yyl-benchmark-breakdown', 'SKILL.md'),
                            ('yyl-video-thumbnail', 'src/render.py'), ('yyl-remotion-video', 'themes/studio-white/tokens.css'),
                            ('yyl-remotion-video', 'templates/charity-doodle-poster/CharityDoodlePoster.tsx')]:
            root = yyl_teardown.skill_root(name)
            self.assertEqual(root.parent, Path(__file__).resolve().parents[1] / '.agents/skills')
            self.assertTrue((root / asset).is_file())

    @patch.dict(os.environ, {}, clear=True)
    def test_workspace_model_routes_and_billing(self):
        for provider, expected in [('kimi', 'kimi-k3.1-pro'), ('deepseek', 'deepseek-flash')]:
            with self.subTest(provider=provider), tempfile.TemporaryDirectory() as tmp:
                store = Store(Path(tmp) / 'test.sqlite')
                with store.tx() as con:
                    reference_local.credential(con, dict(provider=provider, key='unit-test-placeholder'))
                    creds = reference_local.credentials(con)
                    self.assertTrue(next(p['configured'] for p in yyl_teardown.providers(creds) if p['id']==provider))
                    task = jobs.create(con, 'trend', {})
                    self.assertEqual(con.execute('select state from tasks where id=?',(task,)).fetchone()[0], 'approval')
                    jobs.review(con, task, True)
                transport = Mock(return_value={'choices':[{'message':{'content':'summary'}}], 'usage':{'prompt_tokens':20,'completion_tokens':5}})
                generate = model.generate
                with patch.object(model, 'generate', side_effect=lambda prompt, **kw: generate(prompt, transport=transport, **kw)):
                    jobs.run_one(store)
                self.assertEqual(transport.call_args.args[1]['model'], expected)
                with store.connect() as con:
                    ledger = con.execute('select provider,state from cost_ledger where task=?',(task,)).fetchone()
                    self.assertEqual(tuple(ledger), (provider, 'measured'))
                    output = json.loads(con.execute('select output from tasks where id=?',(task,)).fetchone()[0])
                    self.assertEqual(output['model_summary']['text'], 'summary')
        self.assertEqual(model.route(credentials={}, probe=lambda: True), 'offline')
