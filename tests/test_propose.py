"""Myotube studies: File › Segmentation finds myotubes itself (mockup 004-myotuben-berechnen.html).

Run: .venv/bin/python tests/test_propose.py
"""
import helpers  # noqa: F401  (first: temp HOME, offscreen)

import json
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image
from PySide6.QtWidgets import QApplication, QCheckBox, QLabel

from helpers import app, settle
from nkreview import presets
from nkreview import width as W
from nkreview.state import Review, tubes_path
from nkreview.study import MYOTUBES_PER_IMAGE, Study
from test_width import _tubes

LINES = [[(0, y), (700, y)] for y in (80, 190, 300, 410)]


def _ys(paths):
    return sorted(round(float(np.mean([y for _, y in p])) / 110) for p in paths)


def test_propose_finds_each_tube_once_and_the_same_seed_gives_the_same():
    img = _tubes(LINES)
    got = W.propose(img, 3, 4, 7)
    assert len(got) == 3 and len(set(_ys([t["path"] for t in got]))) == 3, "at most planned, no tube twice"
    assert all(len(t["lines"]) == 4 and all(25 < W.length_px(m) < 36 for m in t["lines"]) for t in got)
    assert got == W.propose(img, 3, 4, 7)
    assert len(W.propose(img, 10, 4, 7)) == 4, "only what is there"
    assert W.propose(img, 3, 4, 7, stop=lambda: True) is None
    wide = _tubes([[(0, 250), (700, 250)]], wd=105)          # points far from its centre lie on it too
    assert len(W.propose(wide, 10, 4, 7)) == 1


def test_propose_leaves_out_short_and_unsteady_tubes():
    assert W.propose(_tubes([[(100, 250), (200, 250)]]), 3, 4, 1) == []
    img, real = _tubes(LINES), W.lines_on
    W.lines_on = lambda g, path, n: [{**m, "x1": m["x0"], "y1": m["y0"] + (20 if k % 2 else 45)}
                                     for k, m in enumerate(real(g, path, n))]      # widths that do not agree
    try:
        assert W.propose(img, 3, 4, 1) == []
    finally:
        W.lines_on = real


def test_propose_avoids_own_and_deleted_tubes():
    img = _tubes(LINES)
    path = [[x, 190] for x in range(0, 701, 40)]
    own = [{**m, "myotube": 1, "path": path} for m in W.lines_on(img, path, 4)]
    hand = {"x0": 350.0, "y0": 285.0, "x1": 350.0, "y1": 315.0, "auto": False}
    got = W.propose(img, 10, 4, 7, own + [hand], [[[x, 410] for x in range(0, 701, 40)]])
    assert [round(np.mean([y for _, y in t["path"]])) // 10 for t in got] == [8], got
    assert len(W.propose(img, 2, 4, 7, own)) == 1, "own tubes count toward planned"


def test_taking_proposals_keeps_what_a_person_did_and_fills_up_to_planned():
    img = _tubes(LINES)
    tubes = W.propose(img, 3, 4, 7)
    ln = lambda y, **kw: {"x0": 350.0, "y0": y - 15.0, "x1": 350.0, "y1": y + 15.0, "auto": True, **kw}
    old = ln(80, myotube=1, path=[[0, 80], [700, 80]], chosen="program")
    own = ln(190, myotube=2, path=[[0, 190], [700, 190]])
    fixed = ln(300, myotube=3, path=[[0, 300], [700, 300]], chosen="program", fixed=True)
    theirs = ln(410, myotube=1, by="abc", path=[[0, 410], [700, 410]])
    out = W.take_proposals([old, own, fixed, theirs], [], tubes, 10)
    assert own in out and fixed in out and theirs in out and old not in out, "only untouched proposals are replaced"
    new = [m for m in out if W.is_proposal(m)]
    assert len({m["myotube"] for m in new}) == len(new) // 4 and not {m["myotube"] for m in new} & {2, 3}
    assert all(m["chosen"] == "program" and m["path"] and "by" not in m for m in new)
    assert not any(W.nearest(m["path"], 350, y)[0] < 15 for m in new for y in (190, 300)), "edited while computing"
    assert len({m.get("myotube") for m in W.take_proposals([own], [], tubes, 2) if not m.get("by")}) == 2
    gone = [t["path"] for t in tubes]
    assert W.take_proposals([own], gone, tubes, 10) == [own], "deleted while computing"


def test_an_old_review_file_is_not_changed_by_loading_and_saving():
    s, folder = _study()
    img = folder / "a.tif"
    rv = Review.load(folder, img); rv.widths = [{"x0": 1.0, "y0": 1.0, "x1": 1.0, "y1": 9.0, "auto": False}]
    rv.save(folder, img)
    before = Review.path(folder, img).read_bytes()
    Review.load(folder, img).save(folder, img)
    assert Review.path(folder, img).read_bytes() == before
    assert not {"removed", "computed"} & set(json.loads(before))


def _study(names=("a.tif",), planned=3, um=0.5):
    folder = Path(tempfile.mkdtemp()).resolve()
    for k, name in enumerate(names):
        Image.fromarray(_tubes(LINES[:4 - k % 2])).save(folder / name)
    s = Study(name=f"Auto {folder.name}", folders=[str(folder)])
    presets.apply(s, presets.MYOTUBE)
    s.myotubes_per_image, s.settings.cellpose.pixel_size = planned, um
    s.save()
    return Study.load(s.path), folder


def _window(s):
    from nkreview.qt.app import MainWindow
    app()
    w = MainWindow(s); w.resize(1400, 900); w.show(); settle(1)
    return w


def _wait(cond, seconds=60.0):
    end = time.monotonic() + seconds
    while not cond():
        assert time.monotonic() < end, "timed out"
        settle(.1)
    settle(.3)


def _dialog(w):
    from nkreview.qt.batch import BatchDialog
    return next((d for d in w.findChildren(BatchDialog) if d.isVisible()), None)


def _texts(widget):
    return "\n".join(x.text() for x in widget.findChildren(QLabel) if x.isVisibleTo(widget))


def _own(folder, name):
    rv = Review.load(folder, folder / name)
    return rv, {m["myotube"] for m in rv.widths}


def test_the_window_computes_all_images_also_those_never_opened():
    s, folder = _study(("a.tif", "b.tif"))
    w = _window(s)
    assert w._a_batch.isEnabled()
    assert w.tree.currentItem().toolTip(0).startswith("Not computed")
    w.open_batch(); d = _dialog(w)
    assert d.tree.headerItem().text(1) == "Myotubes" and d.start_btn.isEnabled()
    text = _texts(d)
    assert "Looks for 3 myotubes per image, 4 positions each." in text and "less often than long, sharp ones" in text
    assert d.count_label.text() == "2 selected, 2 to compute"
    assert any(c.text() == "Compute again on images that are already computed" for c in d.findChildren(QCheckBox))
    d._start()
    _wait(lambda: not d.worker.pending() and not w.running and d.n_done == 2)
    for name in ("a.tif", "b.tif"):
        rv, nums = _own(folder, name)
        assert rv.computed and len(nums) == 3 and all(W.is_proposal(m) for m in rv.widths)
        assert not tubes_path(folder, folder / name).exists()
    assert d.run_big.text() == "2 of 2 computed" and "3 myotubes" in d.run_list.item(1).text()
    assert w.review.widths and not w.undo_stack, "they show on the open image"
    assert w.tree.currentItem().toolTip(0).startswith("Computed, not reviewed")
    assert "3 proposed by the program." in _texts(w.widths_card)
    d.close()
    w.open_batch(); d = _dialog(w)
    assert d.count_label.text() == "0 selected, 0 to compute" and not d.start_btn.isEnabled()
    d.close(); w.close()


def test_computing_does_not_prepare_the_enhanced_view():
    """It takes four times as long as the search; Split and K make it when somebody opens it."""
    from nkreview.qt.worker import CellposeWorker
    from nkreview.segment import cached_contrast
    s, folder = _study()
    worker = CellposeWorker()
    assert worker._find_tubes(folder, folder / "a.tif", 3, 4)
    assert cached_contrast(folder, folder / "a.tif") is None
    worker.shutdown()


def test_a_finished_computation_waiting_in_the_cache_is_taken_on_opening():
    from nkreview.qt.worker import CellposeWorker
    s, folder = _study(("a.tif", "b.tif"))
    wk = CellposeWorker(); wk.lines = (3, 4)
    wk.set_queue([(folder, folder / "b.tif")], s.settings.cellpose)
    _wait(lambda: tubes_path(folder, folder / "b.tif").exists()); wk.shutdown()
    assert not Review.path(folder, folder / "b.tif").exists(), "the worker writes only the cache"
    w = _window(s)                                   # b is not the image shown
    rv, nums = _own(folder, "b.tif")
    assert rv.computed and len(nums) == 3 and not tubes_path(folder, folder / "b.tif").exists()
    w.close()


def test_an_image_edited_or_finished_while_computing_loses_nothing():
    s, folder = _study(("a.tif", "b.tif"))
    w = _window(s)
    wk = w.worker
    tubes = lambda name: {"tubes": W.propose(W._grey(np.asarray(Image.open(folder / name))), 3, 4, 5)}
    w.view.widthClicked.emit(100.0, 190.0); settle(.2)          # own tube, after the computation started
    mine = list(w.review.widths)
    tubes_path(folder, folder / "a.tif").write_text(json.dumps(tubes("a.tif")), "utf-8")
    rv = Review.load(folder, folder / "b.tif"); rv.reviewed = True; rv.save(folder, folder / "b.tif")
    tubes_path(folder, folder / "b.tif").write_text(json.dumps(tubes("b.tif")), "utf-8")
    for name in ("a.tif", "b.tif"):
        wk.finished.emit(str(folder / name))
    settle(.3)
    assert w.review.widths[:4] == mine and len({m["myotube"] for m in w.review.widths}) == 3
    assert Review.load(folder, folder / "a.tif").widths == w.review.widths
    assert Review.load(folder, folder / "b.tif").widths == []
    assert not list(tubes_path(folder, folder / "a.tif").parent.glob("*_tubes.json"))
    w.close()


def test_stop_reacts_inside_the_image_and_a_broken_image_fails_alone():
    s, folder = _study(("a.tif", "b.tif", "c.tif"), planned=30)
    (folder / "a.tif").write_bytes(b"not an image")
    w = _window(Study.load(s.path))
    w.open_batch(); d = _dialog(w)
    d._start()
    _wait(lambda: d.failed and w.running)
    assert d.stop_btn.text() == "Stop"
    t = time.monotonic(); d._stop()
    _wait(lambda: not w.running)
    assert time.monotonic() - t < 3
    assert "could not be computed" in d.run_list.item(0).text()
    assert [("not started" in d.run_list.item(k).text()) for k in (1, 2)] == [True, True]
    assert d.run_big.text().startswith("0 of 1 computed")
    assert not Review.load(folder, folder / "c.tif").computed and not tubes_path(folder, folder / "b.tif").exists()
    d.close(); w.close()


def test_select_all_leaves_finished_images_out():
    from nkreview.qt.batch import BatchDialog
    s, folder = _study(("a.tif", "b.tif"))
    rv = Review.load(folder, folder / "a.tif"); rv.reviewed = True; rv.save(folder, folder / "a.tif")
    w = _window(s)
    dlg = BatchDialog(w, s, w.images, w.worker)
    for mode in ("all", "unseg", "default"):
        dlg._select(mode)
        assert {Path(k).name for k in dlg.chosen()} == {"b.tif"}, mode
    dlg.close(); w.close()


def test_not_set_computes_nothing_and_a_new_study_looks_for_all():
    assert MYOTUBES_PER_IMAGE == W.ALL_FOUND
    s, folder = _study(planned=0)
    w = _window(s)
    w.find_and_review(); settle(.3)
    assert _dialog(w) is None and not w.worker.pending()
    w.open_batch(); d = _dialog(w)
    assert not d.start_btn.isEnabled() and "Myotubes per image is not set" in _texts(d)
    d.close(); w.close()


def test_correcting_fixes_the_tube_and_a_deleted_proposal_is_remembered():
    s, folder = _study(planned=2)
    w = _window(s)
    w.find_and_review()
    _wait(lambda: w.review.computed)
    d = _dialog(w)
    if d:
        d.close()
    n = w.lines.numbers()
    assert len(n) == 2 and w.lines.proposed() == set(n)
    badge = [i for i in w.view._width_items if hasattr(i, "rect")]
    from PySide6.QtCore import Qt
    assert badge and all(b.pen().style() == Qt.DashLine for b in badge)
    i, m = w.lines.of(n[0])[0]
    w.lines.drag(i, 1, m["x1"], m["y1"], m["x1"], m["y1"] + 6); settle(.2)
    assert all(m.get("fixed") for _, m in w.lines.of(n[0])) and w.lines.proposed() == {n[1]}
    path = w.lines.path_of(n[1])
    w.lines.select(n[1]); w.lines.delete(); settle(.2)
    assert w.review.removed == [path] and w.lines.numbers() == [n[0]]
    assert "The program looked for 2 and there are 1. Click missing ones." in _texts(w.widths_card)
    w.open_batch(); d = _dialog(w)
    d.force_cb.setChecked(True); d._select("all"); d._start()
    _wait(lambda: d.n_done == 1 and not w.running)
    rv = Review.load(folder, folder / "a.tif")
    assert [m for m in rv.widths if m["myotube"] == n[0]][0]["fixed"], "compute again keeps it"
    assert not any(W.nearest(m["path"], *p)[0] < 15 for m in rv.widths if W.is_proposal(m) for p in path[3:-3])
    d.close()
    w.lines.select(n[0]); w.lines.delete(); settle(.2)
    assert len(w.review.removed) == 2, "a corrected program tube is remembered too"
    w.close()


def _with_proposals(folder, name="a.tif", reviewed=False):
    ln = lambda y, **kw: {"x0": 350.0, "y0": y - 15.0, "x1": 350.0, "y1": y + 15.0, "auto": True,
                          "path": [[0, y], [700, y]], **kw}
    rv = Review.load(folder, folder / name)
    rv.widths = [ln(80, myotube=1, chosen="program"), ln(190, myotube=2),
                 ln(300, myotube=3, chosen="program", fixed=True)]
    rv.removed, rv.computed, rv.reviewed = [[[0, 410], [700, 410]]], True, reviewed
    rv.save(folder, folder / name)


def test_export_says_who_chose_and_reviewed_only_leaves_proposals_out():
    import pandas as pd
    from nkreview.export import export_study
    s, folder = _study()
    _with_proposals(folder)
    read = lambda only, f: pd.read_csv(export_study(s, only_reviewed=only)["folder"] / f)
    d = read(False, "widths.csv")
    assert list(d["chosen_by"]) == ["program", "person", "program"]
    assert read(False, "widths_images.csv")["n_program"][0] == 2
    assert list(read(True, "widths.csv")["myotube"]) == [2, 3]
    assert read(True, "widths_images.csv")["n_program"][0] == 1
    _with_proposals(folder, reviewed=True)
    assert len(read(True, "widths.csv")) == 3


def test_packages_send_only_what_someone_stands_for_and_returns_keep_it():
    from nkreview import package as pk
    from test_package import _reviewer_copy
    s, folder = _study()
    _with_proposals(folder)
    out = Path(tempfile.mkdtemp())
    key = pk.send(s, "Anna", out / "a.odrpkg", s.images())["key_id"]
    sa, _ = pk.open_package(out / "a.odrpkg", _reviewer_copy(folder))
    pk.activate(sa)
    img = sa.images()[0]
    r = Review.load(img.folder, img.path)
    assert [m["myotube"] for m in r.widths] == [2, 3] and not r.removed and not r.computed
    r.widths.append({"x0": 1.0, "y0": 1.0, "x1": 1.0, "y1": 9.0, "auto": True, "by": key, "myotube": 1,
                     "chosen": "program", "fixed": True})
    r.save(img.folder, img.path)
    back = pk.make_return(sa, out / "back.odrpkg")
    pk.activate(s)
    pk.import_review(s, back)
    got = Review.load(folder, folder / "a.tif")
    assert [m.get("by") for m in got.widths] == [None, None, None, key] and got.removed
    assert got.widths[3]["chosen"] == "program" and got.widths[3]["fixed"] is True


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f(); print("ok   ", n, flush=True)
