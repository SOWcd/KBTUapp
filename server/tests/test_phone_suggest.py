"""An organizer's guest list suggests a phone, a school and a year: asked once, saved only on the person's own yes
(logic/phonesuggest.py). Every number here is made up (+7 700 000 00 0x)."""
import base64
import gzip
import io
from pathlib import Path

import pytest

from kbtu import admin, auth, db, logic
from test_core import BOT, INTAKE, delete_now, env, set_clock, tma  # noqa: F401
from test_guest_list import _student, door_event  # noqa: F401

Y = INTAKE % 100  # this year's intake: the student ID's own year is 1, so any year fits above it
OLD = {"Authorization": "tma " + auth.sign_init_data({"id": 7, "first_name": "Test", "username": "Old_Nick"}, BOT)}
NICK = {"Authorization": "tma " + auth.sign_init_data({"id": 3, "first_name": "Test", "username": "Fake_Nick"}, BOT)}


def _load(monkeypatch, cfg, csv: str) -> None:
    """On stdin, as the command takes a list: no phone in the arguments."""
    monkeypatch.setattr(admin.config, "load", lambda: cfg)
    monkeypatch.setattr(admin.sys, "stdin", io.StringIO(csv))
    admin.main(["phone-suggest", "1"])


def _rows(con) -> int:
    return con.execute("SELECT COUNT(*) FROM profile_suggestions").fetchone()[0]


@pytest.fixture
def listed(door_event, monkeypatch, capsys):
    """Four accounts named as the list names them (helpers.login: Guest Testov): one lacking everything, one lacking a
    phone only, one known by username alone, one complete. And two the list does not name: one holds a listed student
    ID, one a listed username (a typed ID, a username that changed hands)."""
    c, cfg, con = door_event
    logic.seed_schools(con, Path(cfg.db_path).parent / "media")
    empty, half = _student(c, con, 1, f"{Y}B030001"), _student(c, con, 2, f"{Y}B030002")
    _student(c, con, 3, f"{Y}B030003")
    c.get("/api/me", headers=NICK)  # Telegram's launch data names the username
    full = _student(c, con, 4, f"{Y}B030004")
    _student(c, con, 6, f"{Y}B030006")
    _student(c, con, 7, f"{Y}B030007")
    c.get("/api/me", headers=OLD)
    con.execute("UPDATE students SET school = NULL, course = NULL WHERE user_id = ?", (empty,))
    con.execute("UPDATE students SET phone = '+77000000099' WHERE user_id = ?", (full,))
    _load(monkeypatch, cfg, f"""\ufeffstudent_id,username,first,last,phone,school,course
{Y}b030001,,Guest,Testov,8 700 000 00 01,site,2
{Y}B030002,,Testov,Guest,87000000002,business,5
,@Fake_Nick,Guest,Testov,+77000000003
{Y}B030004,,Guest,Testov,87000000004,,
{Y}B030009,,Guest,Testov,87000000009,,
{Y}B030006,,Other,Person,87000000006,site,2
,@Old_Nick,Other,Person,87000000007,,
{Y}B030008,,Guest,Testov,12345,no such school,9
,,Guest,Testov,87000000005,,
{Y}B030010,,,,87000000010,,
"broken
""")
    # counts only, never people; the complete profile's row is not kept; an account counts only under the list's name
    assert capsys.readouterr().out == "kept 6, with an account 3, bad rows 4\n"
    return c, cfg, con, empty, half


def test_only_what_the_profile_lacks_is_asked_and_saved(listed, monkeypatch):
    c, cfg, con, empty, half = listed
    site = con.execute("SELECT name FROM orgs WHERE slug = 'site'").fetchone()[0]
    got = c.get("/api/me", headers=tma(1)).json()["suggested"]
    assert got == {"id": got["id"], "event": "Paper tickets", "phone": "+7 (700) \u2022\u2022\u2022 00 01", "school": site, "course": 2}
    mine = c.get("/api/me", headers=tma(2)).json()["suggested"]
    assert set(mine) == {"id", "event", "phone"}  # a school and a year it has are never asked about
    assert c.get("/api/me", headers=tma(4)).json()["suggested"] is None

    # yes needs the consent's version and my own suggestion
    assert c.post("/api/me/suggested", headers=tma(1), json={"id": got["id"], "yes": True}).status_code == 400
    assert c.post("/api/me/suggested", headers=tma(1), json={"id": mine["id"], "yes": True, "consent": "sug1"}).status_code == 404
    assert c.post("/api/me/suggested", headers=tma(4), json={"id": got["id"], "yes": False}).status_code == 404
    me = c.post("/api/me/suggested", headers=tma(1), json={"id": got["id"], "yes": True, "consent": "sug1"}).json()
    assert (me["student"]["phone"], me["student"]["school"], me["student"]["course"], me["suggested"]) == ("+77000000001", site, 2, None)
    assert [tuple(r) for r in con.execute("SELECT version, event_id, fields, at > 0 FROM suggestion_consents WHERE user_id = ?", (empty,))] == [
        ("sug1", 1, '["course", "phone", "school"]', 1)]
    assert not con.execute("SELECT 1 FROM profile_suggestions WHERE student_id = ?", (f"{Y}B030001",)).fetchone()

    me = c.post("/api/me/suggested", headers=tma(2), json={"id": mine["id"], "yes": True, "consent": "sug1"}).json()
    assert (me["student"]["phone"], me["student"]["school"], me["student"]["course"]) == ("+77000000002", "SITE", 2)  # kept, not overwritten
    assert _rows(con) == 4  # the username's, the one with no account yet, the two that name someone else
    # a later yes is its own consent row: the earlier one stays as it was
    con.execute("UPDATE students SET phone = NULL WHERE user_id = ?", (half,))
    _load(monkeypatch, cfg, f"{Y}B030002,,Guest,Testov,87000000022\n")
    again = c.get("/api/me", headers=tma(2)).json()["suggested"]
    assert c.post("/api/me/suggested", headers=tma(2), json={"id": again["id"], "yes": True, "consent": "sug1"}).json()["student"]["phone"] == "+77000000022"
    assert [r[0] for r in con.execute("SELECT fields FROM suggestion_consents WHERE user_id = ? ORDER BY id", (half,))] == ['["phone"]', '["phone"]']


def test_a_listed_id_or_username_under_another_name_shows_nothing(listed):
    """The list's row is for a person, not for whoever holds its ID or username today: with another name on the
    account nothing is shown and nothing can be saved, the full number least of all."""
    c, cfg, con, *_ = listed
    for h, key in ((tma(6), ("student_id", f"{Y}B030006")), (OLD, ("username", "old_nick"))):
        rid = con.execute(f"SELECT id FROM profile_suggestions WHERE {key[0]} = ?", (key[1],)).fetchone()[0]
        assert c.get("/api/me", headers=h).json()["suggested"] is None
        for yes in (True, False):
            assert c.post("/api/me/suggested", headers=h, json={"id": rid, "yes": yes, "consent": "sug1"}).status_code == 404
    assert _rows(con) == 6 and not con.execute("SELECT 1 FROM suggestion_consents").fetchone()
    assert [r[0] for r in con.execute("SELECT phone FROM students WHERE student_id IN (?, ?)", (f"{Y}B030006", f"{Y}B030007"))] == [None, None]
    # the same row once the account carries the list's name: theirs
    con.execute("UPDATE students SET first_name = 'Other', last_name = 'Person' WHERE student_id = ?", (f"{Y}B030006",))
    assert c.get("/api/me", headers=tma(6)).json()["suggested"]["phone"] == "+7 (700) \u2022\u2022\u2022 00 06"


def test_by_username_and_not_mine(listed):
    c, cfg, con, *_ = listed
    got = c.get("/api/me", headers=NICK).json()["suggested"]
    assert got["phone"] == "+7 (700) \u2022\u2022\u2022 00 03" and "school" not in got
    assert c.get("/api/me", headers=tma(3)).json()["suggested"] is None  # the username gone from the account: not theirs
    me = c.post("/api/me/suggested", headers=NICK, json={"id": got["id"], "yes": False}).json()
    assert (me["student"]["phone"], me["suggested"]) == (None, None)
    assert not con.execute("SELECT 1 FROM profile_suggestions WHERE username = 'fake_nick'").fetchone()
    assert not con.execute("SELECT 1 FROM suggestion_consents").fetchone()


def test_first_sign_in_later_a_new_list_and_deleting_the_account(listed, monkeypatch, capsys):
    c, cfg, con, *_ = listed
    _student(c, con, 5, f"{Y}B030009")  # on the list before the account was
    assert c.get("/api/me", headers=tma(5)).json()["suggested"]["phone"] == "+7 (700) \u2022\u2022\u2022 00 09"
    delete_now(c, cfg, tma(5))
    assert not con.execute("SELECT 1 FROM profile_suggestions WHERE student_id = ?", (f"{Y}B030009",)).fetchone()
    monkeypatch.setattr(admin.config, "load", lambda: cfg)  # the event's new list replaces its old one; --gz where stdin can't be passed
    admin.main(["phone-suggest", "1", "--gz", base64.b64encode(gzip.compress(f"{Y}B030002,,Guest,Testov,87000000022\n".encode())).decode()])
    assert capsys.readouterr().out == "kept 1, with an account 1, bad rows 0\n" and _rows(con) == 1
    with pytest.raises(SystemExit, match="no such event"):
        admin.main(["phone-suggest", "999", "--gz", base64.b64encode(gzip.compress(b"x")).decode()])


def test_unanswered_suggestions_go_after_30_days(listed, monkeypatch):
    c, cfg, con, *_ = listed
    t = logic.now()
    night = (t + 5 * 3600) // 86400 * 86400 - 5 * 3600 + 600  # 00:10 in Almaty
    set_clock(monkeypatch, lambda: night + 29 * 86400)
    logic.stats_day(con)
    assert _rows(con) == 6 and c.get("/api/me", headers=tma(1)).json()["suggested"]
    set_clock(monkeypatch, lambda: night + 31 * 86400)
    assert c.get("/api/me", headers=tma(1)).json()["suggested"] is None  # not offered even before the sweep
    logic.stats_day(con)
    assert _rows(con) == 0


def test_deleting_the_account_drops_my_username_suggestion(listed):
    c, cfg, con, *_ = listed
    assert con.execute("SELECT 1 FROM profile_suggestions WHERE username = 'fake_nick'").fetchone()
    delete_now(c, cfg, NICK)
    assert not con.execute("SELECT 1 FROM profile_suggestions WHERE username = 'fake_nick'").fetchone()
