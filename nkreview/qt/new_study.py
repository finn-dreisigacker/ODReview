"""“New study” in one window: what to measure and where the images are; the preset brings the rest.
Every setting stays reachable under “Advanced settings” (studies.StudyWizard)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QListWidget, QPushButton, QVBoxLayout, QWidget,
)

from ..i18n import tr
from ..pipeline.stations import is_line
from ..presets import PRESETS, apply
from ..segment import image_pixel_size
from ..state import list_images
from ..study import MYOTUBES_PER_IMAGE, ROLE_PROBAND, Study, detect_delimiters, guess_roles, list_studies, list_templates, parse_name, tokenize
from . import icons
from .pixel_size import PixelSize
from .studies import StudyForm, StudyWizard, _Tile, fit_to_screen
from .style import T


class _Choice(_Tile):
    def __init__(self, preset: dict, on_click):
        super().__init__(on_click)
        self.setObjectName("choiceCard")
        self.setAccessibleName(tr(preset["title"])); self.setAccessibleDescription(tr(preset["sub"]))
        h = QHBoxLayout(self); h.setContentsMargins(14, 12, 14, 12); h.setSpacing(12)
        ic = QLabel(); ic.setPixmap(icons.pixmap(preset["icon"], T()["accent_primary"], 24)); h.addWidget(ic)
        v = QVBoxLayout(); v.setSpacing(1); h.addLayout(v, 1)
        v.addWidget(QLabel(tr(preset["title"]), objectName="tileTitle"))
        v.addWidget(QLabel(tr(preset["sub"]), objectName="tileSub", wordWrap=True))

    def set_on(self, on: bool) -> None:
        self.setProperty("on", on)
        self.style().unpolish(self); self.style().polish(self)


class NamesDialog(StudyForm, QDialog):
    """Which part of the file names is the subject, the marker, …"""

    def __init__(self, parent, study: Study):
        QDialog.__init__(self, parent)
        self.setWindowTitle(tr("File names")); fit_to_screen(self, 860, 460)
        self.study, self.editing, self._template = study, True, None       # editing: starts from the study's roles
        self.f_list = QListWidget(self); self.f_list.hide()
        self.f_list.addItems(study.folders)
        v = QVBoxLayout(self); v.setContentsMargins(20, 16, 20, 14)
        v.addWidget(self._names_box(), 1)
        bb = QDialogButtonBox()
        bb.addButton(tr("Cancel"), QDialogButtonBox.RejectRole)
        ok = bb.addButton(tr("Use these names"), QDialogButtonBox.AcceptRole); ok.setProperty("class", "primary")
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self._enter_names()

    def accept(self) -> None:
        self.study.delimiters, self.study.roles = self._delims(), self._roles()
        super().accept()


class NewStudy(QDialog):
    """`self.study` is saved after accept."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("New study")); fit_to_screen(self, 680, 520)
        self.kind = ""                          # a preset's key; "" = none, or a saved template
        self.folder: Path | None = None
        self.names: list[str] = []
        self.delimiters: list[str] = []
        self.roles: list[str] = []
        self.names_ok = False                   # read without a doubt, or looked at by the user
        self.study = Study(name="")
        v = QVBoxLayout(self); v.setContentsMargins(28, 22, 28, 20); v.setSpacing(10)

        v.addWidget(self._head("1", tr("What do you want to measure?")))
        grid = QGridLayout(); grid.setSpacing(10); v.addLayout(grid)
        self.cards = {}
        for i, p in enumerate(PRESETS):
            c = _Choice(p, lambda k=p["key"]: self.choose(k))
            self.cards[p["key"]] = c; grid.addWidget(c, i // 2, i % 2)
        self.templates = QComboBox(); self.templates.addItem(tr("Or use a saved template …"), None)
        for t in list_templates():
            self.templates.addItem(t.name, t)
        self.templates.currentIndexChanged.connect(lambda i: i > 0 and self._template_chosen())
        self.templates.setVisible(self.templates.count() > 1)
        v.addWidget(self.templates)

        v.addSpacing(8)
        v.addWidget(self._head("2", tr("Where are the images?")))
        box = QFrame(objectName="settingsCard"); h = QHBoxLayout(box); h.setContentsMargins(14, 10, 10, 10); h.setSpacing(12)
        ic = QLabel(); ic.setPixmap(icons.pixmap("folder", T()["accent_primary"], 22)); h.addWidget(ic)
        col = QVBoxLayout(); col.setSpacing(1); h.addLayout(col, 1)
        self.folder_name = QLabel(tr("No folder chosen"), objectName="tileTitle")
        self.found = QLabel(tr("Sub-folders are included."), objectName="tileSub", wordWrap=True)
        col.addWidget(self.folder_name); col.addWidget(self.found)
        self.b_names = QPushButton(tr("Check file names")); self.b_names.clicked.connect(lambda: self.check_names())
        self.b_names.hide(); h.addWidget(self.b_names)
        self.b_folder = QPushButton(tr("Choose folder")); self.b_folder.clicked.connect(self._pick); h.addWidget(self.b_folder)
        v.addWidget(box)
        self.file_um = 0.0
        self.px_row = QWidget(); pl = QHBoxLayout(self.px_row); pl.setContentsMargins(0, 0, 0, 0)
        pl.addWidget(QLabel(tr("The images do not say how large a pixel is. Pixel size:")))
        self.px = PixelSize(0)
        pl.addWidget(self.px, 1); self.px_row.hide()
        v.addWidget(self.px_row)
        self.px_known = QLabel("", objectName="tileSub", wordWrap=True); self.px_known.hide()
        v.addWidget(self.px_known)

        v.addSpacing(8)
        v.addWidget(self._head("3", tr("What happens next")))
        self.next = QLabel("", wordWrap=True); self.next.setMinimumHeight(54); self.next.setAlignment(Qt.AlignTop)
        v.addWidget(self.next)
        v.addStretch(1)
        self.problem = QLabel("", objectName="checkLine", wordWrap=True); self.problem.setProperty("bad", True)
        self.problem.hide(); v.addWidget(self.problem)
        foot = QHBoxLayout()
        adv = QPushButton(tr("Advanced settings")); adv.setProperty("class", "linkBtn"); adv.clicked.connect(self.advanced)
        cancel = QPushButton(tr("Cancel")); cancel.clicked.connect(self.reject)
        self.b_start = QPushButton(tr("Find and review")); self.b_start.setProperty("class", "primary")
        self.b_start.setDefault(True); self.b_start.clicked.connect(self.start)
        for b in (adv, cancel, self.b_folder, self.b_names):
            b.setAutoDefault(False)
        foot.addWidget(adv); foot.addStretch(1); foot.addWidget(cancel); foot.addWidget(self.b_start)
        v.addLayout(foot)
        self.b_start.setFocus()                 # else the first card has it and looks chosen
        self._refresh()

    @staticmethod
    def _head(n: str, text: str) -> QLabel:
        return QLabel(f"<b>{n}.  {text}</b>")

    # ── choices ──────────────────────────────────────────────
    def choose(self, kind: str) -> None:
        self.kind = kind
        self.templates.setCurrentIndex(0)
        self._refresh()

    def _template_chosen(self) -> None:
        self.kind = ""
        t = self.templates.currentData()
        if t.roles and self._read(t.delimiters, t.roles):
            self.delimiters, self.roles, self.names_ok = list(t.delimiters), list(t.roles), True
        self._refresh()

    def _pick(self) -> None:
        d = QFileDialog.getExistingDirectory(self, tr("Choose image folder"), str(self.folder or Path.home()))
        if d:
            self.set_folder(Path(d))

    def set_folder(self, folder: Path) -> None:
        self.folder = Path(folder)
        paths = list_images(self.folder)
        self.names = [p.name for p in paths]
        self.delimiters = detect_delimiters(self.names)
        self.roles = guess_roles(self.names, self.delimiters)
        self.names_ok = self._read(self.delimiters, self.roles)
        # shortcut: the first image stands for all; mixed folders need the size in the files
        self.file_um = image_pixel_size(paths[0]) if paths else 0.0
        if self.templates.currentIndex() > 0:
            self._template_chosen()
        self._refresh()

    def _read(self, delimiters: list[str], roles: list[str]) -> bool:
        """Every file name fits the roles and names a subject."""
        return bool(self.names) and ROLE_PROBAND in roles and all(
            len(tokenize(n, delimiters)) == len(roles) and parse_name(n, delimiters, roles)[ROLE_PROBAND] for n in self.names)

    def check_names(self) -> bool:
        s = Study(name="", folders=[str(self.folder)], delimiters=list(self.delimiters), roles=list(self.roles))
        if NamesDialog(self, s).exec() != QDialog.Accepted:
            return False
        self.delimiters, self.roles, self.names_ok = s.delimiters, s.roles, True
        self._refresh()
        return True

    def _refresh(self) -> None:
        self.problem.hide()
        for k, c in self.cards.items():
            c.set_on(k == self.kind)
        if self.folder is not None:
            self.folder_name.setText(self.folder.name); self.folder_name.setToolTip(str(self.folder))
            self.b_folder.setText(tr("Change"))
            n = len(self.names)
            subjects = {parse_name(x, self.delimiters, self.roles)[ROLE_PROBAND] for x in self.names} - {""}
            self.found.setText(
                tr("No images in this folder.") if not n else
                tr("{n} images, {s} subjects found in the file names", n=n, s=len(subjects)) if self.names_ok and subjects else
                tr("{n} images. The subjects are not clear from the file names.", n=n))
        self.b_names.setVisible(bool(self.names))
        self.px_row.setVisible(is_line(self.kind) and bool(self.names) and not self.file_um)
        self.px_known.setVisible(is_line(self.kind) and bool(self.names) and bool(self.file_um))
        self.px_known.setText(tr("The images say how large a pixel is ({um} µm/px), so nothing is asked.",
                                 um=f"{self.file_um:.4f}") if self.file_um else "")
        p = next((p for p in PRESETS if p["key"] == self.kind), None)
        text = tr(p["next"], n=tr("all")) if p else tr("The template's settings are used.") if self.templates.currentIndex() > 0 \
            else tr("Choose what to measure to see what the app does.")
        if self.kind in ("treg", "ki67"):
            text += " " + tr("The cut-offs behind the suggestions are starting values, so check them on your images.")
        self.next.setText(text)

    # ── finish ───────────────────────────────────────────────
    def _name(self) -> str:
        taken, base, n = {s.name for s in list_studies()}, self.folder.name if self.folder else "", 1
        name = base
        while name in taken:
            n += 1; name = f"{base} {n}"
        return name

    def _prepared(self) -> Study:
        s = Study(name=self._name(), folders=[str(self.folder)] if self.folder else [])
        if self.kind:
            apply(s, self.kind)
        else:
            self.templates.currentData().apply_to(s)
        if self.folder:
            s.delimiters, s.roles = list(self.delimiters), list(self.roles)
        if is_line(s):
            s.myotubes_per_image = MYOTUBES_PER_IMAGE
            if not self.px_row.isHidden():
                s.settings.cellpose.pixel_size = self.px.um
        return s

    def _missing(self) -> str:
        if not self.kind and self.templates.currentIndex() <= 0:
            return tr("Choose what you want to measure.")
        if self.folder is None:
            return tr("Choose the folder with the images.")
        return "" if self.names else tr("No images in this folder. Choose another one.")

    def start(self) -> None:
        why = self._missing()
        if why:
            self.problem.setText(why); self.problem.show()
            return
        if not self.names_ok and not self.check_names():
            return
        self.study = self._prepared()
        self.study.save()
        self.accept()

    def advanced(self) -> None:
        chosen = self.kind or self.templates.currentIndex() > 0
        w = StudyWizard(self, self._prepared() if chosen else None)
        if w.exec() == QDialog.Accepted:
            self.study = w.study
            self.accept()
