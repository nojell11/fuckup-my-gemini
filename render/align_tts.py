#!/usr/bin/env python3
"""Backward-compatible wrapper pointing to canonical skills/editorial-motion/scripts/align_tts.py."""
import sys
from pathlib import Path

_CANONICAL_DIR = Path(__file__).resolve().parent.parent / 'skills' / 'editorial-motion' / 'scripts'
sys.path.insert(0, str(_CANONICAL_DIR))

from align_tts import main  # noqa: E402

if __name__ == '__main__':
    raise SystemExit(main())
