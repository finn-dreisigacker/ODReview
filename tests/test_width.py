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


def test_no_edge_on_a_flat_image():
    assert W.edges(np.full((200, 200, 3), 120, np.uint8), 100, 100) is None


def test_label_in_um_or_px():
    m = {"x0": 0, "y0": 0, "x1": 30, "y1": 40}
    assert W.label(m, 0.382) == "19.1 µm" and W.label(m, 0) == "50 px"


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
