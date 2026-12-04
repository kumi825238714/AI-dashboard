"""Exercise the acceptance gates with a signed, explicitly isolated capability fixture."""
import base64
import hashlib
import hmac
import os
from pathlib import Path
import time
import unittest
from unittest.mock import patch

from intelligence import prompt_workflow, seedance_registry as registry
from tests import test_dashboard_production as fixture


class PromptWorkflowTests(unittest.TestCase):
    setUp = fixture.ProductionTest.setUp
    apply = fixture.ProductionTest.apply
    script = fixture.ProductionTest.script
    measure = fixture.ProductionTest.measure
    approve = fixture.ProductionTest.approve

    def test_version_bound_authorized_export_and_failed_revocation(self):
        model = 'isolated-test-model'
        issuer = 'isolated-test-adapter'
        auth = 'fixture-attestation-only-' * 3
        ctx = patch.dict(os.environ, {'SEEDANCE_MODEL_IDS':model,'SEEDANCE_ATTESTOR':issuer,'SEEDANCE_ATTESTATION_KEY':auth})
        ctx.start(); self.addCleanup(ctx.stop)
        self.script(5)
        self.approve()
        board = self.apply('generate_storyboard',script_id=self.sid)['storyboards'][0]
        with self.store.tx() as c:
            folder = Path(c.execute('PRAGMA database_list').fetchone()[2]).parent
            source = folder/'original-dot.png'
            source.write_bytes(base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+X2VEAAAAASUVORK5CYII='))
            aid = registry.register_asset(c,source,['prop'],'单测自有素材，限该测试库')
            observed = time.time()-2
            proof = dict(schema=registry.VERSION,issuer=issuer,task_id='test-generation',model_id=model,
                         observed_at=observed,expires_at=observed+3600,status='succeeded',family='seedance',
                         observed=dict(mode='image_to_video',duration_ms=5000,max_shots=1,native_audio=False,
                                       ratio='9:16',resolution='fixture',references=[dict(type='image',purpose='prop')]))
            signature = hmac.new(auth.encode(),registry.canonical(proof),hashlib.sha256).hexdigest()
            registry.import_attestation(c,{'receipt':proof,'hmac_sha256':signature})
        self.apply('review_storyboard','admin',storyboard_id=board['id'],approve=True)
        opts = {'model_id':model,'bindings':[{'asset_id':aid,'purpose':'prop','shot_index':0}]}
        prompt = self.apply('generate_prompt',storyboard_id=board['id'],options=opts)['prompts'][0]
        self.assertTrue(prompt['package']['ready'],prompt['package']['checks'])
        with self.store.connect() as c:
            result=prompt_workflow.export(c,self.event,prompt['id'],prompt['version'])
            self.assertEqual(result['assets'][0]['filename'],source.name)
            self.assertEqual(result['segments'][0]['duration_ms'],5000)
            with self.assertRaises(ValueError):
                prompt_workflow.export(c,self.event,prompt['id'],prompt['version']+1)
        self.apply('plan',prompt_id=prompt['id'],owner='验收',due_date='2027-01-01')
        with self.store.tx() as c:
            c.execute('UPDATE seedance_asset SET revoked=1 WHERE asset_id=?',(aid,))
            with self.assertRaisesRegex(ValueError,'素材'):
                prompt_workflow.export(c,self.event,prompt['id'],prompt['version'])
        with self.assertRaisesRegex(ValueError,'素材'):
            self.apply('plan',prompt_id=prompt['id'],owner='验收',due_date='2027-01-02')
