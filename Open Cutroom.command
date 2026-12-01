#!/bin/bash
set -eu
cd "$(dirname "$0")"
if [ "$(uname -m)" != arm64 ]; then
    echo "The Mac launcher supports Apple Silicon. See README for other platforms."
    exit 1
fi
slot="${CUTROOM_RUNTIME:-$HOME/Library/Application Support/Cutroom/runtime-1}"
mkdir -p "$slot"
if [ ! -x "$slot/venv/bin/python" ] || [ ! -f "$slot/ready-1" ]; then
    if command -v uv >/dev/null 2>&1; then
        runner="$(command -v uv)"
    else
        runner="$slot/uv-aarch64-apple-darwin/uv"
        if [ ! -x "$runner" ]; then
            archive="$(mktemp -t cutroom-uv)"
            trap 'rm -f "$archive"' EXIT
            curl --fail --location --retry 2 -o "$archive" https://github.com/astral-sh/uv/releases/download/0.13.12/uv-aarch64-apple-darwin.tar.gz
            echo "d905e1a64548255c3ed1235fc933e5f7d0d5b7351d2b458c715d47577fe1412c  $archive" | shasum -a 256 -c -
            tar -xzf "$archive" -C "$slot"
            rm -f "$archive"
            trap - EXIT
        fi
    fi
    "$runner" venv --allow-existing --python 3.12 "$slot/venv"
    "$runner" pip install --python "$slot/venv/bin/python" -r requirements.txt
    touch "$slot/ready-1"
fi
"$slot/venv/bin/python" tools/model.py
exec "$slot/venv/bin/python" run_cutroom.py "$@"
