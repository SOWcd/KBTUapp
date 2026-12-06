"""The creator's contacts (logic/nameshare.py): its own consent, Telegram's signed contact for the phone, and
`admin name-share list` showing only those who said yes, gone at once on withdrawal or deletion."""
import json
import time

import pytest

from kbtu import admin, auth, config, db
from kbtu.logic import nameshare
from helpers import BOT, delete_now, env, login, tma  # noqa: F401


def _put(c, tg: int, body: dict):
    return c.put("/api/me/name-share", headers=tma(tg), json=body)


def _yes(c, tg: int, contact: str | None = None) -> dict:
    r = _put(c, tg, {"on": True, "consent": nameshare.CONSENT, **({"contact": contact} if contact else {})})
    assert r.status_code == 200, r.text
    return r.json()["nameShare"]


def _contact(tg: int, phone: str = "77011234567", age: int = 0) -> str:
    return auth.sign_init_data({"user_id": tg, "phone_number": phone, "first_name": "X"}, BOT, int(time.time()) - age, key="contact")


def _list(cfg, monkeypatch, capsys) -> list[str]:
    monkeypatch.setattr(config, "load", lambda: cfg)
    capsys.readouterr()
    admin.main(["name-share", "list"])
    return capsys.readouterr().out.splitlines()


def test_on_off_and_list(env, monkeypatch, capsys):
    c, cfg = env
    login(c, 10, "ann")
    login(c, 11, "ben")
    login(c, 12, "cat")
    assert c.get("/api/me", headers=tma(10)).json()["nameShare"] is None          # not asked yet
    assert _put(c, 10, {"on": True}).status_code == 400                           # a yes names the words it answered
    assert _yes(c, 10) == {"on": True, "phone": False}
    assert _yes(c, 11, _contact(11)) == {"on": True, "phone": True}
    r = _put(c, 12, {"on": False})                                                # "no": kept, never asked again
    assert r.status_code == 200 and r.json()["nameShare"] == {"on": False, "phone": False}
    assert _list(cfg, monkeypatch, capsys) == ["10\tAnn Testov\t", "11\tBen Testov\t+77011234567"]

    assert _put(c, 11, {"on": False}).json()["nameShare"] == {"on": False, "phone": False}   # withdrawn: the phone goes too
    con = db.connect(cfg.db_path)
    assert con.execute("SELECT phone FROM name_share WHERE phone IS NOT NULL").fetchall() == []
    assert _list(cfg, monkeypatch, capsys) == ["10\tAnn Testov\t"]
    log = [json.loads(d) for (d,) in con.execute("SELECT data FROM audit_log WHERE action = 'name_share' ORDER BY id")]
    assert len(log) == 4 and "77011234567" not in json.dumps(log)                  # audited, never the phone

    delete_now(c, cfg, tma(10))                                                    # a deleted account: gone with it
    assert _list(cfg, monkeypatch, capsys) == []
    assert con.execute("SELECT COUNT(*) FROM name_share").fetchone()[0] == 2


@pytest.mark.parametrize("contact", ["someone", "forged", "old", "nophone"])
def test_contact_must_be_mine_and_signed(env, contact):
    c, _ = env
    login(c, 10, "ann")
    bad = {"someone": _contact(99), "forged": _contact(10).replace("77011234567", "77019999999"),
           "old": _contact(10, age=3600), "nophone": _contact(10, phone="")}[contact]
    r = _put(c, 10, {"on": True, "consent": nameshare.CONSENT, "contact": bad})
    assert r.status_code == 400
    assert c.get("/api/me", headers=tma(10)).json()["nameShare"] is None           # nothing saved


def test_not_a_student(env):
    c, _ = env
    c.get("/api/me", headers=tma(20))
    assert _put(c, 20, {"on": True, "consent": nameshare.CONSENT}).status_code == 401
