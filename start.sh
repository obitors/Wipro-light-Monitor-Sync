#!/bin/sh
# One command to install everything and open the app:  ./start.sh
set -e
cd "$(dirname "$0")"

if command -v uv >/dev/null 2>&1; then
    UV=uv
else
    # No uv on this machine: keep a private copy in .bootstrap (needs python3).
    if [ ! -x .bootstrap/bin/uv ]; then
        if ! command -v python3 >/dev/null 2>&1; then
            echo "Python 3 is needed. Install it from https://www.python.org/downloads/ and run this again." >&2
            exit 1
        fi
        echo "Setting up (first run only)..."
        python3 -m venv .bootstrap
        .bootstrap/bin/python -m pip install --quiet --upgrade pip uv
    fi
    UV=.bootstrap/bin/uv
fi

# Keep the environment in a plain `venv` folder, not uv's default `.venv`.
# Some Macs flag everything inside dot-folders as hidden, and Qt refuses to
# load plugin files that are hidden, so the window would never open.
export UV_PROJECT_ENVIRONMENT=venv
"$UV" sync --quiet

exec venv/bin/python -m lightsync "$@"
