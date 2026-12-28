"""Myotube width (test, off by default): edges from one click, lines by hand, export.

Run: QT_QPA_PLATFORM=offscreen .venv/bin/python tests/test_width.py
"""

import helpers  # noqa: F401,E402  (first: temp HOME/APPDATA, Qt offscreen; never the real app data)
import math
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

from nkreview import width as W


def _tube(angle_deg: float, wd: float, size: int = 400) -> np.ndarray:
    """A green tube of width `wd` through the centre, blurred, with noise (as in the Well 1 images)."""
    yy, xx = np.mgrid[0:size, 0:size]; a = math.radians(angle_deg)
    d = np.abs((xx - size / 2) * math.cos(a) + (yy - size / 2) * math.sin(a))
    g = ndi.gaussian_filter(np.where(d < wd / 2, 180.0, 40.0), 2) + np.random.default_rng(0).normal(0, 8, d.shape)
    return np.dstack([g * 0, g, g * 0]).clip(0, 255).astype(np.uint8)


def test_one_click_finds_both_edges_at_any_angle():
    for ang in (0, 30, 75, 120):
        for wd in (20, 40, 70):
            m = W.edges(_tube(ang, wd), 205, 190)           # off centre, near the edge for the thin ones
            assert m is not None and abs(W.length_px(m) - wd) < 2, (ang, wd, m)


def _tubes(lines, wd: float = 30, h: int = 500, w: int = 700) -> np.ndarray:
    """Green tubes of width `wd` along polylines [(x, y), ...], blurred, with noise."""
    off = np.ones((h, w), bool)
    for pts in lines:
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            n = int(math.hypot(bx - ax, by - ay)) * 2 + 1
            x, y = np.linspace(ax, bx, n).round().astype(int), np.linspace(ay, by, n).round().astype(int)
            keep = (x >= 0) & (x < w) & (y >= 0) & (y < h)
            off[y[keep], x[keep]] = False
    g = np.where(ndi.distance_transform_edt(off) <= wd / 2, 180.0, 40.0)
    g = ndi.gaussian_filter(g, 2) + np.random.default_rng(0).normal(0, 8, g.shape)
    return np.dstack([g * 0, g, g * 0]).clip(0, 255).astype(np.uint8)


def _wave(x):
    return 250 + 60 * math.sin(x / 130)


def _on(path, f, tol=4.0):
    return all(abs(y - f(x)) < tol for x, y in path)


def test_a_click_on_a_dark_nucleus_still_finds_the_tube():
    img = _tubes([[(0, 150), (700, 150)]])
    yy, xx = np.mgrid[:500, :700]
    for r, dark in ((6, 10), (9, 110)):          # a small hole, a nucleus
        a = img.copy(); a[(xx - 300) ** 2 + (yy - 150) ** 2 <= r * r] = dark
        path = W.trace(a, 300, 150)
        assert path and W.path_length(path) > 550, (r, path and W.path_length(path))


def test_a_straight_tube_is_followed_and_measured_square_to_it():
    img = _tubes([[(0, 100), (700, 400)]])
    path = W.trace(img, 350, 255)
    assert path is not None and _on(path, lambda x: 100 + x * 3 / 7) and W.path_length(path) > 500
    lines = W.lines_on(img, path, 4)
    assert len(lines) == 4 and all(abs(W.length_px(m) - 30) < 3 and m["auto"] for m in lines)
    for m in lines:
        cos = ((m["x1"] - m["x0"]) * 7 + (m["y1"] - m["y0"]) * 3) / (W.length_px(m) * math.hypot(7, 3))
        assert abs(cos) < 0.1, m
    xs = [(m["x0"] + m["x1"]) / 2 for m in lines]                    # at 1/5 … 4/5 of the path
    lo, hi = sorted((path[0][0], path[-1][0]))
    assert [round((x - lo) / (hi - lo), 1) for x in sorted(xs)] == [0.2, 0.4, 0.6, 0.8]


def test_a_curved_tube_is_followed():
    img = _tubes([[(x, _wave(x)) for x in range(0, 701, 10)]])
    path = W.trace(img, 350, _wave(350))
    assert path is not None and _on(path, _wave, 6) and W.path_length(path) > 550
    assert len(W.lines_on(img, path, 4)) == 4


def test_the_path_stays_on_the_clicked_tube_beside_another_and_across_one():
    two = _tubes([[(0, 200), (700, 200)], [(0, 245), (700, 245)]])
    assert _on(W.trace(two, 350, 200), lambda x: 200)
    cross = _tubes([[(0, 250), (700, 250)], [(200, 0), (500, 500)]])
    path = W.trace(cross, 150, 250)
    assert _on(path, lambda x: 250, 6) and max(x for x, _ in path) > 600


def test_the_path_ends_with_the_tube():
    img = _tubes([[(150, 250), (450, 250)]])
    path = W.trace(img, 300, 250)
    xs = [x for x, _ in path]
    assert 140 < min(xs) < 200 and 400 < max(xs) < 465, (min(xs), max(xs))


def test_nothing_found_on_noise_and_a_short_path_counts_as_nothing():
    flat = _tubes([])
    assert W.trace(flat, 350, 250) is None
    img = _tubes([[(300, 250), (380, 250)]])
    path = W.trace(img, 340, 250)
    assert path is None or W.lines_on(img, path, 4) == []


def test_a_tube_at_the_image_border():
    img = _tubes([[(0, 32), (700, 32)]])
    path = W.trace(img, 350, 32)
    assert path is not None and _on(path, lambda x: 32) and all(0 <= x < 700 for x, _ in path)
    assert len(W.lines_on(img, path, 4)) == 4
    W.trace(img, 3, 3), W.trace(img, 699, 32)                      # corners: no error


def test_a_tiff_with_alpha_measures_the_green_channel():
    from nkreview.state import load_image
    rgb = _tubes([[(0, 250), (700, 250)]])
    f = Path(tempfile.mkdtemp()) / "a.tif"
    Image.fromarray(np.dstack([rgb, np.full(rgb.shape[:2], 255, np.uint8)]), "RGBA").save(f)
    img = load_image(f)
    m = W.edges(img, 350, 250)
    assert img.shape == (500, 700, 3) and abs(W.length_px(m) - 30) < 2, (img.shape, m)


def test_the_stored_path_is_short_and_points_are_found_on_it():
    path = [(float(x), 100.0) for x in range(10, 511, 10)]
    small = W.simplify(path)
    assert small[0] == [10, 100] and small[-1] == [510, 100] and len(small) == 14
    assert W.nearest(small, 110, 130) == (30.0, 100.0)
    assert W.is_short(small, 2592) and not W.is_short(small, 2000)


def test_mean_over_myotube_means_and_numbers():
    ln = lambda n, m=None: {"x0": 0, "y0": 0, "x1": n, "y1": 0, **({"myotube": m} if m else {})}
    s = W.summary([ln(10, 1), ln(20, 1), ln(30, 1), ln(40, 3), ln(99)], 0.5)
    assert s == {"over": "myotubes", "n": 2, "mean": 15.0, "sd": math.sqrt(50), "unassigned": 1}
    assert W.summary([ln(10), ln(20)]) == {"over": "lines", "n": 2, "mean": 15.0, "sd": math.sqrt(50), "unassigned": 2}
    assert W.summary([ln(10, 1)])["sd"] is None and W.summary([])["mean"] is None
    assert W.free_number([ln(1, 1), ln(1, 3)]) == 2 and W.free_number([]) == 1


def test_no_edge_on_a_flat_image():
    assert W.edges(np.full((200, 200, 3), 120, np.uint8), 100, 100) is None


def test_label_in_um_or_px():
    m = {"x0": 0, "y0": 0, "x1": 30, "y1": 40}
    assert W.label(m, 0.382) == "19.1 µm" and W.label(m, 0) == "50 px"


def test_pixel_size_from_the_file_then_the_study_then_this_computer():
    assert W.um_per_px(0.2, 0.3, 0.4) == (0.2, "file")
    assert W.um_per_px(0.0, 0.3, 0.4) == (0.3, "study")
    assert W.um_per_px(0.0, 0.0, 0.4) == (0.4, "computer")
    assert W.um_per_px(0.0, 0.0, None) == (0.0, "")


def _line_study():
    from nkreview import presets
    from nkreview.state import Review
    from nkreview.study import Study
    folder = Path(tempfile.mkdtemp()).resolve()
    Image.fromarray(_tube(30, 40)).save(folder / "a.tif")
    s = Study(name=f"Lines {folder.name}", folders=[str(folder)])
    presets.apply(s, presets.MYOTUBE)
    s.settings.cellpose.pixel_size = 0.5
    s.save()
    rv = Review.load(folder, folder / "a.tif")
    rv.widths += [{"x0": 10.0, "y0": 10.0, "x1": 10.0, "y1": 50.0, "auto": False},
                  {"x0": 180.0, "y0": 200.0, "x1": 220.0, "y1": 200.0, "auto": True}]
    rv.save(folder, folder / "a.tif")
    return s


def test_stations_of_a_line_study():
    from PySide6.QtWidgets import QApplication, QLabel
    from nkreview.qt.station_window import StationView
    from nkreview.study import Study
    app = QApplication.instance() or QApplication([])
    from types import SimpleNamespace
    s = _line_study()
    host = SimpleNamespace(images=s.images(), idx=-1)
    views = {k: StationView(None, s, k, app=host) for k in ("detect", "probability", "review", "export",
                                                              "labels", "measure")}
    for k in ("detect", "probability", "review", "export"):
        assert views[k].save_btn.isHidden() and not views[k]._changed(), k
    assert not hasattr(views["detect"], "ranks") and views["detect"].lines_img.pixmap()
    assert not hasattr(views["review"], "pale_last") and not hasattr(views["review"], "blind")
    lab = views["labels"]
    assert not hasattr(lab, "lblind") and lab.quality.isChecked()
    assert "Positive above OD" not in [x.text() for x in lab.findChildren(QLabel)]
    m = views["measure"]
    assert not hasattr(m, "_chips") and m.px.um == 0.5 and not m._changed()
    row = [m.table.item(1, c).text() for c in range(m.table.columnCount())]
    assert m.table.rowCount() == 2 and row == ["2", "–", "click", "20.0 µm", "study"], row
    assert (m.tubes.currentData(), m.positions.currentData()) == (0, 4)
    m.tubes.setCurrentIndex(m.tubes.findData(3)); m.positions.setCurrentIndex(m.positions.findData(6))
    m.px.unit.setCurrentIndex(m.px.unit.findData("umpx")); m.px.spin.setValue(0.25)
    assert m.table.item(1, 3).text() == "10.0 µm"
    m.save()
    saved = Study.load(m.saved.path)
    assert saved.settings.cellpose.pixel_size == 0.25
    assert (saved.myotubes_per_image, saved.positions_per_myotube) == (3, 6)


def test_nothing_is_segmented_and_export_writes_widths_only():
    from PySide6.QtWidgets import QApplication
    from nkreview.export import export_study
    from nkreview.qt.app import MainWindow
    app = QApplication.instance() or QApplication([])
    s = _line_study()
    w = MainWindow(s); w.show(); _settle(app, 1.5)
    assert w._a_batch.isEnabled()                      # myotubes are looked for there
    w.close()
    out = export_study(s)["folder"]
    assert sorted(p.name for p in out.iterdir()) == ["settings.json", "widths.csv"]


def test_export_says_myotube_and_check_and_sums_up_per_image_and_person():
    import pandas as pd
    from nkreview.export import export_study
    from nkreview.state import Review
    s = _line_study()                                  # 400 px wide, 0.5 µm/px
    folder = Path(s.folders[0])
    rv = Review.load(folder, folder / "a.tif")
    ln = lambda n, **kw: {"x0": 0.0, "y0": 0.0, "x1": float(n), "y1": 0.0, "auto": True, **kw}
    long_, short = [[0, 0], [300, 0]], [[0, 0], [60, 0]]
    rv.widths = [ln(20, myotube=1, path=long_), ln(40, myotube=1, path=long_), ln(50, myotube=2, path=short),
                 ln(99), ln(10, myotube=1, by="R-X")]
    rv.reviewed = True
    rv.save(folder, folder / "a.tif")
    out = export_study(s)["folder"]
    d = pd.read_csv(out / "widths.csv")
    assert list(d.columns)[-11:] == ["line", "myotube", "x0", "y0", "x1", "y1", "auto", "check", "width_px",
                                     "um_per_px", "width_um"] or d.columns[-1] == "reviewer", list(d.columns)
    assert list(d["myotube"].fillna(0)) == [1, 1, 2, 0, 1] and list(d["check"]) == [False, False, True, False, False]
    t = pd.read_csv(out / "widths_images.csv")
    assert list(t.columns)[-13:] == ["reviewed", "counted", "mean_over", "n_myotubes", "n_lines", "n_unassigned",
                                     "n_check", "width_um", "width_um_sd", "width_px", "um_per_px", "reviewer"][-13:] \
        or t.columns[-1] == "reviewer", list(t.columns)
    mine, theirs = t.iloc[0], t.iloc[1]
    assert (mine["mean_over"], mine["n_myotubes"], mine["n_lines"], mine["n_unassigned"], mine["n_check"]) == ("myotubes", 2, 4, 1, 1)
    assert mine["width_px"] == 40.0 and mine["width_um"] == 20.0 and round(mine["width_um_sd"], 2) == 7.07
    assert bool(mine["reviewed"]) and bool(mine["counted"]) and mine["um_per_px"] == 0.5
    assert (theirs["n_lines"], theirs["width_um"], theirs["reviewer"]) == (1, 5.0, "R-X") and pd.isna(theirs["width_um_sd"])


def _settle(app, s=1.0):
    end = time.time() + s
    while time.time() < end:
        app.processEvents(); time.sleep(0.02)


def test_tool_hidden_until_switched_on_then_draw_click_remove_and_export():
    from PySide6.QtWidgets import QApplication
    from nkreview.export import width_rows
    from nkreview.qt.app import MainWindow, _remember
    from nkreview.state import Review
    from nkreview.study import Study
    app = QApplication.instance() or QApplication([])
    folder = Path(tempfile.mkdtemp()).resolve()
    Image.fromarray(_tube(30, 40)).save(folder / "a.tif")       # not segmented, as a fluorescence image would be
    s = Study.from_dict({"name": "Myo", "target": "kern", "folders": [str(folder)]}); s.save()
    w = MainWindow(s); w.resize(1300, 850); w.show(); _settle(app, 2)
    assert w.rail.buttons["width"].isHidden(), "off by default"
    _remember(width_tool=True, width_um_px=0.5); w.apply_display_prefs()
    assert not w.rail.buttons["width"].isHidden()
    w.view.widthDrawn.emit(10.0, 10.0, 10.0, 50.0); _settle(app, 0.3)
    assert w.review.widths == [{"x0": 10.0, "y0": 10.0, "x1": 10.0, "y1": 50.0, "auto": False}]
    assert Review.load(folder, folder / "a.tif").widths == w.review.widths, "saved with the review"
    w.view.widthClicked.emit(200.0, 200.0); _settle(app, 0.3)
    assert len(w.review.widths) == 1, "a click finds nothing while the auto box is off"
    _remember(width_auto=True)
    w.view.widthClicked.emit(200.0, 200.0); _settle(app, 0.3)
    assert len(w.review.widths) == 2 and w.review.widths[1]["auto"]
    rows = width_rows(w.images[0], Review.load(folder, folder / "a.tif"))
    assert [r["width_um"] for r in rows][0] == 20.0 and abs(rows[1]["width_px"] - 40) < 2
    w.view.widthClicked.emit(10.0, 30.0); _settle(app, 0.3)     # on the first line: removes it
    assert len(w.review.widths) == 1 and w.review.widths[0]["auto"]
    w.undo(); _settle(app, 0.3)
    assert len(w.review.widths) == 2
    w.close()


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok   ", name)
