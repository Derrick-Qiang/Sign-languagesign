"""Filesystem roots for the browser assets bundled with SignBridge."""
from pathlib import Path


_WEB_ROOT = Path(__file__).resolve().parent
ANIMATION_WEB = _WEB_ROOT / 'animation'
COMMUNICATION_WEB = _WEB_ROOT / 'communication'
