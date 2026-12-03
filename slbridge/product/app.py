"""Assemble the same-origin SignBridge product application."""
import json
import os
from pathlib import Path
import sys

_PROJECT_ROOT = Path(__file__).resolve().parents[2]


def build_app(recognition_url=None, ffmpeg=None, presentation=None,
              review_artifacts_root=None, review_marks_path=None,
              review_video_cache_dir=None, corpus_root=None,
              generation_config=None, composition_config=None, *,
              project_root=None):
    """Build the product application using the checkout defaults or an explicit project root."""
    from fastapi import FastAPI
    from slbridge.animation.registry import MotionRegistry
    from slbridge.animation.presentation import PresentationBundle
    from slbridge.animation.api import install_animation_routes
    from slbridge.animation.text_generation_routes import mount_text_generation_routes
    from slbridge.animation.word_composition_routes import mount_word_composition_routes
    from slbridge.product.communication import RecognitionGateway
    from slbridge.product.communication_routes import mount_communication_routes
    from slbridge.product.review_routes import mount_review_routes
    from slbridge.animation.corpus_store import CorpusStore

    root = _PROJECT_ROOT if project_root is None else Path(project_root).resolve()
    registry = MotionRegistry(
        root / 'assets/action_archive/signbridge-chrome-extension-motion-demo-20261022.zip',
        '4d98380ac0fe08db90b042df63528ae9be5c96b93f492625ec27a015ea5edae5')
    if presentation is not None:
        registry.presentation = PresentationBundle(presentation, registry.catalog()['assets'])
    app = FastAPI(title='SignLanguage Bridge')
    install_animation_routes(app, registry)
    generation_service = None
    generation_path = Path(generation_config or root / 'configs/animation/generation.linux.json')
    if generation_path.is_file():
        try:
            from slbridge.animation.text_generation_jobs import GenerationService
            generation_service = GenerationService(json.loads(generation_path.read_text(encoding='utf-8')))
        except Exception as error:
            print(f'generation disabled: {error}', file=sys.stderr)
    mount_text_generation_routes(app, generation_service, home_path='/communicate/')

    composition_service = None
    composition_path = Path(composition_config or root / 'configs/animation/word-composition.linux.json')
    if composition_path.is_file():
        try:
            from slbridge.animation.word_composition import WordLibrary, CompositionService
            from slbridge.animation.text_gloss_planner import TextGlossPlanner
            cfg = json.loads(composition_path.read_text(encoding='utf-8'))
            library = WordLibrary(cfg['word_library'])
            standalone = WordLibrary(cfg['standalone_library']) if cfg.get('standalone_library') else None
            composition_service = CompositionService(library, TextGlossPlanner(cfg['planner']),
                                                     standalone_library=standalone)
        except Exception as error:
            print(f'composition disabled: {error}', file=sys.stderr)
    mount_word_composition_routes(app, composition_service)
    gateway = RecognitionGateway(recognition_url, token=os.environ.get('SLBRIDGE_API_TOKEN'),
                                 ffmpeg=ffmpeg) if recognition_url else None
    mount_communication_routes(app, gateway)
    if corpus_root is None:
        corpus_root = root / 'data/SOKE/full-library-20261107'
    corpus = None
    if Path(corpus_root).joinpath('corpus.sqlite3').is_file():
        try:
            corpus = CorpusStore(corpus_root)
        except Exception as error:
            print(f'corpus disabled: {error}', file=sys.stderr)
    mount_review_routes(app, artifacts_root=review_artifacts_root or root / 'artifacts',
                        marks_path=review_marks_path or root / 'artifacts/review-marks/marks.json',
                        compare_motion_root=(os.environ.get('SLBRIDGE_COMPARE_MOTION_ROOT')
                                             or root / 'artifacts/avatar-train-sentences-20261112/motions'),
                        ffmpeg=ffmpeg,
                        video_cache_dir=review_video_cache_dir or root / 'artifacts/review-video-cache',
                        corpus=corpus)
    return app
