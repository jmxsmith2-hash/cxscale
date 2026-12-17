#!/bin/sh
# Open CXscale on macOS or Linux (like CXscale.bat on Windows). It keeps running in the background after you
# close its window, as on Windows: .venv/bin/cxscale stop quits it.
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
    echo "CXscale is not set up yet: run ./setup.sh first."
    exit 1
fi
nohup .venv/bin/python -m cxscale >/dev/null 2>&1 &
echo "CXscale is opening in your browser. To quit it: .venv/bin/cxscale stop"
