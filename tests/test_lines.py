"""Myotube studies in the window: one click measures a tube, click selects, drag moves, Del deletes.

Run: .venv/bin/python tests/test_lines.py
"""
import helpers  # noqa: F401  (first: temp HOME, offscreen)

import tempfile
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from helpers import app, settle
from nkreview import presets
from nkreview import width as W
from nkreview.state import Review
from nkreview.study import Study
from test_width import _tubes

TUBES = [[(0, 150), (700, 150)], [(0, 350), (700, 350)]]


def _window(um=0.5, widths=()):
    from nkreview.qt.app import MainWindow
    app()
    folder = Path(tempfile.mkdtemp()).resolve()
    Image.fromarray(_tubes(TUBES)).save(folder / "a.tif")
    s = Study(name=f"Tubes {folder.name}", folders=[str(folder)])
    presets.apply(s, presets.MYOTUBE)
    s.myotubes_per_image, s.settings.cellpose.pixel_size = 2, um
    s.save()
    if widths:
        rv = Review.load(folder, folder / "a.tif"); rv.widths = list(widths); rv.save(folder, folder / "a.tif")
    w = MainWindow(Study.load(s.path)); w.resize(1400, 900); w.show(); settle(1)
    return w


def _at(w, x, y):
    return w.view.mapFromScene(QPointF(x, y))


def _click(w, x, y):
    QTest.mouseClick(w.view.viewport(), Qt.LeftButton, Qt.NoModifier, _at(w, x, y))
    settle(.1)


def _drag(w, a, b):
    port = w.view.viewport()
    QTest.mousePress(port, Qt.LeftButton, Qt.NoModifier, _at(w, *a))
    p = QPointF(_at(w, *b))
    QApplication.sendEvent(port, QMouseEvent(QEvent.MouseMove, p, port.mapToGlobal(p), Qt.NoButton, Qt.LeftButton,
                                             Qt.NoModifier))
    QTest.mouseRelease(port, Qt.LeftButton, Qt.NoModifier, _at(w, *b))
    settle(.1)


def _texts(w) -> str:
    return "\n".join(x.text() for kind in (QLabel, QPushButton) for x in w.widths_card.findChildren(kind)
                     if x.isVisibleTo(w.widths_card))


def _mid(m):
    return (m["x0"] + m["x1"]) / 2, (m["y0"] + m["y1"]) / 2


def test_one_click_measures_a_tube_and_the_next_one_is_the_next_myotube():
    w = _window()
    assert "No width on this image yet: click a myotube." in _texts(w)
    assert not w.rail.buttons["delete"].isEnabled()
    _click(w, 300, 150)
    got = w.review.widths
    assert len(got) == 4 and {m["myotube"] for m in got} == {1} and all(m["auto"] and m["path"] for m in got), got
    assert all(isinstance(c, int) for p in got[0]["path"] for c in p)
    assert w.lines.sel == (1, -1) and w.rail.buttons["delete"].isEnabled()
    assert w.img_done.text() == "1 myotube" and "1 of 2 myotubes" in w.status.text(), w.status.text()
    _click(w, 40, 150)                             # the same tube again, away from the lines
    assert len(w.review.widths) == 4 and w.lines.sel == (1, -1)
    _click(w, 300, 350)
    assert [m["myotube"] for m in w.review.widths] == [1] * 4 + [2] * 4
    t = _texts(w)
    assert "2 of 2 myotubes. Enter finishes the image." in t and "Over the myotube means" in t and "15.5" in t, t
    w.undo(); settle(.1)
    assert len(w.review.widths) == 4, "one tube is one undo step"
    assert Review.load(w.images[0].folder, w.images[0].path).widths == w.review.widths
    w.close()


def test_click_selects_delete_removes_and_esc_clears():
    w = _window()
    _click(w, 300, 150)
    lines = w.review.widths
    _click(w, *_mid(lines[1]))
    assert w.lines.sel == (1, 1) and "Del removes" in w.banner.text() and len(w.review.widths) == 4
    QTest.keyClick(w, Qt.Key_Backspace); settle(.1)
    assert len(w.review.widths) == 3 and w.lines.sel == (1, -1)
    assert "3 of 4" in _texts(w)
    QTest.keyClick(w, Qt.Key_Escape); settle(.1)
    assert w.lines.sel is None and w.banner.text() == "Click a myotube to measure it."
    QTest.keyClick(w, Qt.Key_Delete); settle(.1)
    assert len(w.review.widths) == 3, "nothing selected, nothing removed"
    _click(w, 40, 150)
    QTest.keyClick(w, Qt.Key_Delete); settle(.1)
    assert w.review.widths == [] and w.lines.sel is None
    w.close()


def test_dragging_a_line_slides_it_and_dragging_an_end_moves_one_edge():
    w = _window()
    _click(w, 300, 150)
    before = dict(w.review.widths[0])
    x, y = _mid(before)
    _drag(w, (x, y + 6), (x + 60, y + 40))
    m = w.review.widths[0]
    assert abs(_mid(m)[0] - x - 60) < 4 and abs(_mid(m)[1] - 150) < 3 and abs(W.length_px(m) - 30) < 3, m
    assert abs(m["x1"] - m["x0"]) < 3 and m["auto"] is False and m["myotube"] == 1 and m["path"]
    top = min((("x0", "y0"), ("x1", "y1")), key=lambda k: m[k[1]])
    other = ("x1", "y1") if top == ("x0", "y0") else ("x0", "y0")
    _drag(w, (m[top[0]], m[top[1]]), (m[top[0]] + 20, m[top[1]] - 10))
    n = w.review.widths[0]
    assert (n[other[0]], n[other[1]]) == (m[other[0]], m[other[1]]), "the other edge stays"
    assert abs(W.length_px(n) - W.length_px(m) - 10) < 2 and abs(n[top[0]] - m[top[0]]) < 1, "direction kept"
    w.undo(); settle(.1)
    assert w.review.widths[0] == m, "one drag is one undo step"
    w.close()


def test_hand_lines_join_the_crossed_or_selected_tube_else_start_one():
    w = _window()
    _click(w, 300, 150)
    w.lines.escape()
    _drag(w, (400, 110), (400, 190))               # crosses tube 1
    assert w.review.widths[-1]["myotube"] == 1 and w.review.widths[-1]["auto"] is False
    assert w.review.widths[-1]["path"] and w.banner.text() == "Line added to myotube 1."
    _click(w, 300, 250)                            # nothing there
    assert w.lines.sel is None and w.banner.text() == "No myotube found here. Drag lines across it by hand."
    _drag(w, (100, 240), (100, 270))
    _drag(w, (200, 240), (200, 270))               # the new one stays selected
    assert [m["myotube"] for m in w.review.widths[-2:]] == [2, 2] and "path" not in w.review.widths[-1]
    w.close()


def test_old_lines_stay_unassigned_and_count_only_without_myotubes():
    ln = {"x0": 100.0, "y0": 135.0, "x1": 100.0, "y1": 165.0, "auto": False}
    w = _window(widths=[ln])
    assert "Not assigned" in _texts(w) and "Over the lines: none belongs to a myotube." in _texts(w)
    _click(w, 300, 350)
    assert "1 not assigned, not in the mean." in _texts(w)
    assert w.review.widths[0] == ln
    w.close()


def test_other_peoples_lines_are_only_shown():
    other = {"x0": 100.0, "y0": 135.0, "x1": 100.0, "y1": 165.0, "auto": False, "by": "R-X", "myotube": 1,
             "path": [[30, 150], [670, 150]]}
    w = _window(widths=[other])
    assert "No width on this image yet" in _texts(w) and w.img_done.text() == "0 myotubes"
    _click(w, 100, 150)                            # on their line: my own measurement of that tube
    assert len(w.review.widths) == 5 and w.lines.sel == (1, -1)
    QTest.keyClick(w, Qt.Key_Delete); settle(.1)
    assert w.review.widths == [other]
    w.close()


def test_rail_keys_card_and_px_warning():
    w = _window(um=0)
    rail = w.rail.buttons
    for k in ("approve", "reject", "unsure", "trim", "draw", "fields"):
        assert rail[k].isHidden(), k
    for k in ("select", "note", "width", "delete", "contrast", "outlines", "split", "fit", "undo"):
        assert not rail[k].isHidden(), k
    assert w.rail.seps[0].isHidden() and w.card.isHidden() and w.progress.isHidden() and w.b_more.isHidden()
    for key in (Qt.Key_2, Qt.Key_T, Qt.Key_C, Qt.Key_X, Qt.Key_U):
        QTest.keyClick(w, key)
    assert w.view._tool == "width"
    assert "No pixel size for this file" in _texts(w)
    opened = []; w.open_station = opened.append
    next(b for b in w.widths_card.findChildren(QPushButton) if b.text() == "Set pixel size").click()
    assert opened == ["measure"]
    w.set_tool("select"); assert w.banner.text() == "Select moves the picture. Press 4 (Width) to measure again."
    w.set_tool("note"); assert w.banner.text() == "Click to set a comment circle."
    assert w.tree.currentItem().toolTip(0).startswith("Not computed")
    w.close()


def test_split_shows_the_lines_on_the_right_too():
    w = _window()
    assert w.split_combo.currentData() == "contrast"
    w._prepare_contrast = lambda: None
    _click(w, 300, 150)
    w.toggle_split(); settle(.2)
    assert len(w.view2._width_items) == len(w.view._width_items) > 0
    w.toggle_split()
    w.close()


def test_an_own_line_under_someone_elses_can_still_be_picked():
    other = {"x0": 300.0, "y0": 135.0, "x1": 300.0, "y1": 165.0, "auto": False, "by": "R-X", "myotube": 1}
    w = _window(widths=[other, {**{k: v for k, v in other.items() if k != "by"}}])
    _click(w, 300, 150)
    assert w.lines.sel == (1, 1), w.lines.sel
    w.close()


def test_labels_stay_inside_the_picture():
    w = _window(widths=[{"x0": 694.0, "y0": 135.0, "x1": 694.0, "y1": 165.0, "auto": False, "myotube": 1}])
    w.lines.select(1)
    right = w.view.mapFromScene(QPointF(700, 0)).x()
    from PySide6.QtWidgets import QGraphicsSimpleTextItem
    labels = [i for i in w.view._width_items if isinstance(i, QGraphicsSimpleTextItem)]
    assert labels and all(w.view.mapFromScene(i.sceneBoundingRect().topLeft()).x() < right for i in labels)
    for i in labels:
        box = i.deviceTransform(w.view.viewportTransform()).mapRect(i.boundingRect())
        assert box.right() <= right + 1, (box.right(), right)
    w.close()


def test_finish_button_has_the_drawn_tick_only_in_myotube_studies():
    w = _window()
    assert not w.b_done.icon().isNull()
    w.review.reviewed = True; w._done_text()        # reads "↺ Undo Reviewed" now
    assert w.b_done.icon().isNull()
    w.review.reviewed = False
    w.study.object_type = "cell"; w._done_text()
    assert w.b_done.icon().isNull()
    w.close()


if __name__ == "__main__":
    import sys, traceback
    bad = 0
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            try:
                f(); print("ok   ", n)
            except Exception:
                bad += 1; print("FAIL ", n); traceback.print_exc()
    sys.exit(bad)
