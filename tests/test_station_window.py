"""Station windows save through the chain (spec 003 §8): version, prerequisites, review rounds.

Run: QT_QPA_PLATFORM=offscreen .venv/bin/python tests/test_station_window.py
"""

import helpers  # noqa: F401,E402  (first: temp HOME/APPDATA, Qt offscreen; never the real app data)
import os
import sys
from PySide6.QtCore import Qt
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["HOME"] = tempfile.mkdtemp()          # studies are written to the app folder under HOME

from PySide6.QtWidgets import QApplication

from PIL import Image
from nkreview.pipeline.graph import template
from nkreview.study import Study

app = QApplication.instance() or QApplication([])


def _study() -> Study:
    s = Study.from_dict({"name": "Station test", "target": "kern"})
    s.pipeline = template("two_stage").to_dict()
    s.save()
    return s


def test_review_rounds_reach_the_review_step():
    """One switch: pale nuclei separately at the end (3 rounds) or not (2)."""
    from nkreview.qt.station_window import StationWindow
    s = _study()
    w = StationWindow(None, s, "review")
    assert not w._changed() and w.pale_last.isChecked()
    assert "missed" in w.round_txt.text()
    w.pale_last.setChecked(False)
    assert "Pale" not in w.round_txt.text()
    assert w._changed()
    w.save()
    saved = w.saved
    assert saved.rounds["n"] == 2 and saved.version == 2
    node = next(n for n in saved.pipeline["nodes"] if n["type"] == "review")
    assert node["params"]["rounds"] == 2
    assert Study.load(saved.path).rounds["n"] == 2


def test_od_is_always_measured_and_needs_i0():
    from nkreview.qt.station_window import StationWindow
    s = _study(); s.measures = ["area"]; s.save()
    w = StationWindow(None, s, "measure")
    assert "od_mean" not in w._chips and w.i0.isChecked() and not w._changed()
    w._chips["area"].setChecked(False); w.save()
    assert w.saved.measures == [], "what the study stores is not filled in behind its back"


def test_probability_has_nothing_to_set():
    from nkreview.qt.station_window import StationWindow
    w = StationWindow(None, _study(), "probability")
    assert not w.hide_below.isEnabled() and not w.learn_after.isEnabled() and not w._changed()


def test_a_stored_switch_is_neither_shown_nor_rewritten():
    from nkreview.pipeline import Pipeline
    from nkreview.qt.station_window import StationWindow
    s = _study()
    for n in s.pipeline["nodes"]:
        n["enabled"] = n["type"] not in ("measure", "i0", "check", "review")
    s.save(); s = Study.load(s.path)
    flags = lambda st: [(n["id"], n.get("enabled", True)) for n in st.pipeline["nodes"]]
    want, print_ = flags(s), Pipeline.from_dict(s.pipeline).fingerprint()
    for key, change in (("measure", lambda w: w.thr.setValue(w.thr.value() + 5)),
                        ("review", lambda w: w.blind.setChecked(not w.blind.isChecked())),
                        ("detect", lambda w: w.edge.setValue(9))):
        w = StationWindow(None, s, key)
        assert not hasattr(w, "switch")
        change(w); w.save()
        s = Study.load(w.saved.path)
        assert flags(s) == want and Pipeline.from_dict(s.pipeline).fingerprint() == print_, key


def test_edge_margin_is_set_in_segmentation_and_nothing_else_changes():
    from nkreview import presets
    from nkreview.qt.station_window import StationWindow
    s = Study(name="Edge"); presets.apply(s, "nk"); s.save(); s = Study.load(s.path)
    w = StationWindow(None, s, "detect")
    assert w.edge.value() == 5
    w.edge.setValue(12)
    assert w._changed() and "wait for" not in w.warn.text(), w.warn.text()
    w.save()
    got = Study.load(s.path)
    assert got.settings.edge_margin == 12 and got.version == 2
    # the single legacy model stays as it is: saving must not send every image to segmentation again
    assert got.models == s.models and got.settings.cellpose.models_key == ""


# every setting the study form writes (StudyForm._collect, plus the Review step's edge
# margin), and the station that reaches it
STATION = {
    "images": ("folders", "delimiters", "roles"),
    "detect": ("method", "threshold", "debris_h", "min_cell_area", "max_cell_area", "cellpose.pixel_size",
               "cellpose.model", "cellpose.input", "cellpose.diameter", "cellpose.flow_threshold",
               "cellpose.cellprob_threshold",     # cellpose.*: per model in the ranked list
               "objectives", "edge_margin"),
    "measure": ("gray_mode", "main_od", "stain_preset", "stain_vectors", "i0_scope", "i0_fields",
                "i0_field_size", "i0_ring_inner", "i0_ring_outer", "i0_min", "i0_max", "i0_check",
                "i0_rel_pct", "od_high"),
    "labels": ("pos_threshold",),
}
IN_SETTINGS_DIALOG = ("name", "groups", "classify_folders")
NO_STATION = ("target",)        # whole cell or nucleus: chosen when a study is created, on purpose


def test_every_study_setting_is_listed_with_its_station():
    import inspect
    import re
    from nkreview.qt.station_window import StationView
    from nkreview.qt.studies import StudyForm
    src = inspect.getsource(StudyForm._collect)
    written = set(re.findall(r"\bst?\.(cellpose\.\w+|\w+)", src)) - {"cellpose", "settings", "apply_target"}
    listed = [k for keys in STATION.values() for k in keys]
    assert written | {"edge_margin"} == set(listed) | set(IN_SETTINGS_DIALOG) | set(NO_STATION)
    for station, keys in STATION.items():
        builder = inspect.getsource(getattr(StationView, f"_build_{station}"))
        for k in keys:
            assert k.split(".")[-1] in builder, (station, k)


def test_the_step_editor_is_gone_and_an_old_two_stage_study_still_opens():
    import importlib.util
    from nkreview.qt.app import MainWindow
    assert importlib.util.find_spec("nkreview.qt.pipeline_editor") is None
    s = _study()
    w = MainWindow(s); w.show(); app.processEvents()
    texts = [a.text() for m in w.menuBar().actions() if m.menu() for a in m.menu().actions()]
    assert "Segmentation…" in texts and not [t for t in texts if "Workflow Steps" in t], texts
    assert w.study.pipeline == s.pipeline
    assert w._settings_fields(), "the command palette still lists the settings"
    w.close()


def test_click_on_a_node_opens_its_station():
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from nkreview.qt.chain import GAP, Y, W, Chain
    c = Chain(); c.resize(1300, 300); c.show(); c.refresh(_study())
    got = []
    c.open_station.connect(got.append)
    app.processEvents()
    pt = c.view.mapFromScene(3 * (W + GAP) + W / 2, Y + 40)    # the fourth node: Review
    QTest.mouseClick(c.view.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(pt))
    assert got == ["review"], got



def test_every_station_builds_and_closes_unchanged():
    from nkreview.pipeline import stations as stn
    from nkreview.qt.station_window import StationView
    s = _study()
    for key in stn.KEYS:
        v = StationView(None, s, key)
        assert not v._changed(), key
        got = []
        v.closed.connect(lambda: got.append(1))
        v.save()                                   # nothing changed: closes, writes nothing
        assert got and v.saved is None, key



def test_clicks_inside_or_beside_do_not_close():
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from nkreview.qt.station_window import StationView
    v = StationView(None, _study(), "measure"); v.resize(1200, 800); v.show(); app.processEvents()
    got = []
    v.closed.connect(lambda: got.append(1))
    for pt in (QPoint(5, 5), QPoint(600, 400), QPoint(100, 300)):     # beside, preview, settings
        QTest.mouseClick(v, Qt.LeftButton, Qt.NoModifier, pt)
    assert not got and v.isVisible()


def test_workflow_opens_in_its_own_window_and_the_main_window_has_no_tabs():
    """2026-12-10: no Image/Workflow tabs; Settings › Study opens the workflow window, the station sits in it."""
    import time
    from PySide6.QtWidgets import QTabBar
    from nkreview.qt.app import MainWindow
    s = _study(); s.save()
    w = MainWindow(s); w.resize(1300, 850); w.show()
    end = time.time() + 1.5
    while time.time() < end:
        app.processEvents(); time.sleep(0.02)
    assert not [t for t in w.findChildren(QTabBar) if t.isVisible()]
    w.open_settings_popover(); app.processEvents()
    w._settings_pop.tiles["study"].click(); app.processEvents()
    wf = w.workflow_win
    assert wf is not None and wf.isVisible() and wf.isWindow()
    assert wf.parentWidget() is w and wf.windowType() == Qt.Tool      # stays above the main window
    w.open_station("images"); app.processEvents()
    v = w._station
    assert v.parent() is wf and v.geometry() == wf.rect()
    wf.close(); app.processEvents()                          # nothing changed: the station goes with it
    assert w._station is None and wf.station is None
    w.close()


def test_import_station_tree_short_names_and_separator_click():
    import tempfile as tf
    from pathlib import Path
    from nkreview.qt.station_window import StationView
    d = Path(tf.mkdtemp())
    names = ["2026-11-12-C2C12-Ki67-P2ME02R2-20x_013.tif", "2026-11-12-C2C12-Ki67-P2ME02R2-20x_014.tif",
             "2026-11-12-C2C12-P2ME02R2-20x_015.tif", "odd.tif"]
    for n in names:
        (d / n).write_bytes(b"")
    s = _study(); s.folders = [str(d)]; s.delimiters = ["-", "_"]
    s.roles = ["datum", "ignorieren", "ignorieren", "proband", "ignorieren", "bildnr"]
    v = StationView(None, s, "images"); v.resize(1200, 800); v.show(); app.processEvents()
    assert v.tree.topLevelItem(0).childCount() == 4
    t = v.names_table
    heads = [t.horizontalHeaderItem(c).text() for c in range(t.columnCount())]
    rows = {t.item(r, t.columnCount() - 1).text(): r for r in range(t.rowCount()) if t.item(r, t.columnCount() - 1)}
    short = rows["2026-11-12-C2C12-P2ME02R2-20x_015.tif"]
    assert t.item(short, heads.index("Subject")).text() == "P2ME02R2"      # Ki67 missing, still read
    assert t.item(0, 0).text().startswith("odd.tif: does not fit")       # does not fit: first, with the reason
    assert v.read_line.text() == "3 of 4 read"
    from PySide6.QtWidgets import QPushButton
    under = next(b for b in v.findChildren(QPushButton, "sepBox") if b.text() == "_")
    under.click(); app.processEvents(); app.processEvents()
    assert v._delims() == ["-"]
    v.cancel() if not v._changed() else None


# ── Segmentation station (plan task 6) ─────────────────────
CPSAM = {"name": "cpsam", "enabled": True, "params": {"input": "rgb", "flow": 0.4, "cellprob": 0.0}}
INSTANSEG = {"name": "instanseg", "enabled": True, "params": {}}


def _seg(models):
    from nkreview.qt.station_window import StationWindow
    s = _study(); s.models = [dict(m) for m in models]; s.sync_models_key(); s.save()
    w = StationWindow(None, s, "detect"); w.resize(1200, 800); w.show(); app.processEvents()
    return w


def test_segmentation_station_has_its_name_and_no_neighbour_links():
    from PySide6.QtWidgets import QLabel, QPushButton
    w = _seg([CPSAM])
    assert w.findChild(QLabel, "stationTitle").text() == "Segmentation"
    assert not [b for b in w.findChildren(QPushButton) if b.property("class") == "navLink"]


def test_opening_a_row_shows_only_that_models_settings():
    w = _seg([INSTANSEG, CPSAM])
    rows = w.ranks.rows
    assert [r.entry["name"] for r in rows] == ["instanseg", "cpsam"]
    assert not rows[1].settings_box.isVisible()
    rows[1].toggle_open(); app.processEvents()
    assert rows[1].settings_box.isVisible() and set(rows[1].fields) == {"input", "flow", "cellprob"}
    rows[0].toggle_open(); app.processEvents()
    assert rows[0].fields == {}                             # InstanSeg reads the image itself


def test_save_is_disabled_when_no_model_is_ticked():
    w = _seg([CPSAM])
    w.ranks.rows[0].check.setChecked(False); app.processEvents()
    assert not w.save_btn.isEnabled() and "Tick at least one model" in w.warn.text()
    w.ranks.rows[0].check.setChecked(True); app.processEvents()
    assert w.save_btn.isEnabled()


def test_catalogue_greys_out_models_that_cannot_run():
    from nkreview.detection import proposers
    keep = proposers.cellpose3_dir; proposers.cellpose3_dir = lambda: None
    try:
        w = _seg([CPSAM])
        acts = {a.data(): a for a in w.catalogue_menu().actions() if a.data()}
        assert not acts["cyto3"].isEnabled() and "needs Cellpose 3" in acts["cyto3"].text()
        assert not acts["cpsam"].isEnabled()                 # already in the list
        assert acts["instanseg"].isEnabled()
        acts["instanseg"].trigger(); app.processEvents()
        assert [r.entry["name"] for r in w.ranks.rows] == ["cpsam", "instanseg"]
    finally:
        proposers.cellpose3_dir = keep


def test_round_box_switches_between_agreement_and_paleness():
    w = _seg([CPSAM, {**INSTANSEG, "enabled": False}])
    assert w.pale_spin.isVisible() and not w.agree_spin.isVisible() and w.pale_spin.value() == 15
    assert not w.view_switch.isVisible()
    w.ranks.rows[1].check.setChecked(True); app.processEvents()
    assert w.agree_spin.isVisible() and not w.pale_spin.isVisible() and w.agree_spin.value() == 2
    assert w.view_switch.isVisible()


def test_run_result_shows_found_counts_and_rounds():
    import numpy as np
    w = _seg([CPSAM, INSTANSEG])
    a = np.zeros((100, 100), np.int32); a[10:20, 10:20] = 1
    b = a.copy(); b[60:70, 60:70] = 2
    w._ranked_done({"cpsam": a, "instanseg": b}, np.full((100, 100, 3), 200, np.uint8))
    assert [r.found.text() for r in w.ranks.rows] == ["1", "2"]
    assert (w.r1_n.text(), w.r2_n.text()) == ("1", "1")
    assert "InstanSeg only 1" in w.r2_sub.text()


def test_save_writes_models_in_rank_order_and_round_limits():
    from nkreview import segment
    w = _seg([CPSAM, INSTANSEG])
    w.ranks.move(1, 0); w.agree_spin.setValue(1); app.processEvents()
    w.save()
    s = w.saved
    assert [m["name"] for m in s.models] == ["instanseg", "cpsam"] and all("params" in m for m in s.models)
    assert s.rounds["agree_min"] == 1 and s.rounds["pale_grey"] == 15.0
    assert s.settings.cellpose.models_key == segment.models_key(s.models, s.rounds) != ""


def test_review_package_stations_are_read_only():
    from nkreview.qt.station_window import StationView
    s = _study()
    s.version, s.review_of = 3, {"owner": "Finn", "images": {}, "cache": tempfile.mkdtemp()}
    v = StationView(None, s, "measure"); v.resize(1200, 800); v.show(); app.processEvents()
    assert "Set by Finn, version 3" in v.lock.text()
    assert not v.save_btn.isVisible() and not v._sc.widget().isEnabled()
    v.close()


def test_segment_and_count_per_objective():
    from types import SimpleNamespace
    from PySide6.QtWidgets import QCheckBox
    from nkreview import presets, segment
    from nkreview.qt.station_window import StationView
    real = segment._read_camera_xmp
    segment._read_camera_xmp = lambda p: (0.32, "20×") if "20x" in Path(p).name else (0.65, "10×")
    try:
        folder = Path(tempfile.mkdtemp()).resolve()
        for n in ("a_20x_1.tif", "b_10x_1.tif"):
            Image.fromarray(helpers.synthetic_image()[0]).save(folder / n)
        s = Study(name="Objectives", folders=[str(folder)]); presets.apply(s, "ki67")
        s.settings.objectives = {"20×": {"min_d": 6.0, "keep": 1}}; s.save(); s = Study.load(s.path)
        host = SimpleNamespace(images=s.images(), idx=-1)
        before = s.path.read_bytes()
        w = StationView(None, s, "detect", app=host)
        assert [w.sizes[o][2].isChecked() for o in ("20×", "10×")] == [True, True]
        assert [w.sizes[o][3].isChecked() for o in ("20×", "10×")] == [True, True]
        w.save()
        assert s.path.read_bytes() == before, "nothing changed, nothing written"
        w = StationView(None, s, "detect", app=host)
        w.sizes["20×"][2].setChecked(False); w.sizes["10×"][3].setChecked(False)
        w.save()
        got = Study.load(w.saved.path)
        assert got.settings.objectives == {"20×": {"min_d": 6.0, "keep": 1, "segment": False},
                                           "10×": {"count": False}}, got.settings.objectives
        assert (got.settings.cellpose.models_key, got.models) == (s.settings.cellpose.models_key, s.models)
        w = StationView(None, got, "detect", app=host)
        assert not w.sizes["20×"][2].isChecked() and not w.sizes["10×"][3].isChecked()
    finally:
        segment._read_camera_xmp = real


def test_positive_above_od_adds_to_the_tables_and_nothing_else():
    """A real Ki67 export: off is today's tables, a value only adds positive/negative."""
    import csv
    import test_stage1_same as same
    from PySide6.QtWidgets import QLabel
    from nkreview.export import export_study
    from nkreview.qt.station_window import StationView
    folder = Path(tempfile.mkdtemp()).resolve()
    for n in range(2):
        Image.fromarray(same._cells_image(n)[0]).save(folder / f"P0{n + 1}_001.tif")
    s = same._study("ki67", folder); same._prepare(s, folder)

    def tables(st):
        out = export_study(st)["folder"]
        return {f: [{k: v for k, v in r.items() if k not in ("study_version", "folder")}    # every save counts up
                    for r in csv.DictReader((out / f).open(encoding="utf-8"))]
                for f in ("cells.csv", "images.csv", "summary.csv")}

    def set_pos(st, v):
        w = StationView(None, st, "labels")
        assert any("Ki67 classes do not change" in x.text() for x in w.findChildren(QLabel))
        w.pos.setValue(v); w.save()
        return Study.load(w.saved.path) if w.saved else st

    off = tables(s)
    on = set_pos(s, 0.2)
    assert on.settings.pos_threshold == 0.2 and on.settings.class_schema is None and on.label_groups == s.label_groups
    got = tables(on)
    changed = set()
    for f in off:
        assert len(off[f]) == len(got[f])
        for a, b in zip(off[f], got[f]):
            changed |= {(f, k) for k in b if a.get(k) != b[k]}
    counts = {f"{x}_{c}" for x in ("n", "share") for c in ("negative", "positive")}
    assert changed == {("cells.csv", "positive"), ("cells.csv", "class"),
                       ("images.csv", "n_negative"), ("images.csv", "n_positive"), ("images.csv", "share_positive")} | {
                       ("summary.csv", k) for k in counts}, sorted(changed)
    assert {r["positive"] for r in got["cells.csv"]} == {"True", "False"}
    assert tables(set_pos(on, 0.0)) == off


def test_classes_that_are_the_od_cut_are_not_frozen_by_saving():
    """An old study without a class scheme: saving Labels must not write one behind its back."""
    from nkreview.qt.station_window import StationView
    s = Study.from_dict({"name": "Old cut", "target": "kern", "settings": {"pos_threshold": 0.1}}); s.save()
    w = StationView(None, s, "labels")
    w.pos.setValue(0.2); w.save()
    got = Study.load(w.saved.path).settings
    assert got.pos_threshold == 0.2 and got.class_schema is None


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok   ", name)
