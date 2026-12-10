"""Ephemeral, thread-bound operation telemetry; never opens the database."""
import copy
import re
import threading
import time
from contextlib import contextmanager

_lock = threading.Lock()
_local = threading.local()
_records = {}
LIMIT = 512
TTL = 1800


def validate_id(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]{8,80}', value):
        raise ValueError('操作进度 ID 无效')
    return value


def parse_span(value):
    if value is None:
        return (0, 100, 0, 0)
    try:
        values = value.split(',') if isinstance(value, str) else value
        start, end, offset, total = map(int, values)
        if not (0 <= start < end <= 100 and 0 <= offset < total <= 80):
            raise ValueError()
        return start, end, offset, total
    except (TypeError, ValueError):
        raise ValueError('操作进度区间无效') from None


def _prune(now):
    for key in list(_records):
        if now - _records[key]['updated_at'] > TTL:
            del _records[key]
    while len(_records) >= LIMIT:
        del _records[min(_records, key=lambda key: _records[key]['updated_at'])]


@contextmanager
def bind(op_id, *, role=None, span=None):
    if not op_id:
        yield
        return
    validate_id(op_id)
    span = parse_span(span)
    previous = getattr(_local, 'context', None)
    _local.context = (op_id, span)
    now = time.time()
    with _lock:
        if op_id not in _records:
            _prune(now)
            _records[op_id] = dict(op_id=op_id, state='running', progress_pct=0,
                started_at=now, updated_at=now, elapsed_sec=0, eta_sec=None,
                stages=[], stage_index=0, stage_key='', stage_label='', detail='',
                unit_current=None, unit_total=None, unit_label=None, role=role, active_bindings=0)
        elif _records[op_id].get('role') != role:
            _local.context = previous
            raise PermissionError('操作进度属于其他角色')
        _records[op_id]['active_bindings'] += 1
    try:
        yield
    except Exception as exc:
        with _lock:
            item = _records.get(op_id)
            if item:
                item.update(state='failed', detail=str(exc)[:160], eta_sec=None,
                            updated_at=time.time(), elapsed_sec=round(time.time()-item['started_at'], 1))
        raise
    else:
        with _lock:
            item = _records.get(op_id)
            if item and item['stages'] and span[1] >= 100 and item['active_bindings'] == 1 and item['state'] != 'failed':
                item.update(state='success', progress_pct=100, eta_sec=0,
                            updated_at=time.time(), elapsed_sec=round(time.time()-item['started_at'], 1))
    finally:
        with _lock:
            if op_id in _records:
                _records[op_id]['active_bindings'] = max(0, _records[op_id]['active_bindings']-1)
        _local.context = previous


def declare(kind, title, stages):
    context = getattr(_local, 'context', None)
    if not context:
        return
    op_id, (_, _, offset, total) = context
    stages = [dict(key=str(s['key']), label=str(s['label'])) if isinstance(s, dict)
              else dict(key=str(i), label=str(s)) for i, s in enumerate(stages)]
    with _lock:
        item = _records.get(op_id)
        if item is None:
            return
        if total:
            merged = item['stages'][:total]
            merged += [dict(key=str(i), label='后续阶段') for i in range(len(merged), total)]
            for i, stage in enumerate(stages[:total-offset]):
                merged[offset+i] = stage
            stages = merged
        item.update(kind=kind, title=title, stages=stages, updated_at=time.time())


def advance(stage_index=None, pct=None, detail='', *, stage_key=None,
            unit_current=None, unit_total=None, unit_label=None, eta_sec=None):
    if isinstance(stage_index, str) and stage_key is None:
        stage_key, stage_index = stage_index, None
    context = getattr(_local, 'context', None)
    if not context:
        return
    op_id, (start, end, offset, _) = context
    with _lock:
        item = _records.get(op_id)
        if item is None:
            return
        now = time.time()
        elapsed = round(max(0.0, now-item['started_at']), 1)
        if stage_key is not None:
            stage_index = next((i-offset for i, s in enumerate(item['stages'])
                                if s['key'] == stage_key), stage_index)
        if stage_index is not None:
            index = min(max(0, offset+stage_index), max(0, len(item['stages'])-1))
            item['stage_index'] = max(item['stage_index'], index)
        if pct is not None:
            item['progress_pct'] = round(max(item['progress_pct'], start+(end-start)*max(0, min(100, pct))/100), 1)
        stage = (item['stages'][item['stage_index']] if item['stages'] else {})
        if eta_sec is None and (isinstance(unit_current, int) and isinstance(unit_total, int)
                               and 1 <= unit_current < unit_total and elapsed >= 0.4):
            eta_sec = max(1, round(elapsed*(unit_total-unit_current)/unit_current))
        item.update(stage_key=stage.get('key', ''), stage_label=stage.get('label', ''),
                    detail=detail or stage.get('label', ''), unit_current=unit_current,
                    unit_total=unit_total, unit_label=unit_label, eta_sec=eta_sec,
                    updated_at=now, elapsed_sec=elapsed)


def get(op_id):
    validate_id(op_id)
    with _lock:
        item = _records.get(op_id)
        if item and time.time()-item['updated_at'] > TTL:
            del _records[op_id]
            item = None
        if not item:
            return None
        result = copy.deepcopy(item)
    result.pop('role', None)
    result.pop('active_bindings', None)
    if result['state'] == 'running':
        result['elapsed_sec'] = round(max(0.0, time.time()-result['started_at']), 1)
    return result


def current_kind():
    context = getattr(_local, 'context', None)
    if not context:
        return None
    with _lock:
        return _records.get(context[0], {}).get('kind')


def start_background(task):
    """Transfer only telemetry context to an authorized deterministic worker."""
    context = getattr(_local, 'context', None)
    if not context:
        return False
    op_id, span = context
    with _lock:
        role = _records[op_id]['role']
    started = threading.Event()
    def run():
        try:
            with bind(op_id, role=role, span=span if span[3] else None):
                started.set()
                task()
        except Exception:
            # bind records the failure for the authenticated polling client.
            started.set()
    threading.Thread(target=run, name='operation-progress', daemon=True).start()
    started.wait(2)
    return True
