"""libVLC で Slinger の映像を Qt の画面に出す。exe には VLC の部品を同梱する(無ければ、入っている VLC を使う)。"""
from __future__ import annotations

import os
import sys
import time

from .qt import QtCore, QtGui, QtWidgets, Signal

STALL_S = 10      # 受信がこれだけ止まったら、つなぎ直す
RETRIES = 5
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
        self.mp = None
        if vlc is None:
            return
        args = ["--no-video-title-show", "--no-sub-autodetect-file", "--quiet"]
        if sys.platform.startswith("linux"):
            # Qt と VLC の X11 の取り合いを避け、GPU に頼らない映像出力にする
            args += ["--no-xlib", "--vout=xcb_x11", "--avcodec-hw=none"]
        self.instance = vlc.Instance(args)
        self.mp = self.instance.media_player_new()
        self.mp.video_set_mouse_input(False)   # マウスとキーは Qt で受ける
        self.mp.video_set_key_input(False)
        self._embedded = False
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._watch)
        self.timer.start(500)

    def play(self, url: str) -> None:
        self.url, self.want, self._tries = url, True, 0
        if self.mp is None:
            self._say(f"VLC が見つかりません。VLC(64bit)を入れてください\n{VLC_ERROR}")
            return
        _keep_awake(True)
        self._start("接続中…")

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
        self._applied = False
        self._say(text)

    def stop(self) -> None:
        self.want = False
        _keep_awake(False)
        if self.mp:
            self.mp.stop()

    def _say(self, text: str) -> None:
        if text != self._shown:
            self._shown = text
            self.message.emit(text)

    def _watch(self) -> None:
        if not self.want:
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
            self._say("")
        # 音は映像より遅れて始まることがあり、その前に決めた音量は効かないので、ずれていたら合わせ直す
        vol = self.mp.audio_get_volume()
        if state == vlc.State.Playing and vol >= 0 and (vol, bool(self.mp.audio_get_mute())) != (
                self.settings.volume, self.settings.muted):
            self.apply()
        ended = state in (vlc.State.Ended, vlc.State.Error, vlc.State.Stopped) and now - self._started > 4
        # つなぎ始めは映像が来るまで時間がかかるので、長めに待つ
        if ended or now - self._moved > (STALL_S if self._good_since else 25):
            self._retry()

    def _retry(self) -> None:
        self.mp.stop()
        self._tries += 1
        if self._tries > RETRIES:
            self.want = False
            _keep_awake(False)
            self._say("映像につながりませんでした。ネットとSlingerの起動を確かめて「つなぎ直す」を押してください。\n"
                      "(映像を見られるのは同時に1台だけです)")
            return
        self._start(f"映像が途切れたため、つなぎ直しています…({self._tries}回目)")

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
