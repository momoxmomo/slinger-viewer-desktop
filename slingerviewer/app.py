"""SlingerViewer(デスクトップ版)の窓。左(縦長なら上)に映像、右(下)に操作パネル。"""
from __future__ import annotations

import os
import socket
import sys
import time
import traceback

from . import recorder as rec
from .channel_tab import ChannelTab, choose_channels
from .channels import Channel, load_channels
from .player import ASPECTS, Player, VideoWidget
from .qt import QtCore, QtGui, QtWidgets, Signal
from .recorder_tab import RecorderTab
from .remote_tab import KEYS, RemoteTab
from .settings import Settings, config_dir
from .ui import STYLE, Jobs, alert, button, confirm, palette

VERSION = "3.6.1"
Qt = QtCore.Qt
K = Qt.Key
SHORTCUTS = {K.Key_Up: "▲", K.Key_Down: "▼", K.Key_Left: "◄", K.Key_Right: "►", K.Key_Return: "決定", K.Key_Enter: "決定",
             K.Key_Backspace: "戻る", K.Key_G: "番組表", K.Key_H: "ホーム", K.Key_O: "オプション", K.Key_I: "番組説明",
             K.Key_P: "再生", K.Key_Space: "一時停止", K.Key_S: "停止", K.Key_BracketLeft: "◄◄", K.Key_BracketRight: "►►",
             K.Key_Comma: "10秒戻し", K.Key_Period: "15秒送り", K.Key_PageUp: "CH ＋", K.Key_PageDown: "CH −",
             K.Key_D: "画面表示", K.Key_F1: "青", K.Key_F2: "赤", K.Key_F3: "緑", K.Key_F4: "黄",
             **{K(K.Key_0 + n): str(n or 10) for n in range(10)}}
HELP = """↑↓←→ カーソル　　Enter 決定　　Backspace 戻る
G 番組表　　H ホーム　　O オプション　　I 番組説明　　D 画面表示
P 再生　　Space 一時停止　　S 停止
[ ] 早戻し・早送り　　, . 10秒戻し・15秒送り
PageUp / PageDown チャンネル　　1〜9, 0 数字(0は10)
F1〜F4 青・赤・緑・黄

F5 つなぎ直す　　M ミュート　　F9 パネルを隠す/出す
F11・ダブルクリック 全画面(Esc で戻る)

録画・削除・電源は、間違えて押さないようキーには割り当てていません。"""


class MainWindow(QtWidgets.QMainWindow):
    waking = Signal()

    def __init__(self):
        super().__init__()
        self.settings = Settings.load()
        self.channels: list[Channel] = load_channels()
        self.waking.connect(lambda: self.toast("レコーダーを起こしています…(15秒ほど)", 15_000))
        self.recorder = rec.Recorder(lambda: self.settings.recorder_host, lambda: self.settings.recorder_mac,
                                     lambda mac: setattr(self.settings, "recorder_mac", mac), self.waking.emit)
        self.jobs, self.route_jobs = Jobs(self), Jobs(self)
        self.token = 0
        self.setWindowTitle(f"SlingerViewer {VERSION}")
        self.setWindowIcon(icon())
        self.resize(1320, 780)
        self.setMinimumSize(420, 400)

        self.video = VideoWidget()
        self.video.doubleClicked.connect(self.toggle_fullscreen)
        self.player = Player(self.video, self.settings)
        self.player.message.connect(self._player_message)
        self.player.reconnect.connect(lambda: self.start_playback(again=True))
        self.status = QtWidgets.QLabel(wordWrap=True, alignment=Qt.AlignmentFlag.AlignCenter)
        self.status.setStyleSheet("background:#000; color:#fff; padding:8px;")
        self.status.hide()
        left = QtWidgets.QWidget()
        lv = QtWidgets.QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(0)
        lv.addWidget(self.video, 1)
        lv.addWidget(self.status)
        self.bar = self._controls()
        lv.addWidget(self.bar)

        self.recorder_tab = RecorderTab(self)
        self.channel_tab = ChannelTab(self)
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.tabBar().setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.tabs.setMinimumWidth(330)
        for w, name in ((self.channel_tab, "チャンネル"), (RemoteTab(self), "リモコン"),
                        (self.recorder_tab, "録画")):
            self.tabs.addTab(w, name)
        self.tabs.tabBar().setExpanding(True)
        self.tabs.tabBar().setUsesScrollButtons(False)
        self.split = QtWidgets.QSplitter()
        self.split.setChildrenCollapsible(False)
        self.split.addWidget(left)
        self.split.addWidget(self.tabs)
        self.split.setStretchFactor(0, 1)
        self.split.setStretchFactor(1, 0)
        self.setCentralWidget(self.split)
        self.tabs.setVisible(not self.settings.collapsed)

        self.note = QtWidgets.QLabel(self, wordWrap=False)
        self.note.setAttribute(Qt.WidgetAttribute.WA_NativeWindow, True)   # 映像より手前に出す
        self.note.setStyleSheet("background:#e8eaed; color:#17191e; padding:9px 16px;")
        self.note.hide()
        self.note_timer = QtCore.QTimer(self, singleShot=True)
        self.note_timer.timeout.connect(self.note.hide)
        QtWidgets.QApplication.instance().installEventFilter(self)

    # -------------------------------------------------- 映像の下の操作
    def _controls(self) -> QtWidgets.QWidget:
        w = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(w)
        row.setContentsMargins(8, 4, 8, 4)
        row.setSpacing(2)
        self.mute = button("音あり", self.toggle_mute, "ミュート (M)", flat=True)
        self.volume = QtWidgets.QSlider(Qt.Orientation.Horizontal, minimum=0, maximum=100, value=self.settings.volume)
        self.volume.setFixedWidth(100)
        self.volume.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.volume.valueChanged.connect(self._set_volume)
        row.addWidget(self.mute)
        row.addWidget(self.volume)
        row.addStretch(1)
        row.addWidget(button("つなぎ直す", self.start_playback, "映像をつなぎ直す (F5)", flat=True))
        row.addWidget(button("映像 ▾", self._video_menu, "画質・比率・音声のずれ", flat=True))
        row.addWidget(button("パネル", self.toggle_panel, "操作パネルを隠す/出す (F9)", flat=True))
        row.addWidget(button("全画面", self.toggle_fullscreen, "全画面 (F11、ダブルクリック)", flat=True))
        row.addWidget(button("設定", self.open_settings, flat=True))
        self._show_mute()
        return w

    def _show_mute(self) -> None:
        self.mute.setText("消音中" if self.settings.muted else "音あり" if self.settings.volume else "音量0")

    def toggle_mute(self) -> None:
        self.settings.muted = not self.settings.muted
        self._show_mute()
        self.settings.save()
        self.player.apply()

    def _set_volume(self, v: int) -> None:
        self.settings.volume = v
        self._show_mute()
        self.player.apply()

    def _video_menu(self) -> None:
        s, m = self.settings, QtWidgets.QMenu(self)

        def saver():
            s.data_saver = not s.data_saver
            s.save()
            self.start_playback()

        def aspect(a):
            s.aspect = a
            s.save()
            self.player.apply()

        def delay(ms):
            s.audio_delay_ms = max(-5000, min(5000, s.audio_delay_ms + ms)) if ms else 0
            s.save()
            self.player.apply()
            self.toast(f"音声のずれ {s.audio_delay_ms:+d}ms")
        a = m.addAction("データ節約(低画質)", saver)
        a.setCheckable(True)
        a.setChecked(s.data_saver)
        sub = m.addMenu("映像の比率")
        for x in ASPECTS:
            a = sub.addAction(x, lambda v=x: aspect(v))
            a.setCheckable(True)
            a.setChecked(x == s.aspect)
        sub = m.addMenu(f"音声のずれ({s.audio_delay_ms:+d}ms)")
        sub.addAction("早める(-100ms)", lambda: delay(-100))
        sub.addAction("遅らせる(+100ms)", lambda: delay(100))
        sub.addAction("0に戻す", lambda: delay(0))
        m.addSeparator()
        m.addAction("キーボードの一覧", lambda: alert(self, "キーボードの一覧", HELP))
        m.exec(QtGui.QCursor.pos())

    # -------------------------------------------------- 映像
    def start_playback(self, _=False, again: bool = False) -> None:
        """自宅のサーバーに直接つながるか調べ、だめなら外出先用のIP(PCのTailscale経由)を使う"""
        self.token += 1
        token, s = self.token, self.settings
        if not again:
            self.player.stop()
            self._player_message("接続中…")
        wait = self.player.settle()
        hosts, port, path = [h.strip() for h in (s.host, s.away_host) if h.strip()], s.port, s.path()

        def job():
            begin = time.monotonic()
            for h in hosts:
                try:
                    socket.create_connection((h, port), 2).close()
                    # Slingboxは同時に1つしか受けないので、前の接続が切れるのを待つ
                    time.sleep(max(0.0, wait - (time.monotonic() - begin)))
                    return f"http://{h}:{port}{path}"
                except OSError:
                    continue
            return ""

        def done(url):
            if token != self.token:
                return
            if url:
                self.player.play(url, again)
            elif again:
                self.player.failed()
            else:
                self._player_message("映像のサーバーにつながりません。ネットと、「設定」のIPを確かめてください。\n"
                                     "外出先では、PCのTailscaleをオンにしてから「つなぎ直す」を押してください。")
        self.route_jobs.run(job, done)

    def _player_message(self, text: str) -> None:
        self.status.setText(text)
        self.status.setVisible(bool(text))

    # -------------------------------------------------- レコーダーの操作
    def _operate(self, job) -> None:
        """電源が切れていたら、入れるか尋ねてからやり直す。job が返した文は知らせる"""
        def first():
            return job() if self.recorder.surely_on() else False

        def done(result):
            if result is False:
                if confirm(self, "レコーダーの電源が切れています", "電源を入れますか?", "入れる", "いいえ"):
                    self.toast("電源を入れています…", 30_000)

                    def again():
                        self.recorder.power_on()
                        return job() or "電源が入りました"
                    self.jobs.run(again, self.toast, self.toast)
            elif result:
                self.toast(result)
        self.jobs.run(first, done, self.toast)

    def press(self, label: str) -> None:
        self._operate(lambda: self.recorder.press(KEYS[label]))

    def press_power(self) -> None:
        """切れていれば入れるか尋ねる。録画中か、録画中か確かめられないときは、切る前に尋ねる"""
        if getattr(self, "_power_busy", False):   # 確認に数秒かかるので、その間の連打は受け付けない
            return
        self._power_busy = True
        self.toast("電源の状態を確認しています…")

        def free(message=None):
            self._power_busy = False
            if message:
                self.toast(message)

        def off():
            self.recorder.press("POWER")
            for _ in range(8):   # 切り替わりに約4秒かかるので、切れたのを確かめてから知らせる
                time.sleep(1)
                if not self.recorder.is_on():
                    return "電源を切りました"
            return "電源の信号を送りましたが、まだ電源が入っています"

        def send():
            self._power_busy = True
            self.toast("電源を切っています…")
            self.jobs.run(off, free, free)

        def check():
            if not self.recorder.is_on():
                return "off"
            try:
                return "いま録画中です。" if self.recorder.is_recording() else ""
            except rec.Failure:
                return "録画中かどうか確かめられませんでした。"

        def done(state):
            free()
            if state == "off":
                self._operate(lambda: "")
            elif not state or confirm(self, "電源を切りますか?", state, "切る"):
                send()
        self.jobs.run(check, done, free)

    def tune(self, ch: Channel) -> None:
        self.toast(f"{ch.name} に切り替えています…", 15_000)
        self._operate(lambda: f"{ch.name} に切り替えました(映像は十数秒遅れます)" if self.recorder.tune(ch.service)
                      else f"{ch.name} に切り替わったか確かめられませんでした")

    # -------------------------------------------------- 窓
    def toast(self, text: str, ms: int = 4000) -> None:
        self.note.setText(text)
        self.note.setVisible(bool(text))
        if text:
            self.note.adjustSize()
            self.note.resize(min(self.note.width(), self.width() - 20), self.note.height())
            self.note.move((self.width() - self.note.width()) // 2, self.height() - self.note.height() - 56)
            self.note.raise_()
            self.note_timer.start(ms)

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        # 縦長・正方形に近い窓では、映像の下にパネルを置く
        tall = self.width() < self.height() * 1.15
        way = Qt.Orientation.Vertical if tall else Qt.Orientation.Horizontal
        if self.split.orientation() != way or not getattr(self, "_placed", False):
            self._placed = True
            self.split.setOrientation(way)
            w, h = self.width(), self.height()
            if tall:
                video = min(int(w * 9 / 16) + 44, int(h * 0.5))
                self.split.setSizes([video, h - video])
            else:
                side = max(360, min(int(w * 0.38), 560))
                self.split.setSizes([w - side, side])

    def toggle_panel(self) -> None:
        self.settings.collapsed = not self.settings.collapsed
        self.settings.save()
        self.tabs.setVisible(not self.settings.collapsed)

    def toggle_fullscreen(self) -> None:
        on = not self.isFullScreen()
        self.bar.setVisible(not on)
        self.tabs.setVisible(not on and not self.settings.collapsed)
        if on:
            self._was_max = self.isMaximized()
            self.showFullScreen()
        else:
            self.showMaximized() if self._was_max else self.showNormal()

    def eventFilter(self, obj, e):  # noqa: N802
        if e.type() == QtCore.QEvent.Type.KeyPress and self.isActiveWindow() and obj is self.windowHandle():
            focus = QtWidgets.QApplication.focusWidget()
            typing = isinstance(focus, QtWidgets.QLineEdit)
            local = {K.Key_F5: self.start_playback, K.Key_F9: self.toggle_panel, K.Key_F11: self.toggle_fullscreen}
            if e.key() in local and not e.isAutoRepeat():
                local[e.key()]()
                return True
            if e.key() == K.Key_Escape:
                if typing:
                    focus.clearFocus()
                elif self.isFullScreen():
                    self.toggle_fullscreen()
                return True
            if typing or e.modifiers() & ~Qt.KeyboardModifier.KeypadModifier:
                return False
            if e.key() == K.Key_M and not e.isAutoRepeat():
                self.toggle_mute()
                return True
            if label := SHORTCUTS.get(e.key()):
                # 押しっぱなしは、カーソルだけ間引いて送る(ためこまないように)
                now = time.monotonic()
                if not e.isAutoRepeat() or label in ("▲", "▼", "◄", "►") and now - getattr(self, "_sent", 0) > 0.25:
                    self._sent = now
                    self.press(label)
                return True
        return super().eventFilter(obj, e)

    def open_settings(self) -> None:
        dlg = SettingsDialog(self)
        if dlg.exec():
            self.start_playback()
        self.channel_tab.draw()

    def closeEvent(self, e):  # noqa: N802
        self.settings.save()
        for j in (self.jobs, self.route_jobs, self.recorder_tab.jobs):
            j.close()
        self.player.release()
        super().closeEvent(e)


class SettingsDialog(QtWidgets.QDialog):
    def __init__(self, main: MainWindow):
        super().__init__(main)
        self.main, self.jobs = main, Jobs(self)
        s = main.settings
        self.setWindowTitle("設定")
        self.setMinimumWidth(460)
        form = QtWidgets.QFormLayout(self)
        self.fields = {}

        def field(name, key):
            w = self.fields[key] = QtWidgets.QLineEdit(str(getattr(s, key)))
            form.addRow(name, w)
        field("映像のサーバー(Slinger)のIP", "host")
        field("外出先用のIP(PCのTailscale)", "away_host")
        field("ポート", "port")
        field("映像のパス", "stream_path")
        field("データ節約の映像のパス", "low_stream_path")
        field("ためておく時間(ミリ秒)", "caching_ms")
        field("レコーダーのIP", "recorder_host")
        self.result = QtWidgets.QLabel(wordWrap=True)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(button("レコーダーを自動で探す", self._find))
        row.addWidget(button("接続テスト", self._test))
        form.addRow(row)
        form.addRow(self.result)
        form.addRow(button("一覧に出す局を選ぶ", lambda: choose_channels(main, self)))
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("やめる", self.reject, flat=True))
        row.addWidget(button("保存", self._save))
        form.addRow(row)

    def _find(self) -> None:
        self.result.setText("探しています…")

        def done(ip):
            if ip:
                self.fields["recorder_host"].setText(ip)
            self.result.setText(f"見つかりました: {ip}" if ip else "見つかりませんでした")
        self.jobs.run(rec.find, done, self.result.setText)

    def _test(self) -> None:
        self.result.setText("確かめています…")
        host, port, recorder = (self.fields[k].text().strip() for k in ("host", "port", "recorder_host"))

        def job():
            try:
                socket.create_connection((host, int(port)), 3).close()
                video = "映像のサーバー: つながりました"
            except (OSError, ValueError) as e:
                video = f"映像のサーバー: つながりません({e})"
            try:
                return f"{video}\nレコーダー: {rec.Recorder(lambda: recorder, lambda: self.settings.recorder_mac).check()} につながりました"
            except rec.Failure as e:
                return f"{video}\n{e}"
        self.jobs.run(job, self.result.setText, self.result.setText)

    def _save(self) -> None:
        values = {k: w.text().strip() for k, w in self.fields.items()}
        try:
            port, wait = int(values["port"]), int(values["caching_ms"])
            if not (0 < port < 65536 and 0 <= wait <= 60000):
                raise ValueError
        except ValueError:
            self.result.setText("ポートと、ためておく時間は、正しい数字で入れてください")
            return
        for k, v in values.items():
            setattr(self.main.settings, k, v)
        self.main.settings.port, self.main.settings.caching_ms = port, wait
        self.main.settings.save()
        self.accept()

    def done(self, r):
        self.jobs.close()
        super().done(r)


def icon() -> QtGui.QIcon:
    out = QtGui.QIcon()
    for n in (16, 24, 32, 48, 64, 128, 256):
        out.addPixmap(QtGui.QPixmap.fromImage(icon_image(n)))
    return out


def icon_image(n: int) -> QtGui.QImage:
    img = QtGui.QImage(n, n, QtGui.QImage.Format.Format_ARGB32)
    img.fill(0)
    q = QtGui.QPainter(img)
    q.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    q.scale(n / 64, n / 64)
    q.setPen(Qt.PenStyle.NoPen)
    q.setBrush(QtGui.QColor("#1f5fa8"))
    q.drawRoundedRect(3, 8, 58, 40, 8, 8)
    q.drawRoundedRect(18, 52, 28, 5, 2, 2)
    q.setBrush(QtGui.QColor("white"))
    q.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(25, 17), QtCore.QPointF(25, 39), QtCore.QPointF(44, 28)]))
    q.end()
    return img


def _excepthook(kind, value, tb) -> None:
    """窓だけの起動でも原因がわかるよう、例外を error.log に残す"""
    try:
        with open(config_dir() / "error.log", "a", encoding="utf-8") as f:
            f.write(time.strftime("[%Y-%m-%d %H:%M:%S]\n") + "".join(traceback.format_exception(kind, value, tb)) + "\n")
    except OSError:
        pass
    sys.__excepthook__(kind, value, tb)


def main() -> int:
    sys.excepthook = _excepthook
    if sys.platform.startswith("linux"):
        os.environ.setdefault("QT_QPA_PLATFORM", "xcb")   # Wayland では VLC の映像を埋め込めない
    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName("SlingerViewer")
    app.setStyle("Fusion")
    app.setPalette(palette())
    app.setStyleSheet(STYLE)
    win = MainWindow()
    win.show()
    win.start_playback()
    return app.exec()
