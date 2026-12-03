"""Optional live-session transport, separate from the v3 clip contract."""
from __future__ import annotations

import asyncio
import hmac
import time

from fastapi import HTTPException, Query, Response, WebSocket
import re
from starlette.websockets import WebSocketDisconnect

from slbridge.realtime.protocol import FrameDecoder, PROTOCOL, boundary_request_id, parse_message, validate_start


_PRACTICE_POSE_LAYOUT = 'coco-wholebody-slrt-63'


def same_origin(websocket):
    origin = websocket.headers.get('origin')
    expected = ('https://' if websocket.url.scheme == 'wss' else 'http://') + websocket.url.netloc
    return origin is None or origin == expected


async def _message(websocket):
    message = await websocket.receive()
    if message['type'] == 'websocket.disconnect':
        raise WebSocketDisconnect(message.get('code', 1000))
    return parse_message(message.get('text'))


def _practice_pose(points):
    if points is None:
        return None
    from slbridge.slrt.preprocess import REFERENCE_SIZE, select_keypoints

    selected = select_keypoints(points[None])[0].astype(float)
    selected[:, :2] /= REFERENCE_SIZE
    return [[round(x, 6), round(y, 6), round(score, 6)] if 0 <= x <= 1 and 0 <= y <= 1 else None
            for x, y, score in selected.tolist()]


def mount_realtime_routes(app, service_getter, *, bearer_token=None,
                          practice_path=None, practice_max_seconds=15):
    @app.get('/v3/realtime/assistance/{job_id}')
    async def advice_result(job_id: str, response: Response,
                            wait_seconds: int = Query(0, ge=0, le=15)):
        service = service_getter()
        if service is None or not re.fullmatch(r'[0-9a-f]{32}',job_id):
            raise HTTPException(404,'Unknown assistance job')
        result = (await service.wait_assistance_result(job_id, wait_seconds)
                  if wait_seconds else service.assistance_result(job_id))
        if result is None:
            raise HTTPException(404,'Unknown or expired assistance job')
        response.headers['Cache-Control'] = 'no-store'
        return result

    @app.get('/v3/realtime')
    async def live_status():
        service = service_getter()
        return service.status() if service is not None else {
            'enabled':False, 'ready':False, 'protocol':PROTOCOL, 'reason':'not_configured'}

    async def live(websocket, *, practice):
        service = service_getter()
        authorized = (bearer_token is None or hmac.compare_digest(
            websocket.headers.get('authorization',''), 'Bearer '+bearer_token))
        if not authorized or not same_origin(websocket) or service is None:
            await websocket.close(code=1008)
            return
        await websocket.accept()
        session = None
        tasks = []
        try:
            start = validate_start(await asyncio.wait_for(_message(websocket), 10))
            if practice:
                def emit_pose(packet, points):
                    session.emit('pose', frame_index=packet.frame_index, time=packet.timestamp,
                                 points=_practice_pose(points))

                session = service.create_session(start, max_seconds=practice_max_seconds, pose_sink=emit_pose)
            else:
                session = service.create_session(start)
            decoder = FrameDecoder(source_epoch=start['source_epoch'], source_id=session.session_id)
            session.start()

            async def receive_frames():
                while True:
                    data = await asyncio.wait_for(_message(websocket), 30)
                    kind = data.get('type')
                    if kind == 'frame':
                        trace = getattr(session, 'sampling_trace', None)
                        if trace is None:
                            accepted = session.submit(decoder.decode(data))
                        else:
                            started = time.perf_counter()
                            try:
                                frame = decoder.decode(data)
                            except ValueError:
                                index = data.get('index')
                                trace.record('frame_rejected', reason='invalid_wire_frame',
                                             frame_index=index if type(index) is int and 0 <= index < 2**31 else None)
                                raise
                            accepted = session.submit(frame, decode_ms=(time.perf_counter()-started)*1000)
                        if not accepted:
                            return
                    elif kind == 'boundary':
                        session.boundary(boundary_request_id(data))
                    elif kind in {'finish','stop','ping'} and set(data) == {'type'}:
                        if kind == 'finish':
                            session.finish()
                            return
                        if kind == 'stop':
                            session.cancel('client_stop')
                            return
                        session.emit('pong')
                    else:
                        raise ValueError('Unknown live message')

            async def send_available_events():
                for event in session.poll():
                    if practice and event['type'] == 'ready':
                        event['capabilities'] = dict(event['capabilities'], pose_layout=_PRACTICE_POSE_LAYOUT)
                    await websocket.send_json(event)

            async def send_events():
                while True:
                    await send_available_events()
                    if not session.is_running:
                        await send_available_events()
                        return
                    await asyncio.sleep(.01)

            receiver = asyncio.create_task(receive_frames())
            sender = asyncio.create_task(send_events())
            tasks = [receiver, sender]
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            if receiver in done:
                receiver.result()
                await asyncio.wait_for(asyncio.shield(sender), 30)
            else:
                sender.result()
        except (ValueError, TimeoutError) as error:
            if session is not None:
                session.cancel('invalid_input' if isinstance(error, ValueError) else 'timeout')
            await websocket.send_json(dict(type='error', protocol=PROTOCOL,
                code='invalid_input' if isinstance(error, ValueError) else 'timeout',
                message='实时输入无效或已超时，请重新开始。'))
        except WebSocketDisconnect:
            pass
        except RuntimeError:
            if session is None:
                await websocket.send_json(dict(type='error', protocol=PROTOCOL, code='runtime_busy',
                                               message='识别服务正在使用，请稍后重试。'))
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)
            if session is not None and session.is_running:
                session.cancel('client_disconnected')
                # Native work keeps its model lease if this bounded wait expires.
                # The service stays busy until the worker's own finally runs.
                await asyncio.to_thread(session.join, 5)
            try:
                await websocket.close()
            except (RuntimeError, WebSocketDisconnect):
                pass

    @app.websocket('/v3/realtime')
    async def live_product(websocket: WebSocket):
        await live(websocket, practice=False)

    if practice_path is not None:
        @app.websocket(practice_path)
        async def live_practice(websocket: WebSocket):
            await live(websocket, practice=True)
