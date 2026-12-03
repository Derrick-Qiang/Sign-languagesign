"""Run the Journey prototype against the existing loopback recognition API."""
from __future__ import annotations

import argparse
import os
from pathlib import Path


def main(argv=None):
    parser = argparse.ArgumentParser(description='Preview the SignBridge Journey prototype')
    parser.add_argument('--port', type=int, default=8794)
    parser.add_argument('--recognition-url', help='Existing loopback v3 recognition API')
    parser.add_argument('--ffmpeg', type=Path, help='Optional ffmpeg executable for WebM, alongside ffprobe')
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error('port must be between 1 and 65535')
    prototype = Path(__file__).resolve().parents[2] / 'prototypes/archive/SignBridge_Journey_2.5D.html'
    if not prototype.is_file():
        parser.error('the Journey prototype HTML must be present in the checkout')

    from fastapi import FastAPI
    import uvicorn

    from slbridge.product.communication import RecognitionGateway
    from slbridge.product.communication_routes import mount_communication_routes

    try:
        gateway = RecognitionGateway(args.recognition_url, token=os.environ.get('SLBRIDGE_API_TOKEN'),
                                     ffmpeg=args.ffmpeg) if args.recognition_url else None
    except ValueError as error:
        parser.error(str(error))
    app = FastAPI(title='SignBridge Journey')
    mount_communication_routes(app, gateway, learning_demo_html=prototype)
    uvicorn.run(app, host='127.0.0.1', port=args.port, workers=1)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
