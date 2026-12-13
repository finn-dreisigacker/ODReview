"""T051: Cohen and Fleiss kappa against hand calculation; disputes and majority; a stale final
is not kept once reviewers disagree. Run: .venv/bin/python tests/test_agreement.py"""
import helpers  # noqa: F401
from nkreview import agreement as ag
from nkreview import objects as ob


def test_cohen_kappa_by_hand():
    # 10 items, A/B agree on 7: po = .7; pA(yes)=.5 pB(yes)=.6 -> pe = .5*.6 + .5*.4 = .5 -> k = .4
    a = ["y"] * 5 + ["n"] * 5
    b = ["y", "y", "y", "y", "n", "y", "y", "n", "n", "n"]
    assert abs(ag.cohen_kappa(a, b) - 0.4) < 1e-9
    assert ag.cohen_kappa(["y", "y"], ["y", "y"]) == 1.0          # all one class: perfect, not 0/0
    assert ag.cohen_kappa([], []) is None


def test_fleiss_kappa_by_hand():
    # 4 items, 3 raters, 2 classes. counts per item (yes, no): (3,0) (0,3) (2,1) (1,2)
    # P_i = (sum n^2 - 3)/6 -> 1, 1, 1/3, 1/3 -> Pbar = 2/3; p_yes = 6/12 -> Pe = .5 -> k = 1/3
    ratings = [["y", "y", "y"], ["n", "n", "n"], ["y", "y", "n"], ["y", "n", "n"]]
    assert abs(ag.fleiss_kappa(ratings) - 1 / 3) < 1e-9


def test_disputed_and_majority():
    e = {"by": {"A": {"value": "nucleus"}, "B": {"value": "not"}, "C": {"value": "nucleus"}}}
    assert ag.disputed(e) and ag.majority(e) == "nucleus"
    tie = {"by": {"A": {"value": "nucleus"}, "B": {"value": "not"}}}
    assert ag.disputed(tie) and ag.majority(tie) is None
    assert not ag.disputed({"by": {"A": {"value": "not"}}})


def test_group_kappa_uses_objects_judged_by_everyone():
    files = [{"labels": {"exists": {
        "1": {"by": {"A": {"value": "nucleus"}, "B": {"value": "nucleus"}}},
        "2": {"by": {"A": {"value": "not"}, "B": {"value": "not"}}},
        "3": {"by": {"A": {"value": "nucleus"}, "B": {"value": "not"}}},
        "4": {"by": {"A": {"value": "nucleus"}}}}}}]                       # B did not judge: left out
    k = ag.study_kappa(files, ["A", "B"])
    assert set(k) == {"exists"} and abs(k["exists"] - ag.cohen_kappa(["nucleus", "not", "nucleus"], ["nucleus", "not", "not"])) < 1e-9


def test_stale_final_goes_when_reviewers_disagree():
    e = {"by": {ob.OWNER: {"value": "nucleus"}}, "final": {"value": "nucleus"}}
    e["by"]["R-7F3K"] = {"value": "not"}
    assert ob.final_of(e) is None                                          # disputed now
    e["final"] = ag.resolve({"value": "nucleus"})                          # conflict round decided
    assert ob.final_of(e)["value"] == "nucleus"


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f(); print("ok   ", n)
