"""Expose an existing loopback preview over LAN HTTP and HTTPS without loading models."""
from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
import ssl


HEADER_LIMIT = 64 * 1024


def _has_header_token(headers: list[bytes], name: bytes, token: bytes) -> bool:
    for line in headers:
        field, _, value = line.lower().partition(b':')
        if field == name and token in (item.strip() for item in value.split(b',')):
            return True
    return False


def forwarded_header(header: bytes, *, secure: bool) -> bytes:
    """Keep Host/Origin intact so Uvicorn can enforce WebSocket same-origin policy."""
    request_line, *headers = header.removesuffix(b'\r\n\r\n').split(b'\r\n')
    websocket = (_has_header_token(headers, b'connection', b'upgrade')
                 and _has_header_token(headers, b'upgrade', b'websocket'))
    removed = (b'x-forwarded-proto:',)
    if not websocket:
        removed += (b'connection:', b'keep-alive:')
    headers = [line for line in headers if not line.lower().startswith(removed)]
    if not websocket:
        # Only the first request on a connection gets its forwarding header rewritten.
        headers.append(b'Connection: close')
    headers.append(b'X-Forwarded-Proto: ' + (b'https' if secure else b'http'))
    return b'\r\n'.join([request_line, *headers]) + b'\r\n\r\n'


async def _pump(reader, writer, *, half_close=False):
    while data := await reader.read(65536):
        writer.write(data)
        await writer.drain()
    if half_close:
        writer.write_eof()


async def handle(reader, writer, *, secure, upstream_host, upstream_port):
    upstream_writer = None
    try:
        header = await asyncio.wait_for(reader.readuntil(b'\r\n\r\n'), 10)
        if len(header) > HEADER_LIMIT:
            return
        upstream_reader, upstream_writer = await asyncio.open_connection(upstream_host, upstream_port)
        upstream_writer.write(forwarded_header(header, secure=secure))
        await upstream_writer.drain()
        upload = asyncio.create_task(_pump(reader, upstream_writer, half_close=True))
        download = asyncio.create_task(_pump(upstream_reader, writer))
        try:
            done, _ = await asyncio.wait((upload, download), return_when=asyncio.FIRST_COMPLETED)
            if upload in done:
                # A normal upload EOF still allows an upstream response.
                await upload
            await download
        finally:
            upload.cancel()
            download.cancel()
            await asyncio.gather(upload, download, return_exceptions=True)
    except (OSError, TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
        pass
    finally:
        writer.close()
        if upstream_writer is not None:
            upstream_writer.close()


async def serve(*, host, http_port, https_port, upstream_host, upstream_port, certfile, keyfile):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certfile, keyfile)
    http = await asyncio.start_server(
        lambda r, w: handle(r, w, secure=False, upstream_host=upstream_host, upstream_port=upstream_port),
        host, http_port, limit=HEADER_LIMIT)
    async with http:
        https = await asyncio.start_server(
            lambda r, w: handle(r, w, secure=True, upstream_host=upstream_host, upstream_port=upstream_port),
            host, https_port, ssl=context, limit=HEADER_LIMIT)
        async with https:
            print(f'HTTP http://{host}:{http_port}/ | HTTPS https://{host}:{https_port}/ '
                  f'-> {upstream_host}:{upstream_port}', flush=True)
            await asyncio.gather(http.serve_forever(), https.serve_forever())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', default='127.0.0.1', help='LAN IP to bind (default: loopback)')
    parser.add_argument('--http-port', type=int, default=8880)
    parser.add_argument('--https-port', type=int, default=8881)
    parser.add_argument('--upstream-host', default='127.0.0.1')
    parser.add_argument('--upstream-port', type=int, default=8878)
    parser.add_argument('--ssl-certfile', required=True, type=Path)
    parser.add_argument('--ssl-keyfile', required=True, type=Path)
    args = parser.parse_args(argv)
    if any(not 1 <= port <= 65535 for port in (args.http_port, args.https_port, args.upstream_port)):
        parser.error('ports must be between 1 and 65535')
    if args.http_port == args.https_port:
        parser.error('HTTP and HTTPS ports must differ')
    for path in (args.ssl_certfile, args.ssl_keyfile):
        if not path.is_file():
            parser.error(f'TLS file does not exist: {path}')
    try:
        asyncio.run(serve(host=args.host, http_port=args.http_port, https_port=args.https_port,
                          upstream_host=args.upstream_host, upstream_port=args.upstream_port,
                          certfile=args.ssl_certfile, keyfile=args.ssl_keyfile))
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
