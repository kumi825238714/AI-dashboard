import io
import json
import unittest
from email.message import Message
from urllib.error import HTTPError

from intelligence import mcp_bridge as mcp


def rpc(method, identifier=None, **params):
    value = {'jsonrpc': '2.0', 'method': method, 'params': params}
    if identifier is not None:
        value['id'] = identifier
    return value


class Response(io.BytesIO):
    def __init__(self, payload, media='application/json', session=None):
        super().__init__(payload if isinstance(payload, bytes) else json.dumps(payload).encode())
        self.headers = Message()
        self.headers['Content-Type'] = media
        if session:
            self.headers['Mcp-Session-Id'] = session


class BridgeTests(unittest.TestCase):
    def test_negotiate_and_forward_same_session_and_notification(self):
        requests = []
        def open_request(req, timeout):
            requests.append((req.full_url, {k.lower(): v for k, v in req.header_items()}))
            if len(requests) == 1:
                return Response({'jsonrpc': '2.0', 'id': 1, 'result': {'protocolVersion': '2025-11-25'}}, session='abc')
            if len(requests) == 2:
                return Response(b'', 'text/plain')
            return Response({'jsonrpc': '2.0', 'id': 2, 'result': {'tools': []}})
        bridge = mcp.Bridge('fixture_token', open_request)
        initialize = list(bridge.forward(rpc('initialize', 1)))
        self.assertIn('人工批准', initialize[0]['result']['instructions'])
        self.assertEqual(list(bridge.forward(rpc('notifications/initialized'))), [])
        self.assertEqual(list(bridge.forward(rpc('tools/list', 2)))[0]['result']['tools'], [])
        for url, headers in requests:
            self.assertEqual(url, 'https://api.dataxapi.com/mcp')
            self.assertEqual(headers['authorization'], 'Bearer fixture_token')
        self.assertNotIn('mcp-session-id', requests[0][1])
        self.assertEqual(requests[-1][1]['mcp-session-id'], 'abc')
        self.assertEqual(requests[-1][1]['mcp-protocol-version'], '2025-11-25')

    def test_sse_multiline_and_empty_priming_event(self):
        data = b'id: event-1\ndata:\n\n: keepalive\n\ndata: {"jsonrpc":"2.0",\ndata: "method":"notifications/progress"}\n\ndata:{"jsonrpc":"2.0","id":2,"result":{}}\n\n'
        bridge = mcp.Bridge(None, lambda req, timeout: Response(data, 'text/event-stream'))
        messages = list(bridge.forward(rpc('tools/list', 2)))
        self.assertEqual(messages[0]['method'], 'notifications/progress')
        self.assertEqual(messages[1]['result'], {})

    def test_paid_call_requires_cap_and_idempotency(self):
        invoked = []
        def open_request(req, timeout):
            invoked.append(json.loads(req.data))
            return Response({'jsonrpc': '2.0', 'id': 3, 'result': {}})
        bridge = mcp.Bridge(None, open_request)
        for args in ({}, {'max_price': '0.01'}, {'max_price': 'NaN', 'idempotency_key': 'test-3'},
                     {'max_price': 1, 'idempotency_key': 'test\n'}):
            with self.assertRaises(mcp.BridgeError):
                list(bridge.forward(rpc('tools/call', 3, name='call', arguments=args)))
        self.assertFalse(invoked)
        args = {'idempotency_key': 'test-3', 'max_price': '0.00'}
        list(bridge.forward(rpc('tools/call', 3, name='call', arguments=args)))
        self.assertEqual(invoked[0]['params']['arguments'], args)

    def test_error_body_redirect_and_key_do_not_leak(self):
        def bad(req, timeout):
            raise HTTPError(req.full_url, 403, 'sensitive source body', {}, io.BytesIO(b'private value'))
        with self.assertRaisesRegex(mcp.BridgeError, '^DataXAPI MCP 返回 HTTP 403$'):
            list(mcp.Bridge(None, bad).forward(rpc('tools/list', 1)))
        bridge = mcp.Bridge('secret-value', lambda req, timeout: Response({'jsonrpc': '2.0', 'id': 1, 'result': 'secret-value'}))
        with self.assertRaisesRegex(mcp.BridgeError, '已屏蔽'):
            list(bridge.forward(rpc('tools/list', 1)))
        self.assertIsNone(mcp.NoRedirect().redirect_request(None, None, 302, '', {}, 'https://unrelated.test'))

    def test_stdio_emits_only_json_lines_and_never_retries(self):
        count = []
        def open_request(req, timeout):
            count.append(True)
            return Response(b'data: {"jsonrpc":"2.0","id":999,"result":{}}\n\n', 'text/event-stream')
        request = json.dumps(rpc('tools/list', 7)).encode() + b'\n'
        output = io.BytesIO()
        mcp.serve(mcp.Bridge(None, open_request), io.BytesIO(b'invalid json\n' + request), output)
        replies = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual([r['id'] for r in replies], [None, 7])
        self.assertEqual(len(count), 1)
