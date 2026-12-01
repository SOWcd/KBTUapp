import pytest

from kbtu import db, logic
from helpers import delete_now, env, login, set_clock, tma  # noqa: F401

CV = {"name": "Ann Example", "headline": "Developer", "contacts": "ann@example.test",
      "sections": [{"key": "experience", "items": [{"title": "Sample Lab", "sub": "2026", "description": "Built a demo."}]}]}


def _ask(c, recipient, cv=CV, consent=logic.friend_cv.CONSENT):
    return c.post("/api/friends/requests", headers=tma(10), json={"userId": recipient, "cv": cv, "cvConsent": consent})


def _cv(sender):
    return f"/api/friends/requests/{sender}/cv"


def _profile(c, sender, tg):
    return c.get(f"/api/users/{sender}", headers=tma(tg))


def test_request_cv_is_explicit_and_only_the_recipient_can_open_it(env):
    c, _ = env
    ann, ben, cat = (login(c, n, name) for n, name in ((10, "ann"), (11, "ben"), (12, "cat")))
    assert _ask(c, ben["id"], consent="old").status_code == 400
    assert _ask(c, ben["id"], cv={**CV, "sections": [{"key": "skills", "items": []}]}).status_code == 400
    assert not c.get("/api/friends", headers=tma(11)).json()["incoming"]
    assert "cvAvailable" not in _profile(c, ann["id"], 11).json()
    assert _ask(c, ben["id"]).is_success
    incoming = c.get("/api/friends", headers=tma(11)).json()["incoming"][0]
    assert incoming["person"]["id"] == ann["id"] and "cvAvailable" not in incoming
    profile = _profile(c, ann["id"], 11)
    assert profile.json()["cvAvailable"] is True and "no-store" in profile.headers["cache-control"]
    assert "ann@example.test" not in profile.text and "Sample Lab" not in profile.text
    for tg in (10, 12):
        assert "cvAvailable" not in _profile(c, ann["id"], tg).json()
        assert c.get(_cv(ann["id"]), headers=tma(tg)).status_code == 404
    full = c.get(_cv(ann["id"]), headers=tma(11))
    assert full.json() == CV and "no-store" in full.headers["cache-control"]
    assert c.get(_cv(2 ** 80), headers=tma(11)).status_code == 404
    assert c.delete(_cv(2 ** 80), headers=tma(10)).status_code == 204
    assert c.delete(_cv(ben["id"]), headers=tma(12)).status_code == 204
    assert c.get(_cv(ann["id"]), headers=tma(11)).json() == CV
    assert c.delete(_cv(ben["id"]), headers=tma(10)).status_code == 204
    assert c.get(_cv(ann["id"]), headers=tma(11)).status_code == 404
    assert "cvAvailable" not in _profile(c, ann["id"], 11).json()
    assert _ask(c, cat["id"], cv=None).is_success
    profile = _profile(c, ann["id"], 12).json()
    assert profile["friendship"] == "incoming" and "cvAvailable" not in profile


@pytest.mark.parametrize("end", ("accept", "decline", "cancel", "block", "delete", "expire"))
def test_request_cv_removed_when_access_ends(env, monkeypatch, end):
    c, cfg = env
    ann, ben = login(c, 10, "ann"), login(c, 11, "ben")
    at = logic.core.now()
    assert _ask(c, ben["id"]).is_success
    if end in ("accept", "decline"):
        assert c.post(f"/api/friends/requests/{ann['id']}/{end}", headers=tma(11)).is_success
    elif end == "cancel":
        assert c.delete(f"/api/friends/requests/{ben['id']}", headers=tma(10)).is_success
    elif end == "block":
        assert c.post("/api/forum/blocks", headers=tma(11), json={"user": ann["id"]}).is_success
    elif end == "delete":
        delete_now(c, cfg, tma(10))
    else:
        set_clock(monkeypatch, lambda: at + logic.friend_cv.LIFE + 1)
        assert c.get(_cv(ann["id"]), headers=tma(11)).status_code == 404
    con = db.connect(cfg.db_path)
    if end == "expire":
        logic.friend_cv.sweep(con)
    assert c.get(_cv(ann["id"]), headers=tma(11)).status_code == 404
    assert "cvAvailable" not in _profile(c, ann["id"], 11).json()
    assert not con.execute("SELECT 1 FROM friend_request_cvs").fetchone()
    if end == "decline":
        assert c.get("/api/friends", headers=tma(10)).json()["outgoing"][0]["cvShared"]
