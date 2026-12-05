"""A client deployment's member verification (logic/memberlist.py): the organiser's list and the one-time e-mail code."""
from __future__ import annotations

import re
import time
from dataclasses import replace

from fastapi.testclient import TestClient

from helpers import env, set_clock, tma  # noqa: F401  (env is a fixture)
from kbtu import akosend, app, db, logic

MAIL = {"members_mail_from": "no-reply@example.org", "smtp_host": "smtp.example.org"}
ROWS = [["Testova Ann", "A-1", "Ann@Uni.example"], ["Testov Bob", "", "bob@uni.example"]]


def client(cfg, monkeypatch, **over):
    """The deployment with the KBTU sign-in off and the code mail on (tg 1 its admin); the mails land in the list."""
    sent = []
    monkeypatch.setattr(akosend, "_smtp", lambda cfg, msg: sent.append(msg))
    clock = [int(time.time())]
    set_clock(monkeypatch, lambda: clock[0])
    c = TestClient(app.create(replace(cfg, admins=frozenset({1}), **{"enable_kbtu_signin": False, **MAIL, **over})))
    return c, sent, clock


def code_of(msg) -> str:
    return re.search(r"\b\d{6}\b", msg.get_content()).group()


def ask(c, uid: int, email: str) -> int:
    return c.post("/api/members/code", headers=tma(uid), json={"email": email}).status_code


def confirm(c, uid: int, code: str):
    policy = c.get("/api/me", headers=tma(uid)).json()["consentNow"]
    return c.post("/api/members/confirm", headers=tma(uid), json={"code": code, "consentVersion": policy})


def test_only_a_deployment_without_the_kbtu_sign_in_has_it(env, monkeypatch):
    c, cfg = env
    for over in ({"enable_kbtu_signin": True}, {"members_mail_from": ""}, {"smtp_host": ""}):
        off, sent, _ = client(cfg, monkeypatch, **over)
        assert "memberList" not in off.get("/api/me", headers=tma(1)).json()
        assert ask(off, 1, "ann@uni.example") == 404
        assert off.post("/api/members/confirm", headers=tma(1), json={"code": "000000"}).status_code == 404
        assert off.get("/api/admin/members", headers=tma(1)).status_code == 404
        assert off.post("/api/admin/members", headers=tma(1), json={"rows": ROWS}).status_code == 404
        assert off.delete("/api/admin/members", headers=tma(1)).status_code == 404
    assert "memberList" not in c.get("/api/me", headers=tma(1)).json()  # KBTU's own answer is as it was


def test_a_listed_member_confirms_by_the_code_from_their_mail(env, monkeypatch):
    _, cfg = env
    c, sent, clock = client(cfg, monkeypatch)
    assert c.get("/api/me", headers=tma(1)).json()["memberList"] is True
    assert c.post("/api/admin/members", headers=tma(2), json={"rows": ROWS}).status_code == 403  # the admin alone
    got = c.post("/api/admin/members", headers=tma(1), json={"rows": ROWS}).json()
    assert got == {"added": 2, "updated": 0, "known": 0, "bad": 0, "waiting": 2, "confirmed": 0}

    assert ask(c, 5, "stranger@uni.example") == 204 and not sent  # the same answer, no mail: the list can't be read
    assert ask(c, 5, "ann@uni.example") == 429  # a minute between two codes
    clock[0] += 61
    assert ask(c, 5, " ANN@uni.example ") == 204 and len(sent) == 1
    assert sent[0]["To"] == "ann@uni.example" and sent[0]["From"] == MAIL["members_mail_from"]
    code = code_of(sent[0])
    assert code not in sent[0]["Subject"]  # a lock screen shows subjects
    wrong = f"{(int(code) + 1) % 10**6:06d}"
    assert confirm(c, 5, wrong).status_code == 400
    assert confirm(c, 6, code).status_code == 400  # someone else's code is nobody's
    assert c.get("/api/me", headers=tma(6)).json()["student"] is None
    assert confirm(c, 5, code).status_code == 204
    s = c.get("/api/me", headers=tma(5)).json()["student"]
    assert (s["studentId"], s["lastName"], s["firstName"], s["email"], s["ms"], s["manual"]) == ("A-1", "Testova", "Ann", "ann@uni.example", True, False)
    assert c.get("/api/me", headers=tma(5)).json()["consentAccepted"] is True
    assert c.get("/api/admin/members", headers=tma(1)).json() == {"waiting": 1, "confirmed": 1}

    assert ask(c, 5, "bob@uni.example") == 409  # confirmed already
    assert ask(c, 7, "ann@uni.example") == 204 and len(sent) == 1  # a confirmed member's address gets no more codes
    again = c.post("/api/admin/members", headers=tma(1), json={"rows": ROWS}).json()
    assert (again["added"], again["updated"], again["known"], again["waiting"]) == (0, 1, 1, 1)  # a new upload brings nobody back

    clock[0] += 61
    assert ask(c, 7, "bob@uni.example") == 204  # no ID in the list: the e-mail stands in
    assert confirm(c, 7, code_of(sent[-1])).status_code == 204
    assert c.get("/api/me", headers=tma(7)).json()["student"]["studentId"] == "bob@uni.example"


def test_a_code_is_spent_by_time_and_by_wrong_guesses(env, monkeypatch):
    _, cfg = env
    c, sent, clock = client(cfg, monkeypatch)
    c.post("/api/admin/members", headers=tma(1), json={"rows": ROWS})
    assert ask(c, 5, "ann@uni.example") == 204
    code = code_of(sent[0])
    wrong = f"{(int(code) + 1) % 10**6:06d}"
    for _ in range(logic.memberlist.TRIES):
        assert confirm(c, 5, wrong).status_code == 400
    assert confirm(c, 5, code).status_code == 400  # five wrong guesses spend it

    clock[0] += 61
    assert ask(c, 5, "ann@uni.example") == 204
    assert confirm(c, 5, code).status_code == 400  # only the newest code counts
    clock[0] += logic.memberlist.CODE_TTL
    assert confirm(c, 5, code_of(sent[1])).status_code == 400  # too late

    for n in range(3):
        clock[0] += 61
        assert ask(c, 5, "ann@uni.example") == 204
    clock[0] += 61
    assert ask(c, 5, "ann@uni.example") == 429  # five a day
    assert confirm(c, 5, code_of(sent[-1])).status_code == 204  # the last one still works


def test_one_address_gets_ten_codes_a_day_whoever_asks(env, monkeypatch):
    _, cfg = env
    c, sent, _ = client(cfg, monkeypatch)
    c.post("/api/admin/members", headers=tma(1), json={"rows": ROWS})
    for uid in range(10, 10 + logic.memberlist.EMAIL_A_DAY + 2):
        assert ask(c, uid, "ann@uni.example") == 204
    assert len(sent) == logic.memberlist.EMAIL_A_DAY


def test_the_deployment_mails_only_so_many_codes_a_day(env, monkeypatch):
    _, cfg = env
    c, sent, _ = client(cfg, monkeypatch)
    monkeypatch.setattr(logic.memberlist, "MAIL_A_DAY", 1)
    c.post("/api/admin/members", headers=tma(1), json={"rows": ROWS})
    assert ask(c, 5, "ann@uni.example") == 204 and ask(c, 6, "bob@uni.example") == 204
    assert len(sent) == 1


def test_the_admin_clears_the_waiting_list_and_the_confirmed_stay(env, monkeypatch):
    _, cfg = env
    c, sent, _ = client(cfg, monkeypatch)
    c.post("/api/admin/members", headers=tma(1), json={"rows": ROWS})
    assert ask(c, 5, "ann@uni.example") == 204 and confirm(c, 5, code_of(sent[0])).status_code == 204
    assert ask(c, 6, "bob@uni.example") == 204
    assert c.delete("/api/admin/members", headers=tma(6)).status_code == 403
    assert c.delete("/api/admin/members", headers=tma(1)).json() == {"waiting": 0, "confirmed": 1}
    assert confirm(c, 6, code_of(sent[1])).status_code == 400  # a code for a row that is gone opens nothing
    assert c.get("/api/me", headers=tma(5)).json()["student"]["studentId"] == "A-1"
    con = db.connect(cfg.db_path)
    assert con.execute("SELECT data FROM audit_log WHERE action = 'member_list_clear'").fetchone()[0] == '{"removed": 1}'
    con.close()


def test_the_list_refuses_rows_it_cannot_trust(env, monkeypatch):
    _, cfg = env
    c, _, _ = client(cfg, monkeypatch)
    rows = [*ROWS, ["Testov Cid", "staff1", "cid@uni.example"], ["Testov Dan", "A-1", "dan@uni.example"], ["Testov Eve", "E-1", "not a mail"],
            ["", "F-1", "fay@uni.example"], ["Testov Gus", "G 1", "gus@uni.example"], ["one", "two"], "x"]
    got = c.post("/api/admin/members", headers=tma(1), json={"rows": rows}).json()
    assert (got["added"], got["bad"], got["waiting"]) == (2, 7, 2)
    assert c.post("/api/admin/members", headers=tma(1), json={"rows": "x"}).status_code == 400
    con = db.connect(cfg.db_path)
    assert [tuple(r) for r in con.execute("SELECT email, member_id, last_name, first_name FROM member_list ORDER BY email")] == [
        ("ann@uni.example", "A-1", "Testova", "Ann"), ("bob@uni.example", "bob@uni.example", "Testov", "Bob")]
    con.close()
