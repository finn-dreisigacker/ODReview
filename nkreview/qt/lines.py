"""Myotube studies in the main window (spec 004, mockup 004-myotuben-ansicht.html): one click
measures a tube, click selects, drag moves, Del deletes; the Widths card beside the image.
Only the own lines are selected and changed; in packages the others' are shown only."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QToolButton, QVBoxLayout, QWidget

from .. import width as W
from ..i18n import tr
from .icons import pixmap
from .style import T

NOT_FOUND = "No myotube found here. Drag lines across it by hand."
HIDDEN_RAIL = ("approve", "reject", "unsure", "trim", "draw", "fields")     # about nuclei and I₀


def tubes_text(u: int, planned: int, finish: bool = False) -> str:
    if not 0 < W.cap(planned) < float("inf"):        # not set, or all found: there is no "of y"
        return tr("1 myotube") if u == 1 else tr("{u} myotubes", u=u)
    if u > planned:
        return tr("{u} myotubes, {tm} planned", u=u, tm=planned)
    text = tr("{u} of {tm} myotubes", u=u, tm=planned)
    return text + tr(". Enter finishes the image.") if finish and u == planned else text


def _recall_um():
    from .app import _recall
    return _recall("width_um_px")


def _crosses(a, b, c, d) -> bool:
    def side(p, q, r):
        return np.sign((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]))
    return side(a, b, c) != side(a, b, d) and side(c, d, a) != side(c, d, b)


class Lines:
    def __init__(self, window):
        self.w = window
        self.sel: tuple[int, int] | None = None     # (myotube, 0 = none; line index, -1 = the whole myotube)
        self.msg = ""
        self.card = QFrame(objectName="widthCard")
        QVBoxLayout(self.card).setContentsMargins(12, 10, 12, 10)
        self.card.hide()

    # ── own lines ─────────────────────────────────────────
    @property
    def me(self):
        s = self.w.study
        return s.my_key["key_id"] if s is not None and s.review_of else None

    def own(self) -> list[tuple[int, dict]]:
        rv = self.w.review
        return [(i, m) for i, m in enumerate(rv.widths) if m.get("by") == self.me] if rv else []

    def numbers(self) -> list[int]:
        return sorted({m["myotube"] for _, m in self.own() if m.get("myotube")})

    def of(self, n: int) -> list[tuple[int, dict]]:
        return [(i, m) for i, m in self.own() if (m.get("myotube") or 0) == n]

    def path_of(self, n: int):
        return next((m["path"] for _, m in self.of(n) if n and m.get("path")), None)

    def proposed(self) -> set[int]:
        """The myotubes on this image the program chose and nobody confirmed or corrected."""
        if self.w.review is None or self.w.review.reviewed:
            return set()
        return {m["myotube"] for _, m in self.own() if m.get("myotube") and W.is_proposal(m)}

    def _fix(self, rv, n: int) -> None:
        """A correction: compute again leaves the whole tube alone from now on."""
        for m in rv.widths:
            if n and m.get("by") == self.me and m.get("myotube") == n and m.get("chosen") == "program":
                m["fixed"] = True

    def _stamp(self, m: dict) -> dict:
        return {**m, "by": self.me} if self.me else m

    def reset(self) -> None:
        self.sel, self.msg = None, ""

    # ── gestures ──────────────────────────────────────────
    def click(self, x: float, y: float) -> None:
        hit = self.w.view.tube_hit(x, y)
        if hit and hit[0] == "tube":
            return self.select(hit[1])
        if hit:
            return self.select(self.w.review.widths[hit[1]].get("myotube") or 0, hit[1])
        path = W.trace(self.w.img, x, y)
        found = W.lines_on(self.w.img, path, self.w.study.positions_per_myotube) if path else []
        if not found:
            self.sel, self.msg = None, tr(NOT_FOUND)
            return self.w._show_lines()
        n = self._measured(path)
        if n:
            return self.select(n)
        n, stored = W.free_number([m for _, m in self.own()]), W.simplify(path)
        self.sel, self.msg = (n, -1), ""
        self.w._edit(lambda rv: rv.widths.extend(self._stamp({**m, "myotube": n, "path": stored}) for m in found))

    def _measured(self, path) -> int:
        """The own myotube this path runs along, 0 if none: a tube is not measured twice."""
        for n in self.numbers():
            other = self.path_of(n)
            if not other:
                continue
            half = np.mean([W.length_px(m) for _, m in self.of(n)]) / 2
            for a, b in ((path, other), (other, path)):
                if np.mean([W.nearest(b, *p)[0] <= half for p in a]) > 0.5:
                    return n
        return 0

    def select(self, n: int, i: int = -1) -> None:
        self.sel, self.msg = (n, i), ""
        self.w._show_lines()

    def escape(self) -> None:
        self.reset()
        self.w._show_lines()

    def hand(self, m: dict) -> None:
        """A line drawn by hand joins the myotube whose path it crosses, else the selected one, else a new one."""
        a, b = (m["x0"], m["y0"]), (m["x1"], m["y1"])
        crossed = next((n for n in self.numbers() for path in [self.path_of(n)]
                        if path and any(_crosses(a, b, c, d) for c, d in zip(path, path[1:]))), 0)
        n = crossed or (self.sel[0] if self.sel and self.of(self.sel[0]) else 0) or W.free_number([o for _, o in self.own()])
        path = self.path_of(n)
        program = any(o.get("chosen") == "program" for _, o in self.of(n))
        line = self._stamp({**m, "myotube": n, **({"path": path} if path else {}),
                            **({"chosen": "program"} if program else {})})
        self.sel, self.msg = (n, -1), tr("Line added to myotube {n}.", n=n)

        def add(rv):
            rv.widths.append(line)
            self._fix(rv, n)
        self.w._edit(add)

    def moved(self, i: int, end: int, ax: float, ay: float, bx: float, by: float) -> dict:
        """Line i after a drag from a to b: end 0/1 moves that edge only, -1 slides the whole line."""
        m = self.w.review.widths[i]
        n = W.length_px(m) or 1.0
        ux, uy = (m["x1"] - m["x0"]) / n, (m["y1"] - m["y0"]) / n
        out = {**m, "auto": False}
        if end >= 0:
            x, y = m[f"x{end}"], m[f"y{end}"]
            s = (bx - x) * ux + (by - y) * uy
            out[f"x{end}"], out[f"y{end}"] = round(x + s * ux, 1), round(y + s * uy, 1)
            return out if W.length_px(out) >= 2 else dict(m)
        if m.get("path"):
            found = W.across(self.w.img, m["path"], W.nearest(m["path"], bx, by)[1])
            if found:
                return {**out, **{k: found[k] for k in ("x0", "y0", "x1", "y1")}}
        s = -(bx - ax) * uy + (by - ay) * ux      # no path (by hand): square to itself
        for k in ("x0", "x1"):
            out[k] = round(m[k] - s * uy, 1)
        for k in ("y0", "y1"):
            out[k] = round(m[k] + s * ux, 1)
        return out

    def drag(self, i: int, end: int, ax: float, ay: float, bx: float, by: float) -> None:
        line = self.moved(i, end, ax, ay, bx, by)
        n = line.get("myotube") or 0
        self.sel, self.msg = (n, i), ""

        def change(rv):
            rv.widths[i] = line
            self._fix(rv, n)
        self.w._edit(change)

    def delete(self) -> None:
        if self.sel is None:
            return
        n, i = self.sel
        if i >= 0:
            gone = {i}
            self.sel = (n, -1) if n and len(self.of(n)) > 1 else None
        else:
            gone, self.sel = {k for k, _ in self.of(n)}, None
        self.msg = ""
        tube = [m for _, m in self.of(n)]
        forget = bool(n) and {k for k, _ in self.of(n)} <= gone and any(m.get("chosen") == "program" for m in tube)

        def remove(rv):
            rv.widths[:] = [m for k, m in enumerate(rv.widths) if k not in gone]
            if forget:                                  # not proposed again
                rv.removed += [next(m["path"] for m in tube if m.get("path"))]
            else:
                self._fix(rv, n)
        self.w._edit(remove)

    # ── what the window says ──────────────────────────────
    def banner(self) -> str:
        tool = self.w.view._tool
        if tool == "select":
            return tr("Select moves the picture. Press 4 (Width) to measure again.")
        if tool == "note":
            return tr("Click to set a comment circle.")
        if self.msg:
            return self.msg
        rv = self.w.review
        if not self.sel and rv and not (rv.computed or rv.reviewed) and self.w.is_computing():
            return tr("Not computed yet. Click a myotube, or wait.")
        if self.sel:
            return tr("Drag a line along the tube, or one of its ends to fix an edge. Del removes.")
        return tr("Layer: width measured at the lines, the band between them is interpolated.") if self.w.view.layer \
            else tr("Click a myotube to measure it.")

    def draw(self) -> None:
        w = self.w
        w.view.set_tubes(w.review.widths, w._um_per_px(), self.sel, self.me, self.proposed(), w.study.min_length_um)

    # ── the Widths card ───────────────────────────────────
    def fill(self) -> None:
        lay = self.card.layout()
        while lay.count():
            old = lay.takeAt(0).widget()
            old.hide(); old.deleteLater()

        def label(text: str, cls: str = "") -> QLabel:
            lb = QLabel(text); lb.setWordWrap(True)
            if cls:
                lb.setProperty("class", cls)
            lay.addWidget(lb)
            return lb

        label(f"<b>{tr('Widths')}</b>")
        um = self.w._um_per_px()
        unit, dec = ("µm", 1) if um else ("px", 0)
        value = lambda m: W.length_px(m) * (um or 1)
        if not um:
            box = QFrame(objectName="widthWarn"); v = QVBoxLayout(box); v.setContentsMargins(10, 8, 10, 8)
            for text in ("No pixel size for this file, so widths are in px.", "Set it in the study's Measure step."):
                lb = QLabel(tr(text)); lb.setWordWrap(True); v.addWidget(lb)
            b = QPushButton(tr("Set pixel size")); b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(lambda: self.w.open_station("measure"))
            v.addWidget(b, 0, Qt.AlignLeft)
            lay.addWidget(box)
        own = self.own()
        rv, planned_tubes = self.w.review, self.w.study.myotubes_per_image
        stale = not rv.reviewed and W.outdated(rv.computed, self.w.study.proposal_key(
            self.w.images[self.w.idx].path, _recall_um()))
        if stale:
            label(tr("The program looked with other settings. File › Segmentation computes this image again."),
                  "muted")
        if not own:
            label(tr("The program found no myotube in this image. Click the myotubes yourself.") if rv.computed
                  else tr("No width on this image yet: click a myotube."), "muted").setAlignment(Qt.AlignCenter)
            return
        nums, proposed = self.numbers(), self.proposed()
        label(f"<b>{tubes_text(len(nums), planned_tubes, finish=True)}</b>")
        if proposed:
            label(tr("{n} proposed by the program. Delete wrong ones, click missing ones; Finish image confirms "
                     "the rest.", n=len(proposed)), "muted")
        if rv.computed and not (rv.reviewed or stale) and len(nums) < planned_tubes:
            label(tr("The program looked for {planned} and there are {n}. Click missing ones.",
                     planned=planned_tubes, n=len(nums)), "muted")

        def row(text: str, on: bool, pick, cells=(), delete=None, tip: str = "", mark=None) -> None:
            holder = QWidget(); h = QHBoxLayout(holder); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(6)
            if mark is not None:                        # who chose the tube: dashed = the program
                dot = QLabel()
                dot.setPixmap(pixmap("st_prop" if mark else "st_wait", T()["fg_secondary"], 12))
                dot.setToolTip(tr("Proposed by the program") if mark else tr("Yours"))
                dot.setAccessibleName(dot.toolTip())
                h.addWidget(dot)
            b = QPushButton(text, objectName="widthRow"); b.setFocusPolicy(Qt.NoFocus)
            b.setProperty("sel", on); b.clicked.connect(lambda _=False: pick())
            h.addWidget(b, 1)
            for cell, name in cells:
                lb = QLabel(cell, objectName=name); h.addWidget(lb)
            if delete:
                x = QToolButton(text="×"); x.setFocusPolicy(Qt.NoFocus); x.setToolTip(tip); x.setAccessibleName(tip)
                x.clicked.connect(lambda _=False: delete())
                h.addWidget(x)
            lay.addWidget(holder)

        def lines(n: int, group) -> None:
            for k, (i, m) in enumerate(group, start=1):
                def remove(i=i, n=n):
                    self.sel = (n, i); self.delete()
                how = tr("click") if m.get("auto") else tr("hand")
                row(f"    {k}", self.sel == (n, i), lambda i=i, n=n: self.select(n, i),
                    cells=((f"{value(m):.{dec}f}", "widthValue"), (how, "widthHow")), delete=remove,
                    tip=tr("Delete this line"))

        loose = self.of(0)
        if loose:
            n_text = tr("1 line") if len(loose) == 1 else tr("{n} lines", n=len(loose))
            row(tr("Not assigned"), self.sel is not None and self.sel[0] == 0, lambda: self.select(0),
                cells=((n_text, "widthHow"),))
            if not nums or (self.sel and self.sel[0] == 0):
                lines(0, loose)
        for n in nums:
            group, on = self.of(n), self.sel is not None and self.sel[0] == n
            path = self.path_of(n)
            short = bool(path) and W.is_short(path, self.w.img.shape[1], self.w.study.min_length_um, um)
            planned = self.w.study.positions_per_myotube
            count = tr("{n} of {m}", n=len(group), m=planned) if len(group) < planned else str(len(group))

            def remove(n=n):
                self.sel = (n, -1); self.delete()
            row(("▾ " if on else "▸ ") + tr("Myotube {n}", n=n), on, lambda n=n: self.select(n),
                cells=(([(tr("check"), "widthCheck")] if short else [])
                       + [(count, "widthHow"), (f"{np.mean([value(m) for _, m in group]):.{dec}f}", "widthValue")]),
                delete=remove if on else None, tip=tr("Delete myotube {n}", n=n),
                mark=n in proposed if rv.computed else None)
            if on:
                lines(n, group)
                if short:
                    label(tr("Short path: check the widths."), "muted")
        s = W.summary([m for _, m in own], um)
        over = s["over"] == "myotubes"
        stats = QWidget(); h = QHBoxLayout(stats); h.setContentsMargins(0, 6, 0, 0); h.setSpacing(8)
        for name, val in ((tr("Myotubes") if over else tr("Lines"), str(s["n"])),
                          (tr("Mean ({unit})", unit=unit), f"{s['mean']:.{dec}f}"),
                          (tr("SD ({unit})", unit=unit), "–" if s["sd"] is None else f"{s['sd']:.{dec}f}")):
            lb = QLabel(f"{name}<br><b>{val}</b>", objectName="widthStat"); h.addWidget(lb, 1)
        lay.addWidget(stats)
        note = tr("Over the myotube means, not over the lines.") if over else tr("Over the lines: none belongs to a myotube.")
        if over and s["unassigned"]:
            note += " " + tr("{k} not assigned, not in the mean.", k=s["unassigned"])
        label(note, "muted")
