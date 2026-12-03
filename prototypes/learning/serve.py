"""Serve the built local preview and its same-origin practice endpoints."""

import argparse
from contextlib import asynccontextmanager
from hashlib import sha256
import json
import logging
import mimetypes
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Lock
from zipfile import BadZipFile, ZipFile

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from prototypes.learning.paths import DEFAULT_PROJECT_ROOT, LearningPaths


MEDIA_HEADERS = {'Cache-Control': 'no-store', 'Cross-Origin-Resource-Policy': 'same-origin'}
LOGGER = logging.getLogger(__name__)


async def prepare_csl_live(paths):
    manifest = paths.csl_live_manifest
    if not manifest.is_file():
        return None

    from starlette.concurrency import run_in_threadpool

    from slbridge.realtime_service import RealtimeConfig, RealtimeService, UnavailableRealtime
    from slbridge.slrt.assets import SLRTConfig

    service = None
    try:
        slrt = SLRTConfig.from_file(manifest)
        config = RealtimeConfig(
            slrt=slrt,
            queue_size=slrt.queue_size,
            sentence_translation=False,
            slrt_source_sha256=sha256(manifest.read_bytes()).hexdigest(),
        )
        service = RealtimeService(None, config)
        await run_in_threadpool(service.warmup)
        return service
    except Exception:
        if service is not None:
            await run_in_threadpool(service.close)
        LOGGER.exception('Local CSL live recognition could not be initialized')
        return UnavailableRealtime()


def create_app(paths, *, inference_factory=prepare_csl_live):
    from fastapi import FastAPI, HTTPException
    from fastapi.responses import FileResponse
    from starlette.concurrency import run_in_threadpool
    from starlette.staticfiles import StaticFiles

    from prototypes.learning.csl_practice import make_csl_practice_router
    from prototypes.learning.libras_live import make_libras_live_router
    from prototypes.learning.practice_media import MAX_VIDEO_SECONDS
    from slbridge.realtime_routes import mount_realtime_routes

    output = paths.output_dir
    sources_path = output / 'assets/libras-sources.json'
    if not sources_path.is_file():
        raise FileNotFoundError(f'Build the learning preview first. Missing {sources_path}')
    sources = json.loads(sources_path.read_text(encoding='utf-8'))
    archive = paths.libras_archive
    media_lock = Lock()
    mimetypes.add_type('text/javascript', '.mjs')

    @asynccontextmanager
    async def lifespan(app):
        with TemporaryDirectory(prefix='signbridge-preview-') as directory:
            app.state.clips = Path(directory)
            app.state.csl_live = await inference_factory(paths)
            try:
                yield
            finally:
                if app.state.csl_live is not None:
                    await run_in_threadpool(app.state.csl_live.close)

    app = FastAPI(lifespan=lifespan, openapi_url=None)

    def csl_service():
        return getattr(app.state, 'csl_live', None)

    mount_realtime_routes(app, csl_service, practice_path='/local/practice/csl/live',
                          practice_max_seconds=MAX_VIDEO_SECONDS)
    app.include_router(make_csl_practice_router(csl_service))
    app.include_router(make_libras_live_router(paths=paths, enable_slrt=True))

    @app.get('/v1/animation/presentation')
    def csl_presentation():
        return FileResponse(output / 'assets/csl-presentation.json', media_type='application/json')

    @app.get('/local/reference-videos')
    def reference_videos():
        return {'libras': [int(id_) for id_ in sources] if archive.is_file() else []}

    @app.get('/local/libras-video/{id_}')
    def libras_video(id_: int):
        record = sources.get(str(id_))
        if record is None or not archive.is_file():
            raise HTTPException(404, 'Local reference video unavailable')
        clip = app.state.clips / f'{id_}.mp4'
        with media_lock:
            if not clip.is_file():
                try:
                    with ZipFile(archive) as source:
                        data = source.read(record['member'])
                except (OSError, BadZipFile, KeyError) as error:
                    raise HTTPException(422, 'Unable to read the local reference') from error
                if sha256(data).hexdigest() != record['sha256']:
                    raise HTTPException(422, 'Local reference checksum changed')
                clip.write_bytes(data)
        return FileResponse(clip, media_type='video/mp4', headers=MEDIA_HEADERS)

    if paths.mediapipe_dir.is_dir():
        app.mount('/vendor/mediapipe', StaticFiles(directory=paths.mediapipe_dir))
    app.mount('/', StaticFiles(directory=output, html=True))
    return app


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-root', type=Path, default=DEFAULT_PROJECT_ROOT, help='SignBridge checkout root')
    parser.add_argument('--output-dir', type=Path, help='Built release directory, relative to the project root if not absolute')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8878)
    parser.add_argument('--ssl-certfile', type=Path, help='TLS certificate chain')
    parser.add_argument('--ssl-keyfile', type=Path, help='TLS private key')
    parser.add_argument('--libras-bundle', type=Path, help='Libras model bundle directory')
    parser.add_argument('--libras-python', type=Path, help='Python interpreter for the Libras worker')
    parser.add_argument('--libras-slrt-bundle', type=Path, help='Extracted Libras EQT44 SLRT transfer package')
    args = parser.parse_args(argv)
    if (args.ssl_certfile is None) != (args.ssl_keyfile is None):
        parser.error('--ssl-certfile and --ssl-keyfile must be provided together')

    import uvicorn

    from slbridge.realtime_protocol import MAX_MESSAGE_BYTES

    paths = LearningPaths(project_root=args.project_root, output_dir=args.output_dir,
                          libras_bundle=args.libras_bundle, libras_python=args.libras_python,
                          libras_slrt_bundle=args.libras_slrt_bundle)
    uvicorn.run(create_app(paths), host=args.host, port=args.port, ws_max_size=MAX_MESSAGE_BYTES,
                ssl_certfile=args.ssl_certfile, ssl_keyfile=args.ssl_keyfile)


if __name__ == '__main__':
    main()
