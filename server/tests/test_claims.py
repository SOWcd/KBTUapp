"""Organisations' lists, "is this you?" (logic/claims.py): matched by an identifier and the name, on the profile only
after the person's own yes, waiting for good otherwise. Every number here is made up (+7 700 000 00 0x)."""
import base64
import gzip
import io
import json
import sqlite3
import types
import zipfile
from pathlib import Path

import pytest

from kbtu import admin, auth, db, logic
from kbtu.logic import claims
from kbtu.migrations import BASE, MIGRATIONS
from helpers import BOT, INTAKE, delete_now, env, it_club, login, set_clock, tma, uid_of  # noqa: F401

Y = INTAKE % 100  # this year's intake: any year of study fits above the student ID's own
HEAD = "telegram_id,username,phone,student_id,first_name,last_name,school,course\n"


def _nick(tg: int, username: str) -> dict:
    return {"Authorization": "tma " + auth.sign_init_data({"id": tg, "first_name": "X", "username": username}, BOT)}


@pytest.fixture
def w(env, monkeypatch):
    """The creator (9) and their club, two students named as the lists name them (Ann Testov, Ben Testov)."""
    c, cfg = env
    con = db.connect(cfg.db_path)
    boss = login(c, 9, "boss")["id"]
    it_club(con, boss)
    con.execute("UPDATE users SET is_founder = 1, role = 'admin' WHERE id = ?", (boss,))
    logic.seed_schools(con, Path(cfg.db_path).parent / "media")
    for tg, name in ((1, "ann"), (2, "ben")):
        login(c, tg, name)
        con.execute("UPDATE students SET student_id = ?, course = NULL, school = NULL WHERE user_id = ?", (f"{Y}B03000{tg}", uid_of(con, tg)))
    monkeypatch.setattr(admin.config, "load", lambda: cfg)

    def load(text, org="it"):
        data = text if isinstance(text, bytes) else (HEAD + text).encode()
        monkeypatch.setattr(admin.sys, "stdin", types.SimpleNamespace(buffer=io.BytesIO(data)))
        admin.main(["claims-import", org])
    yield types.SimpleNamespace(c=c, cfg=cfg, con=con, load=load, boss=boss)
    con.close()


def _mine(w, h) -> list[dict]:
    return w.c.get("/api/me", headers=h).json()["claims"]


def _say(w, h, card, answer, **more):
    body = {"id": card["id"], "answer": answer}
    if answer == "yes":
        body |= {"consent": claims.CONSENT, "fields": sorted(set(card) - {"id", "org"})}
    return w.c.post("/api/me/claims", headers=h, json=body | more)


def _count(w) -> int:
    return w.con.execute("SELECT COUNT(*) FROM pending_claims").fetchone()[0]


def test_only_yes_writes(w):
    w.load(f",,8 700 000 00 01,{Y}b030001,Ann,Testov,site,2\n")
    site = w.con.execute("SELECT name FROM orgs WHERE slug = 'site'").fetchone()[0]
    [card] = _mine(w, tma(1))
    assert card == {"id": card["id"], "org": "IT Club", "phone": "+7 (700) ••• 00 01", "school": site, "course": 2}
    row = lambda: tuple(w.con.execute("SELECT phone, school, course FROM students WHERE user_id = ?", (uid_of(w.con, 1),)).fetchone())  # noqa: E731
    assert row() == (None, None, None) and _mine(w, tma(2)) == []

    assert _say(w, tma(1), card, "yes", consent=None).status_code == 400
    assert _say(w, tma(1), card, "yes", consent="old").status_code == 400
    assert _say(w, tma(1), card, "maybe").status_code == 400
    assert _say(w, tma(1), card, "yes", fields=["phone"]).status_code == 409          # never more than was shown
    assert _say(w, tma(2), card, "yes").status_code == 404                            # someone else's card
    assert _say(w, tma(2), card, "not_me").status_code == 404
    assert row() == (None, None, None) and not w.con.execute("SELECT 1 FROM suggestion_consents").fetchone()

    me = _say(w, tma(1), card, "yes").json()
    assert me["claims"] == [] and row() == ("+77000000001", site, 2)
    assert [tuple(r) for r in w.con.execute("SELECT user_id, version, fields FROM suggestion_consents")] == [
        (uid_of(w.con, 1), claims.CONSENT, '["course", "phone", "school"]')]
    r = dict(w.con.execute("SELECT * FROM pending_claims").fetchone())                # the answered row holds nothing of them
    assert r["status"] == "accepted" and r["fields"] == "{}" and not any(r[k] for k in (*claims.IDS, "first_name", "last_name"))
    assert _say(w, tma(1), card, "not_me").status_code == 404                         # once


def test_not_me_deletes_at_once_and_no_never_asks_again(w):
    w.load(f",,87000000001,{Y}B030001,Ann,Testov,,\n,,87000000002,{Y}B030002,Ben,Testov,,\n")
    [a], [b] = _mine(w, tma(1)), _mine(w, tma(2))
    assert _say(w, tma(1), a, "not_me").json()["claims"] == []
    assert not w.con.execute("SELECT 1 FROM pending_claims WHERE id = ?", (a["id"],)).fetchone()
    assert _say(w, tma(2), b, "no").json()["claims"] == []
    assert [tuple(r) for r in w.con.execute("SELECT status, fields, student_id FROM pending_claims")] == [("declined", "{}", None)]
    assert _mine(w, tma(1)) == _mine(w, tma(2)) == []
    assert not w.con.execute("SELECT 1 FROM students WHERE phone IS NOT NULL").fetchone()
    assert not w.con.execute("SELECT 1 FROM suggestion_consents").fetchone()


def test_a_phone_under_two_names_is_offered_to_nobody(w):
    w.load(f",,87000000001,{Y}B030001,Ann,Testov,site,\n,,+7 700 000 00 01,{Y}B030002,Ben,Testov,site,\n")
    assert [sorted(json.loads(r[0])) for r in w.con.execute("SELECT fields FROM pending_claims")] == [["school"], ["school"]]
    for tg in (1, 2):
        [card] = _mine(w, tma(tg))
        assert "phone" not in card and _say(w, tma(tg), card, "yes").status_code == 200
    assert not w.con.execute("SELECT 1 FROM students WHERE phone IS NOT NULL").fetchone()


def test_a_row_waits_for_its_person_for_good(w, monkeypatch):
    w.load(",@Late_Comer,87000000003,,Cat,Testov,,\n")
    t = logic.now()
    night = (t + 5 * 3600) // 86400 * 86400 - 5 * 3600 + 600 + 400 * 86400  # 00:10 in Almaty, over a year on
    set_clock(monkeypatch, lambda: night)
    logic.stats_day(w.con)
    assert _count(w) == 1
    set_clock(monkeypatch, lambda: t)
    login(w.c, 3, "cat")
    assert [x["phone"] for x in _mine(w, _nick(3, "late_comer"))] == ["+7 (700) ••• 00 03"]


def test_an_identifier_under_another_name_shows_nothing(w):
    """A username that changed hands, a typed phone or student ID: the name must be theirs too."""
    w.con.execute("UPDATE students SET phone = '+77000000008' WHERE user_id = ?", (uid_of(w.con, 1),))
    w.load(f",old_nick,,,Other,Person,site,2\n,,87000000008,,Other,Someone,site,2\n,,,{Y}B030001,Third,Person,site,2\n")
    assert _mine(w, _nick(1, "Old_Nick")) == []
    assert not w.con.execute("SELECT 1 FROM pending_claims WHERE user_id IS NOT NULL").fetchone()
    w.con.execute("UPDATE students SET phone = NULL WHERE user_id = ?", (uid_of(w.con, 1),))  # a phone only fills an empty one
    # a Telegram id in the row decides alone: another account with the row's username and name isn't it
    w.load("777,ann_nick,87000000005,,Ann,Testov,,\n1,,87000000006,,,,,\n")
    assert [x["phone"][-5:] for x in _mine(w, _nick(1, "ann_nick"))] == ["00 06"]


def test_a_matched_row_stays_its_persons(w):
    """Bound at the match: whoever takes the username later, under the same name even, sees nothing."""
    w.load(",ann_nick,87000000001,,Ann,Testov,,\n")
    [card] = _mine(w, _nick(1, "ann_nick"))
    _mine(w, _nick(1, "renamed"))
    w.con.execute("UPDATE students SET first_name = 'Ann' WHERE user_id = ?", (uid_of(w.con, 2),))
    assert _mine(w, _nick(2, "ann_nick")) == []
    assert _mine(w, _nick(1, "renamed")) == [card]


def test_filled_fields_and_the_caps(w, monkeypatch):
    bound = lambda: w.con.execute("SELECT COUNT(*) FROM pending_claims WHERE user_id IS NOT NULL AND status = 'pending'").fetchone()[0]  # noqa: E731
    w.con.execute("UPDATE students SET school = 'SITE', course = 3 WHERE user_id = ?", (uid_of(w.con, 1),))
    monkeypatch.setattr(claims, "A_DAY", 99)
    w.load(f",,,{Y}B030001,Ann,Testov,site,3\n")  # nothing new: no card, and the row isn't bound
    assert _mine(w, tma(1)) == [] and bound() == 0
    for i in range(12):
        w.load(f",,870000001{i:02},{Y}B030001,Ann,Testov,,\n")
    cards = _mine(w, tma(1))
    assert [x["phone"][-5:] for x in cards] == ["01 00", "01 01", "01 02"]             # three, oldest first
    assert bound() == claims.MINE and _count(w) == 13                                 # the rest wait, none dropped
    assert _say(w, tma(1), cards[0], "yes").json()["student"]["phone"] == "+77000000100"
    # the phone filled: the other phones ask nothing now and theirs go (a phone never replaces a phone: its middle is hidden)
    assert _mine(w, tma(1)) == [] and bound() == 0
    assert w.con.execute("SELECT COUNT(*) FROM pending_claims WHERE status = 'declined' AND phone IS NULL").fetchone()[0] == 9
    w.load(f",,,{Y}B030001,Ann,Testov,,4\n")                                           # the cap is free again
    assert [x["course"] for x in _mine(w, tma(1))] == [4]


def test_the_reply_never_says_who_has_an_account(w, capsys):
    w.load(f",,87000000001,{Y}B030001,Ann,Testov,,\nx\n,,87000000009,,No,Match,,\n")
    known = capsys.readouterr().out
    w.load(f",,87000000001,{Y}B039999,Ann,Testov,,\nx\n,,87000000009,,No,Match,,\n")
    assert known == "batch 1: 1 rows saved\nmalformed (no identifier of one person): rows 3\nmalformed (nothing to add): rows 4\n"
    assert capsys.readouterr().out == known.replace("batch 1", "batch 2")
    assert [(r[0], r[1], json.loads(r[2])) for r in w.con.execute("SELECT actor_id, target, data FROM audit_log WHERE action = 'claims_upload' ORDER BY id")] == [
        (w.boss, "org:1", {"batch": 1, "rows": 1}), (w.boss, "org:1", {"batch": 2, "rows": 1})]


def test_files_refused(w, monkeypatch):
    row = f",,87000000001,{Y}B030001,Ann,Testov,,\n"
    for bad, why in ((b"iin,phone\n1,2\n", "only of"), (b"phone,phone\n1,2\n", "only of"), (b"", "only of"), (b"PK\x03\x04junk", "not an xlsx"),
                     (b"\xff\xfe\x00", "UTF-8"), (HEAD.encode(), "no good rows"),
                     # one username under two names: a shared account, nobody's
                     ((HEAD + ",club,87000000001,,Ann,Testov,site,\n,club,87000000001,,Ben,Testov,site,\n").encode(), "no identifier")):
        with pytest.raises(SystemExit, match=why):
            w.load(bad)
    with pytest.raises(SystemExit, match="no such org"):
        w.load(row, org="nobody")
    with monkeypatch.context() as m:
        m.setattr(claims, "MAX_ROWS", 1)
        with pytest.raises(SystemExit, match="more than 1 rows"):
            w.load(row + f",,87000000002,{Y}B030002,Ben,Testov,,\n")
    assert not w.con.execute("SELECT 1 FROM import_batches").fetchone()
    w.load(row)
    with pytest.raises(SystemExit, match="loaded already"):
        w.load(row)
    w.load(row + "\n")
    w.load(row + "\n\n")
    with pytest.raises(SystemExit, match="files a day"):
        w.load(row + "\n\n\n")
    w.con.execute("UPDATE users SET role = 'user' WHERE id = ?", (w.boss,))  # the creator alone
    for cmd in (["claims-import", "it"], ["claims-undo", "1"], ["claims-forget"]):
        with pytest.raises(SystemExit, match="creator"):
            admin.main(cmd)


def _xlsx(cells: list[list[str]]) -> bytes:
    """Numbers as Excel keeps them, the rest inline."""
    out = io.BytesIO()
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    cell = lambda x: f"<c><v>{x}</v></c>" if x[:1].isdigit() and "B" not in x else f'<c t="inlineStr"><is><t>{x}</t></is></c>'  # noqa: E731
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{ns}" xmlns:r="{rel}"><sheets><sheet name="Members" sheetId="1" r:id="r1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="r1" Target="sheet.xml"/></Relationships>')
        z.writestr("xl/sheet.xml", f'<worksheet xmlns="{ns}"><sheetData>'
                   + "".join(f"<row>{''.join(cell(x) for x in r)}</row>" for r in cells) + "</sheetData></worksheet>")
    return out.getvalue()


def test_excel_by_gz_and_undo_and_forget(w, capsys, monkeypatch):
    book = _xlsx([["Student ID", "First name", "Last name", "Phone", "Course", "Team", "Instagram"],
                  [f"{Y}B030001", "Ann", "Testov", "8.7000000001E10", "2.0", "Red", "@ann"],
                  [f"{Y}B030002", "Ben", "Testov", "87000000002.0", "", "", ""]])
    admin.main(["claims-import", "it", "--gz", base64.b64encode(gzip.compress(book)).decode()])
    assert capsys.readouterr().out == "batch 1: 2 rows saved\n"
    assert w.con.execute("SELECT sheet FROM import_batches").fetchone()[0] == "Members"
    [a], [b] = _mine(w, tma(1)), _mine(w, tma(2))
    assert (a["phone"], a["course"], b["phone"]) == ("+7 (700) ••• 00 01", 2, "+7 (700) ••• 00 02")
    assert "Red" not in str([tuple(r) for r in w.con.execute("SELECT * FROM pending_claims")])
    monkeypatch.setattr(admin.sys, "stdin", types.SimpleNamespace(buffer=io.BytesIO(b"8 700 000 00 02\n")))  # never in the arguments
    admin.main(["claims-forget"])
    assert capsys.readouterr().out == "deleted 1\n" and _mine(w, tma(2)) == [] and _count(w) == 1
    assert _say(w, tma(1), a, "yes").status_code == 200
    admin.main(["claims-undo", "1"])
    assert _count(w) == 0 and w.con.execute("SELECT phone FROM students WHERE user_id = ?", (uid_of(w.con, 1),)).fetchone()[0] == "+77000000001"
    assert [r[0] for r in w.con.execute("SELECT action FROM audit_log WHERE action LIKE 'claims%' ORDER BY id")] == ["claims_upload", "claims_forget", "claims_undo"]
    with pytest.raises(SystemExit, match="no such batch"):
        admin.main(["claims-undo", "1"])


def test_deleting_the_account_takes_its_rows(w):
    w.con.execute("UPDATE students SET phone = '+77000000001' WHERE user_id = ?", (uid_of(w.con, 1),))
    w.load(f",,,{Y}B030001,Ann,Testov,site,\n,,,{Y}B030002,Ben,Testov,site,\n")
    assert _mine(w, tma(1)) and _count(w) == 2
    # unbound ones that name this account's identifiers go too, whatever the name on them
    w.load(f",,87000000001,,Other,Person,site,\n,,,{Y}B030001,Third,Person,site,\n1,,,,Fourth,Person,site,\n")
    w.c.get("/api/me", headers=_nick(1, "ann_nick"))
    w.load(",ann_nick,,,Fifth,Person,site,\n")
    delete_now(w.c, w.cfg, _nick(1, "ann_nick"))
    assert [r[0] for r in w.con.execute("SELECT first_name FROM pending_claims")] == ["Ben"]


def test_the_migration_drops_the_old_suggestions():
    con = sqlite3.connect(":memory:", isolation_level=None)
    con.create_function("expected_name", 6, lambda *a: False, deterministic=True)
    con.executescript(db.SCHEMA)
    for n, sql in MIGRATIONS:
        if n == 314:
            con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (3, 'it', 'club', 'IT', 'IT', 'x', 0)")
            con.execute("INSERT INTO events (id, org_id, title, created_at, updated_at) VALUES (5, 3, 'Fair', 0, 0)")
            con.execute("""INSERT INTO profile_suggestions (student_id, username, first_name, last_name, phone, course, event_id, created_at)
                VALUES ('24B030001', NULL, 'Ann', 'Testov', '+77000000001', 2, 5, 7), (NULL, 'ben_nick', 'Ben', 'Testov', '+77000000002', NULL, 5, 8)""")
        con.executescript(sql)
    assert BASE < 314
    # kept under "up to 30 days": dropped, never moved into rows that wait for good
    assert con.execute("SELECT COUNT(*) FROM pending_claims").fetchone() == (0,)
    assert not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'profile_suggestions'").fetchone()


def test_the_lookup_on_every_open_never_walks_the_waiting_rows():
    con = sqlite3.connect(":memory:")
    con.create_function("expected_name", 6, lambda *a: False, deterministic=True)
    con.executescript((Path(db.__file__).with_name("schema.current.sql")).read_text(encoding="utf-8"))
    # a list of student ids alone, then the nightly ANALYZE: the NULL columns must not turn the lookups into a walk
    con.execute("""WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 300)
        INSERT INTO pending_claims (batch_id, student_id, created_at) SELECT 1, 'S' || i, 0 FROM n""")
    con.execute("ANALYZE")
    asked = []
    con.set_trace_callback(asked.append)
    con.row_factory = sqlite3.Row
    claims._waiting(con, {"phone": "x", "student_id": "x"}, {"tg_id": 1, "tg_username": "x"})
    plan = " ".join(r[3] for r in con.execute("EXPLAIN QUERY PLAN " + asked[0]))
    assert "SCAN" not in plan and "by_user " not in plan and all(f"pending_claims_by_{k} " in plan for k in ("tg", "username", "phone", "sid")), plan
