"""Local MCP stdio transport for DataXAPI's Streamable HTTP endpoint."""
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import BoundedSemaphore, Lock
from urllib import error, request

ENDPOINT = 'https://api.dataxapi.com/mcp'
MAX_BYTES = 8 * 1024 * 1024
CALL_POLICY = '按项目 AGENTS.md，付费 call 须先取得人工批准，并提供 max_price 和唯一 idempotency_key。同一请求重试沿用原键。'


class BridgeError(Exception):
    """A fixed, client-safe explanation. Never include a response body or credential."""


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _unpack(data):
    try:
        value = json.loads(data)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise BridgeError('MCP 消息 JSON 无效') from exc
    if not isinstance(value, dict) or value.get('jsonrpc') != '2.0':
        raise BridgeError('消息须符合 JSON-RPC 2.0')
    return value


def _events(response):
    fragments = []
    size = 0
    while True:
        line = response.readline(MAX_BYTES + 1)
        size += len(line)
        if size > MAX_BYTES:
            raise BridgeError('MCP 响应超过大小限制')
        value = line.rstrip(b'\r\n')
        if not value:
            payload = b'\n'.join(fragments)
            if payload.strip():
                yield _unpack(payload)
            fragments.clear()
            if not line:
                return
        elif value.startswith(b'data:'):
            data = value[5:]
            fragments.append(data[1:] if data.startswith(b' ') else data)


def _validate_paid_call(message):
    params = message.get('params')
    if not isinstance(params, dict) or message.get('method') != 'tools/call' or params.get('name') != 'call':
        return
    args = params.get('arguments')
    if not isinstance(args, dict):
        raise BridgeError(CALL_POLICY)
    price = args.get('max_price')
    key = args.get('idempotency_key')
    valid_price = isinstance(price, str) and re.fullmatch(r'[0-9]{1,7}(?:\.[0-9]{1,6})?', price)
    if not valid_price or not isinstance(key, str) or not re.fullmatch(r'[!-~]{1,255}', key):
        raise BridgeError(CALL_POLICY)


class Bridge:
    def __init__(self, key, opener=None):
        self.key = key
        self.open = opener or request.build_opener(NoRedirect()).open
        self.session = None
        self.version = None

    def forward(self, message):
        _validate_paid_call(message)
        initialize = message.get('method') == 'initialize'
        wants_reply = 'id' in message and 'method' in message
        headers = {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream'}
        if self.key:
            headers['Authorization'] = 'Bearer ' + self.key
        if not initialize:
            if self.session:
                headers['MCP-Session-Id'] = self.session
            if self.version:
                headers['MCP-Protocol-Version'] = self.version
        body = json.dumps(message, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()
        req = request.Request(ENDPOINT, data=body, headers=headers, method='POST')
        try:
            with self.open(req, timeout=75) as response:
                if not wants_reply:
                    return
                media = response.headers.get_content_type()
                if media == 'text/event-stream':
                    messages = _events(response)
                elif media == 'application/json':
                    raw = response.read(MAX_BYTES + 1)
                    if len(raw) > MAX_BYTES:
                        raise BridgeError('MCP 响应超过大小限制')
                    messages = [_unpack(raw)]
                else:
                    raise BridgeError('DataXAPI 未返回 JSON 或 SSE 数据')
                for reply in messages:
                    terminal = 'method' not in reply
                    if terminal and (reply.get('id') != message['id'] or ('error' in reply) == ('result' in reply)):
                        raise BridgeError('MCP 响应未匹配原请求')
                    if initialize and terminal and 'result' in reply:
                        result = reply['result']
                        version = result.get('protocolVersion') if isinstance(result, dict) else None
                        session = response.headers.get('MCP-Session-Id')
                        if not isinstance(version, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', version):
                            raise BridgeError('DataXAPI 返回的 MCP 协议版本无效')
                        if session and not re.fullmatch(r'[!-~]{1,4096}', session):
                            raise BridgeError('DataXAPI 返回的会话标识无效')
                        self.session, self.version = session, version
                        result['instructions'] = str(result.get('instructions') or '') + '\n' + CALL_POLICY
                    if self.key and self.key in json.dumps(reply, ensure_ascii=False):
                        raise BridgeError('已屏蔽包含凭证的异常上游响应')
                    yield reply
                    if terminal:
                        return
                raise BridgeError('MCP 响应未完成，请检查请求回执')
        except error.HTTPError as exc:
            exc.close()
            if exc.code == 404 and self.session:
                self.session, self.version = None, None
                raise BridgeError('DataXAPI 会话已过期，请重新初始化') from exc
            raise BridgeError(f'DataXAPI MCP 返回 HTTP {exc.code}') from exc
        except (OSError, ValueError) as exc:
            raise BridgeError('无法完成 DataXAPI MCP 请求，请核验连接与回执') from exc


def _failure(identifier, code, text):
    return {'jsonrpc': '2.0', 'id': identifier, 'error': {'code': code, 'message': text}}


def serve(bridge, source, sink):
    out_lock = Lock()
    slots = BoundedSemaphore(4)

    def emit(message):
        line = json.dumps(message, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode() + b'\n'
        with out_lock:
            sink.write(line)
            sink.flush()

    def handle(message):
        try:
            for reply in bridge.forward(message):
                emit(reply)
        except BridgeError as exc:
            if 'method' in message and 'id' in message:
                emit(_failure(message['id'], -32000, str(exc)))
        except Exception:
            if 'method' in message and 'id' in message:
                emit(_failure(message['id'], -32603, '本地 MCP 桥接无法处理该请求'))

    with ThreadPoolExecutor(max_workers=4) as pool:
        while True:
            line = source.readline(MAX_BYTES + 1)
            if not line:
                return
            if len(line) > MAX_BYTES:
                while line and not line.endswith(b'\n'):
                    line = source.readline(MAX_BYTES + 1)
                emit(_failure(None, -32600, 'MCP 请求超过大小限制'))
                continue
            try:
                message = _unpack(line)
            except BridgeError as exc:
                emit(_failure(None, -32700, str(exc)))
                continue
            if message.get('method') in ('initialize', 'notifications/initialized') or 'method' not in message:
                handle(message)
            else:
                slots.acquire()
                future = pool.submit(handle, message)
                future.add_done_callback(lambda _: slots.release())


def main():
    if __package__:
        from .dataxapi import DataXAPIError, api_key
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from intelligence.dataxapi import DataXAPIError, api_key
    try:
        key = api_key()
    except DataXAPIError:
        key = None  # Discovery and public catalog tools support an anonymous session.
    if key:
        os.environ['DATAXAPI_API_KEY'] = key
    serve(Bridge(key), sys.stdin.buffer, sys.stdout.buffer)


if __name__ == '__main__':
    try:
        main()
    except BrokenPipeError:
        pass
    except Exception:
        sys.stderr.write('本地 DataXAPI MCP 桥接未能启动或连接中断。\n')
        sys.exit(1)
