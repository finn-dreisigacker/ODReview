"""T058: send dialog, import summary and conflict round (majority preselected, tie: none).
Run: QT_QPA_PLATFORM=offscreen .venv/bin/python tests/test_sharing_ui.py"""
import helpers  # noqa: F401
from helpers import app as _app, temp_study

from nkreview import objects as ob
from nkreview.state import Review

app = _app()


def test_send_dialog_lists_reviewers_and_adds_one():
    from nkreview import signing as sg
    from nkreview.qt.sharing import SendDialog
    s, _ = temp_study(2)
    s.reviewers = [sg.reviewer_key("Anna", s.name, s.version)]
    d = SendDialog(None, s, s.images(), selected=[0])
    d.new_name.setText("Ben"); d.add_reviewer()
    v = d.values()
    assert v["names"] == ["Ben"] and v["with_images"] is False and v["blind"] == s.blind
    assert len(v["images"]) == 2
    d.scope.setCurrentIndex(1)
    assert len(d.values()["images"]) == 1                       # selected only


class _App:
    """What the conflict round uses of the main window."""
    def __init__(self, study):
        self.study, self.images = study, study.images()
        self.went, self.cell = [], None
        self.review = Review()

    def go_to(self, i):
        self.went.append(i); info = self.images[i]; self.review = Review.load(info.folder, info.path)

    def select_cell(self, cid):
        self.cell = cid


def _disputed_study():
    ob.set_me(None)
    s, folder = temp_study(1)
    info = s.images()[0]
    r = Review(); r.confirmed, r.discarded = [1], [2]
    r.save(info.folder, info.path)
    r = Review.load(info.folder, info.path)
    ex = r.labels[ob.EXISTS]
    ex["1"]["by"].update({"R-AAAA": {"value": "not"}, "R-BBBB": {"value": "nucleus"}})
    ex["2"]["by"]["R-AAAA"] = {"value": "nucleus"}
    for e in ex.values():
        e["final"] = ob.final_of(e)
    r.save(info.folder, info.path)
    s.reviewers = [{"key_id": "R-AAAA", "name": "Anna"}, {"key_id": "R-BBBB", "name": "Ben"}]
    return s, info


def test_conflict_round_preselects_majority_and_writes_final():
    from nkreview.qt.conflicts import ConflictRound
    s, info = _disputed_study()
    a = _App(s)
    w = ConflictRound(None, a)
    assert w.progress.text().startswith("1 of 2") and a.cell == 1
    assert w.choice() == ob.NUCLEUS                              # 2 of 3
    assert "Anna" in w.votes.text() and "Ben" in w.votes.text()
    w.confirm()
    assert a.cell == 2 and w.choice() is None                    # 1 : 1, the owner chooses
    w.pick(ob.NOT); w.confirm()
    r = Review.load(info.folder, info.path)
    assert r.labels[ob.EXISTS]["1"]["final"]["value"] == ob.NUCLEUS
    assert r.labels[ob.EXISTS]["2"]["final"]["value"] == ob.NOT
    assert 1 in r.confirmed and 2 in r.discarded


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f(); print("ok   ", n)
