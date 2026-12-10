"""Display titles never replace the collected raw title or description."""
import json
import tempfile
import unittest
from pathlib import Path

from intelligence import hotspot_video, jobs, manual_library, operations, reference_schedule, video_structures
from intelligence.store import Store, pack, stamp


class VideoTitleFallbackTests(unittest.TestCase):
    def card(self,body):
        return hotspot_video.card('test','douyin','1234567890123456789',body,{})

    def test_description_first_line_and_eighty_character_limit(self):
        for title in (None,'','  '):
            body=dict(title=title,description=' \n  '+('人工智能实操'*20)+'\n第二行文案')
            original=pack(body)
            self.assertEqual(self.card(body)['title'],('人工智能实操'*20)[:80])
            self.assertEqual(pack(body),original)

    def test_existing_title_text_fallback_and_missing_values(self):
        self.assertEqual(self.card(dict(title='原始独立标题',description='无需回退'))['title'],'原始独立标题')
        self.assertEqual(self.card(dict(title=None,description='  ',text='\n 原视频首行 \n后续内容'))['title'],'原视频首行')
        self.assertIsNone(self.card(dict(title=None,description=None,text=None))['title'])
        self.assertIsNone(self.card(dict(title=123,description=['bad'],text={}))['title'])

    def test_manual_save_uses_display_fallback_and_preserves_body_and_evidence(self):
        with tempfile.TemporaryDirectory(dir='/tmp',prefix='video-title-') as directory:
            store=Store(Path(directory)/'db')
            with store.tx() as c:
                operations.initialize(c)
                c.executescript(reference_schedule.SCHEMA+video_structures.SCHEMA)
                task=jobs.create(c,'import',dict(platform='douyin',source_url='https://www.douyin.com/video/1234567890123456789',
                    observed_at=stamp(),provenance='isolated description fallback test',records=[dict(
                        external_id='1234567890123456789',title=None,description='AI 办公提效三步实操\n原视频更多文案',
                        url='https://www.douyin.com/video/1234567890123456789',metrics={'likes':12})]))
            self.assertEqual(jobs.run_one(store),task)
            with store.tx() as c:
                row=c.execute('SELECT id,body FROM raw_content').fetchone()
                evidence=c.execute('SELECT response,sha256 FROM source_evidence').fetchone()
                self.assertIsNone(json.loads(row['body'])['title'])
                manual_library.write(c,dict(content_id=row['id'],manual=True,boxes=['hotspot']),'editor')
                saved=c.execute('SELECT title FROM manual_reference_library').fetchone()[0]
                self.assertEqual(saved,'AI 办公提效三步实操')
                self.assertEqual(c.execute('SELECT body FROM raw_content').fetchone()[0],row['body'])
                self.assertEqual(tuple(c.execute('SELECT response,sha256 FROM source_evidence').fetchone()),tuple(evidence))
