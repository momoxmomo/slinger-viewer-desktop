"""リモコンタブ。キーの名前はレコーダーに送るもの。"""
from __future__ import annotations

from .qt import QtCore, QtWidgets
from .ui import Segments, button

Qt = QtCore.Qt

# 表示名 → レコーダーに送る名前
KEYS = {"青": "BLUE", "赤": "RED", "緑": "GREEN", "黄": "YELLOW", "番組表": "PROGRAM_LIST", "▲": "UP", "▼": "DOWN",
        "◄": "LEFT", "►": "RIGHT", "決定": "EXEC", "戻る": "BACK", "オプション": "TOOL", "ホーム": "HOME",
        "|◄◄": "PREV", "◄◄": "FR", "再生": "PLAY", "►►": "FF", "►►|": "NEXT", "10秒戻し": "REPLAY", "一時停止": "PAUSE",
        "停止": "PLAY_STOP", "15秒送り": "SKIP", "地デジ": "DTRR", "BS": "BS", "CS": "CS", "CH −": "CH_DOWN", "10キー": "BS_10KEY",
        "CH ＋": "CH_UP", "番組説明": "TITLE_INFO", "画面表示": "DISPLAY", "メニュー": "DVD_MENU", "音声": "AUDIO_SELECT",
        "字幕": "CAPTION_SELECT", "d": "D", "● 録画": "REC", "書込み": "MARK", "削除": "CLEAR", "開/閉": "OPEN_CLOSE",
        **{str(n): "10KEY_0" if n == 10 else f"10KEY_{n}" for n in range(1, 13)}}
COLORS = {"青": "#1e5bd8", "赤": "#c62828", "緑": "#1b8541", "黄": "#947700", "電源": "#b3261e", "決定": "#1f5fa8",
          "● 録画": "#b3372a"}
TIPS = {"|◄◄": "前へ", "◄◄": "早戻し", "►►": "早送り", "►►|": "次へ", "d": "データ放送"}


class RemoteTab(QtWidgets.QScrollArea):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self.setWidgetResizable(True)
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        page = QtWidgets.QWidget()
        page.setMaximumWidth(520)   # 広い画面でも、ボタンが間延びしない幅まで
        v = QtWidgets.QVBoxLayout(page)
        v.setContentsMargins(12, 10, 12, 12)
        v.setSpacing(7)
        self._rows(v, ["電源", "地デジ", "BS", "CS"], 4)
        v.addWidget(self._dpad())
        self._rows(v, ["|◄◄", "◄◄", "再生", "►►", "►►|"], 5)
        self._rows(v, ["10秒戻し", "一時停止", "停止", "15秒送り"], 4)
        self._rows(v, ["青", "赤", "緑", "黄"], 4)
        stack = QtWidgets.QStackedWidget()
        for keys in ([str(n) for n in range(1, 13)] + ["CH −", "10キー", "CH ＋"],
                     ["番組説明", "画面表示", "メニュー", "音声", "字幕", "d", "● 録画", "書込み", "削除", "開/閉"]):
            w = QtWidgets.QWidget()
            inner = QtWidgets.QVBoxLayout(w)
            inner.setContentsMargins(0, 0, 0, 0)
            inner.setSpacing(7)
            self._rows(inner, keys, 3)
            inner.addStretch(1)
            stack.addWidget(w)
        seg = Segments(["数字・CH", "そのほか"], "数字・CH", lambda s: stack.setCurrentIndex(s == "そのほか"))
        v.addWidget(seg, 0, Qt.AlignmentFlag.AlignHCenter)
        v.addWidget(stack)
        v.addStretch(1)
        outer = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(outer)
        row.setContentsMargins(0, 0, 0, 0)
        row.addStretch(1)
        row.addWidget(page, 100)
        row.addStretch(1)
        self.setWidget(outer)

    def _button(self, label: str, style: str = "") -> QtWidgets.QPushButton:
        b = button(label, self.main.press_power if label == "電源" else lambda: self.main.press(label), TIPS.get(label, ""))
        color = COLORS.get(label)
        b.setStyleSheet("QPushButton{padding:7px 2px;%s%s}" % (f"background:{color};" if color else "", style)
                        + "QPushButton:hover{background:#4a6a92;}QPushButton:pressed{background:#8fbcf3;}")
        return b

    def _rows(self, v, labels: list[str], columns: int) -> None:
        g = QtWidgets.QGridLayout()
        g.setSpacing(7)
        for i, label in enumerate(labels):
            b = self._button(label)
            b.setMinimumHeight(36)
            b.setMinimumWidth(40)
            g.addWidget(b, i // columns, i % columns)
        for c in range(columns):
            g.setColumnStretch(c, 1)
        v.addLayout(g)

    def _dpad(self) -> QtWidgets.QWidget:
        """丸い十字キー。四隅によく使うボタン"""
        w = QtWidgets.QWidget()
        g = QtWidgets.QGridLayout(w)
        g.setContentsMargins(0, 4, 0, 4)
        ring = QtWidgets.QFrame()
        ring.setObjectName("ring")
        ring.setFixedSize(196, 196)
        ring.setStyleSheet("#ring{background:#2b2f36; border-radius:98px;}")
        clear = "background:transparent;"
        for label, x, y, bw, bh in (("▲", 63, 4, 70, 54), ("▼", 63, 138, 70, 54), ("◄", 4, 63, 54, 70), ("►", 138, 63, 54, 70),
                                    ("決定", 60, 60, 76, 76)):
            b = self._button(label, "border-radius:38px;" if label == "決定" else clear + "border-radius:26px;")
            b.setParent(ring)
            b.setGeometry(x, y, bw, bh)
        g.addWidget(ring, 0, 1, 3, 1)
        for label, r, c in (("番組表", 0, 0), ("ホーム", 0, 2), ("戻る", 2, 0), ("オプション", 2, 2)):
            b = self._button(label)
            b.setMinimumSize(64, 44)
            b.setMaximumWidth(110)
            side = Qt.AlignmentFlag.AlignLeft if c == 0 else Qt.AlignmentFlag.AlignRight
            g.addWidget(b, r, c, side | (Qt.AlignmentFlag.AlignTop if r == 0 else Qt.AlignmentFlag.AlignBottom))
        g.setColumnStretch(0, 1)
        g.setColumnStretch(2, 1)
        return w
