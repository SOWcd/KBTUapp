"""The student ID's five tries a day in Settings, and the admin's correction of a club role's title."""
from __future__ import annotations

import pytest

from kbtu import admin, config, db, logic
from kbtu.logic import account, queues
from test_core import env, login  # noqa: F401  (env: the fixture)


def _ali(env):
    c, cfg = env
    uid = login(c, 70, "ali")["id"]
    con = db.connect(cfg.db_path)
    con.execute("UPDATE students SET student_id = '26B000009' WHERE user_id = ?", (uid,))
    return cfg, con, uid, lambda: tuple(con.execute("SELECT student_id, course, fixed FROM students WHERE user_id = ?", (uid,)).fetchone())


def test_five_ids_a_day(env, monkeypatch):
    cfg, con, uid, got = _ali(env)
    bek = login(env[0], 71, "bek")["id"]
    con.execute("UPDATE students SET student_id = '26B000002' WHERE user_id = ?", (bek,))
    locked = []
    monkeypatch.setattr(account.settings, "id_clash", lambda c, *a: locked.append(c.in_transaction))
    v = logic.Viewer(uid, "user", True)
    for _ in range(5):                                                   # all taken: counted under the lock
        with pytest.raises(logic.ApiError):
            logic.update_me(con, v, {"studentId": "26B000002"})
    assert locked == [True] * 5 and logic.sid_tries(con, uid) == 5
    with pytest.raises(logic.ApiError) as e:
        logic.update_me(con, v, {"studentId": "26B000001"})
    assert e.value.message == "sid_tries" and got()[0] == "26B000009"


def test_a_free_id_found_then_refused_still_counts(env):
    """A free ID written, then a bad field undoing it: without the count, an unlimited probe of which IDs are free."""
    cfg, con, uid, got = _ali(env)
    with pytest.raises(logic.ApiError) as e:
        logic.update_me(con, logic.Viewer(uid, "user", True), {"studentId": "26B000001", "city": "!"})
    assert e.value.message != "sid_taken" and got() == ("26B000009", 2, "") and logic.sid_tries(con, uid) == 1


def test_org_role_title(env, con, monkeypatch):
    c, cfg = env
    monkeypatch.setattr(config, "load", lambda: cfg)
    logic.create_org(con, None, "Chem", "C", "laptop_3d", False, "chem", "club")
    org = con.execute("SELECT id FROM orgs WHERE slug = 'chem'").fetchone()[0]
    add = "INSERT INTO org_roles (org_id, name, name_kk, name_en, src, ai_wait, color, level, rights, fixed, created_at) VALUES (?, ?, ?, ?, ?, ?, '#000000', 'member', 'memo', ?, 1)"
    rid = con.execute(add, (org, "syn", "kk-syn", "Mentor", "en", 1, 0)).lastrowid
    con.execute(add, (org, "taken", None, None, "ru", 0, 0))
    vice = con.execute("SELECT id FROM org_roles WHERE org_id = ? AND fixed = 1", (org,)).fetchone()[0]
    row = lambda: tuple(con.execute("SELECT name, name_kk, name_en, level, rights, hand FROM org_roles WHERE id = ?", (rid,)).fetchone())  # noqa: E731

    admin.main(["org-role", str(rid), "loan"])                           # Russian alone: the Kazakh stays the AI's
    assert row() == ("loan", "kk-syn", "Mentor", "member", "memo", "ru")
    queues.ai_save(con, "role", rid, {"title": "Mentor"}, "en", {"ru": {"title": "ai"}, "kk": {"title": "ai-kk"}})
    assert row()[:2] == ("loan", "ai-kk")
    admin.main(["org-role", str(rid), "loan", "kaz"])
    assert row() == ("loan", "kaz", "Mentor", "member", "memo", "kk,ru")
    con.execute("UPDATE org_roles SET ai_wait = 1 WHERE id = ?", (rid,))
    queues.ai_save(con, "role", rid, {"title": "Mentor"}, "en", {"ru": {"title": "ai"}, "kk": {"title": "ai-kk"}})
    assert row()[:2] == ("loan", "kaz")

    for bad, word in (([str(vice), "x"], "Vice"), (["99999", "x"], "no such"), ([str(rid), "taken"], "another role")):
        with pytest.raises(SystemExit) as e:
            admin.main(["org-role", *bad])
        assert word in str(e.value)
    assert row()[0] == "loan" and not con.in_transaction
