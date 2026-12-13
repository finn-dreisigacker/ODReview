"""T053: owner key, signed study settings (detected, not prevented), signed reviewer keys.
Run: .venv/bin/python tests/test_signing.py"""
import helpers  # noqa: F401
from helpers import temp_study

from nkreview import signing as sg


def test_owner_key_is_made_once_and_kept_locally():
    k1, k2 = sg.owner_public(), sg.owner_public()
    assert k1 == k2 and len(k1) > 40
    assert (sg.keys_dir() / "owner.pem").is_file()


def test_study_signature_detects_changes_but_not_local_fields():
    s, _ = temp_study()
    d = s.to_dict()
    sig = sg.sign_study(d)
    assert sg.verify_study(d, sig) == sg.OK
    local = {**d, "folders": ["D:/elsewhere"], "app_version": "9.9", "my_key": {"key_id": "R-ABCD"}}
    assert sg.verify_study(local, sig) == sg.OK                   # per computer: not part of it
    changed = {**d, "settings": {**d["settings"], "threshold": 0.5}}
    assert sg.verify_study(changed, sig) == sg.CHANGED
    assert sg.verify_study(d, None) == sg.UNSIGNED


def test_reviewer_key_is_signed_and_unique():
    a = sg.reviewer_key("Anna", "Forte NK", 3)
    b = sg.reviewer_key("Ben", "Forte NK", 3)
    assert a["key_id"].startswith("R-") and len(a["key_id"]) == 6 and a["key_id"] != b["key_id"]
    assert a["key_id"] != "R-OWNR"
    pub = sg.owner_public()
    assert sg.verify_reviewer_key(a, pub)
    assert not sg.verify_reviewer_key({**a, "name": "Mallory"}, pub)


def test_study_version_counts_owner_changes_only():
    from nkreview.study import Study
    s, _ = temp_study()
    v = s.version
    s.save()
    assert Study.load(s.path).version == v, "saving unchanged settings is no new version"
    s.settings.main_od = "dab"; s.save()
    assert Study.load(s.path).version == v + 1
    s.reviewers.append(sg.reviewer_key("Anna", s.name, s.version)); s.level_order.reverse(); s.save()
    assert Study.load(s.path).version == v + 1, "a new reviewer or the sidebar order is no new version"
    s.review_of = {"images": {}}; s.settings.main_od = "grey"; s.save()
    assert Study.load(s.path).version == v + 1, "a review package keeps the owner's version"


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f(); print("ok   ", n)
