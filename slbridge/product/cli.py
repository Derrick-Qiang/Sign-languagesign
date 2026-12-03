"""Run the SignBridge product application."""
import argparse
from pathlib import Path

from .app import build_app


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--project-root', type=Path)
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8879)
    parser.add_argument('--recognition-url')
    parser.add_argument('--ffmpeg')
    # Preserve the abbreviation used before --project-root was added.
    parser.add_argument('--presentation', '--pr', type=Path)
    parser.add_argument('--review-artifacts-root', type=Path, default=None)
    parser.add_argument('--review-marks-path', type=Path, default=None)
    parser.add_argument('--review-video-cache-dir', type=Path, default=None)
    parser.add_argument('--corpus', type=Path, default=None)
    parser.add_argument('--ssl-certfile', type=Path, default=None)
    parser.add_argument('--ssl-keyfile', type=Path, default=None)
    args = parser.parse_args(argv)
    if bool(args.ssl_certfile) != bool(args.ssl_keyfile):
        parser.error('--ssl-certfile and --ssl-keyfile must be provided together')
    tls = {}
    if args.ssl_certfile:
        for label, path in (('certfile', args.ssl_certfile), ('keyfile', args.ssl_keyfile)):
            if not path.is_file():
                parser.error(f'--ssl-{label} {path} does not exist')
        tls = {'ssl_certfile': str(args.ssl_certfile), 'ssl_keyfile': str(args.ssl_keyfile)}
    import uvicorn
    uvicorn.run(build_app(recognition_url=args.recognition_url, ffmpeg=args.ffmpeg,
                          presentation=args.presentation, review_artifacts_root=args.review_artifacts_root,
                          review_marks_path=args.review_marks_path,
                          review_video_cache_dir=args.review_video_cache_dir,
                          corpus_root=args.corpus, project_root=args.project_root),
                host=args.host, port=args.port, workers=1, ws_max_size=256 * 1024, **tls)


if __name__ == '__main__':
    main()
