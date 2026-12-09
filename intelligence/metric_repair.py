"""Opt-in, deterministic repair of shares incorrectly masked by repost availability.

Call repair_shares(connection, apply=False) for a preview; apply=True belongs in an
explicitly approved transaction. Never changes evidence, raw observations or other counters.
"""
import json
from . import douyin, xiaohongshu, insights
from .store import digest, pack
from .video_metrics import withheld_fields, metric_withheld


def repair_shares(c, *, apply=False):
    repairs = []
    for row in c.execute("""SELECT s.*,r.platform,e.response,e.sha256 FROM metric_snapshot s
        JOIN raw_content r ON r.id=s.content JOIN source_evidence e ON e.id=s.evidence
        WHERE r.platform IN ('douyin','xiaohongshu') ORDER BY s.content,s.at""").fetchall():
        metrics = json.loads(row['metrics'])
        if metrics.get('shares') is not None:
            continue
        response, raw = json.loads(row['response']), json.loads(row['raw'])
        if not isinstance(response, dict) or not isinstance(raw, dict) or digest(response) != row['sha256']:
            continue
        data=response.get('data') or {}
        records=[data['item']] if isinstance(data.get('item'),dict) else data.get('items',[])
        if raw not in records:
            continue
        try:
            withheld = withheld_fields(response.get('meta') or {}) | withheld_fields(raw)
            if not metric_withheld(withheld, 'reposts', ()) or metric_withheld(withheld, 'shares', ('share_count','shareCount')):
                continue
            normalized = (douyin._datax_row(raw, False, withheld) if row['platform']=='douyin' and 'id' in raw
                          else (douyin if row['platform']=='douyin' else xiaohongshu).normalize_record(raw, withheld))
            value = normalized['metrics']['shares']
        except (ValueError, TypeError, KeyError):
            continue
        if value is None:
            continue
        repairs.append({'snapshot_id':row['id'],'content_id':row['content'],'shares':value})
        if apply:
            metrics['shares'] = value
            c.execute('UPDATE metric_snapshot SET metrics=? WHERE id=?',(pack(metrics),row['id']))
    if apply:
        for cid in {r['content_id'] for r in repairs}:
            previous = None
            for row in c.execute('SELECT * FROM metric_snapshot WHERE content=? ORDER BY at,id',(cid,)).fetchall():
                derived = insights.snapshot_metrics(json.loads(row['metrics']),previous,row['at'],None)
                derived['content_age_seconds'] = json.loads(row['derived']).get('content_age_seconds')
                c.execute('UPDATE metric_snapshot SET derived=? WHERE id=?',(pack(derived),row['id']))
                previous = row
    return repairs
