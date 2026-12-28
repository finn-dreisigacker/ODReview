"""Workflow chain: seven stations over the study's graph (spec 003 §8, research R10/R11)."""

import helpers  # noqa: F401,E402  (first: temp HOME/APPDATA, Qt offscreen; never the real app data)
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nkreview.pipeline import stations as stn
from nkreview.pipeline.graph import Pipeline, template
from nkreview.study import Study


def study(tpl: str | None = None, **kw) -> Study:
    s = Study.from_dict({"name": "t", "target": "kern", **kw})
    if tpl:
        s.pipeline = template(tpl).to_dict()
    return s


def test_every_node_belongs_to_one_station():
    for tpl in ("od_today", "two_stage"):
        s = study(tpl)
        st = stn.stations(s)
        assert [x["key"] for x in st] == list(stn.KEYS)
        owned = [n for x in st for n in x["nodes"]]
        assert sorted(owned) == sorted(n["id"] for n in s.pipeline["nodes"]), tpl
    two = {x["key"]: x for x in stn.stations(study("two_stage"))}
    assert len(two["detect"]["nodes"]) == 6 and two["measure"]["nodes"] == ["i0", "measure"]


def test_old_study_round_trip_without_loss():
    old = study(None, settings={"cellpose": {"model": "nuclei_ft"}, "pos_threshold": 0.1})
    before = json.dumps(old.pipeline, sort_keys=True)
    st = {x["key"]: x for x in stn.stations(old)}
    assert st["detect"]["summary"] == "nuclei_ft"
    assert "Class" in st["labels"]["summary"] or "pos_neg" in st["labels"]["summary"]
    for x in stn.stations(old):                    # applying what is shown changes nothing
        stn.apply(old, x["key"], {})
    assert json.dumps(old.pipeline, sort_keys=True) == before
    assert old.version == 1, "no change, no new version"


def test_on_or_off_follows_the_study_not_a_stored_switch():
    s = study("two_stage")
    for n in s.pipeline["nodes"]:
        n["enabled"] = n["type"] not in ("measure", "i0", "preprocess", "merge", "propose", "check")
    st = {x["key"]: x for x in stn.stations(s)}
    assert st["measure"]["enabled"] and st["detect"]["enabled"]
    assert not st["probability"]["enabled"] and st["probability"]["summary"] == "not available yet"
    assert st["labels"]["enabled"] is bool(st["labels"]["summary"] != "none")


def test_a_line_study_has_its_own_chain():
    from nkreview import presets
    want = {"images": "1 folder", "detect": "Line", "probability": "not for lines",
            "review": "by hand, no rounds", "labels": "Image quality", "measure": "Width", "export": "Widths table"}
    for p in presets.PRESETS:
        s = Study(name=p["key"], folders=["/tmp/x"])
        presets.apply(s, p["key"])
        st = stn.stations(s)
        got = {x["key"]: x["summary"] for x in st}
        line = p["key"] == presets.MYOTUBE
        assert stn.is_line(s) is line and stn.is_line(p["key"]) is line
        if line:
            assert got == want, got
            assert [x["key"] for x in st if not x["applies"]] == ["probability"]
            assert [x["key"] for x in st if not x["enabled"]] == ["probability"]
        else:
            assert all(x["applies"] for x in st)
            assert got["probability"] == "not available yet" and got["export"] == "3 tables"
            assert got["review"] == "3 rounds" and got["detect"] != "Line"


def test_needs_switch_prerequisites_on():
    s = study("two_stage")
    stn.apply(s, "measure", {"measures": ["area"]})
    assert stn.needs(s).get("i0") is None, "no OD, no I₀ needed"
    stn.apply(s, "measure", {"measures": ["area", "od_mean"]})
    assert "OD (mean)" in stn.needs(s)["i0"]
    # a rule on a measure switches that measure on
    group = {"key": "size", "label": "Size", "applies_to": "object",
             "classes": [{"key": "small", "label": "small"}, {"key": "big", "label": "big"}],
             "rule": {"measure": "diameter_eq_um", "bounds": [{"class": "small", "min": None},
                                                              {"class": "big", "min": 10}]}}
    stn.apply(s, "labels", {"label_groups": [group]})
    assert "diameter_eq" in s.measures
    assert "rule of Size" in stn.needs(s)["diameter_eq"]
    # switching it off while a rule needs it is refused, in plain words
    try:
        stn.apply(s, "measure", {"measures": ["area", "od_mean"]})
    except stn.NeededError as e:
        assert "Size" in str(e)
    else:
        raise AssertionError("a needed measure was switched off")


def test_version_counts_changes():
    s = study("od_today")
    stn.apply(s, "review", {"blind": True})
    stn.apply(s, "review", {"blind": True})
    assert s.version == 2 and s.blind


def test_two_rounds_take_effect_without_a_review_step():
    from nkreview import presets
    from nkreview.study import pale_round
    s = Study(name="rounds")
    presets.apply(s, "nk"); s.save()
    assert pale_round(Study.load(s.path))
    stn.apply(s, "review", {"rounds": {**s.rounds, "n": 2}}); s.save()
    assert not pale_round(Study.load(s.path))


def test_a_review_step_still_decides_the_rounds():
    from nkreview.study import pale_round
    for node, n, want in ((3, 2, True), (2, 3, False)):
        s = study("two_stage", rounds={"n": n, "agree_min": 2, "pale_grey": 15.0})
        next(x for x in s.pipeline["nodes"] if x["type"] == "review")["params"] = {"rounds": node}
        assert pale_round(s) is want, (node, n)


def test_chain_is_centred():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from nkreview.qt.chain import Chain
    app = QApplication.instance() or QApplication([])
    assert Chain().view.alignment() == Qt.AlignCenter


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok   ", name)
