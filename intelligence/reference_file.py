"""Transient local MP4 decoding; reuse the approved watch/vision accounting path."""
import base64
import hashlib
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading

from . import jobs, materials, reference_analysis, reference_listen, reference_vision, reference_watch
from .store import stamp

LOCK = threading.Lock()


def _run(args, timeout=60, on_progress=None):
    command=[materials.ffmpeg(), '-nostdin', '-hide_banner', '-protocol_whitelist', 'file,pipe', '-threads', '1']
    try:
        if on_progress is None:
            return subprocess.run([*command,*args], stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
        command += ['-progress','pipe:2','-stats_period','1.2',*args]
        with subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as proc:
            def ticks():
                values={}
                for line in iter(proc.stderr.readline,b''):
                    key,_,value=line.decode('ascii',errors='ignore').strip().partition('=')
                    values[key]=value
                    if key=='progress':
                        try:on_progress(float(values.get('out_time_us',0))/1e6,int(values.get('frame',0)))
                        except (ValueError,TypeError):pass
                        values={}
            reader=threading.Thread(target=ticks,daemon=True)
            timer=threading.Timer(timeout,proc.kill);timer.daemon=True
            reader.start();timer.start()
            try:
                chunks=[];size=0
                for chunk in iter(lambda:proc.stdout.read(1024*1024),b''):
                    size+=len(chunk)
                    if size>256*1024*1024:
                        proc.kill()
                        raise ValueError('原件抽帧超出临时内存上限')
                    chunks.append(chunk)
                proc.wait();reader.join(timeout=5)
                return subprocess.CompletedProcess(command,proc.returncode,b''.join(chunks),b'')
            finally:
                timer.cancel()
                if proc.poll() is None:proc.kill()
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError('本机视频未能在时限内解码，请核对原件与 FFmpeg') from exc


def probe(source, maximum):
    result = _run(['-f','mov','-i',str(source)], timeout=15)
    text = result.stderr.decode('utf-8',errors='replace')
    match = re.search(r'Duration: (\d+):(\d+):(\d+(?:\.\d+)?)',text)
    if not match or not re.search(r'Stream .*Video:',text):
        raise ValueError('原件没有可验证的视频画面或时长')
    h,m,s = map(float,match.groups())
    duration = round(h*3600+m*60+s,3)
    if not 0 < duration <= maximum:
        raise ValueError(f'视频时长须大于零且不超过 {maximum} 秒')
    return duration, bool(re.search(r'Stream .*Audio:',text))


def _jpegs(result):
    if result.returncode or len(result.stdout)>256*1024*1024:
        raise ValueError('原件画面解码失败或超出临时内存上限')
    # JPEG image2pipe contains complete baseline files, never arbitrary raw pixels.
    frames = re.findall(b'\xff\xd8.*?\xff\xd9',result.stdout,re.S)
    if not frames or b''.join(frames)!=result.stdout:
        raise ValueError('未取得完整的 JPEG 帧序列')
    return [base64.b64encode(frame).decode('ascii') for frame in frames]


def frames(source, duration, on_progress=None):
    scale = "scale=w='min(512,iw)':h='min(512,ih)':force_original_aspect_ratio=decrease"
    output = ['-map','0:v:0','-an','-sn','-dn','-filter_threads','1','-c:v','mjpeg',
              '-q:v','4','-pix_fmt','yuvj420p','-flags:v','+bitexact','-f','image2pipe','pipe:1']
    # A quarter-step decode also covers the final partial second, including low-fps
    # media with no source frame after a seek near EOF. Keep half-step opening frames.
    rate = max(4 / reference_watch.STEP, 2 / duration)
    step=reference_vision.sampling_step(duration)
    keep=lambda i,n: (i/rate<=3 and i%2==0) or i%(4*step)==0 or i==n-1
    def tick(seconds,n):
        if on_progress:
            on_progress(dict(type='progress',operation='decode',current_sec=max(0,min(duration,seconds)),duration=duration,
                             frames=sum(keep(i,n) for i in range(min(n,math.ceil(duration*rate))))))
    result = _run(['-v','error','-f','mov','-i',str(source),'-vf',f'setpts=PTS-STARTPTS,fps={rate}:start_time=0:round=up,{scale}',
                   '-frames:v',str(math.ceil(duration*rate)),*output],timeout=max(60,min(180,duration/3)),on_progress=tick if on_progress else None)
    images = _jpegs(result)
    sampled = [dict(at=round(i/rate,3),jpeg=jpeg) for i,jpeg in enumerate(images)
               if i/rate<duration and keep(i,len(images))]
    reference_vision.estimate_calls(duration,sampled,step=step)
    return sampled


def start(store, data, *, transport=None):
    data=dict(data)
    background=data.pop('async_mode',False)
    if type(background) is not bool:
        raise ValueError('异步拆解选项必须为布尔值')
    keys = {'content_id','snapshot_id','provider','authorized','approve_calls','extension','file','same_edition'}
    if set(data)!=keys or data['same_edition'] is not True or data['extension'] not in ('mp4','mov','m4v'):
        raise ValueError('请确认 MP4/MOV/M4V 原件为当前作品同一版本')
    approval = {k:data[k] for k in keys-{'extension','file','same_edition'}}
    if (data['authorized'] is not True or type(data['snapshot_id']) is not int or not isinstance(data['content_id'],str)
            or data['provider'] not in ('codex','kimi','deepseek') or type(data['approve_calls']) is not int):
        raise ValueError('请确认作品、版本与模型调用授权')
    raw = reference_listen._file(data)
    with store.connect() as c:
        source,_ = reference_analysis._load(c,data['content_id'])
        if source['snapshot_id']!=data['snapshot_id']:
            raise ValueError('视频快照已更新，请重新核对版本')
        policy = reference_watch.limits(c,data['provider'])
    # Keep format/duration errors synchronous, even when the expensive work is asynchronous.
    with tempfile.TemporaryDirectory(prefix='edu-reference-probe-') as folder:
        original=Path(folder)/('original.'+data['extension']);original.write_bytes(raw)
        duration,audio=probe(original,policy['max_seconds'])
    expected=source['body'].get('duration_seconds')
    if type(expected) in (int,float) and expected>0 and abs(expected-duration)>1.5:
        raise ValueError('原件时长和作品快照不一致，请核实同一版本')
    def decode(*args, on_progress=None, **kwargs):
        if not LOCK.acquire(blocking=False):
            raise jobs.Blocked('本机正在处理视频原件，请稍后再试')
        try:
            with tempfile.TemporaryDirectory(prefix='edu-reference-file-') as folder:
                original=Path(folder)/('original.'+data['extension']);original.write_bytes(raw)
                if on_progress:on_progress(dict(type='progress',operation='decode',current_sec=0,duration=duration,frames=0))
                page = dict(state='success',duration=duration,frames=frames(original,duration,on_progress=on_progress),annotations={})
                if audio and Path('/usr/bin/swift').is_file():
                    if on_progress:on_progress(dict(type='progress',operation='listen',current_sec=duration,duration=duration,frames=len(page['frames'])))
                    threshold = float(os.environ.get('INTEL_SOUND_CONFIDENCE','.65'))
                    if not .5<=threshold<=1:
                        raise jobs.Blocked('声音分类置信度阈值须为 0.5 至 1')
                    try:
                        with reference_listen.LOCK:
                            heard = reference_listen._run(original,duration,.35,Path(folder)/'swift-cache')
                        page['local_sound'] = dict(reference_listen.summarize(heard,duration,.35,threshold),analyzed_at=stamp())
                        page['sound_identity'] = dict(digest=hashlib.sha256(raw).hexdigest(),version=reference_listen.VERSION,threshold=threshold)
                    except ValueError:
                        page['local_sound_notice'] = '本机听音未取得完整证据；画面拆解继续，可在报告中另行核验声音。'
                elif not audio:
                    page['local_sound_notice'] = '原件无音轨，未执行本机听音。'
                else:
                    page['local_sound_notice'] = '本机 Swift 不可用，未执行本机听音。'
                return page
        finally:
            LOCK.release()
    return reference_watch.start(store,approval,send=decode,transport=transport,background=background,local_file=True)
