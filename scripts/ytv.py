#!/usr/bin/env python3
"""tatsumi-yt-video-auto-kit のコマンド。使い方: python3 scripts/ytv.py --help"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ytvkit.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
