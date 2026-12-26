#!/usr/bin/env bash
# SlingerViewer を Linux に入れる(Fedora / Ubuntu 系)。入れ直し・更新も同じ。
#   入れる:  bash linux/install.sh
#   消す:    bash linux/install.sh --remove   (設定 ~/.config/SlingerViewer は残す)
set -euo pipefail
cd "$(dirname "$0")/.."
APP="$HOME/.local/share/SlingerViewer"
BIN="$HOME/.local/bin/slingerviewer"
DESK="$HOME/.local/share/applications/slingerviewer.desktop"
ICON="$HOME/.local/share/icons/hicolor/256x256/apps/slingerviewer.png"

if [ "${1:-}" = "--remove" ]; then
    rm -rf "$APP" "$BIN" "$DESK" "$ICON"
    echo "消しました"
    exit
fi

# 映像の再生(VLC)と、Qt の画面表示に必要な部品。揃っていれば管理者権限は使わない
if command -v dnf >/dev/null; then
    # Fedora 標準の H.264 の部品(OpenH264)では、VLC の映像が出ない。RPM Fusion の libavcodec-freeworld が要る
    if ! rpm -q libavcodec-freeworld >/dev/null && ! rpm -q rpmfusion-free-release >/dev/null; then
        echo "先に RPM Fusion (free) を登録してください: https://rpmfusion.org/Configuration"; exit 1
    fi
    need=(python3 python3-pip vlc-libs vlc-plugins-base vlc-plugin-ffmpeg xcb-util-cursor libavcodec-freeworld)
    miss=(); for p in "${need[@]}"; do rpm -q "$p" >/dev/null || miss+=("$p"); done
    if [ ${#miss[@]} -gt 0 ]; then
        echo "足りない部品を入れます: ${miss[*]}"
        sudo dnf install -y "${miss[@]}"
    fi
elif command -v apt-get >/dev/null; then
    need=(python3 python3-venv vlc libxcb-cursor0)
    miss=(); for p in "${need[@]}"; do dpkg -s "$p" >/dev/null 2>&1 || miss+=("$p"); done
    [ ${#miss[@]} -eq 0 ] || { sudo apt-get update; sudo apt-get install -y "${miss[@]}"; }
else
    echo "VLC、Python 3.10以上、xcb-util-cursor(libxcb-cursor)を先に入れてください"
fi

mkdir -p "$APP" "$(dirname "$BIN")" "$(dirname "$DESK")" "$(dirname "$ICON")"
rm -rf "$APP/slingerviewer"
cp -r slingerviewer run.py requirements.txt "$APP/"
cp linux/slingerviewer.png "$ICON"
"$APP/.venv/bin/python" -c '' 2>/dev/null || python3 -m venv --clear "$APP/.venv"
"$APP/.venv/bin/pip" install -q --disable-pip-version-check -r "$APP/requirements.txt"

cat > "$BIN" <<RUN
#!/usr/bin/env bash
exec "$APP/.venv/bin/python" "$APP/run.py" "\$@"
RUN
chmod +x "$BIN"
cat > "$DESK" <<RUN
[Desktop Entry]
Type=Application
Name=SlingerViewer
Comment=Slingerの映像を見ながらレコーダーを操作する
Exec="$BIN"
Icon=slingerviewer
Terminal=false
Categories=AudioVideo;Video;Player;
StartupWMClass=SlingerViewer
RUN
update-desktop-database "$(dirname "$DESK")" 2>/dev/null || true
echo "入れました。アプリ一覧の「SlingerViewer」か、端末の slingerviewer で起動できます。"
