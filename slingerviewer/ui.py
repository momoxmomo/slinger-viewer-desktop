"""画面の部品"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from .qt import QtCore, QtGui, QtWidgets, Signal

Qt = QtCore.Qt

STYLE = """
QWidget { font-size: 13px; }
QToolTip { border: 1px solid #4a505b; padding: 4px; }
QPushButton { background: #2b2f36; border: none; border-radius: 9px; padding: 7px 12px; }
QPushButton:hover { background: #383d46; } QPushButton:pressed { background: #1f5fa8; }
QPushButton:checked { background: #28527f; } QPushButton:disabled { color: #676d77; }
QPushButton[flat="true"] { background: transparent; color: #8fbcf3; }
QPushButton[flat="true"]:hover { background: #2b2f36; }
QTabWidget::pane { border: none; } QTabBar::tab { padding: 10px 18px; color: #aab0ba; border-bottom: 2px solid transparent; }
QTabBar::tab:selected { color: #fff; border-bottom: 2px solid #5b9bea; } QTabBar::tab:hover { color: #fff; }
QListWidget, QTreeWidget { background: #17191e; border: none; outline: none; }
QListWidget::item, QTreeWidget::item { padding: 7px 8px; border-bottom: 1px solid #2a2d33; }
QListWidget::item:hover, QTreeWidget::item:hover { background: #22262d; }
QListWidget::item:selected, QTreeWidget::item:selected { background: #28527f; color: #fff; }
QLineEdit, QComboBox { background: #22262d; border: 1px solid #3a3f49; border-radius: 6px; padding: 5px 7px; }
QScrollBar:vertical { width: 11px; background: transparent; } QScrollBar:horizontal { height: 11px; background: transparent; }
QScrollBar::handle { background: #454b56; border-radius: 5px; min-height: 28px; min-width: 28px; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { width: 0; height: 0; background: none; }
QSplitter::handle { background: #2a2d33; }
"""


def palette() -> QtGui.QPalette:
    pal, role = QtGui.QPalette(), QtGui.QPalette.ColorRole
    for r, c in {role.Window: "#17191e", role.WindowText: "#e8eaed", role.Base: "#1d2026", role.AlternateBase: "#22262d",
                 role.Text: "#eef0f3", role.Button: "#2b2f36", role.ButtonText: "#eef0f3", role.Highlight: "#28527f",
                 role.HighlightedText: "#ffffff", role.ToolTipBase: "#22262d", role.ToolTipText: "#eef0f3",
                 role.PlaceholderText: "#8d939d", role.Link: "#8fbcf3"}.items():
        pal.setColor(r, QtGui.QColor(c))
    for r in (role.WindowText, role.Text, role.ButtonText):
        pal.setColor(QtGui.QPalette.ColorGroup.Disabled, r, QtGui.QColor("#6c717b"))
    return pal


def button(text: str, action, tip: str = "", flat: bool = False, checkable: bool = False) -> QtWidgets.QPushButton:
    b = QtWidgets.QPushButton(text)
    b.setFocusPolicy(Qt.FocusPolicy.NoFocus)   # 矢印キーなどは、いつもレコーダーへ送る
    b.setFlat(flat)
    b.setCheckable(checkable)
    if tip:
        b.setToolTip(tip)
    b.clicked.connect(lambda *_: action())
    return b


class Segments(QtWidgets.QWidget):
    """1つだけ選べる切り替え"""

    def __init__(self, labels: list[str], selected: str, action):
        super().__init__()
        row = QtWidgets.QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(3)
        group = QtWidgets.QButtonGroup(self)
        for label in labels:
            b = button(label, lambda v=label: action(v), checkable=True)
            b.setChecked(label == selected)
            group.addButton(b)
            row.addWidget(b)


class Jobs(QtCore.QObject):
    """時間のかかる仕事を裏で1件ずつ行い、結果を画面のスレッドで受け取る"""
    _finished = Signal(object, object)

    def __init__(self, parent):
        super().__init__(parent)
        self._pool = ThreadPoolExecutor(1)
        self._closed = False
        self._finished.connect(self._deliver)

    def run(self, job, done=lambda _: None, error=lambda _: None) -> None:
        if self._closed:
            return

        def work():
            try:
                call, value = done, job()
            except Exception as e:  # noqa: BLE001
                call, value = error, str(e) or type(e).__name__
            if not self._closed:
                self._finished.emit(call, value)
        self._pool.submit(work)

    def _deliver(self, call, value) -> None:
        if not self._closed:
            call(value)

    def close(self) -> None:
        self._closed = True
        self._pool.shutdown(wait=False, cancel_futures=True)


def alert(parent, title: str, text: str) -> None:
    box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Icon.NoIcon, title, text, parent=parent)
    box.addButton("閉じる", QtWidgets.QMessageBox.ButtonRole.RejectRole)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.exec()


def confirm(parent, title: str, text: str, yes: str, no: str = "やめる") -> bool:
    """既定は「やめる」(Enterで消してしまわないように)"""
    box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Icon.NoIcon, title, f"{title}\n\n{text}".strip(), parent=parent)
    box.setTextFormat(Qt.TextFormat.PlainText)
    ok = box.addButton(yes, QtWidgets.QMessageBox.ButtonRole.AcceptRole)
    cancel = box.addButton(no, QtWidgets.QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(cancel)
    box.setEscapeButton(cancel)
    box.exec()
    return box.clickedButton() is ok
