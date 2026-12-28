"""New study in one window: what to measure, where the images are, then find and review.

Run: .venv/bin/python tests/test_new_study.py
"""
import helpers  # noqa: F401  (first: temp HOME, offscreen)

import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from helpers import app, settle, synthetic_image

from nkreview import labels as lb
from nkreview.study import Study, Template


def _folder(names):
    d = Path(tempfile.mkdtemp()).resolve() / "Scans"
    d.mkdir()
    for n in names:
        Image.fromarray(synthetic_image()[0]).save(d / n)
    return d


KI67 = [f"2026-08-27-C2C12-Ki67-{p}-20x_00{i}.tif" for p in ("FE01R3", "P2ME02R2") for i in (1, 2)]


def _dialog(folder=None, kind=None):
    app()
    from nkreview.qt.new_study import NewStudy
    d = NewStudy()
    if kind:
        d.choose(kind)
    if folder:
        d.set_folder(folder)
    return d


def test_every_preset_gives_valid_classes_and_survives_saving():
    from nkreview.presets import PRESETS, apply
    want = {"nk": ("zelle", []), "treg": ("zelle", ["foxp3"]), "ki67": ("kern", ["ki67"]), "myotube": ("kern", [])}
    assert [p["key"] for p in PRESETS] == list(want)
    for key, (target, groups) in want.items():
        s = Study(name=key); apply(s, key); s.save()
        s = Study.load(s.path)
        assert (s.target, [g["key"] for g in s.label_groups]) == (target, groups), key
        assert all(lb.validate(g, s.measures) == [] for g in s.label_groups), key
        assert s.models, key
    assert s.object_type == "myotube" and s.settings.cellpose.pixel_size == 0      # never the nucleus estimate


def test_changing_the_preset_leaves_nothing_of_the_one_before():
    from nkreview.presets import apply
    s = Study(name="x"); apply(s, "treg"); apply(s, "nk")
    n = Study(name="x"); apply(n, "nk")
    assert s.to_dict() == n.to_dict()


def test_ki67_grades_follow_the_od():
    from nkreview.presets import apply
    s = Study(name="x"); apply(s, "ki67"); g = s.label_groups[0]
    assert [c["label"] for c in g["classes"]] == ["0", "1+", "2+", "3+"]
    assert [lb.rule_value(g, lb.rule_inputs({"od": v}, {})) for v in (.05, .15, .25, .5)] == [c["key"] for c in g["classes"]]


def test_template_keeps_classes_and_kind():
    from nkreview.presets import apply
    s = Study(name="x"); apply(s, "ki67")
    t = Template.from_study(s, "T"); t.save()
    new = Study(name="y"); Template.load(t.path).apply_to(new)
    assert new.label_groups == s.label_groups and new.object_type == s.object_type


def test_dialog_reads_subjects_and_saves_a_ready_study():
    f = _folder(KI67); d = _dialog(f, "ki67")
    assert "4 images" in d.found.text() and "2 subjects" in d.found.text()
    d.start()
    assert d.result() == d.DialogCode.Accepted
    s = Study.load(d.study.path)
    assert s.name == "Scans" and s.folders == [str(f)] and {i.proband for i in s.images()} == {"FE01R3", "P2ME02R2"}
    d2 = _dialog(f, "ki67"); d2.start()
    assert d2.study.name == "Scans 2", "a second study on the same folder gets its own name"


def test_no_card_looks_chosen_at_first():
    d = _dialog(); d.show(); settle(.3)
    assert not any(c.hasFocus() or c.property("on") for c in d.cards.values())


def test_proposal_names_the_measure_in_plain_words():
    from nkreview.presets import apply
    from nkreview.qt.cellpanel import CellPanel
    app(); s = Study(name="x"); apply(s, "ki67"); p = CellPanel(); p.configure(s.measures, s.label_groups)
    p.show_cell({"cell": 1, "od": 0.2, "od_mean": 0.2, "status": "kept", "i0": 215.0, "i0_ok": True, "area_px": 100}, {"od_mean": 0.2},
                s=s.settings, chosen={"ki67": None}, proposed={"ki67": "weak"})
    assert "od_mean" not in p.proposal_note["ki67"].text() and "OD 0.20" in p.proposal_note["ki67"].text()


def test_dialog_says_what_is_missing():
    d = _dialog(); d.start()
    assert d.result() != d.DialogCode.Accepted and "measure" in d.problem.text()
    d.choose("nk"); d.start()
    assert "folder" in d.problem.text()
    d.set_folder(Path(tempfile.mkdtemp())); d.start()
    assert "No images" in d.problem.text() and d.result() != d.DialogCode.Accepted


def test_file_names_are_asked_only_when_not_read():
    asked = []
    for names, n in ((KI67, 0), (["img_001.tif", "img_002.tif"], 1)):
        d = _dialog(_folder(names), "ki67"); asked.clear()
        d.check_names = lambda: asked.append(1) or False       # the reviewer closes the window
        d.start()
        assert len(asked) == n
        assert (d.result() == d.DialogCode.Accepted) == (n == 0)


def test_pixel_size_is_asked_for_myotubes_without_one_only():
    f = _folder(KI67); d = _dialog(f, "ki67")
    assert d.px_row.isHidden()
    d.choose("myotube")
    assert not d.px_row.isHidden()
    d.px.unit.setCurrentIndex(d.px.unit.findData("umpx")); d.px.spin.setValue(0.382); d.start()
    assert Study.load(d.study.path).settings.cellpose.pixel_size == 0.382


def test_new_myotube_studies_start_with_five_myotubes_of_four_positions():
    f = _folder(KI67[:1]); d = _dialog(f, "myotube"); d.px.unit.setCurrentIndex(d.px.unit.findData("umpx")); d.px.spin.setValue(0.4); d.start()
    s = Study.load(d.study.path)
    assert (s.myotubes_per_image, s.positions_per_myotube) == (-1, 4)
    s.myotubes_per_image, s.positions_per_myotube = 7, 3; s.save()
    assert (Study.load(s.path).myotubes_per_image, Study.load(s.path).positions_per_myotube) == (7, 3)
    old = Study.from_dict({"name": "old", "object_type": "myotube"})
    assert (old.myotubes_per_image, old.positions_per_myotube) == (0, 4)
    d = _dialog(_folder(KI67), "ki67"); d.start()      # not written at the default: other studies stay as they were
    assert not {"myotubes_per_image", "positions_per_myotube"} & set(d.study.to_dict())


def test_every_myotube_image_opens_ready_to_measure_and_finishes_at_once():
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest
    from nkreview.presets import apply
    from nkreview.qt.app import MainWindow
    from nkreview.state import Review
    app(); f = _folder(KI67[:2]); s = Study(name="M2", folders=[str(f)]); apply(s, "myotube"); s.save()
    for info in Study.load(s.path).images():
        img = np.zeros((200, 200, 3), np.uint8); img[80:120, :, 1] = 200
        Image.fromarray(img).save(info.path)
    w = MainWindow(Study.load(s.path)); w.resize(1300, 850); w.show(); settle(1)
    for k in range(2):
        assert w.view._tool == "width" and w.view_combo.currentData() == "rgb", k
        QTest.mouseClick(w.view.viewport(), Qt.LeftButton, Qt.NoModifier, w.view.mapFromScene(QPointF(100, 100)))
        settle(.3)
        assert len(w.review.widths) == 4, "a click on the image measures the tube"
        here = w.idx
        w.enter_key(); settle(.3)
        assert Review.load(w.images[here].folder, w.images[here].path).reviewed, "one Enter finishes the image"
    w.close()


def test_summary_counts_the_reviewers_class_not_the_rule():
    from nkreview.export import label_counts, summarize
    from nkreview.presets import apply
    s = Study(name="x"); apply(s, "ki67")
    base = dict(status="kept", confirmed=True, od=.05, subject="A", group="", timepoint="", cell_type="", marker="", image="i")
    rows = [{**base, "ki67_rule": "negative", "ki67_final": "strong"}, {**base, "ki67_rule": "negative", "ki67_final": "negative"},
            {**base, "ki67_rule": "weak", "ki67_final": None}]
    [r] = summarize(rows, None, s.label_groups)
    assert (r["ki67_n_strong"], r["ki67_n_negative"], r["ki67_n_weak"], r["ki67_open"]) == (1, 1, 0, 1)
    assert r["ki67_share_strong"] == 0.5, "share of the judged ones"
    empty = label_counts([], s.label_groups)
    assert empty["ki67_n_strong"] == 0 and empty["ki67_share_strong"] is None


def test_class_judged_in_the_app_reaches_summary_and_images():
    import pandas as pd
    from nkreview.export import export_study
    from nkreview.objects import set_object_label
    from nkreview.presets import apply
    from nkreview.state import Review
    f = _folder(KI67[:1]); s = Study(name="E", folders=[str(f)]); apply(s, "ki67"); s.save(); s = Study.load(s.path)
    info = s.images()[0]; rv = Review.load(info.folder, info.path)
    rv.manual = [[[85, 85], [115, 85], [115, 115], [85, 115]]]; rv.reviewed = True
    from nkreview.objects import MANUAL_ID_BASE
    rv.confirmed = [MANUAL_ID_BASE]
    set_object_label(rv.labels, "ki67", MANUAL_ID_BASE, "negative")
    rv.save(info.folder, info.path)
    out = export_study(s)["folder"]
    for name in ("summary.csv", "images.csv"):
        d = pd.read_csv(out / name)
        assert d["ki67_n_negative"][0] == 1 and d["ki67_n_strong"][0] == 0, name


def test_find_and_review_starts_the_segmentation():
    from nkreview.presets import apply
    from nkreview.qt.app import MainWindow
    from nkreview.qt.batch import BatchDialog
    app(); f = _folder(KI67[:2]); s = Study(name="S", folders=[str(f)]); apply(s, "ki67"); s.save()
    w = MainWindow(Study.load(s.path)); w.show(); settle(1)
    queued = []; w.worker.set_queue = lambda items, *a, **k: queued.append(len(items))
    w.find_and_review(); settle(.2)
    assert queued == [2] and any(d.isVisible() for d in w.findChildren(BatchDialog))
    w.close()


def test_myotube_study_opens_with_the_width_tool_and_its_own_pixel_size():
    import pandas as pd
    from nkreview.export import export_study
    from nkreview.presets import apply
    from nkreview.qt.app import MainWindow
    from nkreview.qt.batch import BatchDialog
    app(); f = _folder(KI67[:1]); s = Study(name="M", folders=[str(f)]); apply(s, "myotube")
    s.settings.cellpose.pixel_size, s.myotubes_per_image = 0.5, 10; s.save(); s = Study.load(s.path)
    w = MainWindow(s); w.show(); settle(1)
    assert not w.rail.buttons["width"].isHidden()
    assert "Segmentation" not in w.banner.text()
    assert w.rail.buttons["width"].isChecked() and w.view._tool == "width", "the line below the image says: click"
    queued = []; w.worker.set_queue = lambda items, *a, **k: queued.append(len(items))
    w.find_and_review(); settle(.2)
    assert w.rail.buttons["width"].isChecked() and queued == [1], "the program looks for myotubes at once"
    for d in w.findChildren(BatchDialog):
        d.close()
    w.view.widthClicked.emit(100.0, 100.0); settle(.2)
    w.view.widthDrawn.emit(10.0, 10.0, 10.0, 50.0); settle(.2)
    assert w._um_per_px() == 0.5 and w.review.widths[-1]["x0"] == 10.0
    w.close()
    d = pd.read_csv(export_study(s)["folder"] / "widths.csv")
    assert d["width_um"].iloc[-1] == 20.0
    # another study: the tool is gone again
    s2 = Study(name="N", folders=[str(f)]); apply(s2, "nk"); s2.save()
    w = MainWindow(Study.load(s2.path)); w.show(); settle(.6)
    assert w.rail.buttons["width"].isHidden()
    w.close()


if __name__ == "__main__":
    import sys, traceback
    bad = 0
    for n, fn in list(globals().items()):
        if n.startswith("test_"):
            try:
                fn(); print("ok   ", n)
            except Exception:
                bad += 1; print("FAIL ", n); traceback.print_exc(limit=-2)
    sys.stdout.flush()
    sys.exit(bool(bad))
