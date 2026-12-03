"""The LAN entrypoint must preserve streaming bytes and same-origin host identity."""
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
import subprocess
import sys


@asynccontextmanager
async def _proxy_connection(upstream, *, secure=False):
    from scripts.runtime.lan_proxy import handle

    async with await asyncio.start_server(upstream, '127.0.0.1', 0) as backend:
        async with await asyncio.start_server(
            lambda reader, writer: handle(
                reader, writer, secure=secure, upstream_host='127.0.0.1',
                upstream_port=backend.sockets[0].getsockname()[1]),
            '127.0.0.1', 0,
        ) as proxy:
            reader, writer = await asyncio.open_connection('127.0.0.1', proxy.sockets[0].getsockname()[1])
            try:
                yield reader, writer
            finally:
                writer.close()
                await writer.wait_closed()


def test_forwarded_scheme_is_owned_by_proxy_without_changing_origin():
    from scripts.runtime.lan_proxy import forwarded_header
    raw = (b'GET /v3/realtime HTTP/1.1\r\nHost: lan:8881\r\n'
           b'Origin: https://lan:8881\r\nX-Forwarded-Proto: http\r\n'
           b'Upgrade: websocket\r\nConnection: Upgrade\r\n\r\n')
    result = forwarded_header(raw, secure=True)
    assert result.count(b'X-Forwarded-Proto:') == 1
    assert result.endswith(b'X-Forwarded-Proto: https\r\n\r\n')
    assert b'Host: lan:8881\r\nOrigin: https://lan:8881\r\n' in result
    assert b'Upgrade: websocket\r\nConnection: Upgrade\r\n' in result


def test_secure_http_relay_closes_after_the_first_response():
    async def run():
        headers = []

        async def upstream(reader, writer):
            try:
                while not reader.at_eof():
                    request = await reader.readuntil(b'\r\n\r\n')
                    headers.append(request)
                    close = b'\r\nconnection: close\r\n' in request.lower()
                    connection = b'close' if close else b'keep-alive'
                    writer.write(b'HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: ' + connection + b'\r\n\r\n')
                    await writer.drain()
                    if close:
                        break
            except asyncio.IncompleteReadError:
                pass
            finally:
                writer.close()
                await writer.wait_closed()

        async with _proxy_connection(upstream, secure=True) as (reader, writer):
            writer.write(b'GET /first HTTP/1.1\r\nHost: lan:8881\r\n'
                         b'cOnNeCtIoN: keep-alive\r\nKEEP-ALIVE: timeout=5\r\n\r\n'
                         b'GET /second HTTP/1.1\r\nHost: lan:8881\r\n\r\n')
            await writer.drain()
            first = await asyncio.wait_for(reader.readuntil(b'\r\n\r\n'), 3)
            assert first.startswith(b'HTTP/1.1 200 OK\r\n')
            assert await asyncio.wait_for(reader.read(1), 3) == b''

        assert len(headers) == 1
        assert headers[0].startswith(b'GET /first HTTP/1.1\r\n')
        assert b'\r\nX-Forwarded-Proto: https\r\n' in headers[0]
        assert headers[0].lower().count(b'\r\nconnection:') == 1
        assert b'\r\nconnection: close\r\n' in headers[0].lower()
        assert b'\r\nkeep-alive:' not in headers[0].lower()

    asyncio.run(run())


def test_websocket_upgrade_keeps_the_bidirectional_stream():
    async def run():
        headers = []
        client_frame = b'\x81\x81\x00\x00\x00\x00A'
        server_frame = b'\x81\x01B'
        handshake = (b'HTTP/1.1 101 Switching Protocols\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n'
                     b'Sec-WebSocket-Accept: s3pPLMBiTxaQ9kYGzzhZRbK+xOo=\r\n\r\n')

        async def upstream(reader, writer):
            try:
                headers.append(await reader.readuntil(b'\r\n\r\n'))
                writer.write(handshake)
                await writer.drain()
                if await reader.readexactly(len(client_frame)) == client_frame:
                    writer.write(server_frame)
                    await writer.drain()
            finally:
                writer.close()
                await writer.wait_closed()

        async with _proxy_connection(upstream, secure=True) as (reader, writer):
            writer.write(b'GET /v3/realtime HTTP/1.1\r\nHost: lan:8881\r\n'
                         b'Origin: https://lan:8881\r\nConnection: keep-alive, UpGrAdE\r\nUpgrade: WebSocket\r\n'
                         b'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n\r\n')
            await writer.drain()
            assert await asyncio.wait_for(reader.readuntil(b'\r\n\r\n'), 3) == handshake
            writer.write(client_frame)
            await writer.drain()
            assert await asyncio.wait_for(reader.readexactly(len(server_frame)), 3) == server_frame

        assert b'Connection: keep-alive, UpGrAdE\r\nUpgrade: WebSocket\r\n' in headers[0]
        assert b'X-Forwarded-Proto: https\r\n' in headers[0]

    asyncio.run(run())


def test_relay_delivers_response_after_client_half_closes_upload():
    async def run():
        uploaded = []
        reply = b'HTTP/1.1 200 OK\r\nContent-Length: 3\r\nConnection: close\r\n\r\nOK!'

        async def upstream(reader, writer):
            try:
                await reader.readuntil(b'\r\n\r\n')
                uploaded.append(await reader.read())
                # Respond only after the request stream reaches EOF upstream.
                writer.write(reply)
                await writer.drain()
            finally:
                writer.close()
                await writer.wait_closed()

        async with _proxy_connection(upstream) as (reader, writer):
            writer.write(b'POST /upload HTTP/1.1\r\nHost: lan:8880\r\nContent-Length: 3\r\n\r\n\x00\xff\x01')
            await writer.drain()
            writer.write_eof()
            assert await asyncio.wait_for(reader.read(), 3) == reply

        assert uploaded == [b'\x00\xff\x01']

    asyncio.run(run())


def test_relay_keeps_http_upload_and_response_bytes():
    from scripts.runtime.lan_proxy import handle

    async def run():
        seen = []
        payload = b'\x00\xff\x01' * 30000

        async def upstream(reader, writer):
            seen.append(await reader.readuntil(b'\r\n\r\n'))
            seen.append(await reader.readexactly(len(payload)))
            writer.write(b'HTTP/1.1 200 OK\r\nContent-Length: 3\r\nConnection: close\r\n\r\nOK!')
            await writer.drain()
            writer.close()

        backend = await asyncio.start_server(upstream, '127.0.0.1', 0)
        backend_port = backend.sockets[0].getsockname()[1]
        proxy = await asyncio.start_server(
            lambda r, w: handle(r, w, secure=False, upstream_host='127.0.0.1', upstream_port=backend_port),
            '127.0.0.1', 0)
        try:
            reader, writer = await asyncio.open_connection('127.0.0.1', proxy.sockets[0].getsockname()[1])
            writer.write(b'POST /local/libras-live/windows HTTP/1.1\r\nHost: lan:8880\r\nContent-Length: '
                         + str(len(payload)).encode() + b'\r\n\r\n' + payload)
            await writer.drain()
            reply = await asyncio.wait_for(reader.read(), 3)
            writer.close()
            await writer.wait_closed()
            assert reply.endswith(b'\r\n\r\nOK!')
            assert b'Host: lan:8880\r\n' in seen[0]
            assert b'X-Forwarded-Proto: http\r\n' in seen[0]
            assert seen[1] == payload
        finally:
            proxy.close()
            backend.close()
            await proxy.wait_closed()
            await backend.wait_closed()

    asyncio.run(run())


def test_lan_proxy_help_works_outside_checkout(tmp_path):
    script = Path(__file__).resolve().parents[1] / 'scripts/runtime/lan_proxy.py'
    result = subprocess.run([sys.executable, str(script), '--help'], cwd=tmp_path,
                            text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    assert '--upstream-port' in result.stdout
    assert '--ssl-certfile' in result.stdout
