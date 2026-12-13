"""Sending and taking back reviews (spec 003 §6, docs/mockups/reviewer.html screens 1 and 3)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QVBoxLayout)

from ..i18n import tr

SCOPES = ("All images", "Selected images", "Not reviewed yet")


def _mb(n: float) -> str:
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{n / 1e6:.0f} MB"


class SendDialog(QDialog):
    """Who gets a package, which images, with or without the image files, blind or not."""

    def __init__(self, parent, study, images: list, selected: list[int] | None = None):
        super().__init__(parent)
        self.setWindowTitle(tr("Send to Reviewer"))
        self.study, self.all, self.selected = study, list(images), list(selected or [])
        lay = QVBoxLayout(self); lay.setSpacing(8)
        lead = QLabel(tr("A package with contours, candidates and contrast images. The reviewer needs "
                         "neither a model nor a GPU.")); lead.setWordWrap(True); lead.setProperty("class", "muted")
        lay.addWidget(lead)
        self.rows = QVBoxLayout(); self.rows.setSpacing(2); lay.addLayout(self.rows)
        self.checks: dict[str, QCheckBox] = {}
        for k in study.reviewers:
            self._row(k["name"], tr("already has version {n}").format(n=k.get("version", "?")), False)
        add = QHBoxLayout()
        self.new_name = QLineEdit(placeholderText=tr("Name of a new reviewer"))
        b = QPushButton(tr("Add Reviewer")); b.clicked.connect(self.add_reviewer)
        self.new_name.returnPressed.connect(self.add_reviewer)
        add.addWidget(self.new_name, 1); add.addWidget(b); lay.addLayout(add)
        line = QFrame(); line.setFrameShape(QFrame.HLine); lay.addWidget(line)
        h = QHBoxLayout(); h.addWidget(QLabel(tr("Images"))); h.addStretch(1)
        self.scope = QComboBox(); self.scope.addItems([tr(x) for x in SCOPES])
        self.scope.model().item(1).setEnabled(bool(self.selected))
        h.addWidget(self.scope); lay.addLayout(h)
        self.with_images = QCheckBox(); lay.addWidget(self.with_images)
        self.blind = QCheckBox(tr("Blind: reviewers see nobody else's judgements"))
        self.blind.setChecked(study.blind); lay.addWidget(self.blind)
        self.scope.currentIndexChanged.connect(self._sizes); self._sizes()
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.ok = bb.addButton(tr("Create Packages…"), QDialogButtonBox.AcceptRole)
        self.ok.setProperty("class", "primary")
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._update_ok()

    def _row(self, name: str, sub: str, on: bool) -> None:
        cb = QCheckBox(f"{name}   {sub}" if sub else name); cb.setChecked(on)
        cb.toggled.connect(self._update_ok)
        self.checks[name] = cb; self.rows.addWidget(cb)

    def add_reviewer(self) -> None:
        name = self.new_name.text().strip()
        if not name:
            return
        if name in self.checks:
            self.checks[name].setChecked(True)
        else:
            self._row(name, tr("new key, signed by you"), True)
        self.new_name.clear(); self._update_ok()

    def _update_ok(self) -> None:
        if hasattr(self, "ok"):
            self.ok.setEnabled(any(c.isChecked() for c in self.checks.values()))

    def _images(self) -> list:
        i = self.scope.currentIndex()
        if i == 1:
            return [self.all[k] for k in self.selected if 0 <= k < len(self.all)]
        if i == 2:
            from ..state import Review
            from .batch import has_judgements
            return [x for x in self.all if not has_judgements(Review.load(x.folder, x.path))]
        return list(self.all)

    def _sizes(self) -> None:
        imgs = self._images()
        size = sum(x.path.stat().st_size for x in imgs if x.path.exists())
        self.with_images.setText(tr("Include the image files ({size}); without them the reviewer is asked "
                                    "where the images are").format(size=_mb(size)))

    def values(self) -> dict:
        return {"names": [n for n, c in self.checks.items() if c.isChecked()], "images": self._images(),
                "with_images": self.with_images.isChecked(), "blind": self.blind.isChecked()}


def import_summary(parent, reports: list[dict], disputed: int, kappa: dict, names: dict) -> bool:
    """What came back; True = start the conflict round."""
    d = QDialog(parent); d.setWindowTitle(tr("Import Review"))
    lay = QVBoxLayout(d)
    rows = "".join(
        f"<tr><td>{r['name']} {r['key_id']}</td><td align=right>{r['judgements']}</td>"
        f"<td align=right>{r['drawn_matched'] + r['drawn_new']}</td><td>{r['version']}"
        f"{(' ' + tr('outdated')) if r['outdated'] else ''}{'' if r['key_ok'] else ' ' + tr('unknown key')}</td></tr>"
        for r in reports)
    head = f"<tr><th align=left>{tr('Reviewer')}</th><th>{tr('Judgements')}</th><th>{tr('Drawn')}</th><th align=left>{tr('Version')}</th></tr>"
    lay.addWidget(QLabel(f"<table cellspacing=6>{head}{rows}</table>"))
    m = sum(r["drawn_matched"] for r in reports); n = sum(r["drawn_new"] for r in reports)
    note = QLabel(tr("Drawn nuclei that match an existing one (IoU ≥ 0.5) count as a vote for it: "
                     "{m} matched, {n} new.").format(m=m, n=n)); note.setWordWrap(True); note.setProperty("class", "muted")
    lay.addWidget(note)
    for r in reports:
        if r["outdated"]:
            w = QLabel(tr("{name}'s package is for version {v}; the study is at a newer version. "
                          "The judgements were taken back anyway.").format(name=r["name"], v=r["version"]))
            w.setWordWrap(True); w.setObjectName("banner"); lay.addWidget(w)
        if r["missing"]:
            w = QLabel(tr("Not found here: {names}").format(names=", ".join(r["missing"][:5])))
            w.setWordWrap(True); w.setObjectName("banner"); lay.addWidget(w)
    if kappa:
        lay.addWidget(QLabel("<b>" + tr("Agreement") + "</b>  " + "   ".join(
            f"{names.get(g, g)} κ {v:.2f}" for g, v in kappa.items())))
    lay.addWidget(QLabel("<b>" + tr("{n} nuclei are disputed").format(n=disputed) + "</b>"))
    bb = QDialogButtonBox()
    later = bb.addButton(tr("Later"), QDialogButtonBox.RejectRole)
    go = bb.addButton(tr("Start Conflict Round"), QDialogButtonBox.AcceptRole); go.setProperty("class", "primary")
    go.setEnabled(disputed > 0); later.clicked.connect(d.reject); go.clicked.connect(d.accept)
    lay.addWidget(bb)
    return d.exec() == QDialog.Accepted


def package_name(study, name: str) -> str:
    from ..study import _slug
    return f"{_slug(study.name)}_v{study.version}_{_slug(name)}.odrpkg"


def return_name(study) -> str:
    from ..study import _slug
    return f"{_slug(study.name)}_v{study.version}_{_slug(study.my_key['name'])}_back.odrpkg"


__all__ = ["SendDialog", "import_summary", "package_name", "return_name", "Path"]
