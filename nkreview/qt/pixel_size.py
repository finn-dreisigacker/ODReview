"""A myotube study's pixel size, typed in Fiji's px/µm or in µm/px (mockup 004-myotuben-massstab.html).

Stored is µm/px (`um`), and only typing changes it: showing it, or switching the unit, never rounds
what is stored."""

from __future__ import annotations

from PySide6.QtCore import QLocale, Signal
from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ..i18n import tr

DECIMALS = 8            # of the stored µm/px: 2.6208 px/µm comes back as 2.6208


def px_per_um(um: float) -> str:
    return f"{1 / um:.4f}"


class _Spin(QDoubleSpinBox):
    """A decimal comma counts as a point."""
    def validate(self, text, pos):
        return super().validate(text.replace(",", "."), pos)

    def valueFromText(self, text):
        return super().valueFromText(text.replace(",", "."))


class PixelSize(QWidget):
    changed = Signal()

    def __init__(self, um: float, parent=None):
        from .app import _recall, _remember
        super().__init__(parent)
        self.um, self.file_um, self.computer_um = float(um or 0), 0.0, float(_recall("width_um_px") or 0)
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(4)
        h = QHBoxLayout(); h.setSpacing(6); v.addLayout(h)
        self.spin = _Spin(); self.spin.setFixedWidth(120); self.spin.setAccessibleName(tr("Pixel size"))
        self.spin.setLocale(QLocale.c()); self.spin.setSpecialValueText(tr("not set"))
        self.unit = QComboBox(); self.unit.setAccessibleName(tr("Unit"))
        self.unit.addItem("px/µm (Fiji)", "pxum"); self.unit.addItem("µm/px", "umpx")
        self.unit.setCurrentIndex(max(0, self.unit.findData(_recall("px_unit"))))
        h.addWidget(self.spin); h.addWidget(self.unit); h.addStretch(1)
        self.info = QLabel(""); self.info.setWordWrap(True); self.info.setProperty("class", "muted")
        self.note = QLabel(""); self.note.setWordWrap(True); self.note.setObjectName("widthWarn")
        v.addWidget(self.info); v.addWidget(self.note)
        self._show()
        self.spin.valueChanged.connect(self._typed)
        self.unit.currentIndexChanged.connect(lambda _: (_remember(px_unit=self.unit.currentData()), self._show()))

    def _fiji(self) -> bool:
        return self.unit.currentData() == "pxum"

    def _show(self) -> None:
        self.spin.blockSignals(True)
        self.spin.setDecimals(4 if self._fiji() else 6); self.spin.setRange(0, 1000 if self._fiji() else 20)
        self.spin.setSingleStep(0.01)
        self.spin.setValue((1 / self.um if self._fiji() else self.um) if self.um else 0)
        self.spin.blockSignals(False)
        self._describe()

    def _typed(self, value: float) -> None:
        self.um = round(1 / value if self._fiji() else value, DECIMALS) if value else 0.0
        self._describe()
        self.changed.emit()

    def set_file(self, um: float) -> None:
        """The size the image shown carries itself; it counts before this one."""
        self.file_um = um
        self._describe()

    def _describe(self) -> None:
        um, notes = self.um, []
        if um:
            same = f"{um:.6f} µm/px" if self._fiji() else f"{px_per_um(um)} px/µm"
            self.info.setText(tr("= {value}. A 100 µm scale bar is {n} px long.", value=same, n=round(100 / um)))
            if um > 1.5 or um < 0.05:
                notes.append(tr("100 µm would be {n} px. Is the unit right?", n=round(100 / um)))
        elif self.computer_um:
            self.info.setText(tr("Not set: the value from Settings › Display is used ({value} px/µm).",
                                 value=px_per_um(self.computer_um)))
        else:
            self.info.setText(tr("Not set: widths stay in px."))
        if self.file_um:
            notes.append(tr("This image's file says {um} µm/px ({px} px/µm). That counts first; your value is for "
                            "files without one.", um=f"{self.file_um:.4f}", px=px_per_um(self.file_um)))
        self.note.setText("\n".join(notes)); self.note.setVisible(bool(notes))
