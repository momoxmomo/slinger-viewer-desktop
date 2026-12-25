"""チャンネルタブ。押すと選局、右クリックで編集・削除、つかんで動かすと並べ替え。"""
from __future__ import annotations

from .channels import BANDS, PRESETS, Channel, find_preset, save_channels
from .qt import QtCore, QtGui, QtWidgets
from .ui import Segments, alert, button, confirm

Qt = QtCore.Qt
ROLE = Qt.ItemDataRole.UserRole


class ChannelTab(QtWidgets.QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        bar = QtWidgets.QHBoxLayout()
        bar.setContentsMargins(8, 6, 8, 6)
        bar.addWidget(Segments(list(BANDS), main.settings.channel_band, self._set_band))
        bar.addStretch(1)
        bar.addWidget(button("＋ 追加", lambda: self.edit(None), flat=True))
        self.list = QtWidgets.QListWidget()
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.setDragDropMode(QtWidgets.QAbstractItemView.DragDropMode.InternalMove)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.itemClicked.connect(lambda i: main.tune(i.data(ROLE)))
        self.list.customContextMenuRequested.connect(self._menu)
        self.list.model().rowsMoved.connect(self._moved)
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addLayout(bar)
        v.addWidget(self.list, 1)

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        self.refresh()

    def _set_band(self, band: str) -> None:
        self.main.settings.channel_band = band
        self.main.settings.save()
        self.refresh()

    def refresh(self) -> None:
        self.draw()

    def draw(self) -> None:
        band = self.main.settings.channel_band
        self.list.clear()
        for c in self.main.channels:
            if c.band == band:
                item = QtWidgets.QListWidgetItem(f"{c.digits}   {c.name}")
                item.setData(ROLE, c)
                self.list.addItem(item)

    def _moved(self, *_) -> None:
        """ほかの放送の局の位置はそのままにして、この放送の局だけ並べ替える"""
        band = self.main.settings.channel_band
        order = iter([self.list.item(i).data(ROLE) for i in range(self.list.count())])
        self.main.channels[:] = [next(order) if c.band == band else c for c in self.main.channels]
        save_channels(self.main.channels)

    def _menu(self, pos) -> None:
        item = self.list.itemAt(pos)
        if not item:
            return
        c = item.data(ROLE)
        m = QtWidgets.QMenu(self)
        m.addAction("編集", lambda: self.edit(c))
        m.addAction("一覧から消す", lambda: self._remove(c))
        m.exec(QtGui.QCursor.pos())

    def _remove(self, c: Channel) -> None:
        if confirm(self, f"{c.name} を一覧から消しますか?", "「設定」の「一覧に出す局を選ぶ」で戻せます。", "消す"):
            self.main.channels.remove(c)
            save_channels(self.main.channels)
            self.draw()

    def edit(self, old: Channel | None) -> None:
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("局の編集" if old else "局の追加")
        form = QtWidgets.QFormLayout(dlg)
        name = QtWidgets.QLineEdit(old.name if old else "")
        digits = QtWidgets.QLineEdit(old.digits if old else "")
        band = QtWidgets.QComboBox()
        band.addItems(list(BANDS))
        band.setCurrentText(old.band if old else self.main.settings.channel_band)
        form.addRow("局名", name)
        form.addRow("番号(地デジはリモコンの番号)", digits)
        form.addRow("放送", band)

        def known(text):   # 知っている局名なら、残りを自動で入れる
            if not old and (p := find_preset(text)):
                digits.setText(p.digits)
                band.setCurrentText(p.band)
        name.textChanged.connect(known)

        def ok():
            c = Channel(name.text().strip(), digits.text().strip(), band.currentText())
            if not c.name:
                alert(dlg, "局名がありません", "局名を入れてください。")
            elif not c.service:
                alert(dlg, "番号がちがいます", "番号は数字だけで入れてください。地デジは宮城の局だけです(1・2・3・4・5・8)。")
            else:
                ch = self.main.channels
                if old:
                    ch[ch.index(old)] = c
                else:
                    ch.append(c)
                save_channels(ch)
                self.draw()
                dlg.accept()
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("やめる", dlg.reject, flat=True))
        row.addWidget(button("保存", ok))
        form.addRow(row)
        dlg.exec()


def choose_channels(main, parent) -> None:
    """一覧に出す局を、用意してある局からまとめて選ぶ"""
    dlg = QtWidgets.QDialog(parent)
    dlg.setWindowTitle("一覧に出す局を選ぶ")
    dlg.resize(420, 600)
    v = QtWidgets.QVBoxLayout(dlg)
    lst = QtWidgets.QListWidget()
    same = {(c.band, c.number) for c in main.channels}
    for c in PRESETS:
        item = QtWidgets.QListWidgetItem(f"{c.band} {c.digits}  {c.name}")
        item.setCheckState(Qt.CheckState.Checked if (c.band, c.number) in same else Qt.CheckState.Unchecked)
        item.setData(ROLE, c)
        lst.addItem(item)
    v.addWidget(lst)
    row = QtWidgets.QHBoxLayout()
    v.addLayout(row)
    row.addStretch(1)
    row.addWidget(button("やめる", dlg.reject, flat=True))
    row.addWidget(button("決定", dlg.accept))
    if not dlg.exec():
        return
    items = [lst.item(i) for i in range(lst.count())]
    off = {(c.band, c.number) for i in items if i.checkState() == Qt.CheckState.Unchecked for c in [i.data(ROLE)]}
    keep = [c for c in main.channels if (c.band, c.number) not in off]
    have = {(c.band, c.number) for c in keep}
    keep += [c for i in items if i.checkState() == Qt.CheckState.Checked
             for c in [i.data(ROLE)] if (c.band, c.number) not in have]
    main.channels[:] = keep
    save_channels(keep)
