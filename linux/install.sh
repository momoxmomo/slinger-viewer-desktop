#!/usr/bin/env bash
# SlingerViewer — Pop!_OS / Ubuntu 用インストーラ
# 使い方:  bash linux/install.sh
set -euo pipefail
cd "$(dirname "$0")/.."
APP_DIR="$(pwd)"

echo "== 必要なパッケージを入れます（パスワードを聞かれます）=="
sudo apt update
# vlc: 映像の再生(libvlc) / libxcb-cursor0: Qt の画面表示に必要
sudo apt install -y python3 python3-venv python3-pip vlc libxcb-cursor0

echo "== Python の部品を入れます =="
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

echo "== 起動コマンドとアプリメニューを登録します =="
mkdir -p "$HOME/.local/bin" "$HOME/.local/share/applications"
cat > "$HOME/.local/bin/slingerviewer" <<LAUNCH
#!/usr/bin/env bash
# Wayland でも映像を埋め込めるよう X11(XWayland) で動かす
export QT_QPA_PLATFORM=xcb
cd "$APP_DIR"
exec "$APP_DIR/.venv/bin/python" run.py "\$@"
LAUNCH
chmod +x "$HOME/.local/bin/slingerviewer"

cat > "$HOME/.local/share/applications/slingerviewer.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=SlingerViewer
Comment=Slinger で BDZ-EW510 を見る・操作する・録画予約する
Exec=$HOME/.local/bin/slingerviewer
Icon=video-display
Terminal=false
Categories=AudioVideo;Video;Player;
DESK
update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true

echo
echo "完了しました。アプリ一覧の「SlingerViewer」から起動できます。"
echo "（端末からは  slingerviewer  でも起動できます）"
