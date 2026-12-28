"""T052: send a package, two reviewers judge, return, merge per reviewer; a changed study.json
shows as changed; an older study version gives the outdated hint; images found by checksum.
Run: .venv/bin/python tests/test_package.py"""
import helpers  # noqa: F401
from helpers import circle, temp_study

import json
import shutil
import tempfile
import zipfile
from pathlib import Path

import numpy as np

from nkreview import objects as ob
from nkreview import package as pk
from nkreview.objects import MANUAL_ID_BASE
from nkreview.segment import _cp_paths, cache_dir
from nkreview.state import Review


def _owner_study():
    ob.set_me(None)                                   # the owner (an earlier test left a reviewer)
    s, folder = temp_study(2, name="Forte NK", blind=True)
    for img in sorted(folder.glob("*.tif")):
        npz, meta = _cp_paths(folder, img)
        m = np.zeros((200, 200), np.int32)
        m[circle(m.shape, 60, 60, 15)] = 1
        m[circle(m.shape, 140, 140, 15)] = 2
        np.savez_compressed(npz, masks=m)
        meta.write_text("{}", "utf-8")
        r = Review(); r.confirmed, r.discarded = [1], [2]
        r.save(folder, img)
    return s, folder


def _poly(cy, cx, r=15):
    t = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    return [[float(cx + r * np.cos(a)), float(cy + r * np.sin(a))] for a in t]


def _reviewer_copy(folder):
    """The reviewer's own copy of the images, in another layout."""
    root = Path(tempfile.mkdtemp()).resolve()
    for p in folder.glob("*.tif"):
        (root / "sub").mkdir(exist_ok=True)
        shutil.copyfile(p, root / "sub" / p.name)
    return root


def _judge(study, edit):
    pk.activate(study)
    for info in study.images():
        r = Review.load(info.folder, info.path)
        edit(r)
        r.save(info.folder, info.path)


def _round_trip():
    s, folder = _owner_study()
    out = Path(tempfile.mkdtemp())
    anna = pk.send(s, "Anna", out / "anna.odrpkg", s.images())
    ben = pk.send(s, "Ben", out / "ben.odrpkg", s.images())
    sa, rep_a = pk.open_package(out / "anna.odrpkg", _reviewer_copy(folder))
    sb, rep_b = pk.open_package(out / "ben.odrpkg", _reviewer_copy(folder))
    return s, folder, out, anna, ben, sa, rep_a, sb, rep_b


def test_reviewer_sees_no_judgements_and_owner_cache_is_untouched():
    s, folder, out, anna, ben, sa, rep_a, sb, rep_b = _round_trip()
    assert rep_a["status"] == "ok" and rep_a["found"] == 2 and not rep_a["missing"]
    assert sa.my_key["key_id"] == anna["key_id"] and sa.review_of["owner"]
    pk.activate(sa)
    info = sa.images()[0]
    assert not (info.folder / ".nk_cache").exists(), "the reviewer's image folder stays clean"
    r = Review.load(info.folder, info.path)
    assert r.confirmed == [] and r.discarded == [], "blind: the owner's judgements stay hidden"
    assert sa.blind


def test_return_and_merge_per_reviewer():
    s, folder, out, anna, ben, sa, rep_a, sb, rep_b = _round_trip()

    def anna_edit(r):
        r.confirmed = [1, 2]
        r.manual = [_poly(60, 62), _poly(30, 170)]          # one on nucleus 1, one new
        r.confirmed += [MANUAL_ID_BASE, MANUAL_ID_BASE + 1]
    _judge(sa, anna_edit)
    _judge(sb, lambda r: setattr(r, "discarded", [1]))
    pa, pb = pk.make_return(sa, out / "a_back.odrpkg"), pk.make_return(sb, out / "b_back.odrpkg")
    with zipfile.ZipFile(pa) as z:
        assert not any(n.startswith("images/") or n.startswith("cache/") for n in z.namelist())

    pk.activate(s)
    ra = pk.import_review(s, pa)
    rb = pk.import_review(s, pb)
    assert ra["key_ok"] and not ra["outdated"] and ra["drawn_matched"] == 2 and ra["drawn_new"] == 2
    img = sorted(folder.glob("*.tif"))[0]
    d = json.loads(Review.path(folder, img).read_text("utf-8"))
    ex = d["labels"]["exists"]
    assert set(ex["1"]["by"]) == {ob.OWNER, anna["key_id"], ben["key_id"]}
    assert ex["1"]["final"] is None and ex["2"]["final"] is None          # both disputed now
    new = [k for k, o in d["objects"].items() if o.get("drawn_by") == anna["key_id"]]
    assert len(new) == 1 and ex[new[0]]["by"][anna["key_id"]]["value"] == "nucleus"
    assert pk.disputes(s)["n"] == 4                                       # 2 images x 2 nuclei

    again = pk.import_review(s, pa)                                       # same reviewer again
    d2 = json.loads(Review.path(folder, img).read_text("utf-8"))
    assert again["drawn_new"] == 0 and len(d2["objects"]) == len(d["objects"])
    r = Review.load(folder, img)
    assert 1 in r.confirmed and 2 in r.discarded, "the owner's own view is unchanged"


def test_export_has_each_reviewer_and_kappa():
    from nkreview.export import _entry_cols, agreement_rows
    e = {"by": {ob.OWNER: {"value": "nucleus"}, "R-AAAA": {"value": "not"}}, "final": None}
    cols = _entry_cols("exists", e, {ob.OWNER: "Finn", "R-AAAA": "Anna"})
    assert cols["exists_Finn"] == "nucleus" and cols["exists_Anna"] == "not" and cols["exists_final"] is None
    s, folder, out, anna, ben, sa, rep_a, sb, rep_b = _round_trip()
    _judge(sa, lambda r: setattr(r, "confirmed", [1, 2]))
    pk.activate(s)
    pk.import_review(s, pk.make_return(sa, out / "a_back.odrpkg"))
    rows = agreement_rows(s)
    ex = next(r for r in rows if r["group"] == "exists")
    assert ex["method"] == "Cohen" and ex["reviewers"] == f"{pk.reviewer_names(s)[ob.OWNER]}, Anna" and ex["kappa"] == 0.0


def test_changed_study_and_outdated_package():
    s, folder = _owner_study()
    out = Path(tempfile.mkdtemp())
    pk.send(s, "Anna", out / "a.odrpkg", s.images())
    bad = out / "bad.odrpkg"
    with zipfile.ZipFile(out / "a.odrpkg") as zi, zipfile.ZipFile(bad, "w") as zo:
        for n in zi.namelist():
            data = zi.read(n)
            if n == "study.json":
                d = json.loads(data); d["settings"]["main_od"] = "changed"; data = json.dumps(d).encode()
            zo.writestr(n, data)
    sx, rep = pk.open_package(bad, _reviewer_copy(folder))
    assert rep["status"] == "changed"

    sa, _ = pk.open_package(out / "a.odrpkg", _reviewer_copy(folder))
    _judge(sa, lambda r: setattr(r, "confirmed", [1]))
    back = pk.make_return(sa, out / "back.odrpkg")
    pk.activate(s)
    s.version += 1; s.save()
    rep = pk.import_review(s, back)
    assert rep["outdated"] and rep["judgements"] == 2


def test_images_inside_the_package():
    s, folder = _owner_study()
    out = Path(tempfile.mkdtemp())
    pk.send(s, "Anna", out / "a.odrpkg", s.images(), with_images=True)
    sa, rep = pk.open_package(out / "a.odrpkg", None)
    assert rep["found"] == 2 and len(sa.images()) == 2


def _line(x, **kw):
    return {"x0": float(x), "y0": 10.0, "x1": float(x), "y1": 50.0, "auto": False, **kw}


def _lines(study):
    """The lines of the study's first image, as that side sees them."""
    pk.activate(study)
    i = sorted(study.images(), key=lambda i: i.path.name)[0]
    return [(w["x0"], w.get("by")) for w in Review.load(i.folder, i.path).widths]


def _add_line(study, x):
    """Through the window, as a reviewer draws it."""
    from PySide6.QtWidgets import QApplication
    from nkreview.qt.app import MainWindow
    app = QApplication.instance() or QApplication([])
    pk.activate(study)
    w = MainWindow(study); w.show()
    for _ in range(200):
        app.processEvents()
        if w.result is not None:
            break
        import time; time.sleep(0.02)
    w.add_width(_line(x))
    w.close()


def _with_owner_line(blind):
    s, folder = _owner_study()
    s.blind = blind; s.save()
    img = sorted(folder.glob("*.tif"))[0]
    r = Review.load(folder, img); r.widths = [_line(10)]; r.save(folder, img)
    return s, folder


def test_blind_packages_carry_no_lines():
    s, folder = _with_owner_line(blind=True)
    out = Path(tempfile.mkdtemp())
    pk.send(s, "Anna", out / "a.odrpkg", s.images())
    sa, _ = pk.open_package(out / "a.odrpkg", _reviewer_copy(folder))
    pk.activate(sa)
    assert _lines(sa) == []
    assert _lines(s) == [(10.0, None)], "the owner keeps the line"


def test_lines_go_there_and_back_once():
    from nkreview.export import export_study
    s, folder = _with_owner_line(blind=False)
    out = Path(tempfile.mkdtemp())
    anna = pk.send(s, "Anna", out / "a.odrpkg", s.images())
    ben = pk.send(s, "Ben", out / "b.odrpkg", s.images())
    sa, _ = pk.open_package(out / "a.odrpkg", _reviewer_copy(folder))
    sb, _ = pk.open_package(out / "b.odrpkg", _reviewer_copy(folder))
    ka, kb = anna["key_id"], ben["key_id"]
    _add_line(sa, 100); _add_line(sb, 150)
    pa, pb = pk.make_return(sa, out / "a_back.odrpkg"), pk.make_return(sb, out / "b_back.odrpkg")
    pk.activate(s)
    for p in (pb, pa, pa):
        pk.import_review(s, p)
    want = [(10.0, None), (150.0, kb), (100.0, ka)]
    assert _lines(s) == want, _lines(s)

    old = out / "old_back.odrpkg"                    # from the version before: no "widths" at all
    with zipfile.ZipFile(pa) as zi, zipfile.ZipFile(old, "w") as zo:
        for n in zi.namelist():
            data = zi.read(n)
            if n.startswith("reviews/"):
                d = json.loads(data); d.pop("widths", None); data = json.dumps(d).encode()
            zo.writestr(n, data)
    pk.import_review(s, old)
    assert _lines(s) == want, "nothing lost"

    pk.send(s, "Anna", out / "a2.odrpkg", s.images())            # a newer package keeps my own lines
    _add_line(sa, 120)
    sa2, _ = pk.open_package(out / "a2.odrpkg", _reviewer_copy(folder))
    pk.activate(sa2)
    got = _lines(sa2)
    assert sorted(got) == sorted(want + [(120.0, ka)]), got

    pk.activate(s)
    text = (export_study(s, only_reviewed=False)["folder"] / "widths.csv").read_text("utf-8")
    head, *rows = text.strip().split("\n")
    assert head.split(",")[-1] == "reviewer" and {r.split(",")[-1] for r in rows} >= {"Anna", "Ben"}
    s2, _folder = _with_owner_line(blind=False)
    assert "reviewer" not in (export_study(s2, only_reviewed=False)["folder"] / "widths.csv").read_text("utf-8")


def test_myotube_and_path_go_there_and_back():
    s, folder = _with_owner_line(blind=False)
    out = Path(tempfile.mkdtemp())
    key = pk.send(s, "Anna", out / "a.odrpkg", s.images())["key_id"]
    sa, _ = pk.open_package(out / "a.odrpkg", _reviewer_copy(folder))
    pk.activate(sa)
    img = sorted(sa.images(), key=lambda i: i.path.name)[0]
    r = Review.load(img.folder, img.path)
    r.widths.append(_line(100, by=key, myotube=2, path=[[1, 2], [41, 2]]))
    r.widths.append(_line(150, by=key))
    r.save(img.folder, img.path)
    back = pk.make_return(sa, out / "a_back.odrpkg")
    pk.activate(s)
    pk.import_review(s, back)
    mine = sorted(s.images(), key=lambda i: i.path.name)[0]
    got = Review.load(mine.folder, mine.path).widths
    assert got[1] == _line(100, by=key, myotube=2, path=[[1, 2], [41, 2]]), got
    assert "myotube" not in got[2] and "path" not in got[2] and got[0] == _line(10), got


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f(); print("ok   ", n)
