"""Douyin records and DataXAPI v1 contract mapping. Transport is provided by the scheduler."""
import hashlib
import math
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit

BILLBOARD = 'https://www.douyin.com/share/billboard'
PUBLIC = 'https://www.douyin.com'
FIELDS = {'views': 'play_count', 'likes': 'digg_count', 'comments': 'comment_count',
          'favorites': 'collect_count', 'shares': 'share_count', 'followers': 'follower_count',
          'hot_level': 'hot_level'}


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
        parts = urlsplit(url or '')
        if parts.scheme not in ('https', 'http') or not parts.hostname or parts.username or parts.password:
            return None
        if platform and parts.hostname not in ('douyin.com', 'www.douyin.com', 'v.douyin.com', 'www.iesdouyin.com'):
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


def normalize_record(record):
    if not isinstance(record, dict):
        raise ValueError('抖音记录必须是对象')
    title = _string(record.get('title') or record.get('desc') or record.get('sentence'))
    topic = bool(record.get('sentence')) or record.get('content_type') == 'hot_topic'
    external = record.get('external_id') or record.get('aweme_id') or record.get('item_id') or record.get('video_id')
    supplied_url = record.get('url') or record.get('share_url') or record.get('link')
    url = _link(supplied_url, platform=True)
    if supplied_url and not url:
        raise ValueError('抖音原始链接须使用有效的平台域名')
    if topic:
        if not title:
            raise ValueError('缺少热点词名称')
        external = external or 'topic-' + hashlib.sha256(title.encode()).hexdigest()
        url = url or BILLBOARD
    elif not external and url:
        match = re.fullmatch(r'/(?:share/)?(?:video|note)/(\d+)/?', urlsplit(url).path)
        external = match.group(1) if match else None
    if not isinstance(external, (str, int)) or isinstance(external, bool) or not str(external).strip():
        raise ValueError('抖音记录缺少有效内容 ID')
    external = str(external).strip()
    if not topic and url is None and external.isascii() and external.isdigit():
        url = PUBLIC + '/video/' + external
    if not url:
        raise ValueError('抖音记录缺少有效原始链接')
    if not topic:
        match = re.fullmatch(r'/(?:share/)?(?:video|note)/(\d+)/?', urlsplit(url).path)
        if match and external.isdigit() and external != match.group(1):
            raise ValueError('抖音视频链接与编号不一致')
    author = record.get('author')
    profile = author if isinstance(author, dict) else {}
    metrics = record.get('metrics') or {}
    stats = record.get('statistics') or {}
    if not isinstance(metrics, dict) or not isinstance(stats, dict):
        raise ValueError('抖音互动指标必须是对象')
    values = {}
    for name, alias in FIELDS.items():
        fallback = profile.get(alias) if name == 'followers' else None
        value = metrics.get(name, record.get(name, stats.get(alias, record.get(alias, fallback))))
        values[name] = _number(value)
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
    cover = record.get('cover')
    if isinstance(cover, dict):
        cover = next(iter(cover.get('url_list') or []), None)
    description = _string(record.get('description') or record.get('high_quality_text'))
    visible = ' '.join([title or '', description or '', *tags])
    labels = {'教程演示': ('教程', '演示'), '口播': ('口播',), '剧情': ('剧情',),
              '课程获客': ('报名', '招生', '训练营'), 'AI 工具': ('Codex', 'ChatGPT', 'Seedance', 'AI 工具')}
    markers = {key: [word for word in terms if word.casefold() in visible.casefold()] for key, terms in labels.items()}
    return {'external_id': external, 'content_type': 'hot_topic' if topic else record.get('content_type') or 'video', 'url': url,
            'source_url': _link(record.get('source_url')) or url, 'title': title, 'description': description,
            'author': _string(profile.get('nickname') or record.get('nickname')) or _string(author),
            'cover': _link(cover), 'metrics': values, 'published_at': _published(record.get('published_at') or record.get('create_time')),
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
    return endpoint, params


def _datax_row(row, topic, unavailable):
    if not isinstance(row, dict):
        raise ValueError('DataXAPI 条目须为对象')
    approx = row.get('approximate') or []
    withheld = {a.get('field') for a in approx if isinstance(a, dict)} | set(unavailable)
    identifier = _string(row.get('id'))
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
        metrics = {k: v for k, v in source_metrics.items() if 'metrics.' + k not in withheld}
        metrics['followers'] = None if 'author.followers' in withheld else author.get('followers')
        content_type = row.get('type')
        if content_type not in ('video', 'image', 'text', 'article', None):
            raise ValueError('未知的抖音作品类型')
        record = {'external_id': identifier, 'url': row.get('url'), 'title': row.get('title'),
                  'description': row.get('text'), 'metrics': metrics, 'published_at': row.get('published_at'),
                  'content_type': content_type, 'author': author.get('name') or author.get('username'),
                  'cover': ext.get('cover_url'), 'duration_seconds': ext.get('duration'), 'tags': row.get('hashtags')}
        item = normalize_record(record)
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
    unavailable = meta.get('unavailable') or {}
    if not isinstance(unavailable, dict):
        result['message'] = 'DataXAPI 不可用字段标记无效'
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
