"""Server-only model verification and storage for authorized production assets."""
import argparse
import hashlib
import hmac
import json
import math
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import build_opener, HTTPRedirectHandler, Request

from .materials import VIDEO_LIMIT, local_evidence
from .store import pack

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS seedance_capability_receipt(
    issuer TEXT NOT NULL, task_id TEXT NOT NULL, model_id TEXT NOT NULL,
    body TEXT NOT NULL, proof TEXT NOT NULL, PRIMARY KEY(issuer,task_id))""",
    """CREATE TABLE IF NOT EXISTS seedance_asset(
    asset_id TEXT PRIMARY KEY, filename TEXT NOT NULL, type TEXT NOT NULL,
    path TEXT NOT NULL, sha TEXT NOT NULL, uses TEXT NOT NULL, grant_source TEXT NOT NULL,
    expires REAL, revoked INTEGER NOT NULL DEFAULT 0, media_checked INTEGER NOT NULL DEFAULT 0, usable_duration_ms INTEGER)""",
)
MODES = {'text_to_video', 'image_to_video', 'multimodal', 'first_last_frame', 'extend'}
PURPOSES = {
    'subject': {'image', 'video'}, 'scene': {'image', 'video'}, 'prop': {'image', 'video'},
    'motion': {'video'}, 'voice': {'audio'}, 'first_frame': {'image'}, 'last_frame': {'image'},
    'screen_recording': {'video'}, 'music': {'audio'}, 'sound_effect': {'audio'},
}
ARK = 'https://ark.cn-beijing.volces.com/api/v3/contents/generations/tasks/'
POST_USES = {'screen_recording', 'music', 'sound_effect'}
VERSION = 'seedance-capability-receipt/1'


def initialize(c):
    for statement in SCHEMA:
        c.execute(statement)
    columns={row[1] for row in c.execute('PRAGMA table_info(seedance_asset)')}
    if 'media_checked' not in columns:
        c.execute('ALTER TABLE seedance_asset ADD COLUMN media_checked INTEGER NOT NULL DEFAULT 0')
    if 'usable_duration_ms' not in columns:
        c.execute('ALTER TABLE seedance_asset ADD COLUMN usable_duration_ms INTEGER')


def canonical(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(',', ':')).encode()


def _required(value, message):
    if not value:
        raise ValueError(message)


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _configured(model_id):
    return model_id in [value.strip() for value in os.getenv('SEEDANCE_MODEL_IDS', '').split(',') if value.strip()]


def _secret():
    key = os.getenv('SEEDANCE_ATTESTATION_KEY', '').encode()
    _required(len(key) >= 32, '请在服务端配置接入平台的回执验签密钥（至少 32 字节）')
    return key


def _signature(body, key):
    return hmac.new(key, canonical(body), hashlib.sha256).hexdigest()


def _ark_key():
    key = os.getenv('ARK_API_KEY', '').encode()
    _required(key, '服务端缺少对应账户的 ARK_API_KEY')
    return hmac.new(key, b'local-seedance-ark-cache/1', hashlib.sha256).digest()


def _validate_receipt(body):
    _required(isinstance(body, dict) and body.get('schema') == VERSION and body.get('status') == 'succeeded'
              and body.get('family') == 'seedance', '需要已成功的 Seedance 平台验证回执')
    for field in ('model_id', 'issuer', 'task_id'):
        _required(isinstance(body.get(field), str) and 0 < len(body[field]) <= 160, '回执身份字段无效')
    _required(_configured(body['model_id']), '模型未列入本机接入配置')
    now = time.time()
    observed, expires = body.get('observed_at'), body.get('expires_at')
    ttl = float(os.getenv('SEEDANCE_RECEIPT_MAX_AGE_DAYS', '30')) * 86400
    _required(_finite(ttl) and ttl > 0 and _finite(observed) and _finite(expires)
              and now - ttl <= observed <= now < expires and observed < expires, '回执已过期或验证时间无效')
    profile = body.get('observed')
    _required(isinstance(profile, dict), '缺少实测参数组合')
    bounds = ('duration_ms', 'max_shots')
    _required(all(type(profile.get(k)) is int and profile[k] > 0 for k in bounds)
              and profile.get('mode') in MODES and type(profile.get('native_audio')) is bool,
              '实测时长、镜头数、音频或模式无效')
    for field, pattern in [('ratio', r'[1-9]\d{0,2}:[1-9]\d{0,2}'), ('resolution', r'[\w.-]{1,32}')]:
        _required(isinstance(profile.get(field), str) and re.fullmatch(pattern, profile[field]), '实测画幅或分辨率无效')
    refs = profile.get('references')
    _required(isinstance(refs, list) and len(refs) <= 256 and all(
        isinstance(r, dict) and set(r) == {'type', 'purpose'} and isinstance(r['purpose'], str)
        and isinstance(r['type'], str) and r['type'] in PURPOSES.get(r['purpose'], set())
        and r['purpose'] not in POST_USES for r in refs), '实测参考素材类型或用途无效')
    for flag in ('lip_sync','chinese_speech'):
        _required(flag not in profile or type(profile[flag]) is bool, '声音能力须为实测布尔值')
    _required(not profile.get('chinese_speech') or profile['native_audio'], '中文语音实测须同时支持原生音频')
    _required(not profile.get('lip_sync') or profile.get('chinese_speech'), '口型实测须同时支持中文台词')
    mode = profile['mode']
    purposes = {r['purpose'] for r in refs}
    _required((mode != 'text_to_video' or not refs) and (mode == 'text_to_video' or bool(refs))
              and (mode != 'image_to_video' or any(r['type']=='image' for r in refs))
              and (mode != 'first_last_frame' or {'first_frame', 'last_frame'} <= purposes)
              and (mode != 'extend' or any(r['type']=='video' for r in refs)), '实测模式与参考素材不一致')
    return profile


def _persist(c, body, proof):
    _validate_receipt(body)
    initialize(c)
    old = c.execute('SELECT body FROM seedance_capability_receipt WHERE issuer=? AND task_id=?',
                    (body['issuer'], body['task_id'])).fetchone()
    if old and json.loads(old[0]) != body:
        raise ValueError('同一任务已有不同回执，请核查原始验证记录')
    c.execute('INSERT OR IGNORE INTO seedance_capability_receipt VALUES(?,?,?,?,?)',
              (body['issuer'], body['task_id'], body['model_id'], pack(body), proof))


def import_attestation(c, envelope):
    body = envelope.get('receipt')
    issuer = os.getenv('SEEDANCE_ATTESTOR')
    _required(isinstance(body, dict) and issuer and issuer != 'volcengine-ark'
              and body.get('issuer') == issuer, '回执签发平台与服务端配置不匹配')
    expected = _signature(body, _secret())
    _required(hmac.compare_digest(expected, str(envelope.get('hmac_sha256', ''))), '平台回执验签失败')
    _persist(c, body, expected)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _trusted_archive(archive, path):
    base=os.getenv('SEEDANCE_ARK_ARCHIVE_ROOT','').strip()
    if not base or path is None:
        return False
    # This trust anchor is a read-only export mounted from the actual originating service.
    root=Path(base).absolute()
    entry=Path(path).absolute()
    try:
        parts=entry.relative_to(root).parts
        if not parts or root.is_symlink() or not root.is_dir() or root.stat().st_mode & 0o222:
            return False
        current=root
        for name in parts:
            current=current/name
            if name in ('.','..') or current.is_symlink() or current.stat().st_mode & 0o222:
                return False
        return entry.is_file() and entry.stat().st_size<=1048576 and json.loads(entry.read_text())==archive
    except (OSError,ValueError):
        return False


def verify_ark(c, task_id, archived_request, *, archive_path=None):
    """Match a server-archived create request and create receipt to the authenticated GET."""
    _required(isinstance(task_id,str) and re.fullmatch(r'[\w-]{1,128}',task_id), '任务 ID 无效')
    key = _ark_key()
    _required(isinstance(archived_request,dict) and isinstance(archived_request.get('request'),dict)
              and isinstance(archived_request.get('response'),dict)
              and archived_request['response'].get('id') == task_id, '须提供同一平台创建操作归档的原始请求和返回该任务 ID 的创建回执')
    req = archived_request['request']
    _required(_configured(req.get('model')) and 'seedance' in str(req['model']).lower()
              and set(req) <= {'model','content','duration','ratio','resolution','generate_audio','safety_identifier'}
              and isinstance(req.get('content'),list) and req['content']
              and all(isinstance(p,dict) and set(p)=={'type','text'} and p['type']=='text'
              and isinstance(p['text'],str) and p['text'].strip() for p in req['content']),
              '标准适配器只核验已配置 Seedance 模型的纯文本单镜头请求')
    request = Request(ARK + task_id, headers={'Authorization':'Bearer ' + os.environ['ARK_API_KEY']})
    try:
        with build_opener(_NoRedirect()).open(request,timeout=12) as response:
            raw = response.read(131073)
        _required(len(raw) <= 131072, '方舟回执过大')
        result = json.loads(raw)
    except (HTTPError, URLError, OSError) as exc:
        raise ValueError('无法读取本账户的历史任务，请核对权限、任务 ID 与网络') from exc
    _required(result.get('status')=='succeeded' and result.get('id')==task_id and result.get('draft') is not True
              and (result.get('content') or {}).get('video_url'), '平台任务缺少可核验的正式视频或成功状态')
    raw_duration=result.get('duration')
    if isinstance(raw_duration,str) and re.fullmatch(r'[1-9]\d*',raw_duration):
        result['duration']=int(raw_duration)
    for k in ('model','ratio','resolution','duration','generate_audio'):
        _required(k in req and k in result and type(req[k]) is type(result[k]) and req[k]==result[k],
                  f'历史请求和平台回执的 {k} 无法一一对应')
    _required(type(req['duration']) is int and req['duration'] > 0 and type(req['generate_audio']) is bool,
              '请使用明确指定时长与声音策略的成功记录')
    observed = result.get('updated_at')
    _required(_finite(observed), '平台回执缺少完成时间')
    body = dict(schema=VERSION, issuer='volcengine-ark', family='seedance', status='succeeded',
                task_id=task_id, model_id=result['model'], archive_sha256=hashlib.sha256(canonical(archived_request)).hexdigest(),
                observed_at=observed,
                expires_at=observed + float(os.getenv('SEEDANCE_RECEIPT_MAX_AGE_DAYS','30')) * 86400,
                observed=dict(mode='text_to_video', duration_ms=req['duration'] * 1000,
                max_shots=1, references=[], ratio=req['ratio'], resolution=req['resolution'], native_audio=req['generate_audio']))
    if not _trusted_archive(archived_request,archive_path):
        return dict(status='partial',task_id=task_id,verified_fields={k:result[k] for k in
                    ('model','ratio','resolution','duration','generate_audio')},mode=None,
                    reason='方舟回执已核对。缺少受信服务端创建归档，输入模式尚未证实，档位未启用。')
    _persist(c, body, _signature(body,key))
    return dict(status='verified',model_id=result['model'],task_id=task_id,mode='text_to_video')


def models(c):
    groups = {}
    for raw, proof in c.execute('SELECT body,proof FROM seedance_capability_receipt ORDER BY model_id,task_id'):
        try:
            body = json.loads(raw)
            profile = _validate_receipt(body)
            if body['issuer'] == 'volcengine-ark':
                key = _ark_key()
            else:
                _required(body['issuer'] == os.getenv('SEEDANCE_ATTESTOR'), '来源失效')
                key = _secret()
            _required(hmac.compare_digest(_signature(body,key),proof), '验签失败')
        except (ValueError, TypeError, KeyError):
            continue
        mid = body['model_id']
        model = groups.setdefault(mid,dict(model_id=mid,label=mid,capabilities=[],verified_at=0,expires_at=None))
        model['verified_at'] = max(model['verified_at'],body['observed_at'])
        deadline = min(body['expires_at'], body['observed_at'] + float(os.getenv('SEEDANCE_RECEIPT_MAX_AGE_DAYS','30'))*86400)
        model['expires_at'] = min(model['expires_at'] or deadline,deadline)
        refs = profile['references']
        profile = dict(profile, multi_shot=profile['max_shots'] > 1, max_references=len(refs),
                       reference_types=sorted({r['type'] for r in refs}), first_frame=any(r['purpose']=='first_frame' for r in refs),
                       last_frame=any(r['purpose']=='last_frame' for r in refs),
                       evidence_id=body['task_id'], issuer=body['issuer'], verified_at=body['observed_at'],expires_at=deadline)
        model['capabilities'].append(profile)
    return list(groups.values())


def _kind(path):
    with path.open('rb') as f:
        first = f.read(32)
    if first.startswith((b'\x89PNG\r\n\x1a\n', b'\xff\xd8\xff')) or (first[:4]==b'RIFF' and first[8:12]==b'WEBP'):
        return 'image'
    if first[:4]==b'RIFF' and first[8:12]==b'WAVE' or first.startswith((b'ID3',b'fLaC')):
        return 'audio'
    if first[4:8]==b'ftyp' and first[8:12] in (b'M4A ', b'M4B '):
        return 'audio'
    if first[4:8]==b'ftyp' and first[8:12] in (b'isom',b'iso2',b'mp41',b'mp42',b'avc1',b'qt  ',b'M4V '):
        return 'video'
    raise ValueError('素材类型不可识别，请使用 PNG/JPEG/WebP、MP4/MOV、WAV/FLAC/MP3/M4A')


def _decode_media(path, kind):
    """Verify a decodable image or measure up to 30 seconds of actual decoded picture/sound."""
    binary=os.environ.get('INTEL_FFMPEG') or shutil.which('ffmpeg')
    if not binary and kind=='image' and shutil.which('sips'):
        with tempfile.TemporaryDirectory() as folder:
            output=Path(folder)/'decoded.bmp'
            try:
                subprocess.run(['sips','-Z','64','-s','format','bmp',str(path),'--out',str(output)],
                               timeout=10,check=True,capture_output=True)
                with output.open('rb') as stream:
                    _required(stream.read(2)==b'BM' and output.stat().st_size>54,'图片没有可解码的画面')
            except (OSError,subprocess.SubprocessError) as exc:
                raise ValueError('图片未能解码，请重新导出真实文件') from exc
            return None
    _required(binary,'请安装 FFmpeg 或通过 INTEL_FFMPEG 配置本地解码器以核对实际媒体')
    command=[binary,'-nostdin','-v','error','-xerror','-progress','pipe:1','-protocol_whitelist','file,pipe','-threads','1']
    if kind=='video':
        command+=['-f','mov']
    command+=['-i',str(path),'-map','0:a:0' if kind=='audio' else '0:v:0','-sn','-dn']
    if kind=='audio':
        command+=['-vn','-af','asetpts=PTS-STARTPTS','-t','30']
    elif kind=='video':
        command+=['-an','-vf','setpts=PTS-STARTPTS','-t','30']
    else:
        command+=['-an','-frames:v','1']
    output=['-f','null','-']
    if kind=='video':
        # Progress timestamps can identify the start of the final frame rather than its end.
        # Measure the decoded presentation times and frame durations before resetting timestamps.
        command[command.index('setpts=PTS-STARTPTS')]='trim=duration=30,showinfo=checksum=0,setpts=PTS-STARTPTS'
        command[command.index('error')]='info'
        command+=['-fps_mode','passthrough','-frames:v','10000','-threads','1']

    try:
        run=subprocess.run(command+output,capture_output=True,timeout=60,check=True)
    except (OSError,subprocess.SubprocessError) as exc:
        raise ValueError('媒体没有可解码的画面或声音，请提供完整原文件') from exc
    report=run.stdout.decode('ascii',errors='ignore')
    if kind!='audio':
        frames=re.findall(r'^frame=\s*([0-9]+)$',report,re.M)
        _required(frames and int(frames[-1])>0,'媒体没有可解码的画面')
    if kind=='image':
        return None
    if kind=='video':
        decoded=run.stderr.decode('utf-8',errors='replace')
        tb=re.search(r'config in time_base:\s*(\d+)/(\d+)',decoded)
        packets=re.findall(r'\bn:\s*\d+\s+pts:\s*(-?\d+)\s+pts_time:\S+\s+duration:\s*(\d+)',decoded)
        _required(tb and packets and int(tb[2])>0,'无法核验实录的解码帧时长')
        finish=max(int(pts)+int(dur) for pts,dur in packets)-min(int(pts) for pts,_ in packets)
        usable=finish*int(tb[1])*1000//int(tb[2])
        _required(usable>0,'实录无有效时长')
        return min(30000,usable)
    durations=re.findall(r'^out_time_us=([0-9]+)$',report,re.M)
    _required(durations and int(durations[-1])>=1000,'无法实测媒体可用时长')
    return min(30000,int(durations[-1])//1000)


def register_asset(c, source, uses, grant_source, expires=None):
    initialize(c)
    path = Path(source)
    _required(isinstance(grant_source,str) and 0 < len(grant_source.strip()) <= 500, '请登记可核查的素材授权来源')
    _required(re.fullmatch(r'[^\x00-\x1f/\\]{1,160}',path.name), '文件名无效')
    _required(expires is None or _finite(expires) and expires > time.time(), '授权有效期无效')
    db_path = next((row[2] for row in c.execute('PRAGMA database_list') if row[1]=='main'), '')
    _required(db_path,'素材入库需要使用持久化本地数据库')
    directory = Path(db_path).resolve().parent / 'seedance-assets'
    directory.mkdir(mode=0o700,exist_ok=True)
    with local_evidence(path,VIDEO_LIMIT) as (verified, sha):
        kind = _kind(verified)
        usable_duration = _decode_media(verified,kind)
        _required(isinstance(uses,list) and uses and all(isinstance(u,str) and kind in PURPOSES.get(u,set()) for u in uses),
                  '用途与文件类型不匹配')
        uses = sorted(set(uses))
        destination = directory / sha
        with tempfile.NamedTemporaryFile(dir=directory,delete=False) as dst:
            temp = Path(dst.name)
        try:
            shutil.copyfile(verified,temp)
            os.replace(temp,destination)
        finally:
            temp.unlink(missing_ok=True)
    identity = hashlib.sha256(canonical([sha,path.name,uses,grant_source,expires])).hexdigest()
    asset_id = 'asset-' + identity
    c.execute('''INSERT INTO seedance_asset(asset_id,filename,type,path,sha,uses,grant_source,expires,revoked,media_checked,usable_duration_ms)
              VALUES(?,?,?,?,?,?,?,?,0,1,?) ON CONFLICT(asset_id) DO UPDATE SET
              media_checked=1,usable_duration_ms=excluded.usable_duration_ms''',
              (asset_id,path.name,kind,str(destination),sha,pack(uses),grant_source.strip(),expires,usable_duration))
    return asset_id


def assets(c):
    return [dict(asset_id=aid,filename=name,type=kind,uses=json.loads(uses),expires_at=expiry,sha256=sha,usable_duration_ms=duration)
            for aid,name,kind,uses,expiry,sha,duration in c.execute(
            'SELECT asset_id,filename,type,uses,expires,sha,usable_duration_ms FROM seedance_asset WHERE revoked=0 AND media_checked=1 AND (expires IS NULL OR expires>?) ORDER BY filename,asset_id',(time.time(),))]


def asset_exists(c, asset_id):
    row = c.execute('SELECT path,sha FROM seedance_asset WHERE asset_id=? AND revoked=0 AND media_checked=1 AND (expires IS NULL OR expires>?)',
                    (asset_id,time.time())).fetchone()
    if not row:
        return False
    try:
        path = Path(row[0])
        if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= VIDEO_LIMIT:
            return False
        sha = hashlib.sha256()
        with path.open('rb') as src:
            for block in iter(lambda: src.read(1024*1024),b''):
                sha.update(block)
        return sha.hexdigest() == row[1]
    except OSError:
        return False


def main():
    p = argparse.ArgumentParser(description='服务端登记 Seedance 能力验证回执和已授权的本地制作素材')
    p.add_argument('--db',required=True)
    sub = p.add_subparsers(dest='command',required=True)
    att = sub.add_parser('import-receipt')
    att.add_argument('file')
    ark = sub.add_parser('verify-ark')
    ark.add_argument('task_id')
    ark.add_argument('archived_request')
    fil = sub.add_parser('register-asset')
    fil.add_argument('file')
    fil.add_argument('--use',action='append',required=True,choices=sorted(PURPOSES))
    fil.add_argument('--grant-source',required=True)
    fil.add_argument('--expires',help='带时区的 ISO 8601 授权到期时间')
    rev = sub.add_parser('revoke-asset')
    rev.add_argument('asset_id')
    sub.add_parser('status')
    args = p.parse_args()
    with sqlite3.connect(args.db) as c:
        initialize(c)
        if args.command=='import-receipt':
            import_attestation(c,json.loads(Path(args.file).read_text()))
        elif args.command=='verify-ark':
            path=Path(args.archived_request)
            _required(path.is_file() and path.stat().st_size<=1048576,'归档请求须为 1 MiB 以内的服务端记录')
            print(pack(verify_ark(c,args.task_id,json.loads(path.read_text()),archive_path=path)))
        elif args.command=='register-asset':
            expiry = datetime.fromisoformat(args.expires) if args.expires else None
            _required(expiry is None or expiry.tzinfo is not None,'请注明授权到期时间的时区')
            print(register_asset(c,args.file,args.use,args.grant_source,expiry.timestamp() if expiry else None))
        elif args.command=='revoke-asset':
            _required(c.execute('UPDATE seedance_asset SET revoked=1 WHERE asset_id=?',(args.asset_id,)).rowcount,'素材不存在')
        else:
            print(pack({'models':models(c),'assets':assets(c)}))


if __name__ == '__main__':
    try:
        main()
    except (ValueError,OSError,sqlite3.Error) as err:
        raise SystemExit(str(err))
