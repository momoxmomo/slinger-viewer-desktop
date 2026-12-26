"""libVLC で Slinger の映像を Qt の画面に出す。exe には VLC の部品を同梱する(無ければ、入っている VLC を使う)。"""
from __future__ import annotations

import os
import sys
import tempfile
import time

from .qt import QtCore, QtGui, QtWidgets, Signal

DELAYS = (3, 5, 10, 15, 20)   # つなぎ直す前の待ち(秒)。Slingboxは同時に1本だけなので、前の接続が切れるのを待つ
STALL_S = 10      # 受信がこれだけ止まったら、つなぎ直す
DARK_S = 20       # 真っ黒がこれだけ続いたら知らせる
DARK_KBPS = 600   # 真っ黒な映像はデータがとても少ない(実測 約160、ふだんは約2000)
ASPECTS = ["16:9", "4:3", "元のまま"]


def _keep_awake(on: bool) -> None:
    """視聴中は画面オフ・スリープにならないようにする(Windows)"""
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000003 if on else 0x80000000)


def _prepare_vlc_path() -> None:
    if sys.platform != "win32":
        return
    for d in (os.path.join(getattr(sys, "_MEIPASS", ""), "vlc") if hasattr(sys, "_MEIPASS") else "",
              r"C:\Program Files\VideoLAN\VLC"):
        dll = os.path.join(d, "libvlc.dll")
        if d and os.path.exists(dll):
            os.add_dll_directory(d)
            os.environ["PYTHON_VLC_LIB_PATH"] = dll
            os.environ["PYTHON_VLC_MODULE_PATH"] = os.path.join(d, "plugins")
            os.environ["VLC_PLUGIN_PATH"] = os.path.join(d, "plugins")
            return


_prepare_vlc_path()
try:
    import vlc
    VLC_ERROR = ""
except Exception as e:  # noqa: BLE001  (VLC が無いなど)
    vlc = None
    VLC_ERROR = str(e)


class VideoWidget(QtWidgets.QFrame):
    """VLC が直接描く黒い枠"""
    doubleClicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_NativeWindow, True)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_DontCreateNativeAncestors, True)
        pal = self.palette()
        pal.setColor(QtGui.QPalette.ColorRole.Window, QtGui.QColor("black"))
        self.setPalette(pal)
        self.setAutoFillBackground(True)
        self.setMinimumSize(240, 135)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Expanding)

    def mouseDoubleClickEvent(self, e):  # noqa: N802
        self.doubleClicked.emit()


class Player(QtCore.QObject):
    message = Signal(str)   # 画面に出す文(空=再生中)
    reconnect = Signal()    # つなぎ先を調べ直して、もう一度 play してほしい

    def __init__(self, video: VideoWidget, settings):
        super().__init__(video)
        self.video, self.settings = video, settings
        self.url = ""
        self.want = False
        self._tries = 0
        self._started = self._moved = 0.0
        self._bytes = -1
        self._shown = None
        self._good_since = 0.0
        self._closed = -99.0   # 最後に接続を切った時刻
        self._dark_from = self._dark_bytes = self._dark_at = 0.0
        self._dark = False
        self._waiting = False   # つなぎ直すのを待っている(次に _start するまで見張らない)
        self._again = QtCore.QTimer(self, singleShot=True)
        self._again.timeout.connect(self.reconnect)
        self.mp = None
        if vlc is None:
            return
        args = ["--no-video-title-show", "--no-sub-autodetect-file", "--no-snapshot-preview", "--no-osd", "--quiet"]
        if sys.platform.startswith("linux"):
            # Qt と VLC の X11 の取り合いを避け、復号は GPU に頼らない
            args += ["--no-xlib", "--avcodec-hw=none"]
        self.instance = vlc.Instance(args)
        self.mp = self.instance.media_player_new()
        self.mp.video_set_mouse_input(False)   # マウスとキーは Qt で受ける
        self.mp.video_set_key_input(False)
        self._embedded = False
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._watch)
        self.timer.start(500)

    def play(self, url: str, again: bool = False) -> None:
        """again: 途切れたあとの自動のつなぎ直し"""
        self.url, self.want = url, True
        if not again:
            self._tries = 0
        if self.mp is None:
            self._say(f"VLC が見つかりません。VLC(64bit)を入れてください\n{VLC_ERROR}")
            return
        _keep_awake(True)
        self._start(self._retry_text() if again else "接続中…")

    def _start(self, text: str) -> None:
        if not self._embedded:
            wid = int(self.video.winId())
            self.mp.set_hwnd(wid) if sys.platform == "win32" else self.mp.set_xwindow(wid)
            self._embedded = True
        media = self.instance.media_new(self.url)
        media.add_option(f":network-caching={self.settings.caching_ms}")
        self.mp.set_media(media)
        self.mp.play()
        self._started = self._moved = time.monotonic()
        self._bytes, self._good_since = -1, 0.0
        self._applied = self._dark = self._waiting = False
        self._dark_at = self._started
        self._dark_bytes = self._dark_from = 0.0
        self._say(text)

    def stop(self) -> None:
        self._again.stop()
        self._waiting = False
        _keep_awake(False)
        if self.mp:
            if self.want:
                self._closed = time.monotonic()
            self.mp.stop()
        self.want = False

    def settle(self) -> float:
        """前の接続が切れるまで、あと何秒待つとよいか"""
        return max(0.0, 2 - (time.monotonic() - self._closed))

    def _say(self, text: str) -> None:
        if text != self._shown:
            self._shown = text
            self.message.emit(text)

    def _watch(self) -> None:
        if not self.want or self._waiting:
            return
        now, state = time.monotonic(), self.mp.get_state()
        media = self.mp.get_media()
        stats = vlc.MediaStats()
        if media and media.get_stats(stats) and stats.demux_read_bytes != self._bytes:
            self._bytes, self._moved = stats.demux_read_bytes, now
        if state == vlc.State.Playing and self.mp.has_vout():
            if not self._applied:
                self._applied = True
                self.apply()
            self._good_since = self._good_since or now
            if now - self._good_since > 30:   # しばらく映っていれば、数え直す
                self._tries = 0
            self._check_dark(now, stats.demux_read_bytes)
            self._say("映像が真っ黒です。レコーダーの電源がオフかもしれません。\n(「リモコン」の「電源」で入れられます)" if self._dark else "")
        # 音は映像より遅れて始まることがあり、その前に決めた音量は効かないので、ずれていたら合わせ直す
        vol = self.mp.audio_get_volume()
        if state == vlc.State.Playing and vol >= 0 and (vol, bool(self.mp.audio_get_mute())) != (
                self.settings.volume, self.settings.muted):
            self.apply()
        ended = state in (vlc.State.Ended, vlc.State.Error, vlc.State.Stopped) and now - self._started > 4
        # つなぎ始めは映像が来るまで時間がかかるので、長めに待つ
        if ended or now - self._moved > (STALL_S if self._good_since else 25):
            self._retry()

    def _check_dark(self, now: float, total: int) -> None:
        """データがとても少ないときだけ、映像を1枚小さく写し取り、真っ黒かを確かめる"""
        if now - self._dark_at < 5:
            return
        kbps = (total - self._dark_bytes) * 8 / 1000 / (now - self._dark_at)
        self._dark_at, self._dark_bytes = now, total
        if kbps > DARK_KBPS or not self._is_black():
            self._dark, self._dark_from = False, 0.0
            return
        self._dark_from = self._dark_from or now
        self._dark = now - self._dark_from >= DARK_S

    def _is_black(self) -> bool:
        path = os.path.join(tempfile.gettempdir(), f"slingerviewer_{os.getpid()}.png")
        try:
            if self.mp.video_take_snapshot(0, path, 64, 36) != 0:
                return False
            img = QtGui.QImage(path)
            return not img.isNull() and all(img.pixelColor(x, y).lightness() < 40
                                            for x in range(0, img.width(), 3) for y in range(0, img.height(), 3))
        finally:
            try:
                os.remove(path)
            except OSError:
                pass

    def _retry_text(self) -> str:
        return f"映像が途切れたため、つなぎ直しています…({self._tries}回目)"

    def failed(self) -> None:
        """つなぎ直しで、サーバーが見つからなかった"""
        self.want = True
        self._retry()

    def _retry(self) -> None:
        self.mp.stop()
        self._tries += 1
        if self._tries > len(DELAYS):
            self.want = False
            _keep_awake(False)
            self._say("映像につながりませんでした。ネットとSlingerの起動を確かめて「つなぎ直す」を押してください。\n"
                      "(映像を見られるのは同時に1台だけです)")
            return
        self._waiting = True
        self._say(self._retry_text())
        self._again.start(DELAYS[self._tries - 1] * 1000)

    def apply(self) -> None:
        """音量・比率・音声のずれを、設定に合わせる"""
        if not self.mp:
            return
        s = self.settings
        self.mp.audio_set_volume(s.volume)
        self.mp.audio_set_mute(s.muted)
        self.mp.audio_set_delay(s.audio_delay_ms * 1000)
        self.mp.video_set_aspect_ratio(s.aspect if ":" in s.aspect else None)

    def release(self) -> None:
        self.stop()
        if self.mp:
            self.timer.stop()
            self.mp.release()
            self.instance.release()
            self.mp = None
