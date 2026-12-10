"""Explicit live smoke test: temporary auth, real media download, no model or DB."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from intelligence import yyl_teardown as teardown


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--folder', required=True)
    args = parser.parse_args()
    root = Path(args.folder).resolve()
    if not str(root).startswith(('/tmp/', '/private/tmp/')):
        raise ValueError('必须使用 /tmp 隔离目录')
    root.mkdir(parents=True, exist_ok=True)
    calls, media = [], {}
    original = teardown._curl_request

    def request(url, output, **kwargs):
        began = time.monotonic()
        status = original(url, output, **kwargs)
        calls.append(dict(operation='api' if '/api/v1/' in url else 'media',
                          endpoint=url.split('/api/v1/', 1)[1].split('?')[0] if '/api/v1/' in url else 'video',
                          status=status, bytes=output.stat().st_size, elapsed_sec=round(time.monotonic()-began, 2)))
        return status

    def inspect(path, data, root, transcriber):
        duration, has_audio = teardown.reference_file.probe(path, 1800)
        media.update(bytes=path.stat().st_size, sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                     duration_seconds=duration, has_audio=has_audio)
        return dict(duration_seconds=duration)

    identified = teardown.identify_url('https://www.douyin.com/video/7702421397875789082')
    with patch.object(teardown, '_curl_request', side_effect=request), patch.object(teardown, '_video_source', side_effect=inspect):
        result = teardown._dtk_v5_fetch(identified, root)
    report = dict(passed=bool(result and media), url=identified['url'], metadata_summary=result.get('metadata_summary'),
                  manifest=result.get('manifest_text'), requests=calls, media=media,
                  scope='真实 v5 元数据、完整视频下载与 ffprobe；未运行 Whisper/Codex，未访问正式库')
    (root / 'live-v5-report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not report['passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
