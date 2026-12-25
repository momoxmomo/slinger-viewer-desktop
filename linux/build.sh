#!/usr/bin/env bash
# 単体で動くフォルダ(dist/SlingerViewer)を作る。install.sh を先に実行しておくこと。
# 作ったフォルダを別の PC で使う場合も、その PC に vlc と libxcb-cursor0 は必要です。
set -euo pipefail
cd "$(dirname "$0")/.."
.venv/bin/pip install pyinstaller
.venv/bin/pyinstaller --noconfirm --clean SlingerViewer.spec
cat > dist/SlingerViewer/slingerviewer.sh <<'RUN'
#!/usr/bin/env bash
export QT_QPA_PLATFORM=xcb
exec "$(dirname "$0")/SlingerViewer" "$@"
RUN
chmod +x dist/SlingerViewer/slingerviewer.sh
echo "完了: dist/SlingerViewer/slingerviewer.sh で起動できます"
