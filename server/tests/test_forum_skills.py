"""The skills catalog in moderators' hands (forum.skill_mod): approve, rename, merge one into another, delete; each one
logged, and none for anyone but the forum's moderators."""
from __future__ import annotations

import dataclasses

import pytest
from fastapi.testclient import TestClient

from kbtu import db, logic, app as server
from test_core import env, login, tma  # noqa: F401  (env: the fixture)


def _setup(env):
    _, cfg = env
    c = TestClient(server.create(dataclasses.replace(cfg, forum=True)))
    con = db.connect(cfg.db_path)
    mod = logic.Viewer(login(c, 95, "mod")["id"], "moderator", True)
    con.execute("UPDATE users SET role = 'moderator' WHERE id = ?", (mod.id,))
    stu = logic.Viewer(login(c, 96, "stu")["id"], "user", True)
    other = logic.Viewer(login(c, 97, "oth")["id"], "user", True)
    return c, con, mod, stu, other


def _logged(con, action: str, sid: int) -> list[tuple]:
    return [tuple(r) for r in con.execute("SELECT actor_id, data FROM audit_log WHERE action = ? AND target = ?", (action, f"skill:{sid}"))]


def test_only_moderators_and_only_real_skills(env):
    c, con, mod, stu, _ = _setup(env)
    s = logic.add_skill(con, stu, "svelte")
    assert c.patch(f"/api/forum/skills/{s['id']}", headers=tma(96), json={"approve": True}).status_code == 403
    with pytest.raises(logic.ApiError):
        logic.forum.skill_mod(con, stu, s["id"], {"delete": True})
    assert con.execute("SELECT approved FROM skills WHERE id = ?", (s["id"],)).fetchone()[0] == 0
    assert c.patch("/api/forum/skills/999999", headers=tma(95), json={"approve": True}).status_code == 404


def test_rename_normalises_and_never_takes_anothers_name(env):
    c, con, mod, stu, _ = _setup(env)
    a, b = logic.add_skill(con, stu, "pyhton"), logic.add_skill(con, stu, "rust")
    r = c.patch(f"/api/forum/skills/{a['id']}", headers=tma(95), json={"name": "  🐍 Python  "})
    assert r.status_code == 200 and r.json() == {"id": a["id"], "name": "python", "people": 0, "public": False}
    assert _logged(con, "skill_edit", a["id"]) == [(mod.id, "pyhton")]  # the name it had
    for bad in ("", "🙂", "x" * 30, None):
        assert c.patch(f"/api/forum/skills/{a['id']}", headers=tma(95), json={"name": bad}).status_code == 400
    r = c.patch(f"/api/forum/skills/{a['id']}", headers=tma(95), json={"name": "Rust"})
    assert r.status_code == 409 and r.json()["message"] == "taken"  # merge it instead
    assert con.execute("SELECT name FROM skills WHERE id = ?", (b["id"],)).fetchone()[0] == "rust"
    # renamed to its own name: no conflict with itself; approve in the same call
    r = c.patch(f"/api/forum/skills/{a['id']}", headers=tma(95), json={"name": "python", "approve": True})
    assert r.status_code == 200 and r.json()["public"] is True


def test_merge_moves_people_and_requests_without_doubles(env):
    c, con, mod, stu, other = _setup(env)
    old, into = logic.add_skill(con, stu, "js"), logic.add_skill(con, stu, "javascript")
    ask = logic.create_ask(con, stu, {"kind": "help", "title": "A frontend hand"}, None)
    con.executemany("INSERT INTO user_skills (user_id, skill_id) VALUES (?, ?)",
                    [(stu.id, old["id"]), (stu.id, into["id"]), (other.id, old["id"])])  # stu has both: one row after
    con.execute("INSERT INTO ask_skills (ask_id, skill_id) VALUES (?, ?)", (ask["id"], old["id"]))
    for bad in ({"into": old["id"]}, {"into": 999999}, {"into": str(into["id"])}, {"into": None}):
        assert c.patch(f"/api/forum/skills/{old['id']}", headers=tma(95), json=bad).status_code == 400
    r = c.patch(f"/api/forum/skills/{old['id']}", headers=tma(95), json={"into": into["id"]})
    assert r.status_code == 200 and r.json() == {"id": into["id"], "name": "javascript", "people": 2, "public": False}
    assert not con.execute("SELECT 1 FROM skills WHERE id = ?", (old["id"],)).fetchone()
    assert sorted(r[0] for r in con.execute("SELECT user_id FROM user_skills WHERE skill_id = ?", (into["id"],))) == sorted([stu.id, other.id])
    assert [r[0] for r in con.execute("SELECT skill_id FROM ask_skills WHERE ask_id = ?", (ask["id"],))] == [into["id"]]
    assert _logged(con, "skill_merge", old["id"]) == [(mod.id, str(into["id"]))]


def test_delete_takes_it_off_everyone(env):
    c, con, mod, stu, _ = _setup(env)
    s = logic.add_skill(con, stu, "spam skill")
    con.execute("INSERT INTO user_skills (user_id, skill_id) VALUES (?, ?)", (stu.id, s["id"]))
    r = c.patch(f"/api/forum/skills/{s['id']}", headers=tma(95), json={"delete": True, "into": 1, "name": "kept"})
    assert r.status_code == 200 and r.json() is None  # delete wins over the rest of the body
    assert not con.execute("SELECT 1 FROM skills WHERE id = ?", (s["id"],)).fetchone()
    assert not con.execute("SELECT 1 FROM user_skills WHERE skill_id = ?", (s["id"],)).fetchone()
    assert _logged(con, "skill_delete", s["id"]) == [(mod.id, "spam skill")]
    # "delete" must be true itself, not just truthy
    t = logic.add_skill(con, stu, "kept skill")
    assert c.patch(f"/api/forum/skills/{t['id']}", headers=tma(95), json={"delete": 1}).status_code == 200
    assert con.execute("SELECT 1 FROM skills WHERE id = ?", (t["id"],)).fetchone()
