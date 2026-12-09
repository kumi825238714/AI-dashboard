"""Douyin records and DataXAPI v1 contract mapping. Transport is provided by the scheduler."""
import hashlib
import math
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit

from .video_metrics import OPTIONAL_METRICS, metric_withheld, withheld_fields

BILLBOARD = 'https://www.douyin.com/share/billboard'
PUBLIC = 'https://www.douyin.com'
FIELDS = {'views': ('play_count', 'plays'), 'likes': ('digg_count', 'like_count'), 'comments': ('comment_count',),
          'favorites': ('collect_count', 'favorite_count'), 'shares': ('share_count', 'shareCount'),
          'followers': ('follower_count',), 'hot_level': ()}
OBSERVED_METRICS = {**FIELDS, **OPTIONAL_METRICS}
WORK_PATH = re.compile(r'/(?:share/)?(?:video|note)/([1-9][0-9]{0,19})/?')


def _string(value):
    return value.strip() if isinstance(value, str) and value.strip() else None


def _number(value):
    if isinstance(value, str) and re.fullmatch(r'\d{1,19}', value):
        value = int(value)
    if type(value) is int and 0 <= value <= 2**63 - 1:
        return value
    return None


def _link(url, *, platform=False):
    try:
        if not isinstance(url, str) or re.search(r'[\s\x00-\x1f\x7f\\]', url):
            return None
        parts = urlsplit(url)
        if parts.scheme not in ('https', 'http') or not parts.hostname or parts.username or parts.password:
            return None
        if platform and (parts.netloc.lower() != parts.hostname or
                         parts.hostname not in ('douyin.com', 'www.douyin.com', 'v.douyin.com', 'www.iesdouyin.com')):
            return None
        return url
    except (TypeError, ValueError, AttributeError):
        return None


def _published(value):
    if value is None:
        return None
    try:
        if type(value) in (int, float) and math.isfinite(value) and value > 0:
            return datetime.fromtimestamp(value, timezone.utc).isoformat()
        if isinstance(value, str):
            stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
            if stamp.tzinfo is not None:
                return stamp.isoformat()
    except (ValueError, OverflowError, OSError):
        pass
    return None


def _opening(captions):
    if not isinstance(captions, list):
        return None
    samples = []
    for caption in captions:
        if not isinstance(caption, dict):
            continue
        start, end = caption.get('start'), caption.get('end')
        text = _string(caption.get('text'))
        if type(start) in (int, float) and type(end) in (int, float) and 0 <= start < end <= 3 and text:
            samples.append({'start': start, 'end': end, 'text': text})
    if not samples:
        return None
    excerpts = ' '.join(s['text'] for s in samples)
    return {'scope': '前三秒内完整落入窗口的授权字幕', 'captions': samples,
            'contains_question': any(q in excerpts for q in ('？', '?', '怎么', '如何'))}


def normalize_record(record, withheld=()):
    if not isinstance(record, dict):
        raise ValueError('抖音记录必须是对象')
    withheld = set(withheld) | withheld_fields(record)
    title = _string(record.get('title') or record.get('desc') or record.get('sentence'))
    if withheld & {'title', 'desc', 'sentence'}:
        title = None
    topic = bool(record.get('sentence')) or record.get('content_type') == 'hot_topic'
    external = next((record[key] for key in ('external_id', 'aweme_id', 'item_id', 'video_id')
                     if key not in withheld and record.get(key)), None)
    supplied_url = record.get('original_url') or record.get('url') or record.get('share_url') or record.get('link')
    if withheld & {'original_url', 'url', 'share_url', 'link'}:
        supplied_url = None
    url = _link(supplied_url, platform=True)
    if supplied_url and not url:
        raise ValueError('抖音原始链接须使用有效的平台域名')
    if topic:
        if not title:
            raise ValueError('缺少热点词名称')
        external = external or 'topic-' + hashlib.sha256(title.encode()).hexdigest()
        url = url or BILLBOARD
    elif not external and url:
        match = WORK_PATH.fullmatch(urlsplit(url).path)
        external = match.group(1) if match else None
    if not isinstance(external, (str, int)) or isinstance(external, bool) or not str(external).strip():
        raise ValueError('抖音记录缺少有效内容 ID')
    external = str(external).strip()
    if not topic:
        if not re.fullmatch(r'[1-9][0-9]{0,19}', external):
            raise ValueError('抖音作品 ID 无效')
        if url:
            parts = urlsplit(url)
            if parts.hostname == 'v.douyin.com':
                if not re.fullmatch(r'/[A-Za-z0-9_-]+/?', parts.path):
                    raise ValueError('无效的抖音分享链接')
            else:
                match = WORK_PATH.fullmatch(parts.path)
                if not match or external != match.group(1):
                    raise ValueError('抖音作品链接与编号不一致')
        else:
            path = '/note/' if record.get('content_type') in ('image', 'note') else '/video/'
            url = PUBLIC + path + external
    author = record.get('author')
    profile = author if isinstance(author, dict) else {}
    byline = _string(profile.get('nickname') or profile.get('name') or record.get('nickname')) or _string(author)
    if withheld & {'author', 'author.nickname', 'author.name', 'nickname'}:
        byline = None
    published = None if withheld & {'published_at', 'create_time'} else _published(
        record.get('published_at') or record.get('create_time'))
    metrics = record.get('metrics') or {}
    stats = record.get('statistics') or {}
    if not isinstance(metrics, dict) or not isinstance(stats, dict):
        raise ValueError('抖音互动指标必须是对象')
    values = {}
    for name, aliases in OBSERVED_METRICS.items():
        groups = (metrics, stats, record, profile) if name == 'followers' else (metrics, stats, record)
        candidates = (group[key] for group in groups for key in (name, *aliases) if key in group)
        values[name] = None if metric_withheld(withheld, name, aliases) else next((n for n in map(_number,candidates) if n is not None),None)
        if name == 'shares' and values[name] is None and not metric_withheld(withheld, name, (*aliases, 'reposts')):
            values[name] = _number(next((g['reposts'] for g in groups if 'reposts' in g), None))
    if withheld & {'author.followers', 'author.follower_count', 'author'}:
        values['followers'] = None
    tags = record.get('tags')
    if tags is None:
        tags = re.findall(r'#([^\s#，。！？]+)', title or '')
    if not isinstance(tags, list) or any(not isinstance(t, str) for t in tags):
        raise ValueError('抖音标签必须是文本数组')
    seconds = record.get('duration_seconds')
    if seconds is None and isinstance(record.get('video'), dict):
        millis = _number(record['video'].get('duration'))
        seconds = millis / 1000 if millis is not None else None
    if type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds < 0:
        seconds = None
    video = record.get('video') if isinstance(record.get('video'), dict) else {}
    cover = record.get('cover') or record.get('cover_url') or video.get('cover')
    if isinstance(cover, dict):
        urls = cover.get('url_list')
        cover = next((u for u in urls if _link(u)), None) if isinstance(urls, list) else cover.get('url')
    if withheld & {'cover', 'cover_url', 'video', 'video.cover', 'video.cover.url_list', 'video.cover.url', 'ext.cover_url'}:
        cover = None
    description = None if withheld & {'description', 'high_quality_text', 'text'} else _string(
        record.get('description') or record.get('high_quality_text'))
    visible = ' '.join([title or '', description or '', *tags])
    labels = {'教程演示': ('教程', '演示'), '口播': ('口播',), '剧情': ('剧情',),
              '课程获客': ('报名', '招生', '训练营'), 'AI 工具': ('Codex', 'ChatGPT', 'Seedance', 'AI 工具')}
    markers = {key: [word for word in terms if word.casefold() in visible.casefold()] for key, terms in labels.items()}
    return {'external_id': external, 'content_type': 'hot_topic' if topic else record.get('content_type') or 'video', 'url': url,
            'original_url': None if topic else url,
            'url_kind': 'billboard' if topic else 'original' if supplied_url else 'canonical_from_id',
            'source_url': _link(record.get('source_url')) or url, 'title': title, 'description': description,
            'author': byline, 'cover': _link(cover), 'metrics': values, 'published_at': published,
            'duration_seconds': seconds, 'tags': tags, 'raw': record,
            'analysis': {'evidence_scope': '热点榜词条' if topic else '标题、标签及可见描述',
                         'text_signals': {k: v for k, v in markers.items() if v}, 'first_three_seconds': _opening(record.get('captions')) if not topic else None}}

DATA_API = 'https://api.dataxapi.com/v1/'
HOT_BOARDS = {'hot_search', 'rising', 'topics', 'searches', 'music'}
VIDEO_BOARDS = {'low_fan', 'high_like', 'high_completion', 'high_follow'}


def datax_request(job):
    scope = job.get('scope')
    params = {'view': 'full'}
    if scope == 'hot':
        board = job.get('board', 'hot_search')
        if board not in HOT_BOARDS | VIDEO_BOARDS:
            raise ValueError('不支持的抖音榜单')
        params['board'] = board
        endpoint = 'douyin.videos.trending' if board in VIDEO_BOARDS else 'douyin.trends.list'
    elif scope == 'keyword':
        query = _string(job.get('query'))
        if not query:
            raise ValueError('抖音搜索需要关键词')
        params['query'] = query
        if job.get('sort') is not None:
            if job['sort'] not in ('relevance', 'latest', 'popular'):
                raise ValueError('不支持的抖音视频排序')
            params['sort'] = job['sort']
        endpoint = 'douyin.videos.search'
    elif scope in ('account', 'snapshot'):
        target = _string(job.get('target'))
        if not target:
            raise ValueError('缺少抖音账号或作品目标')
        if _link(target, platform=True):
            if urlsplit(target).hostname != 'v.douyin.com':
                path = r'/(?:share/)?user/[\w-]+/?' if scope == 'account' else r'/(?:share/)?(?:video|note)/\d+/?'
                if not re.fullmatch(path, urlsplit(target).path):
                    raise ValueError('抖音目标链接与任务类型不一致')
            params['url'] = target
        elif re.fullmatch(r'[A-Za-z0-9_-]+' if scope == 'account' else r'\d+', target):
            params['id'] = target
        else:
            raise ValueError('请提供有效的抖音平台 ID 或链接')
        endpoint = 'douyin.users.videos.list' if scope == 'account' else 'douyin.videos.get'
    else:
        raise ValueError('不支持的抖音任务范围')
    if job.get('cursor') is not None:
        if scope not in ('hot', 'keyword', 'account') or not _string(job['cursor']):
            raise ValueError('无效的分页游标')
        params['cursor'] = job['cursor']
    return endpoint, params


def _datax_row(row, topic, unavailable):
    if not isinstance(row, dict):
        raise ValueError('DataXAPI 条目须为对象')
    withheld = withheld_fields(row) | set(unavailable)

    def visible(key, value):
        return None if key in withheld or key.partition('.')[0] in withheld else value

    identifier = _string(visible('id', row.get('id')))
    if topic:
        record = {'external_id': 'topic-' + identifier if identifier else None, 'sentence': row.get('name'),
                  'hot_level': None if 'heat' in withheld else row.get('heat'), 'url': BILLBOARD}
        item = normalize_record(record)
        item['rank'] = _number(row.get('rank'))
    else:
        author, ext = row.get('author') or {}, row.get('ext') or {}
        source_metrics = row.get('metrics') or {}
        if any(not isinstance(d, dict) for d in (author, ext, source_metrics)):
            raise ValueError('DataXAPI 作者、平台扩展和指标须为对象')
        metrics = dict(source_metrics, followers=author.get('followers'))
        content_type = visible('type', row.get('type'))
        if content_type not in ('video', 'image', 'text', 'article', None):
            raise ValueError('未知的抖音作品类型')
        record = {'external_id': identifier, 'url': visible('url', row.get('url')), 'title': visible('title', row.get('title')),
                  'description': visible('text', row.get('text')), 'metrics': metrics,
                  'published_at': visible('published_at', row.get('published_at')), 'content_type': content_type,
                  'author': visible('author.name', author.get('name')) or visible('author.username', author.get('username')),
                  'cover': visible('ext.cover_url', ext.get('cover_url')), 'duration_seconds': visible('ext.duration', ext.get('duration')),
                  'tags': visible('hashtags', row.get('hashtags'))}
        item = normalize_record(record, withheld)
        if content_type is None and 'type' not in withheld and record['url']:
            match = WORK_PATH.fullmatch(urlsplit(record['url']).path)
            if match and '/video/' in match.group():
                content_type = 'video'
        item['content_type'] = content_type
    item['raw'] = row
    return item


def datax_result(job, envelope):
    endpoint, _ = datax_request(job)
    source = DATA_API + endpoint.replace('.', '/')
    result = {'source_url': source, 'response': envelope, 'items': [], 'status': 'failed', 'message': ''}
    if not isinstance(envelope, dict) or envelope.get('code') != 'ok':
        code = envelope.get('code') if isinstance(envelope, dict) else None
        if code in ('unauthorized', 'insufficient_balance', 'key_budget_exceeded', 'run_budget_exceeded',
                    'account_suspended', 'forbidden', 'key_scope_denied', 'rate_limited', 'cost_cap_exceeded'):
            result['status'] = 'blocked'
        result['message'] = f'DataXAPI 抖音请求失败（{code}）'
        return result
    meta = envelope.get('meta')
    data = envelope.get('data')
    if not isinstance(meta, dict) or meta.get('capability') != endpoint or not isinstance(data, dict):
        result['message'] = 'DataXAPI 抖音响应结构或 capability 不匹配'
        return result
    if endpoint == 'douyin.videos.get':
        rows = ([data['item']] if data['item'] is not None else []) if 'item' in data else None
    else:
        rows = data.get('items')
    if not isinstance(rows, list):
        result['message'] = 'DataXAPI 抖音响应缺少约定的作品或列表字段'
        return result
    try:
        unavailable = withheld_fields(meta)
    except ValueError as exc:
        result['message'] = str(exc)
        return result
    invalid = 0
    for row in rows:
        try:
            item = _datax_row(row, endpoint == 'douyin.trends.list', unavailable)
            if endpoint == 'douyin.videos.get':
                target = str(job.get('target') or '')
                target_id = re.fullmatch(r'(?:https?://(?:www\.)?douyin\.com/(?:video|note)/)?(\d+)/?', target)
                if target_id and item['external_id'] != target_id.group(1):
                    raise ValueError('快照作品与请求目标不符')
            item['source_url'] = source
            result['items'].append(item)
        except (TypeError, ValueError):
            invalid += 1
    result['status'] = 'partial' if invalid or meta.get('result_status') == 'partial' else 'success'
    if rows and invalid == len(rows):
        result['status'] = 'failed'
    result['message'] = f'DataXAPI 抖音取得 {len(result["items"])} 条，校验跳过 {invalid} 条'
    return result
