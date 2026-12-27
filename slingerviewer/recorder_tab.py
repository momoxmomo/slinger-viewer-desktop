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


def _key(r) -> tuple:
    return ("r", r.channel, r.start) if isinstance(r, Reservation) else ("t", r.dest, r.id)


def _deletable(r) -> bool:
    return isinstance(r, Reservation) or not (r.protected or r.recording)


class RecorderTab(QtWidgets.QWidget):
    def __init__(self, main):
        super().__init__()
        self.main, self.recorder, self.jobs = main, main.recorder, Jobs(self)
        self.page = "予約"
        self.reservations: list[Reservation] = []
        self.loaded = False
        self.tried = 0.0
        self.recordings: list[Recording] | None = None
        self.opened: set = set()
        self.selecting = False       # 複数選択して削除するモード
        self.picked: set = set()
        self.matched: list = []      # いまのページと絞り込みに当てはまる項目

        bar = QtWidgets.QHBoxLayout()
        bar.setContentsMargins(8, 6, 8, 6)
        bar.addWidget(Segments(["予約", "おまかせ", "録画"], self.page, self._set_page))
        # 内蔵HDDと外付けの残り。切り替えの右横に出す
        self.space = QtWidgets.QLabel()
        self.space.setStyleSheet("color:#aab0ba; font-size:11px; padding-left:8px;")
        bar.addWidget(self.space)
        bar.addStretch(1)
        bar.addWidget(button("選択", lambda: self.select_mode(not self.selecting), flat=True))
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
        self.select_bar = QtWidgets.QWidget()
        pick = QtWidgets.QHBoxLayout(self.select_bar)
        pick.setContentsMargins(12, 0, 8, 6)
        self.picked_count = QtWidgets.QLabel()
        pick.addWidget(self.picked_count, 1)
        pick.addWidget(button("すべて", lambda: self._toggle([r for r in self.matched if _deletable(r)]), flat=True))
        pick.addWidget(button("削除", self._delete_picked, flat=True))
        pick.addWidget(button("やめる", lambda: self.select_mode(False), flat=True))
        self.select_bar.hide()
        v.addWidget(self.select_bar)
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
        self.select_mode(False)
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
            if self.selecting:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)   # 切り替えは行のクリックで行う
                item.setCheckState(0, Qt.CheckState.Checked if _key(r) in self.picked else Qt.CheckState.Unchecked)
                if not _deletable(r):
                    item.setData(0, Qt.ItemDataRole.CheckStateRole, None)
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
                if self.selecting and (can := [_key(r) for r in items if _deletable(r)]):
                    n = sum(k in self.picked for k in can)
                    g.setFlags(g.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
                    g.setCheckState(0, Qt.CheckState.Unchecked if not n else
                                    Qt.CheckState.Checked if n == len(can) else Qt.CheckState.PartiallyChecked)
                for r in items:
                    add(g, r)
                g.setExpanded(key in self.opened)
            self.info.setText(f"{len(hits)}件" if ready else "")
        else:
            hits = [r for r in self.reservations if r.auto == (self.page == "おまかせ")]
            for r in hits:
                add(self.tree, r)
            self.info.setText((f"{len(hits)}件" + ("   レコーダーが自動で入れた予約" if self.page == "おまかせ" else ""))
                              if ready else "")
        self.tree.blockSignals(False)
        self.matched = hits
        self.picked_count.setText(f"{len(self._targets())}件を選択中")
        self.tree.verticalScrollBar().setValue(at)
        if ready:
            self.message.setText("" if hits else "ありません")
        self.message.setVisible(bool(self.message.text()))

    def _clicked(self, item) -> None:
        r = item.data(0, ROLE)
        if self.selecting:
            if isinstance(r, (Reservation, Recording)):
                if _deletable(r):
                    self._toggle([r])
                else:
                    self.main.toast("保護中や録画中の番組は削除できません")
            else:   # シリーズの行は中身をまとめて選ぶ。開くのは左の矢印で
                self._toggle([item.child(i).data(0, ROLE) for i in range(item.childCount())
                              if _deletable(item.child(i).data(0, ROLE))])
            return
        if isinstance(r, Reservation):
            self.edit(r)
        elif isinstance(r, Recording):
            self._menu(r)
        else:
            item.setExpanded(not item.isExpanded())

    # -------------------------------------------------- 複数選択して削除
    def select_mode(self, on: bool) -> None:
        if on == self.selecting:
            return
        self.selecting, self.picked = on, set()
        self.select_bar.setVisible(on)
        self.draw()

    def _toggle(self, items: list) -> None:
        """全部選ばれていれば外し、そうでなければ全部選ぶ"""
        keys = {_key(r) for r in items}
        if keys <= self.picked:
            self.picked -= keys
        else:
            self.picked |= keys
        self.draw()

    def _targets(self) -> list:
        """消す対象。絞り込みで隠れている分は含めない"""
        return [r for r in self.matched if _key(r) in self.picked and _deletable(r)]

    def _delete_picked(self) -> None:
        items = self._targets()
        if not items:
            self.main.toast("削除する番組を選んでください")
            return
        lines = "\n".join(f"・{span(r.start, r.seconds)} {r.title}" for r in items[:8])
        if len(items) > 8:
            lines += f"\nほか{len(items) - 8}件"
        recorded = isinstance(items[0], Recording)
        if recorded:
            lines += "\n\n元に戻せません。"
        elif any(r.recording for r in items):
            lines += "\n\nいま録画中の予約も含まれています。"
        if not confirm(self, f"{'録画' if recorded else '予約'}{len(items)}件を削除しますか?", lines, "削除する"):
            return
        self.select_mode(False)
        self.main.toast(f"{len(items)}件を削除しています…", 600_000)

        def job():
            done, errors = 0, []
            for r in items:
                try:
                    self.recorder.cancel(r) if isinstance(r, Reservation) else self.recorder.delete_checked(r)
                    done += 1
                except Exception as e:  # noqa: BLE001
                    errors.append(f"{r.title}: {e}")
                    # つながらないときは、残りを試さずにやめる
                    if not isinstance(e, rec.Failure) or not e.code:
                        break
            return done, errors

        def finished(result):
            done, errors = result
            if errors:
                self.main.toast("")
                alert(self, "削除できないものがありました",
                      f"{len(items)}件中{done}件を削除しました。\n\n" + "\n".join(errors[:8]))
            else:
                self.main.toast(f"{done}件を削除しました")
            self.load()
        self.jobs.run(job, finished, lambda e: (self._error("削除できませんでした", e), self.load()))

    def _load_space(self) -> None:
        """残りの容量。読めなくても一覧の邪魔はしない。外付けがつながっていなければ内蔵だけ出す"""
        def job():
            found = ((name, self.recorder.free_mb(dest)) for dest, name in ((rec.HDD, "HDD"), (rec.USB, "外付け")))
            return "\n".join(f"{name} 残り {free / 1000:.1f}GB" for name, free in found if free is not None)
        self.jobs.run(job, self.space.setText)

    def load(self) -> None:
        self._load_space()
        if self.page != "録画":
            self.load_reservations()
            return
        if self.recordings is None:
            self._note("レコーダーから読み込んでいます…")

        def job():
            found = []
            for dest in (rec.HDD, rec.USB):
                if self.recorder.free_mb(dest) is not None:
                    found += self.recorder.recordings(dest)
            return sorted(found, key=lambda r: -r.start)

        def done(result):
            self.recordings = result
            self.draw()
        self.jobs.run(job, done, self._failed)

    def load_reservations(self, quiet: bool = False) -> None:
        """quiet なら、失敗しても知らせず、1分以内なら読み直さない"""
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
