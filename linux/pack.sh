#!/usr/bin/env bash
# 配布用の SlingerViewer-linux.tar.gz を作る(Windows の Git Bash でも動く)
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p dist
tar czf dist/SlingerViewer-linux.tar.gz --exclude=__pycache__ --transform 's,^,SlingerViewer-linux/,' \
    slingerviewer run.py requirements.txt linux/install.sh linux/slingerviewer.png
echo "dist/SlingerViewer-linux.tar.gz"
