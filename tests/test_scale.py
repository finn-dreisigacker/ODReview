"""Myotube scale, "all found", minimum length and the found layer (mockup 004-myotuben-massstab.html).

Run: .venv/bin/python tests/test_scale.py
"""
import helpers  # noqa: F401  (first: temp HOME, offscreen)

import json
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from helpers import app, settle
from nkreview import presets
from nkreview import width as W
from nkreview.export import width_rows
from nkreview.state import Review, tubes_path
from nkreview.study import ImageInfo, Study
from test_propose import LINES, _study, _texts, _wait, _window
from test_width import _tubes

FIJI = 2.6208                                   # px/µm as Fiji reports it


def _station(study):
    from nkreview.qt.station_window import StationView
    app()
    return StationView(None, study, "measure")


def test_all_found_is_the_default_and_readable_for_an_older_version():
    from nkreview.qt.new_study import NewStudy
    app()
    folder = Path(tempfile.mkdtemp()).resolve()
    Image.fromarray(_tubes(LINES)).save(folder / "a.tif")
    d = NewStudy(); d.set_folder(folder); d.choose("myotube")
    assert "all myotubes" in d.next.text() and "-1" not in d.next.text()
    d.px.spin.selectAll(); QTest.keyClicks(d.px.spin, "2,6208")
    assert "262 px" in d.px.info.text() and "0.381563" in d.px.info.text()
    d.start()
    s = Study.load(d.study.path)
    assert s.myotubes_per_image == W.ALL_FOUND < 0, "an older version clamps it to 0 = not set, no error"
    assert f"{1 / s.settings.cellpose.pixel_size:.4f}" == "2.6208"
    stored = json.loads(s.path.read_text("utf-8"))
    assert "min_length_um" not in stored
    stored["myotubes_per_image"] = 10
    assert Study.from_dict(stored).myotubes_per_image == 10, "existing studies keep theirs"


def test_measure_station_leaves_an_untouched_study_alone_and_shows_fiji_again():
    s, folder = _study()
    s.settings.cellpose.pixel_size = round(1 / FIJI, 8); s.myotubes_per_image = 10; s.save()
    s = Study.load(s.path)
    before, version = s.path.read_bytes(), s.version
    v = _station(s)
    assert f"{v.px.spin.value():.4f}" == "2.6208"
    v.px.unit.setCurrentIndex(v.px.unit.findData("umpx"))
    assert f"{v.px.spin.value():.6f}" == "0.381563" and not v._changed()
    v.px.unit.setCurrentIndex(v.px.unit.findData("pxum"))
    v.save()
    assert s.path.read_bytes() == before and Study.load(s.path).version == version
    v = _station(Study.load(s.path))
    v.tubes.setCurrentIndex(v.tubes.findData(W.ALL_FOUND)); v.minlen.setValue(150); v.save()
    got = Study.load(s.path)
    assert (got.myotubes_per_image, got.min_length_um) == (W.ALL_FOUND, 150) and got.version == version + 1
    assert got.settings.cellpose.pixel_size == round(1 / FIJI, 8)
    v = _station(got)
    v.px.spin.setValue(0)
    assert not v.minlen.isEnabled() and v.minlen.value() == 150, "kept for later"
    v.px.unit.setCurrentIndex(v.px.unit.findData("umpx")); v.px.spin.setValue(2.6208)
    assert "Is the unit right?" in v.px.note.text() and "38 px" in v.px.info.text()


def test_all_found_has_no_cap_and_compute_again_with_fewer_keeps_own_tubes():
    img = _tubes(LINES)
    tubes = W.propose(img, W.ALL_FOUND, 4, 7)
    assert len(tubes) == 4
    all_ = W.take_proposals([], [], tubes, W.ALL_FOUND)
    assert len({m["myotube"] for m in all_}) == 4
    mine = [{**m, "fixed": True} if m["myotube"] <= 2 else m for m in all_]
    out = W.take_proposals(mine, [], W.propose(img, 1, 4, 7, mine[:8]), 1)
    assert out == mine[:8]
    assert W.propose(img, W.ALL_FOUND, 4, 7, stop=lambda: True) is None
    from nkreview.qt.lines import tubes_text
    assert tubes_text(4, W.ALL_FOUND, finish=True) == "4 myotubes"


def test_minimum_length_reaches_search_card_and_table():
    img = _tubes(LINES)                                             # 700 px long at 0.5 µm/px: 350 µm
    assert W.propose(img, 9, 4, 7, min_um=400, um=0.5) == []
    assert len(W.propose(img, 9, 4, 7, min_um=400)) == 4, "without a pixel size the 20 % apply"
    path = [[0, 80], [300, 80]]                                     # 150 µm; 20 % of 700 px would take it
    assert not W.is_short(path, 700) and W.is_short(path, 700, 200, 0.5)
    s, folder = _study()
    rv = Review.load(folder, folder / "a.tif")
    rv.widths = [{"x0": 100.0, "y0": 65.0, "x1": 100.0, "y1": 95.0, "auto": True, "myotube": 1, "path": path}]
    rv.save(folder, folder / "a.tif")
    info = s.images()[0]
    assert not width_rows(info, rv, 0.5)[0]["check"] and width_rows(info, rv, 0.5, 200)[0]["check"]
    s.min_length_um = 200.0; s.save()
    w = _window(Study.load(s.path))
    assert "check" in "\n".join(x.text() for x in w.widths_card.findChildren(type(w.banner)))
    w.close()


def test_changed_settings_never_leave_old_proposals_looking_current():
    from nkreview.qt.worker import CellposeWorker
    s, folder = _study(("a.tif", "b.tif"))
    wk = CellposeWorker(); wk.lines = (3, 4, 0.0, 0.5, None)
    wk.set_queue([(folder, folder / "b.tif")], s.settings.cellpose)
    _wait(lambda: tubes_path(folder, folder / "b.tif").exists()); wk.shutdown()
    s.myotubes_per_image = 2; s.save()
    w = _window(Study.load(s.path))                                  # the cache is from 3 planned
    assert not tubes_path(folder, folder / "b.tif").exists() and Review.load(folder, folder / "b.tif").widths == []
    w.open_batch(); d = _dialog(w); d._start()
    _wait(lambda: d.n_done == 2 and not w.running); d.close()
    w.open_batch(); d = _dialog(w)
    assert d.count_label.text() == "0 selected, 0 to compute"; d.close()
    w.study.min_length_um = 100.0
    w.open_batch(); d = _dialog(w)
    assert d.count_label.text() == "2 selected, 2 to compute", d.count_label.text(); d.close()
    w._show_lines()
    settle(.3)
    assert "other settings" in _texts(w.widths_card)
    # reviews from before the settings were recorded get the old ones when a station saves
    rv = Review.load(folder, folder / "b.tif"); rv.computed = True; rv.save(folder, folder / "b.tif")
    new = Study.from_dict(w.study.to_dict(), w.study.file); new.myotubes_per_image = W.ALL_FOUND
    w.study.min_length_um = 0.0
    w._station_saved(new, "measure")
    got = Review.load(folder, folder / "b.tif").computed
    assert isinstance(got, str) and got.startswith("2/4"), got
    w.close()


def _dialog(w):
    from nkreview.qt.batch import BatchDialog
    return next(d for d in w.findChildren(BatchDialog) if d.isVisible())


def _bands(view):
    return [it for it in view._width_items if it.data(0) == "band"]


def test_key_i_shows_the_layer_from_the_first_to_the_last_line():
    s, folder = _study()
    w = _window(s)
    w.view.widthClicked.emit(350.0, 190.0); settle(.3)
    assert w.review.widths and not _bands(w.view) and not w.rail.buttons["layer"].isHidden()
    w.activateWindow()
    QTest.keyClick(w, Qt.Key_I); settle(.3)
    (band,) = _bands(w.view)
    xs = [(m["x0"] + m["x1"]) / 2 for m in w.review.widths]
    r = band.boundingRect()
    assert abs(r.left() - min(xs)) < 8 and abs(r.right() - max(xs)) < 8 and 25 < r.height() < 40, r
    assert band.isVisible() and w.rail.buttons["layer"].isChecked()
    QTest.keyClick(w, Qt.Key_Space); settle(.2)
    assert not any(it.isVisible() for it in w.view._width_items)
    QTest.keyClick(w, Qt.Key_Space); QTest.keyClick(w, Qt.Key_I); settle(.2)
    assert not _bands(w.view)
    w.close()
    cells, _ = helpers.temp_study(1, "Cells")
    w = _window(cells)
    assert w.rail.buttons["layer"].isHidden()
    was = w.cb_fields.isChecked()
    w.activateWindow(); QTest.keyClick(w, Qt.Key_I); settle(.2)
    assert w.cb_fields.isChecked() != was and not w.view.layer
    w.close()


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name, flush=True)
