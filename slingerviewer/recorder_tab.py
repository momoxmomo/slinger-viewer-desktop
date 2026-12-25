"""録画タブ(予約と、録画した番組)。"""
from __future__ import annotations

import time
from dataclasses import replace
from datetime import datetime

from . import recorder as rec
from .channels import channel_name, fold
from .recorder import JST, span
from .qt import QtCore, QtGui, QtWidgets
from .recorder import Recording, Reservation
from .ui import Jobs, Segments, alert, button, confirm

Qt = QtCore.Qt
ROLE = Qt.ItemDataRole.UserRole


class RecorderTab(QtWidgets.QWidget):
    def __init__(self, main):
        super().__init__()
        self.main, self.recorder, self.jobs = main, main.recorder, Jobs(self)
        self.page = "予約"
        self.reservations: list[Reservation] = []
        self.loaded = False
        self.tried = 0.0
        self.recordings: list[Recording] | None = None
        self.disks = ""
        self.opened: set = set()

        bar = QtWidgets.QHBoxLayout()
        bar.setContentsMargins(8, 6, 8, 6)
        bar.addWidget(Segments(["予約", "おまかせ", "録画"], self.page, self._set_page))
        bar.addStretch(1)
        bar.addWidget(button("更新", self.load, flat=True))
        self.info = QtWidgets.QLabel()
        self.info.setStyleSheet("color:#aab0ba; padding:0 12px 6px;")
        self.search = QtWidgets.QLineEdit(placeholderText="番組名で探す", clearButtonEnabled=True)
        self.search.textChanged.connect(self.draw)
        self.genre = QtWidgets.QComboBox()
        self.genre.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.genre.addItem("すべてのジャンル", -1)
        for i, g in enumerate(rec.GENRES):
            self.genre.addItem(g, i)
        self.genre.currentIndexChanged.connect(self.draw)
        self.filter = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(self.filter)
        row.setContentsMargins(8, 0, 8, 6)
        row.addWidget(self.search, 1)
        row.addWidget(self.genre)
        self.tree = QtWidgets.QTreeWidget(headerHidden=True)
        self.tree.setWordWrap(True)
        self.tree.setIndentation(18)
        self.tree.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.tree.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.tree.itemClicked.connect(self._clicked)
        self.tree.itemExpanded.connect(lambda i: self.opened.add(i.data(0, ROLE)))
        self.tree.itemCollapsed.connect(lambda i: self.opened.discard(i.data(0, ROLE)))
        self.message = QtWidgets.QLabel(wordWrap=True, alignment=Qt.AlignmentFlag.AlignCenter)
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addLayout(bar)
        for w in (self.info, self.filter, self.message):
            v.addWidget(w)
        v.addWidget(self.tree, 1)

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        self.draw()
        self.load()

    def _set_page(self, page: str) -> None:
        self.page = page
        self.message.clear()
        self.draw()
        self.load()

    # -------------------------------------------------- 一覧
    def _name(self, channel) -> str:
        return channel_name(self.main.channels, *channel)

    def _describe(self, r) -> str:
        head = f"{r.title}\n{span(r.start, r.seconds)}  {self._name(r.channel)}\n"
        if isinstance(r, Reservation):
            repeat = next((n for k, n in rec.repeats(r.start) if k == r.repeat and k != "1"), "")
            marks = ["● 録画中" if r.recording else "⚠ ほかの予約と重複" if r.conflict else "", rec.mode_name(r.mode),
                     "USB" if r.dest == rec.USB else "", repeat]
        else:
            marks = [f"{r.seconds // 60}分", "USB" if r.dest == rec.USB else "", "● 録画中" if r.recording else "",
                     "未視聴" if r.unwatched else "", "保護" if r.protected else ""]
        return head + "・".join(m for m in marks if m)

    def draw(self) -> None:
        recorded = self.page == "録画"
        self.filter.setVisible(recorded)
        ready = self.recordings is not None if recorded else self.loaded
        at = self.tree.verticalScrollBar().value()
        self.tree.blockSignals(True)
        self.tree.clear()

        def add(parent, r):
            item = QtWidgets.QTreeWidgetItem(parent, [self._describe(r)])
            item.setData(0, ROLE, r)
        if recorded:
            words = [fold(w) for w in self.search.text().split()]
            genre = self.genre.currentData()
            hits = [r for r in self.recordings or [] if genre in (-1, r.genre) and all(w in fold(r.title) for w in words)]
            groups: dict = {}
            for r in hits:
                groups.setdefault(rec.series_key(r), []).append(r)
            for key, items in groups.items():
                if len(items) == 1:
                    add(self.tree, items[0])
                    continue
                days = [datetime.fromtimestamp(r.start, JST) for r in (items[-1], items[0])]
                new = sum(r.unwatched for r in items)
                g = QtWidgets.QTreeWidgetItem(self.tree, [
                    f"{rec.series_title(items[0].title)}({len(items)})\n{days[0].month}/{days[0].day}〜{days[1].month}/{days[1].day}"
                    f"  {self._name(items[0].channel)}" + (f"・未視聴 {new}" if new else "")])
                g.setData(0, ROLE, key)
                for r in items:
                    add(g, r)
                g.setExpanded(key in self.opened)
            self.info.setText(f"{len(hits)}件   {self.disks}" if ready else "")
        else:
            hits = [r for r in self.reservations if r.auto == (self.page == "おまかせ")]
            for r in hits:
                add(self.tree, r)
            self.info.setText((f"{len(hits)}件" + ("   レコーダーが自動で入れた予約" if self.page == "おまかせ" else ""))
                              if ready else "")
        self.tree.blockSignals(False)
        self.tree.verticalScrollBar().setValue(at)
        if ready:
            self.message.setText("" if hits else "ありません")
        self.message.setVisible(bool(self.message.text()))

    def _clicked(self, item) -> None:
        r = item.data(0, ROLE)
        if isinstance(r, Reservation):
            self.edit(r)
        elif isinstance(r, Recording):
            self._menu(r)
        else:
            item.setExpanded(not item.isExpanded())

    def load(self) -> None:
        if self.page != "録画":
            self.load_reservations()
            return
        if self.recordings is None:
            self._note("レコーダーから読み込んでいます…")

        def job():
            found, space = [], []
            for dest, name in ((rec.HDD, "HDD"), (rec.USB, "USB")):
                free = self.recorder.free_mb(dest)
                if free is not None:
                    found += self.recorder.recordings(dest)
                    space.append(f"{name} 残り{free / 1000:.1f}GB")
            return sorted(found, key=lambda r: -r.start), " / ".join(space)

        def done(result):
            self.recordings, self.disks = result
            self.draw()
        self.jobs.run(job, done, self._failed)

    def load_reservations(self, quiet: bool = False) -> None:
        """番組表に印を出すためにも呼ばれる。quiet なら、失敗しても知らせず、1分以内なら読み直さない"""
        if quiet and time.time() - self.tried < 60:
            return
        self.tried = time.time()
        if not quiet and not self.loaded:
            self._note("レコーダーから読み込んでいます…")
        self.jobs.run(self.recorder.reservations, self._got, (lambda _: None) if quiet else self._failed)

    def _got(self, found: list[Reservation]) -> None:
        self.reservations, self.loaded = found, True
        self.draw()

    def _note(self, text: str) -> None:
        self.message.setText(text)
        self.message.show()

    def _failed(self, text: str) -> None:
        self.main.toast(text) if self.tree.topLevelItemCount() else self._note(text)

    # -------------------------------------------------- 予約
    def edit(self, r: Reservation) -> None:
        """予約の変更と取り消し"""
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("予約の変更")
        dlg.setMinimumWidth(400)
        v = QtWidgets.QVBoxLayout(dlg)
        note = f"{r.title}\n\n{span(r.start, r.seconds)}\n{self._name(r.channel)}"
        if r.auto:
            note += "\n\nレコーダーが自動で入れた「おまかせ」の予約です。取り消しても、また入ることがあります。"
        if r.conflict:
            note += "\n\n⚠ ほかの予約と重なっていて、録画できないおそれがあります。"
        label = QtWidgets.QLabel(note, wordWrap=True)
        label.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(label)
        form = QtWidgets.QFormLayout()
        v.addLayout(form)

        def choice(name, options, now):
            box = QtWidgets.QComboBox()
            # いまの値が選択肢に無ければ、そのまま残せるようにする
            for k, n in options + ([] if any(k == now for k, _ in options) else [(now, f"いまのまま({now})")]):
                box.addItem(n, k)
            box.setCurrentIndex(box.findData(now))
            form.addRow(name, box)
            return box
        mode = choice("画質", rec.MODES, r.mode)
        dest = choice("録画先", rec.DESTS, r.dest)
        repeat = choice("毎回録画", rec.repeats(r.start), r.repeat)
        row = QtWidgets.QHBoxLayout()
        v.addLayout(row)

        def then(action):
            return lambda: (dlg.accept(), action())

        def store():
            self._save(replace(r, mode=mode.currentData(), dest=dest.currentData(), repeat=repeat.currentData()))
        row.addWidget(button("予約を取り消す", then(lambda: self._cancel(r)), flat=True))
        row.addStretch(1)
        row.addWidget(button("閉じる", dlg.reject, flat=True))
        if not r.recording:
            row.addWidget(button("変更", then(store)))
        dlg.exec()

    def _save(self, r: Reservation) -> None:
        verb = "変更" if r.id else "予約"
        self.main.toast(f"{verb}しています…", 30_000)

        def job():
            self.recorder.save(r)
            return self.recorder.reservations()   # 本当に入ったか、読み直して確かめる

        def done(found):
            self._got(found)
            made = next((x for x in found if x.channel == r.channel and abs(x.start - r.start) < 600), None)
            self.main.toast("")
            if not made:
                alert(self, "予約を確認できません", "レコーダーは受け付けましたが、予約の一覧に見当たりません。\n"
                                          "レコーダーの予約リストを確かめてください。")
            elif made.conflict:
                alert(self, "予約が重なっています", "予約しましたが、ほかの予約と重なっていて、録画できないおそれがあります。\n\n" + made.title)
            else:
                self.main.toast(f"{verb}しました: {made.title}")
        self.jobs.run(job, done, lambda e: self._error(f"{verb}できませんでした", e))

    def _cancel(self, r: Reservation) -> None:
        text = f"{r.title}\n{span(r.start, r.seconds)}" + ("\n\nいま録画中です。" if r.recording else "")
        if not confirm(self, "予約を取り消しますか?", text, "取り消す"):
            return

        def job():
            self.recorder.cancel(r)
            return self.recorder.reservations()
        self.jobs.run(job, lambda f: (self._got(f), self.main.toast("取り消しました")),
                      lambda e: self._error("取り消せませんでした", e))

    def _error(self, title: str, text: str) -> None:
        self.main.toast("")
        alert(self, title, text)

    # -------------------------------------------------- 録画した番組
    def _menu(self, t: Recording) -> None:
        m = QtWidgets.QMenu(self)
        m.addAction("再生する", lambda: self._play(t))
        m.addAction("番組の説明", lambda: self.jobs.run(
            lambda: self.recorder.detail(t), lambda s: alert(self, t.title, s or "説明はありません"), self.main.toast))
        m.addAction("保護を外す" if t.protected else "保護する(消せないようにする)", lambda: self._change(
            "保護を外しました" if t.protected else "保護しました", lambda: self.recorder.protect(t, not t.protected)))
        m.addAction("名前を変える", lambda: self._rename(t))
        m.addSeparator()
        m.addAction("削除する", lambda: self._delete(t))
        m.exec(QtGui.QCursor.pos())

    def _play(self, t: Recording) -> None:
        self.main.toast("レコーダーで再生を始めます…", 30_000)
        self.jobs.run(lambda: self.recorder.play(t), lambda _: self.main.toast("再生しています。操作は「リモコン」でできます"),
                      lambda e: self._error("再生できませんでした", e))

    def _rename(self, t: Recording) -> None:
        name, ok = QtWidgets.QInputDialog.getText(self, "名前を変える", "新しい名前", text=t.title)
        if ok and name.strip() and name.strip() != t.title:
            self._change("名前を変えました", lambda: self.recorder.rename(t, name.strip()))

    def _delete(self, t: Recording) -> None:
        if t.protected or t.recording:
            alert(self, "削除できません", "録画中です。" if t.recording else "保護されています。先に保護を外してください。")
        elif confirm(self, "この録画を削除しますか?", f"{t.title}\n{span(t.start, t.seconds)}\n\n元に戻せません。", "削除する"):
            self._change("削除しました", lambda: self.recorder.delete(t))

    def _change(self, text: str, job) -> None:
        self.jobs.run(job, lambda _: (self.main.toast(text), self.load()), lambda e: self._error("できませんでした", e))
