#!/bin/sh
# My Machine on the 230 (or any Linux box): copy this folder over, then
#   sh START.sh
# Everything it needs is Python's standard library; Pillow and ffmpeg are
# optional readers only. It serves on this box's localhost by default.
cd "$(dirname "$0")" || exit 1
exec python3 -m personal_machine serve --port 8765 "$@"
