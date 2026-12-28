"""Stage 1 ("one way") must not change a number: exports, the study after load+save, fingerprint,
model key, version and round 2 of seven studies, recorded on the code before stage 1
(tests/fixtures/stage1/). No model runs: the contours are written into the cache.

    bash one.sh tests/test_stage1_same.py
    .venv/bin/python tests/test_stage1_same.py --record    # only on the untouched code
"""
import helpers  # noqa: F401  (first: temp HOME, offscreen)

import csv
import inspect
import json
import math
import shutil
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path

import numpy as np
from PIL import Image

from helpers import circle

from nkreview import presets, segment
from nkreview.export import export_study
from nkreview.objects import MANUAL_ID_BASE, set_object_label
from nkreview.pipeline import Pipeline
from nkreview.state import Review
from nkreview.study import Study, pale_round, studies_dir

FIX = Path(__file__).parent / "fixtures" / "stage1"
CASES = ("nk", "treg", "ki67", "myotube", "old_schema1", "old_od_today", "old_two_stage")
NOT_COMPARED = {"folder", "folders", "app_version", "created_at"}
# (cy, cx, r, colour): brown of several strengths, one blue, one cut off by the image edge
CELLS = ((60, 60, 14, (150, 105, 75)), (60, 150, 14, (185, 150, 125)), (150, 60, 14, (110, 70, 45)),
         (150, 150, 14, (150, 150, 195)), (100, 3, 12, (140, 100, 70)), (105, 105, 12, (165, 125, 100)))


def _cells_image(seed: int):
    img = np.random.default_rng(seed).integers(216, 225, (200, 200, 1)).repeat(3, axis=2).astype(np.uint8)
    lab = np.zeros((200, 200), np.int32)
    for k, (cy, cx, r, rgb) in enumerate(CELLS, start=1):
        m = circle((200, 200), cy, cx, r)
        img[m] = np.array(rgb) - 5 * seed
        lab[m] = k
    lab[circle((200, 200), 105, 105, 12)] = 0          # the last one stays for the reviewer to draw
    return img, lab


def _tube_image():
    img = np.zeros((200, 200, 3), np.uint8)
    img[..., 1] = 40
    img[80:120, :, 1] = 180
    return img, np.zeros((200, 200), np.int32)


def _study(case: str, folder: Path) -> Study:
    """Load + save, as opening the study in the app does."""
    if case.startswith("old_"):
        d = json.loads((FIX / f"{case}.study.json").read_text("utf-8"))
        f = studies_dir() / f"{case}.json"
        f.write_text(json.dumps({**d, "folders": [str(folder)]}), "utf-8")
    else:
        s = Study(name=case, folders=[str(folder)], delimiters=["_"], roles=["proband", "bildnr"],
                  created_at="2026-01-01T00:00:00")
        presets.apply(s, case)
        if case in ("ki67", "myotube"):
            s.settings.cellpose.model = "instanseg"    # not whether `ft` is installed here
        if case == "myotube":
            s.settings.cellpose.pixel_size = 0.5
        s.save()
        f = s.path
    Study.load(f).save()
    return Study.load(f)


def _prepare(study: Study, folder: Path) -> None:
    """Contours as Segmentation leaves them, and one reviewer's work."""
    lines = [{"x0": 100.0, "y0": 80.0, "x1": 100.0, "y1": 120.0, "auto": True},
             {"x0": 20.0, "y0": 80.0, "x1": 50.0, "y1": 120.0, "auto": False}]
    for n, info in enumerate(study.images()):
        lab = _tube_image()[1] if study.object_type == "myotube" else _cells_image(n)[1]
        if study.object_type != "myotube":
            npz, meta = segment._cp_paths(info.folder, info.path)
            np.savez_compressed(npz, masks=lab.astype(np.uint16))
            meta.write_text(json.dumps(asdict(segment.params_for_image(info.path, study.settings.cellpose))), "utf-8")
        rv = Review.load(info.folder, info.path)
        if study.object_type == "myotube":
            rv.widths = lines[: 2 - n]
        else:
            rv.manual = [[[95, 95], [115, 95], [115, 115], [95, 115]]]
            rv.confirmed = [1, 2, 4, MANUAL_ID_BASE]
            rv.discarded = [3]
            for g in study.label_groups:
                for cid, c in zip((1, 2, MANUAL_ID_BASE), g["classes"][::-1] + g["classes"]):
                    set_object_label(rv.labels, g["key"], cid, c["key"])
            rv.widths = lines[:1] if n == 0 else []    # the width test tool in a cell study
        rv.reviewed = True
        rv.save(info.folder, info.path)


def _round2(study: Study) -> bool:
    takes_study = "study" in inspect.signature(pale_round).parameters      # stage 1 step 4 changes it
    return pale_round(study if takes_study else study.pipeline)


def result(case: str) -> dict:
    """{file name: content} of one case, everything machine-dependent left out."""
    folder = Path(tempfile.mkdtemp()).resolve()
    for n in range(2):
        img = _tube_image()[0] if case == "myotube" else _cells_image(n)[0]
        Image.fromarray(img).save(folder / f"P0{n + 1}_001.tif")
    study = _study(case, folder)
    _prepare(study, folder)
    out = export_study(study)["folder"]
    got = {}
    for f in sorted(out.glob("*.csv")):
        rows = list(csv.DictReader(f.open(encoding="utf-8"))) if f.stat().st_size > 2 else []
        got[f.name] = [{k: v for k, v in r.items() if k not in NOT_COMPARED} for r in rows]
    got["study.json"] = {
        "study": {k: v for k, v in study.to_dict().items() if k not in NOT_COMPARED},
        "fingerprint": Pipeline.from_dict(study.pipeline).fingerprint(),
        "models_key": study.settings.cellpose.models_key, "version": study.version, "pale_round": _round2(study)}
    shutil.rmtree(folder)
    return got


def differences(want, got, where="") -> list[str]:
    """Text exact, numbers to 0.0001."""
    if isinstance(want, dict) and isinstance(got, dict):
        return [d for k in sorted(want.keys() | got.keys(), key=str)
                for d in ([f"{where}/{k}: only on one side"] if (k in want) != (k in got)
                          else differences(want[k], got[k], f"{where}/{k}"))]
    if isinstance(want, list) and isinstance(got, list) and len(want) == len(got):
        return [d for i, (a, b) in enumerate(zip(want, got)) for d in differences(a, b, f"{where}/{i}")]
    if want == got:
        return []
    try:
        if not isinstance(want, bool) and math.isclose(float(want), float(got), rel_tol=0, abs_tol=1e-4):
            return []
    except (TypeError, ValueError):
        pass
    return [f"{where}: {want!r} became {got!r}"]


def test_same_numbers_as_before_stage_1():
    bad = []
    for case in CASES:
        want = json.loads((FIX / f"{case}.expected.json").read_text("utf-8"))
        if case == "myotube":          # the one wanted change of stage 1: no cells, so no empty cell tables
            for name in ("cells.csv", "images.csv", "summary.csv"):
                assert want.pop(name) == []
        bad += differences(want, json.loads(json.dumps(result(case))), case)
    assert not bad, f"{len(bad)} differences:\n" + "\n".join(bad[:20])


if __name__ == "__main__":
    if "--record" in sys.argv:
        for case in CASES:
            (FIX / f"{case}.expected.json").write_text(json.dumps(result(case), indent=1, sort_keys=True) + "\n", "utf-8")
            print("recorded", case)
    else:
        test_same_numbers_as_before_stage_1()
        print("ok    test_same_numbers_as_before_stage_1")
