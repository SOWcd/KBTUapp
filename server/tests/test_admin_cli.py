"""Admin CLI confirmations, user lookup, and clean argument failures."""
import base64
import gzip
import io
import json
import zipfile
from urllib.parse import urlsplit

import pytest

from kbtu import admin, admin_orgs, config, db, logic, xlsx
from helpers import env, ev_row, it_club, login, tma  # noqa: F401
from test_vol import _xlsx


@pytest.fixture
def cli(env, monkeypatch):
    c, cfg = env
    monkeypatch.setattr(config, "load", lambda: cfg)
    con = db.connect(cfg.db_path)
    yield c, con
    con.close()


def _packed(raw):
    return base64.b64encode(gzip.compress(raw)).decode()


def test_duplicate_telegram_username(cli):
    c, con = cli
    first, second = login(c, 10, "first"), login(c, 11, "second")
    login(c, 12, "admin")
    con.execute("UPDATE users SET role = 'admin' WHERE tg_id = 12")
    con.execute("UPDATE users SET tg_username = 'Duplicate' WHERE tg_id = 10")
    con.execute("UPDATE users SET tg_username = 'duplicate' WHERE tg_id = 11")
    admin.main(["org", "chess", "Chess Club", "CH", "laptop_3d"])
    oid = con.execute("SELECT id FROM orgs WHERE slug = 'chess'").fetchone()[0]
    who = "@DUPLICATE"
    for args in (["move", who, "12", "--yes"], ["move", "12", who, "--yes"], ["unlink", who, "--yes"],
                 ["staff", who, "--yes"], ["founder", who, "--yes"], ["role", who, "chess", "head"],
                 ["unseat", who, "1"], ["fix", who, "reset"], ["mark", who, "idea"]):
        with pytest.raises(SystemExit, match="use the Telegram ID"):
            admin.main(args)
    url = f"/api/admin/orgs/{oid}/role"
    response = c.put(url, headers=tma(12), json={"who": who, "role": "head"})
    assert response.status_code == 400 and response.json()["error"] == "bad_input"
    assert "use the Telegram ID" in response.json()["message"]
    assert not con.execute("SELECT 1 FROM org_members WHERE org_id = ?", (oid,)).fetchone()
    assert c.put(url, headers=tma(12), json={"who": "11", "role": "head"}).status_code == 200
    admin.main(["mark", "10", "idea"])
    assert con.execute("SELECT mark FROM users WHERE id = ?", (first["id"],)).fetchone()[0] == "idea"
    assert con.execute("SELECT user_id FROM org_members WHERE org_id = ?", (oid,)).fetchone()[0] == second["id"]


def test_destructive_commands_default_to_no(cli, monkeypatch):
    c, con = cli
    login(c, 10, "first")
    c.get("/api/me", headers=tma(11))
    con.execute("INSERT INTO qr_sessions (id, title, pin_hash, created_at) VALUES (1, 'Test', 'test', 0)")
    prompts = []

    def decline(prompt):
        prompts.append(prompt)
        return ""

    monkeypatch.setattr("builtins.input", decline)
    monkeypatch.setattr(db, "init", lambda *_: pytest.fail("redelete started before confirmation"))
    commands = (["staff", "10"], ["staff", "11", "First", "Last"], ["founder", "10"], ["move", "10", "11"],
                ["unlink", "10"], ["redelete"], ["checkin", "expect", "1", _packed(b"[]"), "--only"],
                ["donation", "remove", "1"], ["credit", "del", "1"])
    for args in commands:
        with pytest.raises(SystemExit, match="^cancelled$"):
            admin.main(args)
    assert len(prompts) == len(commands) and all(prompt.endswith("[y/N] ") for prompt in prompts)
    assert not con.execute("SELECT 1 FROM users WHERE is_founder = 1").fetchone()

    def no_stdin(_):
        raise EOFError

    monkeypatch.setattr("builtins.input", no_stdin)
    with pytest.raises(SystemExit, match="use --yes"):
        admin.main(["founder", "10"])
    admin.main(["founder", "--yes", "10"])
    assert con.execute("SELECT tg_id FROM users WHERE is_founder = 1").fetchone()[0] == 10

    monkeypatch.setattr("builtins.input", lambda _: " Y ")
    admin.main(["founder", "11"])
    founder = con.execute("SELECT id, tg_id FROM users WHERE is_founder = 1").fetchall()
    assert [row["tg_id"] for row in founder] == [11]
    assert con.execute("SELECT target FROM audit_log WHERE action = 'founder' ORDER BY id DESC LIMIT 1").fetchone()[0] == f"user:{founder[0]['id']}"


def test_move_carries_the_ban_to_both(cli):
    """The support moves a stolen account that got banned: the Telegram that earned it stays banned"""
    c, con = cli
    first = login(c, 10, "first")
    c.get("/api/me", headers=tma(11))
    con.execute("UPDATE users SET banned_at = 1 WHERE id = ?", (first["id"],))
    admin.main(["move", "10", "11", "--yes"])
    assert con.execute("SELECT tg_id FROM users WHERE id = ?", (first["id"],)).fetchone()[0] == 11
    assert [r[0] for r in con.execute("SELECT banned_at FROM users WHERE tg_id IN (10, 11)")] == [1, 1]


@pytest.mark.parametrize("merge_credits", [False, True])
@pytest.mark.parametrize("table, column", [
    ("subscriptions", "user_id"), ("saved_events", "user_id"), ("outside_going", "user_id"), ("post_reactions", "user_id"),
    ("broadcast_votes", "user_id"), ("blocks", "user_id"), ("blocks", "blocked_id"),
])
def test_move_refuses_targets_own_rows(cli, table, column, merge_credits):
    c, con = cli
    source = login(c, 10, "first")["id"]
    target = c.get("/api/me", headers=tma(11)).json()["id"]
    it_club(con, source)
    eid = ev_row(con)
    if table == "subscriptions":
        con.execute("INSERT INTO subscriptions (user_id, org_id, created_at) VALUES (?, 1, 0)", (target,))
    elif table == "saved_events":
        con.execute("INSERT INTO saved_events (user_id, event_id, created_at) VALUES (?, ?, 0)", (target, eid))
    elif table == "outside_going":
        con.execute("""INSERT INTO outside_events (id, title, starts_at, timed, over_at, url, source, read_title, read_day, emoji, color, created_at)
            VALUES (1, 'Fest', 0, 0, 1, 'https://a.kz', 'https://a.kz', 'Fest', 0, 'x', 'x', 0)""")
        con.execute("INSERT INTO outside_going (event_id, user_id, created_at) VALUES (1, ?, 0)", (target,))
    elif table == "post_reactions":
        pid = con.execute("INSERT INTO posts (org_id, title, created_at) VALUES (1, 'Test', 0)").lastrowid
        con.execute("INSERT INTO post_reactions (post_id, user_id, kind) VALUES (?, ?, 'heart')", (pid, target))
    elif table == "broadcast_votes":
        con.execute("INSERT INTO broadcast_votes (name, user_id, vote, at) VALUES ('test', ?, 1, 0)", (target,))
    else:
        pair = (target, source) if column == "user_id" else (source, target)
        con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, 0)", pair)
    before = [tuple(r) for r in con.execute(f"SELECT * FROM {table}")]
    with pytest.raises(SystemExit, match=f"the target has its own {table}"):
        admin.main(["move", "--yes", "10", "11", *(["--merge-credits"] if merge_credits else [])])
    assert [tuple(r) for r in con.execute(f"SELECT * FROM {table}")] == before
    assert con.execute("SELECT tg_id FROM users WHERE id = ?", (source,)).fetchone()[0] == 10
    assert con.execute("SELECT tg_id FROM users WHERE id = ?", (target,)).fetchone()[0] == 11
    assert not con.execute("SELECT 1 FROM audit_log WHERE action = 'account_move'").fetchone()


def test_move_signs_out_both_telegrams(cli):
    """A move puts the account on another Telegram: a browser or iPhone signed in under the old one is signed out
    (whoever holds that Telegram now keeps no way into the account), and so is the target's own; the calendar
    subscribed there stops too."""
    c, con = cli
    first = login(c, 10, "first")
    c.get("/api/me", headers=tma(11))
    target = con.execute("SELECT id FROM users WHERE tg_id = 11").fetchone()[0]
    for uid, d in ((first["id"], b"a" * 32), (target, b"b" * 32)):
        con.execute("INSERT INTO web_sessions (digest, user_id, created_at, last_used_at) VALUES (?, ?, 0, 0)", (d, uid))
    feed = urlsplit(c.post("/api/me/calendar", headers=tma(10)).json()["feed"]).path
    assert c.get(feed).status_code == 200
    admin.main(["move", "10", "11", "--yes"])
    assert con.execute("SELECT tg_id FROM users WHERE id = ?", (first["id"],)).fetchone()[0] == 11
    assert not con.execute("SELECT 1 FROM web_sessions").fetchone()
    assert c.get(feed).status_code == 404


@pytest.mark.parametrize("bad", [str(2**63), "\u0661", "\u00b2"])
def test_invalid_cli_ids(cli, bad):
    date = "2030-01-01 12:00"
    for args in (["reg-until", bad, "2030-01-01T12:00:00+05:00"], ["event-link", bad, "https://example.org"],
                 ["came", "1", bad], ["seat", "1", bad], ["unseat", "1", bad],
                 ["photo-call", bad], ["checkin", "expect", bad, _packed(b"[]")], ["grant", "session", bad, "init26"],
                 ["casting", "from-event", bad, date], ["meeting", "new", "Meeting", date, bad, "Hall", "Agenda"]):
        with pytest.raises(SystemExit) as exc:
            admin.main(args)
        assert exc.value.code == admin.__doc__


def test_checkin_new_and_replace_validate_the_whole_list(cli, tmp_path, monkeypatch):
    c, con = cli
    people = tmp_path / "people.json"
    new = ["checkin", "new", "Test session", str(people)]
    with pytest.raises(SystemExit, match="readable UTF-8 JSON file"):
        admin.main(new)
    for raw in ("{", "{}", "[null]", '[{"email": true}]',
                '[{"email": "one@example.org"}, {"email": "two@example.org", "course": "first"}]'):
        people.write_text(raw, encoding="utf-8")
        with pytest.raises(SystemExit):
            admin.main(new)
    assert not con.execute("SELECT 1 FROM qr_sessions").fetchone()
    people.write_text('[{"email": "ONE@example.org", "course": "1"}, {"name": "No email"}]', encoding="utf-8")
    admin.main(new)
    sid = str(con.execute("SELECT id FROM qr_sessions").fetchone()[0])
    expected = "SELECT email FROM qr_expected ORDER BY email"
    assert [r[0] for r in con.execute(expected)] == ["one@example.org"]

    replacement = _packed(json.dumps([{"name": "Test Person", "studentId": "24B12345"}]).encode())
    expect = ["checkin", "expect", sid]
    for bad in ("!", base64.b64encode(b"not gzip").decode(), _packed(b"["), _packed(b"{}"),
                _packed(b'[{"name": "Missing ID"}]'), _packed(b'[{"name": "\\ud800", "studentId": "24B12345"}]')):
        with pytest.raises(SystemExit, match="people"):
            admin.main([*expect, bad, "--only", "--yes"])
        assert [r[0] for r in con.execute(expected)] == ["one@example.org"]
    with pytest.raises(SystemExit, match="no such session"):
        admin.main(["checkin", "expect", "999", replacement])
    admin.main([*expect, replacement[:76] + "\n" + replacement[76:]])
    assert [r[0] for r in con.execute(expected)] == ["id:24b12345", "one@example.org"]
    monkeypatch.setattr("builtins.input", lambda _: pytest.fail("--yes prompted"))
    admin.main([*expect, replacement, "--only", "--yes"])
    assert [r[0] for r in con.execute(expected)] == ["id:24b12345"]

    login(c, 10, "admin")
    con.execute("UPDATE users SET role = 'admin', is_founder = 1 WHERE tg_id = 10")
    for session, award in (("999", "init26"), (sid, "unknown")):
        with pytest.raises(SystemExit, match="refused: bad_input"):
            admin.main(["grant", "session", session, award])
    admin.main(["grant", "session", sid, "init26"])


def test_org_and_auto_publish_roll_back_when_audit_fails(cli, monkeypatch):
    _, con = cli

    def fail(*_):
        raise RuntimeError("audit failed")

    create = ["org", "chess", "Chess Club", "CH", "laptop_3d"]
    with monkeypatch.context() as patched:
        patched.setattr(logic.clubs, "log_action", fail)
        with pytest.raises(RuntimeError, match="audit failed"):
            admin.main(create)
    assert not con.execute("SELECT 1 FROM orgs WHERE slug = 'chess'").fetchone()
    admin.main(create)
    admin.main(["auto-publish", "chess", "on"])
    monkeypatch.setattr(admin_orgs, "log_action", fail)
    with pytest.raises(RuntimeError, match="audit failed"):
        admin.main(["auto-publish", "chess", "off"])
    assert con.execute("SELECT auto_publish FROM org_flags JOIN orgs ON org_id = orgs.id WHERE slug = 'chess'").fetchone()[0] == 1


def test_feeds_counts_the_clubs_socials(cli, capsys, monkeypatch):
    monkeypatch.delenv("INSTAGRAM_COOKIES", raising=False)
    """Every YouTube channel and Instagram account among the clubs' links is a feed source by itself; `feeds` counts them,
    each once, alongside Telegram channels and TikTok link counts."""
    from kbtu import instagram, youtube
    _, con = cli
    links = ["https://instagram.com/chess_kbtu", "https://www.instagram.com/chess_kbtu?igsi=x",  # the same account twice
             "https://youtube.com/@ChessKBTU/videos", "https://telegram.me/chess_news", "https://t.me/+AbCdEfGh12345",  # typed before Studio
             "https://www.tiktok.com/@chess_kbtu?_r=1", "https://vt.tiktok.com/ZSabc123/"]
    oid = create_org_with(con, "Chess Club", "CH", links)
    other = create_org_with(con, "Go Club", "GO", [])
    con.execute("""INSERT INTO chats (title, kind, url, created_at, status, org_id, main, tg_chat_id)
        VALUES ('Go', 'channel', 'https://t.me/go_news', 0, 'org', ?, 1, -100500)""", (other,))  # its channel in Studio
    gone = create_org_with(con, "Old Club", "OC", ["https://t.me/old_news"])
    con.execute("UPDATE orgs SET status = 'hidden' WHERE id = ?", (gone,))
    assert [w["handle"] for w in instagram.feed.wanted(con)] == ["chess_kbtu"]
    assert [w["path"] for w in youtube.feed.wanted(con)] == ["@ChessKBTU"]
    for _ in range(2):  # read twice: still one source
        youtube.feed.read(con, oid, "@ChessKBTU", "UC" + "a" * 22)
    capsys.readouterr()
    admin.main(["feeds"])
    assert capsys.readouterr().out.splitlines() == [
        "youtube: 1 link(s), 1 read, 1 found, 0 post(s)",
        "instagram (off: no Graph credentials or Instagram cookies): 1 link(s), 0 read, 0 found, 0 post(s)",
        "telegram: 2 public channel(s), 2 mirrored, 0 not mirrored; 1 invite link(s)",
        "tiktok (off: TIKTOK unset): 1 link(s), 0 read, 0 found, 0 post(s)"]  # a single video is not a profile
    assert con.execute("SELECT count(*) FROM yt_channels").fetchone()[0] == 1


def create_org_with(con, name: str, short: str, links: list[str]) -> int:
    oid = logic.create_org(con, None, name, short, "trophy_3d", True)
    con.execute("UPDATE orgs SET links = ? WHERE id = ?", (json.dumps(links), oid))
    return oid


M = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


P = "http://schemas.openxmlformats.org/package/2006/relationships"


RELS = f'<Relationships xmlns="{P}"><Relationship Id="r1" Target="worksheets/sheet1.xml"/></Relationships>'


BOOK = f'<workbook xmlns="{M}" xmlns:r="{R}"><sheets><sheet name="A" r:id="r1"/></sheets></workbook>'


def _zip(parts: dict[str, bytes | str], method=zipfile.ZIP_DEFLATED) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", method) as z:
        for name, body in parts.items():
            z.writestr(name, body)
    return buf.getvalue()


def test_malformed_xlsx_is_bad():
    """4: read() promises Bad (admin.py catches only that), never a raw KeyError, ParseError, TypeError, ValueError or
    BadZipFile; and a DTD is refused in UTF-16 too, where a byte search for "<!ENTITY" can't see it."""
    sheet = f'<worksheet xmlns="{M}"><sheetData><row r="1"><c r="A1" t="s"><v>x</v></c></row></sheetData></worksheet>'
    cases = {
        "no rels": _zip({"xl/workbook.xml": BOOK}),
        "broken xml": _zip({"xl/workbook.xml": "<workbook", "xl/_rels/workbook.xml.rels": RELS}),
        "no sheets": _zip({"xl/workbook.xml": f'<workbook xmlns="{M}"/>', "xl/_rels/workbook.xml.rels": RELS}),
        "shared index not a number": _zip({"xl/workbook.xml": BOOK, "xl/_rels/workbook.xml.rels": RELS, "xl/worksheets/sheet1.xml": sheet}),
    }
    good = _zip({"xl/workbook.xml": BOOK, "xl/_rels/workbook.xml.rels": RELS,
                 "xl/worksheets/sheet1.xml": f'<worksheet xmlns="{M}"><sheetData/></worksheet>'}, zipfile.ZIP_STORED)
    cases["crc"] = good.replace(b"<sheetData/>", b"<sheetDatb/>")  # stored, so the bytes change in place: a CRC mismatch
    for what, data in cases.items():
        with pytest.raises(xlsx.Bad):
            print(what)  # pytest shows it on a failure
            xlsx.read(data)
    utf16 = ('<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE w [<!ENTITY a "aaaa">]>'
             f'<workbook xmlns="{M}"><sheets/></workbook>').encode("utf-16")
    assert b"<!ENTITY" not in utf16
    with pytest.raises(xlsx.Bad, match="DTD"):
        xlsx.read(_zip({"xl/workbook.xml": utf16, "xl/_rels/workbook.xml.rels": RELS}))
    assert xlsx.read(_xlsx({"A": [["x", "y"], [], ["", "z"]]})) == ({"A": [["x", "y"], [], ["", "z"]]}, 0)


def test_ai_health_names_links_never_keys(cli, capsys):
    from kbtu import llm
    _, con = cli
    path = con.execute("PRAGMA database_list").fetchone()[2]
    for _ in range(llm.SICK):
        llm._count(path, "cf:@cf/x", False, why="http 401")
    llm._count(path, "groq:y", True, 1200)
    admin.main(["ai-health"])
    out = capsys.readouterr().out
    assert out.splitlines()[0].startswith("dead  cf:@cf/x") and "http 401 5" in out and "2 links, 1 dead" in out


def test_org_logo_stores_the_channel_avatar(cli, monkeypatch):
    from PIL import Image
    from kbtu import media
    _, con = cli
    admin.main(["org", "psy", "Psychological service", "PS", "laptop_3d"])
    pic = io.BytesIO()
    Image.new("RGB", (64, 64), (200, 30, 30)).save(pic, "PNG")

    async def peek(_, url):
        return {"image": pic.getvalue()}

    monkeypatch.setattr(media, "chat_peek", peek)
    admin.main(["org-logo", "psy", "https://t.me/PsySupportKBTU"])
    got = con.execute("SELECT f.kind, f.width FROM orgs o JOIN files f ON f.id = o.logo_file_id WHERE o.slug = 'psy'").fetchone()
    assert tuple(got) == ("org_logo", 64)
