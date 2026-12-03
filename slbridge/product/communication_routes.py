"""Product page and a bounded raw-video bridge; no model imports here."""
from pathlib import Path
import asyncio
import os
import tempfile

import httpx
from fastapi import HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from starlette.requests import ClientDisconnect

from slbridge.communication_messages import message as ui_message
from slbridge.product.communication import RecognitionBusy, RecognitionContractChanged, RecognitionUnavailable, VideoInputError
from slbridge.web import COMMUNICATION_WEB

_WEB = COMMUNICATION_WEB
_STATIC = {'index.html', 'assist.html', 'meeting.html', 'app.js', 'product.css', 'conversation.mjs', 'recognition-controller.mjs', 'request-id.mjs', 'capture.mjs',
           'meeting-app.js', 'meeting.css', 'selection.mjs', 'screen-capture.mjs', 'caption-session.mjs',
           'realtime.html', 'realtime.css', 'realtime-app.mjs', 'realtime-client.mjs', 'realtime-capture.mjs', 'video-frame-observer.mjs', 'realtime-demo.mjs',
           'conversation-transfer.mjs', 'i18n.mjs', 'embed.mjs', 'shell.html', 'shell.js',
           'llm-settings.html', 'llm-settings.css', 'llm-settings.mjs',
           'review.html', 'review.css', 'review-app.mjs'}


def _ui_text(request: Request, code: str) -> str:
    return ui_message(code, request.headers.get('accept-language'))


def mount_communication_routes(app, gateway, *, demo_catalog=None, learning_demo_html=None):
    from slbridge.product.communication_demos import mount_demo_routes
    mount_demo_routes(app,demo_catalog)
    from slbridge.product.communication_live import mount_live_bridge
    mount_live_bridge(app, gateway)
    learning_page = learning_demo_html or os.environ.get('SLBRIDGE_LEARNING_DEMO_HTML')
    if learning_page:
        prototype = Path(learning_page).resolve()
        mediapipe = prototype.parent / 'vendor/mediapipe'
        if mediapipe.is_dir():
            from fastapi.staticfiles import StaticFiles

            app.mount('/learning-demo/vendor/mediapipe', StaticFiles(directory=mediapipe),
                      name='learning-demo-mediapipe')

        @app.get('/learning-demo/', include_in_schema=False)
        def learning_demo():
            if not prototype.is_file():
                raise HTTPException(404, 'SignBridge learning prototype is missing')
            return FileResponse(prototype, media_type='text/html',
                                headers={'Cache-Control': 'no-cache', 'X-Content-Type-Options': 'nosniff'})

    @app.get('/communicate/')
    @app.get('/communicate/{name}')
    def page(name: str = 'shell.html'):
        if name not in _STATIC or not (_WEB/name).is_file():
            raise HTTPException(404, 'Unknown product resource')
        return FileResponse(_WEB/name, headers={'Cache-Control': 'no-cache', 'X-Content-Type-Options': 'nosniff'})

    @app.api_route('/v1/config/llm', methods=['GET','PUT'])
    async def llm_config(request: Request):
        if gateway is None or not getattr(gateway,'base_url',None):
            if request.method == 'GET':
                return {'configured': False, 'reason': 'recognition_not_configured', 'restart_required': False}
            raise HTTPException(503, _ui_text(request, 'recognition_not_configured'))
        headers = {}
        if request.headers.get('content-type'):
            headers['Content-Type'] = request.headers['content-type']
        token = getattr(gateway,'token',None)
        if token:
            headers['Authorization'] = 'Bearer '+token
        try:
            async with httpx.AsyncClient(base_url=gateway.base_url, timeout=10, trust_env=False) as client:
                upstream = await client.request(request.method, '/v1/config/llm',
                                                content=await request.body() or None, headers=headers)
        except httpx.HTTPError as error:
            raise HTTPException(503, _ui_text(request, 'recognition_unavailable')) from error
        return Response(content=upstream.content, status_code=upstream.status_code,
                        media_type=upstream.headers.get('content-type','application/json').split(';')[0])

    @app.get('/v1/communication/recognition')
    async def recognition_status():
        if gateway is None:
            return {'enabled': False, 'ready': False, 'languages': [], 'reason': 'not_configured'}
        try:
            return await gateway.status()
        except RecognitionUnavailable:
            return {'enabled': True, 'ready': False, 'languages': [], 'reason': 'unavailable'}

    @app.post('/v1/communication/recognitions')
    async def recognize(request: Request, sign_language: str = Query(pattern='^(csl|libras)$'),
                        request_id: str = Query(min_length=1, max_length=128, pattern=r'^[A-Za-z0-9][A-Za-z0-9_.:-]*$'),
                        filename: str = Query(min_length=1, max_length=200)):
        if gateway is None:
            raise HTTPException(503, _ui_text(request, 'recognition_not_configured_text'))
        suffix = Path(filename).suffix.lower()
        if suffix not in gateway.extensions or any(c in filename for c in '/\\\r\n\x00'):
            raise HTTPException(422, _ui_text(request, 'invalid_video_type'))
        if gateway.lock.locked():
            raise HTTPException(429, _ui_text(request, 'recognition_busy'))
        async with gateway.lock:
            try:
                content_length = request.headers.get('content-length')
                try:
                    declared_size = int(content_length) if content_length is not None else None
                except ValueError as exc:
                    raise HTTPException(400, _ui_text(request, 'invalid_content_length')) from exc
                if declared_size is not None and declared_size > gateway.max_upload_bytes:
                    raise HTTPException(413, _ui_text(request, 'video_too_large'))
                with tempfile.TemporaryDirectory(prefix='signbridge-product-', dir=gateway.temporary_root) as directory:
                    source = Path(directory)/('video'+suffix)
                    size = 0
                    with source.open('wb') as output:
                        async for chunk in request.stream():
                            size += len(chunk)
                            if size > gateway.max_upload_bytes:
                                raise HTTPException(413, _ui_text(request, 'video_too_large'))
                            output.write(chunk)
                    if not size:
                        raise HTTPException(422, _ui_text(request, 'video_empty'))
                    task = asyncio.create_task(gateway.recognize(source, sign_language, request_id, filename))
                    try:
                        while not task.done():
                            if await request.is_disconnected():
                                raise ClientDisconnect()
                            await asyncio.wait({task}, timeout=.1)
                        return await task
                    finally:
                        if not task.done():
                            task.cancel()
                            await asyncio.gather(task, return_exceptions=True)
            except ClientDisconnect:
                return Response(status_code=499)
            except RecognitionBusy as exc:
                raise HTTPException(429, _ui_text(request, exc.code)) from exc
            except RecognitionContractChanged as exc:
                raise HTTPException(409, _ui_text(request, exc.code)) from exc
            except RecognitionUnavailable as exc:
                raise HTTPException(503, _ui_text(request, exc.code)) from exc
            except VideoInputError as exc:
                raise HTTPException(422, _ui_text(request, exc.code)) from exc
