"""Rendering edge cases without a browser or database mutation."""
from intelligence.runtime_paths import node_binary
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(node_binary(), "需要 Node")
class ShotTimelineTest(unittest.TestCase):
    def test_real_timestamp_gaps_missing_values_and_escaping(self):
        script = r'''
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
global.window=global;global.document={addEventListener(){}};
global.esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
vm.runInThisContext(fs.readFileSync('web/operations.js','utf8'));
assert.equal(LocalOps.shotTimeline([]),'');
assert.equal(LocalOps.shotTimeline([{start_ms:null,end_ms:1000},{start_ms:0,end_ms:Infinity},{start_ms:2,end_ms:1}]),'');
const shots=[{start_ms:0,end_ms:3000,role:'"<img src=x>',visual:'<script>alert(1)</script>',narration:'<b>口播</b>'},
  {start_ms:5000,end_ms:15000,role:'演示',timing:{comfortable:false,fast_ms:10000,comfortable_ms:12000,budget_ms:10000}}];
const timeline=LocalOps.shotTimeline(shots),cards=LocalOps.shotCards(shots);
assert.match(timeline,/x="0%" width="20%"/);
assert.match(timeline,/x="33\.33333333333333%" width="66\.66666666666666%"/);
assert(!timeline.includes('style='),'The app CSP disallows inline styles');
assert.match(timeline,/镜2 · 5–15s/);
assert(!timeline.includes('<img'));
assert(!cards.includes('<script>')&&!cards.includes('<b>'));
assert(cards.includes('&lt;b&gt;口播&lt;/b&gt;'));
assert(cards.includes('口播待测时')&&cards.includes('建议精简口播'));
assert(LocalOps.shotCards([{start_ms:0,end_ms:3000,narration:'test',speech_estimate:{fast_ms:1000,comfortable_ms:2000}}],undefined,{reserve_ms:400}).includes('预算 2600 ms'));
'''
        result = subprocess.run([node_binary(), "-e", script], cwd=ROOT,
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
