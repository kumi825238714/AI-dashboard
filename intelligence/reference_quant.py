"""Deterministic, ephemeral RGB measurements and provenance-aware pool matching."""
from . import operation_progress as progress
import base64
import binascii
from collections import Counter
import json
import math
from pathlib import Path
import random
from statistics import fmean, pstdev
import subprocess
import tempfile

from . import materials
from .ops_common import number, text
from .store import config, pack, stamp

SCHEMA = """
CREATE TABLE IF NOT EXISTS reference_quant_profile(
 content_id TEXT NOT NULL REFERENCES raw_content(id),
 snapshot_id INTEGER NOT NULL REFERENCES metric_snapshot(id), source_kind TEXT NOT NULL,
 duration_seconds REAL, cut_count INTEGER, avg_shot_sec REAL, cadence_label TEXT,
 cut_timestamps TEXT NOT NULL DEFAULT '[]', motion_peaks TEXT NOT NULL DEFAULT '[]',
 palette_hex TEXT NOT NULL DEFAULT '[]', mean_luma REAL, contrast_std REAL,
 lighting_key TEXT, color_temp TEXT, safe_caption_zone TEXT, created_at REAL NOT NULL,
 PRIMARY KEY(content_id,snapshot_id)
);
"""
ARRAYS = ("cut_timestamps", "motion_peaks", "palette_hex")
MOTION = ("cut_count", "avg_shot_sec", "cadence_label", "cut_timestamps", "motion_peaks")
STYLE = ("palette_hex", "mean_luma", "contrast_std", "lighting_key", "color_temp", "safe_caption_zone")
FRAME_BYTES = 48 * 48 * 3
DEFAULTS = dict(cut_floor=26.0, cut_multiplier=2.1, min_cut_interval=.8, histogram_floor=18.0)
MOTION_SCOPE = "基于已验证观片采样帧的像素突变与节奏测算，采样粒度受帧率上限约束。"
STYLE_SCOPE = "基于关键帧 RGB 聚类与亮度分布实测。"


def exists(c, table):
    return bool(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone())


def profile(c, cid, sid):
    if not exists(c, "reference_quant_profile"):
        return None
    row = c.execute("SELECT * FROM reference_quant_profile WHERE content_id=? AND snapshot_id=?", (cid, sid)).fetchone()
    if not row:
        return None
    result = dict(row)
    for key in ARRAYS:
        result[key] = json.loads(result[key])
    return result


def _persist(c, cid, sid, source, values):
    if not c.execute("SELECT 1 FROM metric_snapshot WHERE id=? AND content=?", (sid, cid)).fetchone():
        raise ValueError("量化内容与快照不匹配")
    body = dict(content_id=cid, snapshot_id=sid, source_kind=source,
                **{k:None for k in ("duration_seconds", *MOTION, *STYLE)}, created_at=stamp())
    body.update(values)
    for key in ARRAYS:
        body[key] = pack(body[key] or [])
    keys = list(body)
    c.execute(f"""INSERT INTO reference_quant_profile({','.join(keys)}) VALUES({','.join('?' for _ in keys)})
        ON CONFLICT(content_id,snapshot_id) DO UPDATE SET
        {','.join(k+'=excluded.'+k for k in keys if k not in ('content_id','snapshot_id'))}""", list(body.values()))
    return profile(c, cid, sid)


def _decode(images):
    command = [materials.ffmpeg(), '-nostdin', '-v', 'error', '-protocol_whitelist', 'pipe',
               '-threads', '1', '-f', 'image2pipe', '-c:v', 'mjpeg', '-i', 'pipe:0',
               '-an', '-sn', '-dn', '-filter_threads', '1', '-vf', 'scale=48:48',
               '-fps_mode', 'passthrough', '-frames:v', str(len(images)),
               '-f', 'rawvideo', '-pix_fmt', 'rgb24', 'pipe:1']
    try:
        result = subprocess.run(command, input=b''.join(images), capture_output=True, timeout=25)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("量化解码失败，原有观片结果保持可用") from exc
    if result.returncode or len(result.stdout) != len(images)*FRAME_BYTES:
        raise ValueError("量化帧解码不完整")
    return [result.stdout[i:i+FRAME_BYTES] for i in range(0, len(result.stdout), FRAME_BYTES)]


def _histogram(frame):
    # Four spatial regions retain composition changes that a global histogram loses.
    bins = [0]*96
    for y in range(48):
        for x in range(48):
            region = (y//24*2+x//24)*24
            i = (y*48+x)*3
            for ch in range(3):
                bins[region+ch*8+frame[i+ch]//32] += 1
    return bins


def _palette(frames):
    chosen = [frames[round(i*(len(frames)-1)/max(1, min(16,len(frames))-1))] for i in range(min(16,len(frames)))]
    # Uniform sampling, including neutral borders; preserve their real area ratio.
    points = Counter(tuple(frame[i:i+3]) for frame in chosen for i in range(0,FRAME_BYTES,12))
    ordered = sorted(points)
    centers = [ordered[random.Random(17).randrange(len(ordered))]]
    distance = lambda p,q: sum((a-b)**2 for a,b in zip(p,q))
    while len(centers) < min(5,len(ordered)):
        centers.append(max(ordered, key=lambda p:(min(distance(p,q) for q in centers)*points[p],p)))
    for _ in range(8):
        groups = [[] for _ in centers]
        for p,count in points.items():
            groups[min(range(len(centers)), key=lambda i:distance(p,centers[i]))].append((p,count))
        centers = [tuple(sum(p[ch]*n for p,n in group)/sum(n for _,n in group) for ch in range(3))
                   if group else center for center,group in zip(centers,groups)]
    colors = Counter()
    for p,count in points.items():
        center = min(centers,key=lambda q:distance(p,q))
        colors['#'+''.join(f'{round(v):02X}' for v in center)] += count
    total = sum(colors.values())
    return [dict(hex=h,ratio=round(n/total,4)) for h,n in sorted(colors.items(),key=lambda pair:(-pair[1],pair[0]))]


def lighting(mean):
    return None if mean is None else ('高调明亮 (High-Key)' if mean>=155 else
                                     '暗调高反差 (Low-Key)' if mean<=90 else '均衡自然 (Balanced)')


def _measure(times, frames, duration, rules):
    histograms = [_histogram(frame) for frame in frames]
    diffs = [fmean(abs(a-b) for a,b in zip(left,right)) for left,right in zip(frames,frames[1:])]
    hist_changes = [sum(abs(a-b) for a,b in zip(left,right))*255/(48*48*3*2)
                    for left,right in zip(histograms,histograms[1:])]
    threshold = max(rules['cut_floor'], fmean(diffs)*rules['cut_multiplier']) if diffs else rules['cut_floor']
    cuts, last_cut = [], None
    for at,delta,hist in zip(times[1:],diffs,hist_changes):
        if delta>=threshold and hist>=rules['histogram_floor'] and (last_cut is None or at-last_cut>=rules['min_cut_interval']):
            cuts.append(round(at,2))
            last_cut = at
    peaks = [dict(at_sec=round(at,2),delta=round(delta,2)) for at,delta in
             sorted(zip(times[1:],diffs),key=lambda p:(-p[1],p[0]))[:3] if delta>0]
    lumas = [[.299*frame[i]+.587*frame[i+1]+.114*frame[i+2] for i in range(0,FRAME_BYTES,3)] for frame in frames]
    mean = round(fmean(map(fmean,lumas)),2)
    rb = fmean(fmean(frame[0::3])-fmean(frame[2::3]) for frame in frames)
    gradients = []
    for start,end in ((0,10),(10,36),(36,48)):
        gradients.append(fmean(abs(luma[y*48+x]-luma[y*48+x-1])+abs(luma[y*48+x]-luma[(y-1)*48+x])
                               for luma in lumas for y in range(max(1,start),end) for x in range(1,48)))
    zone = ('底部 22% 区域低纹理，适合双行主字幕' if gradients[2]<=min(gradients[:2])+2 else
            '顶部/中部偏净，底部画面信息密，建议加半透底条')
    avg = round(duration/max(1,len(cuts)+1),2)
    return dict(duration_seconds=duration,cut_count=len(cuts),avg_shot_sec=avg,cut_timestamps=cuts,motion_peaks=peaks,
                cadence_label='快节奏高频卡点' if avg<2.2 else '标准教学口播节奏' if avg<=4.5 else '长镜头沉浸演示',
                palette_hex=_palette(frames),mean_luma=mean,contrast_std=round(fmean(map(pstdev,lumas)),2),
                lighting_key=lighting(mean),color_temp='暖调亲和' if rb>12 else '冷调科技' if rb< -12 else '中性写实',
                safe_caption_zone=zone)


def record_from_frames(c, content_id, snapshot_id, duration, frames, *, source_kind='watch'):
    """Decode one image2pipe batch; isolate corrupt frames without shifting timestamps."""
    if type(duration) not in (int,float) or not math.isfinite(duration) or not 0<duration<=1800:
        raise ValueError("量化时长无效")
    if not isinstance(frames,list) or not 1<=len(frames)<=4096:
        raise ValueError("量化采样帧数量无效")
    times, images = [], []
    total = 0
    for frame in frames:
        at = frame.get('at') if isinstance(frame,dict) else None
        if type(at) not in (int,float) or not math.isfinite(at) or not 0<=at<=duration or times and at<=times[-1]:
            raise ValueError("量化时间码须递增且位于片长内")
        try:
            encoded = frame.get('jpeg')
            if not isinstance(encoded,str) or len(encoded)>3*1024*1024:
                continue
            image = base64.b64decode(encoded,validate=True)
        except (ValueError,binascii.Error):
            continue
        if not image.startswith(b'\xff\xd8') or not image.endswith(b'\xff\xd9'):
            continue
        total += len(image)
        if total>128*1024*1024:
            raise ValueError("量化采样超出内存上限")
        times.append(at);images.append(image)
    if not images:
        return None
    try:
        decoded = _decode(images)
    except ValueError:
        valid_times, decoded = [], []
        for at,image in zip(times,images):
            try:
                decoded.extend(_decode([image]));valid_times.append(at)
            except ValueError:
                continue
        times = valid_times
    if not decoded:
        return None
    rules = dict(DEFAULTS)
    overrides = config(c).get('reference_quant',{})
    if isinstance(overrides,dict):
        for key,value in overrides.items():
            if key in rules and type(value) in (int,float) and math.isfinite(value) and 0<value<=255:
                rules[key] = value
    values = _measure(times,decoded,duration,rules)
    # One surviving frame provides color evidence, never a full-film cut count.
    if len(decoded)<2:
        values.update({k:[] if k in ARRAYS else None for k in MOTION})
    return _persist(c,content_id,snapshot_id,source_kind,values)


def optical(c, cid, sid):
    if not exists(c,'ops_optics'):
        return None
    from .ops_optics import VERSION
    row = c.execute("""SELECT * FROM ops_optics WHERE content_id=? AND snapshot_id=? AND version=?
        AND trim(source)<>'' AND created_at<=? ORDER BY created_at DESC,rowid DESC LIMIT 1""",(cid,sid,VERSION,stamp())).fetchone()
    return dict(row) if row else None


def _peaks(motion):
    points = [p for p in motion.get('timeline',[]) if type(p.get('ms')) in (int,float)
              and type(p.get('value')) in (int,float) and math.isfinite(p['value']) and p['value']>0]
    return [dict(at_sec=round(p['ms']/1000,2),delta=p['value']) for p in sorted(points,key=lambda p:(-p['value'],p['ms']))[:3]]


def extraction(c, box, video):
    cid,sid = video['content_id'],video['snapshot_id']
    p = profile(c,cid,sid)
    keys = MOTION if box=='motion' else STYLE
    result = {k:(p.get(k) if p else [] if k in ARRAYS else None) for k in keys}
    result.update(status='pending',scope=MOTION_SCOPE if box=='motion' else STYLE_SCOPE)
    if p:
        result['status'] = 'observed' if any(result.get(k) not in (None,[]) for k in keys) else 'pending'
        result['source_kind'] = p['source_kind']
        if p['source_kind'] in ('ops_optics','cover_design'):
            result['scope'] = '授权灰阶历史实测；没有 RGB 原帧，不能回推色板、色温或真实切镜次数。'
    elif box=='motion':
        old = optical(c,cid,sid)
        if old:
            result.update(motion_peaks=_peaks(json.loads(old['motion'])),source_kind='ops_optics',
                          scope='桥接授权灰阶样本峰值；RGB 切镜与节奏尚待量化，不把帧差当切镜次数。')
    return result


def quantify(c, data):
    """Backfill measurements or decode an explicitly authorized same-edition upload."""
    progress.declare('quantify', '量化参考视频', ['解析来源与快照', 'FFmpeg 切点节奏与主色板量化', '匹配参考框并落库'])
    progress.advance(0, 20)
    from . import reference_boxes, reference_file, reference_listen
    allowed = {'content_id','snapshot_id','file','extension','authorized','same_edition'}
    if not isinstance(data,dict) or set(data)-allowed:
        raise ValueError('请仅提交来源快照及可选的同版授权原件')
    cid = text(data.get('content_id'),'内容 ID')
    sid = number(data['snapshot_id'],'快照 ID',1) if data.get('snapshot_id') is not None else None
    video = reference_boxes._video(c,cid,sid)
    if sid is not None and video['snapshot_id']!=sid:
        raise ValueError('量化必须绑定匹配的有效快照')
    sid = video['snapshot_id']
    old = profile(c,cid,sid)
    if 'file' in data:
        if data.get('authorized') is not True or data.get('same_edition') is not True or data.get('extension') not in ('mp4','mov','m4v'):
            raise ValueError('请确认本机原件为有权分析的同一版本 MP4/MOV/M4V')
        if video['carrier_type']!='video' or data.get('snapshot_id')!=sid:
            raise ValueError('视频原件须绑定明确的视频快照')
        raw = reference_listen._file(data)
        with tempfile.TemporaryDirectory(prefix='reference-quant-',dir='/tmp') as directory:
            source = Path(directory)/('original.'+data['extension']);source.write_bytes(raw)
            duration,_ = reference_file.probe(source,1800)
            known = video.get('duration_seconds')
            if type(known) in (int,float) and known>0 and abs(known-duration)>1.5:
                raise ValueError('原件时长与快照不一致，请核对同版完整原件')
            progress.advance(1, 65, "FFmpeg 切点节奏与主色板量化")
            frames = reference_file.frames(source,duration)
            p = record_from_frames(c,cid,sid,duration,frames,source_kind='authorized_file')
        if not p:
            raise ValueError('原件未取得可量化画面')
    elif old and old['source_kind'] not in ('ops_optics','cover_design'):
        p = old
    else:
        values = dict(duration_seconds=video.get('duration_seconds'))
        sample = optical(c,cid,sid) if video['carrier_type']=='video' else None
        cover = reference_boxes._cover(c,video)
        if sample:
            light = json.loads(sample['lighting'])
            metrics = {m.get('label'):m.get('value') for m in light.get('metrics',[])}
            values.update(motion_peaks=_peaks(json.loads(sample['motion'])),mean_luma=metrics.get('平均亮度'),
                          contrast_std=metrics.get('平均帧内对比度'))
            source_kind = 'ops_optics'
        elif cover:
            values['mean_luma'] = round(fmean(cover['quadrant_mean_luma_0_255']),2)
            cover_data = json.loads(c.execute('SELECT result FROM material_analysis WHERE id=?',(cover['material_id'],)).fetchone()[0])
            contrast = cover_data.get('rms_contrast_0_255')
            if type(contrast) in (int,float) and math.isfinite(contrast) and 0<=contrast<=255:
                values['contrast_std'] = contrast
            source_kind = 'cover_design'
        else:
            return dict(status='pending',profile=None,message='没有可回填的实测数据，请上传同版授权原件；历史观片未保留帧。')
        values['lighting_key'] = lighting(values.get('mean_luma'))
        p = _persist(c,cid,sid,source_kind,values)
    progress.advance(2, 100)
    return dict(status='observed',profile=p,quant_motion=extraction(c,'motion',video),quant_style=extraction(c,'style',video))


def recommend(c, *, content_id=None, duration_seconds=None):
    from . import reference_boxes as boxes
    target = boxes._video(c,text(content_id,'内容 ID'),None) if content_id is not None else None
    if duration_seconds is not None:
        if type(duration_seconds) not in (int,float) or not math.isfinite(duration_seconds) or not 1<=duration_seconds<=1800:
            raise ValueError('目标时长须为 1 至 1800 秒')
    candidates = {k:[] for k in boxes.BOXES}
    saved = boxes.list_boxes(c)
    # Prepare again so stale snapshots, retracted evidence and illegal carriers cannot be suggested.
    def add(box, fields, source_kind, base, reason, saved_item=None):
        try:
            item = boxes._prepare(c,fields,box)
            if item['carrier_type'] in ('report','script') and boxes._video(c,item['content_id'],None)['carrier_type']!='video':
                return
        except (ValueError,LookupError):
            return
        cid,sid = item['content_id'],item['snapshot_id']
        duration = item.get('duration_seconds')
        score = base
        if duration_seconds and type(duration) in (int,float) and duration>0:
            score += round(20*min(duration,duration_seconds)/max(duration,duration_seconds),2)
        if target and cid==target['content_id']:
            score += 15 if box=='hotspot' else 2
        metrics = item.get('metrics') or {}
        interaction = sum(max(0,v) for k,v in metrics.items() if k in ('likes','comments','favorites','shares') and type(v) in (int,float))
        score += min(10,math.log10(1+interaction)*2)
        extracted = item.get('extracted') or {}
        preview = extracted.get({'motion':'quant_motion','style':'quant_style','structure':'beat_sheet','hotspot':'buyer_modeling'}[box])
        candidates[box].append(dict(source_kind=source_kind,box_id=saved_item['id'] if saved_item else None,
            content_id=cid,snapshot_id=sid,report_id=item.get('report_id'),carrier_type=item['carrier_type'],
            title=item.get('title'),platform=item['platform'],duration_seconds=duration,score=round(score,2),reason=reason,
            quant_preview=preview,**({'script_id':item['script_id'],'script_version':item['script_version']} if item.get('script_id') else {})))
    for box,items in saved.items():
        for item in items:
            fields = {k:item[k] for k in ('content_id','snapshot_id','report_id','script_id','script_version') if item.get(k) is not None}
            # A box identity must still resolve to exactly the frozen snapshot.
            try:
                fresh = boxes._prepare(c,fields,box)
            except (ValueError,LookupError):
                continue
            if fresh['snapshot_id']!=item['snapshot_id']:
                continue
            observed = fresh['status']=='observed'
            add(box,fields,'box',500 if observed else 260,'已入参考池，具有实测/来源证据' if observed else '已入参考池，拆解待核验',item)
    for row in c.execute('SELECT id FROM raw_content ORDER BY last_seen DESC,id'):
        try:
            video = boxes._video(c,row['id'],None)
        except (ValueError,LookupError):
            continue
        cid,sid = video['content_id'],video['snapshot_id']
        fields = dict(content_id=cid,snapshot_id=sid)
        watched = exists(c,'reference_watch') and c.execute("SELECT 1 FROM reference_watch WHERE content=? AND snapshot_id=? AND state='success'",(cid,sid)).fetchone()
        optics = optical(c,cid,sid) if video['carrier_type']=='video' else None
        measured = profile(c,cid,sid)
        for box in boxes.BOXES:
            if box in ('motion','structure') and video['carrier_type']!='video':
                continue
            if box=='style' and video['carrier_type']!='video' and not boxes._cover(c,video):
                continue
            kind,base,reason = ('watched',400,'已完成同快照全片观片拆解') if watched else (
                ('content',350,'同快照授权像素量化样本') if (optics or measured) and box in ('motion','style') else
                ('content',100,'来源与互动指标可追溯，画面拆解待核验'))
            add(box,fields,kind,base,reason)
        if video['carrier_type']=='video' and exists(c,'video_structure_report'):
            for report in c.execute('SELECT id FROM video_structure_report WHERE content_id=? ORDER BY version DESC',(cid,)):
                add('structure',dict(content_id=cid,report_id=report['id']),'report',390,'已保存结构报告，保留报告版本与来源快照')
    for box,items in candidates.items():
        unique = {}
        for item in sorted(items,key=lambda x:(-x['score'],x['content_id'],x.get('report_id') or '',x.get('box_id') or '')):
            key = item['content_id']
            unique.setdefault(key,item)
        candidates[box] = list(unique.values())[:5]
    return dict(recommendations=candidates)


def auto_fill(c, data, role):
    progress.declare('auto_fill', '智能配齐参考框', ['解析来源与快照', '匹配已拆解与量化素材', '匹配参考框并落库'])
    progress.advance(0, 20)
    from . import reference_boxes as boxes
    if role not in ('editor','admin'):
        raise PermissionError('需要内容运营或管理员权限')
    if not isinstance(data,dict) or set(data)-{'project_id','slots','content_id','snapshot_id','duration_seconds'}:
        raise ValueError('请提交项目、待补齐槽位、可选热点内容和目标时长')
    data = dict(data)
    if 'project_id' in data:
        from .ops_fusion import _project
        project = _project(c,data['project_id'])
        refs = project.get('references') or {}
        data.setdefault('duration_seconds',project['duration_seconds'])
        hotspot = refs.get('hotspot') or {}
        # A caller overriding the content must supply its own matching snapshot.
        if 'content_id' not in data and hotspot.get('content_id'):
            data['content_id'] = hotspot['content_id']
            data.setdefault('snapshot_id',hotspot.get('snapshot_id'))
        if 'slots' not in data:
            data['slots'] = [key for key in boxes.BOXES if not refs.get(key)]
            if not data['slots']:
                return dict(filled=False,items={},box_ids={})
    slots = data.get('slots')
    if not isinstance(slots,list) or not 1<=len(slots)<=4 or any(not isinstance(k,str) or k not in boxes.BOXES for k in slots) or len(set(slots))!=len(slots):
        raise ValueError('请选择 1 至 4 个不重复的参考框')
    cid = data.get('content_id')
    if data.get('snapshot_id') is not None:
        if cid is None:
            raise ValueError('快照须同时指定内容')
        requested_sid = number(data['snapshot_id'],'快照 ID',1)
        if boxes._video(c,text(cid,'内容 ID'),requested_sid)['snapshot_id']!=requested_sid:
            raise ValueError('自动配框必须绑定匹配的有效快照')
    progress.advance(1, 65, "匹配已拆解与量化素材")
    recommendations = recommend(c,content_id=cid,duration_seconds=data.get('duration_seconds'))['recommendations']
    c.execute('SAVEPOINT reference_auto_fill')
    try:
        items = {k:None for k in slots}
        for box in slots:
            if box=='hotspot' and cid:
                fields = dict(content_id=cid,snapshot_id=data.get('snapshot_id'))
            elif recommendations[box]:
                chosen = recommendations[box][0]
                fields = {k:chosen[k] for k in ('content_id','snapshot_id','report_id','script_id','script_version') if chosen.get(k) is not None}
                if chosen['box_id']:
                    previous = boxes.select(c,{box:chosen['box_id']})[box]
                    fields.update({k:previous[k] for k in ('reason','query','clip_start_sec','clip_end_sec') if previous.get(k) is not None})
            else:
                continue
            items[box] = boxes.write(c,dict(fields,action='save',box=box),role)['item']
        c.execute('RELEASE reference_auto_fill')
    except BaseException:
        c.execute('ROLLBACK TO reference_auto_fill');c.execute('RELEASE reference_auto_fill')
        raise
    progress.advance(2, 100)
    return dict(filled=any(items.values()),items=items,box_ids={k:v['id'] for k,v in items.items() if v})
