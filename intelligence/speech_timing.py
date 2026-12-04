"""Measure an actual local Mandarin read, or a PCM WAV recorded for the displayed line."""
import base64
import binascii
import hashlib
import io
import os
import subprocess
import tempfile
import threading
import wave
from pathlib import Path

MAX_FILE = 2 * 1024 * 1024
MAX_RECORDINGS = 5 * 1024 * 1024
_TTS_SLOT = threading.BoundedSemaphore(1)


def _read_wave(raw):
    if not raw or len(raw) > MAX_FILE:
        raise ValueError('每个镜头请提供不超过 2 MiB 的 PCM WAV 录音')
    try:
        with wave.open(io.BytesIO(raw), 'rb') as stream:
            rate, frames = stream.getframerate(), stream.getnframes()
            width, channels = stream.getsampwidth(), stream.getnchannels()
            if stream.getcomptype() != 'NONE' or channels not in (1, 2) or width not in (1, 2, 3, 4):
                raise ValueError('录音须使用单声道或双声道整数 PCM WAV')
            if not 8000 <= rate <= 192000 or not 0 < frames <= 60 * rate:
                raise ValueError('录音需要有效的采样率和时长，单镜头最多 60 秒')
            pcm = stream.readframes(frames)
    except (wave.Error, EOFError, OSError) as err:
        raise ValueError('未能读取 PCM WAV，请重新导出录音') from err
    if len(pcm) != frames * channels * width:
        raise ValueError('录音数据不完整，请重新上传')
    # Decode the high byte across all samples. Header-only, constant DC and digital silence
    # cannot serve as a spoken read. The reviewer checks what the speaker actually said.
    peaks = pcm[width-1::width]
    if width > 1:
        peaks = peaks.translate(_SIGNED_BYTES)
    if max(peaks) - min(peaks) < 2:
        raise ValueError('录音缺少有效声音，请重新试读')
    return (frames * 1000 + rate - 1) // rate, {
        'audio_sha256': hashlib.sha256(raw).hexdigest(), 'sample_rate': rate, 'frames': frames}


_SIGNED_BYTES = bytes(i ^ 128 for i in range(256))


def _synthesize(narration, target, voice, rate):
    if '[[' in narration or ']]' in narration or '\x00' in narration:
        raise ValueError('口播含语音控制标记，请改为可朗读的文字')
    try:
        result = subprocess.run(['/usr/bin/say', '-v', voice, '-r', str(rate), '--file-format=WAVE',
                                 '--data-format=LEI16@22050', '-o', str(target), '-f', '-'],
                                input=narration.encode(), stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=18, check=False)
        if result.returncode == 0 and target.is_file() and target.stat().st_size <= MAX_FILE:
            return target.read_bytes()
    except (OSError, subprocess.TimeoutExpired):
        pass
    raise ValueError('本机中文语音合成不可用，请上传对应镜头的真人试读 PCM WAV')


def measure(shots, recordings=None):
    """Never accept client-reported durations. A hash binds an observation to this exact line."""
    if not isinstance(shots, list) or not 1 <= len(shots) <= 30:
        raise ValueError('请选择含有效镜头的脚本')
    lines = {}
    for shot in shots:
        if not isinstance(shot, dict):
            raise ValueError('镜头无效')
        sid, line = shot.get('shot_id'), shot.get('narration')
        if not isinstance(sid, str) or not sid or sid in lines or not isinstance(line, str) or len(line) > 600:
            raise ValueError('镜头 ID 或口播内容无效')
        lines[sid] = line
    spoken = {sid: line for sid, line in lines.items() if line.strip()}
    uploads = {}
    if recordings is not None:
        if not isinstance(recordings, list) or len(recordings) != len(spoken):
            raise ValueError('请为每个有台词的镜头提供一份对应的试读录音')
        size = 0
        for record in recordings:
            if not isinstance(record, dict) or set(record) != {'shot_id', 'narration_sha256', 'audio_base64'}:
                raise ValueError('录音需要镜头 ID、原文摘要和 PCM WAV 文件')
            sid, encoded = record['shot_id'], record['audio_base64']
            if not isinstance(sid, str) or sid not in spoken or sid in uploads:
                raise ValueError('试读录音与当前镜头不匹配')
            if hashlib.sha256(spoken[sid].encode()).hexdigest() != record['narration_sha256']:
                raise ValueError('台词已变，请针对当前台词重新试读')
            if not isinstance(encoded, str) or len(encoded) > 4 * ((MAX_FILE + 2) // 3):
                raise ValueError('每个试读录音最多 2 MiB')
            try:
                uploads[sid] = base64.b64decode(encoded, validate=True)
            except (ValueError, binascii.Error) as err:
                raise ValueError('试读录音编码无效') from err
            size += len(uploads[sid])
            if size > MAX_RECORDINGS:
                raise ValueError('同一脚本试读录音合计最多 5 MiB')
    if not spoken:
        return []
    local = recordings is None
    if local:
        voice = os.environ.get('INTEL_SCRIPT_VOICE', 'Tingting')
        try:
            rate = int(os.environ.get('INTEL_SCRIPT_SPEECH_RATE', '165'))
        except ValueError as err:
            raise ValueError('本机语速配置无效') from err
        if not voice or len(voice) > 100 or not 80 <= rate <= 240:
            raise ValueError('本机语音或语速配置无效，语速范围为 80 至 240')
        if not _TTS_SLOT.acquire(blocking=False):
            raise ValueError('本机正在测量其他脚本，请稍后再试')
    result = []
    try:
        with tempfile.TemporaryDirectory(prefix='edu-spoken-') as folder:
            for i, (sid, line) in enumerate(spoken.items()):
                raw = _synthesize(line, Path(folder) / f'{i}.wav', voice, rate) if local else uploads[sid]
                duration, evidence = _read_wave(raw)
                if local:
                    evidence.update(voice=voice, rate=rate)
                result.append({'shot_id': sid, 'narration_sha256': hashlib.sha256(line.encode()).hexdigest(),
                               'duration_ms': duration, 'method': 'local_tts' if local else 'human_recording',
                               'evidence': evidence})
    finally:
        if local:
            _TTS_SLOT.release()
    return result
