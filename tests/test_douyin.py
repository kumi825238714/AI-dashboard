import unittest

from intelligence import douyin


class DouyinTests(unittest.TestCase):
    def test_native_video_retains_evidence_and_unknown_counts(self):
        source = {'aweme_id': '501', 'desc': '单元测试 #教程', 'create_time': 1700000000,
                  'author': {'nickname': '测试作者', 'follower_count': 0},
                  'video': {'duration': 3450}, 'statistics': {'digg_count': 0, 'play_count': '1.0万'}}
        item = douyin.normalize_record(source)
        self.assertEqual(item['raw'], source)
        self.assertEqual(item['metrics']['followers'], 0)
        self.assertEqual(item['metrics']['likes'], 0)
        self.assertIsNone(item['metrics']['views'])
        self.assertIsNone(item['metrics']['comments'])
        self.assertEqual(item['duration_seconds'], 3.45)
        self.assertRegex(item['published_at'], r'\+00:00$')
        self.assertIsNone(item['analysis']['first_three_seconds'])

    def test_opening_only_uses_fully_observed_timed_captions(self):
        data = {'external_id': '50', 'title': '测试', 'captions': [
            {'start': 0, 'end': 2.1, 'text': '怎么用？'}, {'start': 2.1, 'end': 8, 'text': '不应切入窗口'}]}
        opening = douyin.normalize_record(data)['analysis']['first_three_seconds']
        self.assertEqual(len(opening['captions']), 1)
        self.assertTrue(opening['contains_question'])
        with self.assertRaises(ValueError):
            douyin.normalize_record(dict(data, url='https://example.test/video/50'))

    def test_topic_id_is_stable_and_heat_is_distinct(self):
        a = douyin.normalize_record({'sentence': '测试热词', 'hot_level': 33})
        b = douyin.normalize_record({'sentence': '测试热词', 'hot_level': 44})
        self.assertEqual(a['external_id'], b['external_id'])
        self.assertEqual(a['content_type'], 'hot_topic')
        self.assertEqual(a['metrics']['hot_level'], 33)
        self.assertIsNone(a['metrics']['views'])

    def test_datax_contract_paths_and_targets(self):
        cases = [({'scope': 'hot'}, 'douyin.trends.list', {'board': 'hot_search'}),
                 ({'scope': 'hot', 'board': 'low_fan'}, 'douyin.videos.trending', {'board': 'low_fan'}),
                 ({'scope': 'keyword', 'query': '新的搜索词'}, 'douyin.videos.search', {'query': '新的搜索词'}),
                 ({'scope': 'account', 'target': 'X-Y'}, 'douyin.users.videos.list', {'id': 'X-Y'}),
                 ({'scope': 'snapshot', 'target': 'https://www.douyin.com/video/42'}, 'douyin.videos.get', {'url': 'https://www.douyin.com/video/42'})]
        for job, name, args in cases:
            with self.subTest(scope=job):
                self.assertEqual(douyin.datax_request(job), (name, dict(args, view='full')))
        for job in ({'scope': 'account', 'target': 'https://evil.test'}, {'scope': 'snapshot', 'target': 'topic-name'},
                    {'scope': 'account', 'target': 'https://www.douyin.com/video/42'}, {'scope': 'hot', 'board': 'invented'}):
            with self.assertRaises(ValueError):
                douyin.datax_request(job)

    def test_full_view_contract_preserves_native_row_and_suppresses_approximations(self):
        job = {'scope': 'keyword', 'query': '测试'}
        row = {'id': '42', 'url': 'https://www.douyin.com/video/42', 'title': None, 'type': 'video', 'text': '测试正文',
               'published_at': '2026-12-01T01:00:00Z', 'metrics': {'likes': 0, 'views': 1000, 'favorites': 9},
               'author': {'name': '测试作者', 'followers': 200}, 'hashtags': ['测试'], 'ext': {'duration': 12.3},
               'approximate': [{'field': 'metrics.views', 'kind': 'lower_bound'}]}
        env = {'code': 'ok', 'data': {'items': [row]}, 'meta': {'capability': 'douyin.videos.search', 'result_status': 'partial',
               'unavailable': {'author.followers': 'capability'}}}
        res = douyin.datax_result(job, env)
        self.assertEqual(res['response'], env)
        self.assertEqual(res['status'], 'partial')
        item = res['items'][0]
        self.assertEqual(item['raw'], row)
        self.assertIsNone(item['metrics']['views'])
        self.assertIsNone(item['metrics']['followers'])
        self.assertEqual((item['metrics']['likes'], item['metrics']['favorites']), (0, 9))
        self.assertEqual((item['title'], item['description'], item['duration_seconds']), (None, '测试正文', 12.3))

    def test_trend_views_are_never_used_as_video_views(self):
        env = {'code': 'ok', 'meta': {'capability': 'douyin.trends.list', 'result_status': 'complete'},
               'data': {'items': [{'name': '单元测试热榜', 'rank': 4, 'heat': 10, 'ext': {'views': 999}}]}}
        item = douyin.datax_result({'scope': 'hot'}, env)['items'][0]
        self.assertEqual((item['metrics']['hot_level'], item['metrics']['views'], item['rank']), (10, None, 4))
        self.assertEqual(item['content_type'], 'hot_topic')

    def test_snapshot_rejects_different_work_and_bad_response_shape(self):
        job = {'scope': 'snapshot', 'target': '42'}
        for data in ({'item': {'id': '1', 'title': '另一个作品'}}, {'items': []}, {'item': {'id': '42', 'url': 'https://www.douyin.com/video/1'}}):
            env = {'code': 'ok', 'meta': {'capability': 'douyin.videos.get', 'result_status': 'complete'}, 'data': data}
            self.assertEqual(douyin.datax_result(job, env)['status'], 'failed')
        good = {'code': 'ok', 'data': {'item': {'id': '42', 'title': '测试作品'}}, 'meta': {'capability': 'douyin.videos.get', 'result_status': 'complete'}}
        self.assertEqual(douyin.datax_result(job, good)['items'][0]['external_id'], '42')
        wrong = dict(good, meta={'capability': 'douyin.users.videos.list', 'result_status': 'complete'})
        self.assertEqual(douyin.datax_result(job, wrong)['status'], 'failed')

    def test_quota_errors_empty_and_partial_rows(self):
        job = {'scope': 'account', 'target': '123'}
        self.assertEqual(douyin.datax_result(job, {'code': 'key_budget_exceeded'})['status'], 'blocked')
        for rows, status in (([], 'success'), ([None, {'id': '1', 'title': '测试'}], 'partial'), ([None], 'failed')):
            env = {'code': 'ok', 'meta': {'capability': 'douyin.users.videos.list', 'result_status': 'complete'}, 'data': {'items': rows}}
            self.assertEqual(douyin.datax_result(job, env)['status'], status)
