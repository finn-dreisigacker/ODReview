"""Conflict round (spec 003 §6, docs/mockups/reviewer.html screen 4): only disputed nuclei, one after
the other, the majority preselected (a tie: none), keys 1/2/3, Return confirms, Backspace goes back.
The owner sees the names here and only here."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QButtonGroup, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from .. import objects as ob
from ..agreement import majority, resolve
from ..i18n import tr
from ..package import disputes, reviewer_names
from ..state import Review

CHOICES = ((ob.NUCLEUS, "Nucleus"), (ob.NOT, "Not"), (ob.UNSURE, "Unsure"))


class ConflictRound(QDialog):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app, self.study = app, app.study
        self.setWindowTitle(tr("Conflict Round")); self.setModal(False)
        self.names = reviewer_names(self.study)
        self.items = disputes(self.study)["items"]
        self.i = 0
        lay = QVBoxLayout(self)
        self.progress = QLabel(); lay.addWidget(self.progress)
        self.title = QLabel(objectName="h3"); lay.addWidget(self.title)
        self.votes = QLabel(); self.votes.setTextFormat(Qt.RichText); lay.addWidget(self.votes)
        row = QHBoxLayout(); self.group = QButtonGroup(self)
        for n, (val, text) in enumerate(CHOICES, 1):
            b = QPushButton(f"{tr(text)}  {n}"); b.setCheckable(True); b.setProperty("value", val)
            self.group.addButton(b); row.addWidget(b)
            QShortcut(QKeySequence(str(n)), self, activated=lambda v=val: self.pick(v))
        lay.addLayout(row)
        self.hint = QLabel(); self.hint.setProperty("class", "muted"); lay.addWidget(self.hint)
        foot = QHBoxLayout()
        back = QPushButton(tr("Back")); back.clicked.connect(self.back)
        self.ok = QPushButton(tr("Confirm and Next")); self.ok.setProperty("class", "primary")
        self.ok.clicked.connect(self.confirm); self.ok.setDefault(True)
        foot.addWidget(back); foot.addStretch(1); foot.addWidget(self.ok); lay.addLayout(foot)
        QShortcut(QKeySequence(Qt.Key_Backspace), self, activated=self.back)
        self._show()

    def _entry(self) -> dict:
        info, sid = self.items[self.i]
        return (self.app.review.labels.get(ob.EXISTS) or {}).get(sid) or {}

    def _show(self) -> None:
        if self.i >= len(self.items):
            self.progress.setText(tr("All disputed nuclei are decided."))
            self.title.clear(); self.votes.clear(); self.hint.clear(); self.ok.setEnabled(False)
            return
        info, sid = self.items[self.i]
        k = next(n for n, x in enumerate(self.app.images) if x.path == info.path)
        if getattr(self.app, "idx", None) != k:
            self.app.go_to(k)
        self.app.select_cell(int(sid))
        self.progress.setText(tr("{i} of {n}").format(i=self.i + 1, n=len(self.items)) + f"   {info.path.name}")
        self.title.setText(tr("Nucleus {id}").format(id=sid))
        e = self._entry()
        label = dict(CHOICES)
        lines = [f"{self.names.get(kid, kid)}   <b>{tr(label.get(j.get('value'), j.get('value') or '–'))}</b>"
                 for kid, j in (e.get("by") or {}).items()]
        for g, entries in (self.app.review.labels or {}).items():          # other groups: shown, not decided here
            if g not in (ob.EXISTS, ob.CLASS) and sid in entries:
                lines.append(f"{g}: " + ", ".join(f"{self.names.get(kid, kid)} {j.get('value')}"
                                                   for kid, j in (entries[sid].get("by") or {}).items()))
        self.votes.setText("<br>".join(lines))
        m = majority(e)
        self.pick(m)
        n = len(e.get("by") or {})
        self.hint.setText(tr("Majority ({k} of {n}) preselected").format(
            k=sum(1 for j in e["by"].values() if j.get("value") == m), n=n) if m else tr("A tie: please choose."))

    def pick(self, value) -> None:
        self.group.setExclusive(False)
        for b in self.group.buttons():
            b.setChecked(b.property("value") == value)
        self.group.setExclusive(True)
        self.ok.setEnabled(value is not None and self.i < len(self.items))

    def choice(self):
        b = self.group.checkedButton()
        return b.property("value") if b else None

    def confirm(self) -> None:
        v = self.choice()
        if v is None or self.i >= len(self.items):
            return
        info, sid = self.items[self.i]
        e = self.app.review.labels.setdefault(ob.EXISTS, {}).setdefault(sid, {"by": {}})
        e["final"] = resolve({"value": v}, by=ob.OWNER)
        self.app.review.save(info.folder, info.path)
        self.app.review = Review.load(info.folder, info.path)     # the owner's view follows the final result
        self.i += 1
        self._show()

    def back(self) -> None:
        if self.i > 0:
            self.i -= 1; self._show()
