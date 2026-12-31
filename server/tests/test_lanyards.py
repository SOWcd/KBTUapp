"""Lanyards: the clubs' (the server's logic.account.LANYARDS and the web's awards.ts SKINS + CLUB_LOOKS are one) and the schools'."""
import re
from pathlib import Path

from PIL import Image

from kbtu import db, logic
from test_core import env, login, tma  # noqa: F401  (env: the fixture)

AWARDS = Path(__file__).resolve().parents[2] / "web" / "src" / "lib" / "awards.ts"


def test_lanyards_match_the_web():
    src = AWARDS.read_text()
    hand = re.search(r"const SKINS = \{(.*?)\} as const", src, re.S).group(1)
    looks = re.search(r"export const CLUB_LOOKS = \{(.*?)\n\} satisfies", src, re.S).group(1)
    web = re.findall(r"(\w+): '\w+'", hand) + re.findall(r"^  (\w+): \{", looks, re.M)
    assert len(web) == len(set(web)) and set(web) == set(logic.account.LANYARDS)
    schools = re.search(r"export const SCHOOL_LOOKS = \{(.*?)\n\} satisfies", src, re.S).group(1)
    assert set(re.findall(r"^  (\w+): \{", schools, re.M)) == set(logic.account.SCHOOL_LANYARDS)


def test_minis_are_fully_painted():
    """A Look tile's thumbnail covers its whole card: three schools' were once saved cut off or empty."""
    minis = sorted((AWARDS.parents[1] / "assets" / "lanyards" / "minis").glob("*.webp"))
    assert minis
    for f in minis:
        im = Image.open(f).convert("RGBA")
        assert all(im.getpixel((x, y))[3] >= 250 for x in (8, im.width - 9) for y in (8, im.height - 9)), f.name


def test_school_slug():
    """A student's school as prod writes it (the portal's full names and abbreviations, Settings' names) to its org."""
    cases = {"\u0428\u0418\u0422\u0438\u0418": "site", "\u0428\u043a\u043e\u043b\u0430 \u0438\u043d\u0444\u043e\u0440\u043c\u0430\u0446\u0438\u043e\u043d\u043d\u044b\u0445 \u0442\u0435\u0445\u043d\u043e\u043b\u043e\u0433\u0438\u0439 \u0438 \u0438\u043d\u0436\u0435\u043d\u0435\u0440\u0438\u0438": "site",
             "\u0428\u042d\u0438\u041d\u0413\u0418": "seogi", "\u0411\u0428": "business", "\u0411\u0438\u0437\u043d\u0435\u0441 \u0448\u043a\u043e\u043b\u0430": "business", "\u0428\u0425\u0418": "sce",
             "\u0428\u041c\u0438\u0417\u0422": "smsgt", "\u0428\u0413": "geology", "\u041a\u041c\u0410": "kma", "\u0428\u041f\u041c": "sam", "\u041c\u0428\u042d": "ise",
             "\u0428\u043a\u043e\u043b\u0430 \u043f\u0440\u0430\u0432\u0430": "law", "\u0428\u043a\u043e\u043b\u0430 \u0441\u043e\u0446\u0438\u0430\u043b\u044c\u043d\u044b\u0445 \u043d\u0430\u0443\u043a": "sss",
             " site ": "site", "\u0414\u0418\u0422": None, "": None, None: None}
    assert {k: logic.account.school_slug(k) for k in cases} == cases
    assert set(logic.account.SCHOOL_LANYARDS) == {s["slug"] for s in logic.clubs.SCHOOLS}


def test_school_lanyard(env, con):
    """A school's lanyard is its own students' alone, with no joining, and mine by default; a school no longer mine falls back to KBTU's."""
    c, cfg = env
    ann, bob = login(c, 80, "ann"), login(c, 81, "bob")                 # both SITE (login)
    site, ise = 1, 2
    con.execute("""INSERT INTO orgs (id, slug, kind, name, short, emoji, official, created_at) VALUES (1, 'site', 'school', 'IT', 'IT', 'laptop_3d', 1, 0),
        (2, 'ise', 'school', 'ISE', 'IS', 'laptop_3d', 1, 0)""")
    con.execute("UPDATE students SET school = 'ISE' WHERE user_id = ?", (bob["id"],))
    con.commit()
    A, B = tma(80, "Ann"), tma(81, "Bob")
    assert c.get("/api/me", headers=A).json()["skin"] == site          # never picked: my school's comes by itself (owner, Nov 2)
    assert c.patch("/api/me", headers=A, json={"skin": None}).json()["skin"] is None   # KBTU's picked: it stays
    assert c.patch("/api/me", headers=A, json={"skin": site}).json()["skin"] == site
    assert c.patch("/api/me", headers=A, json={"skin": ise}).status_code == 400   # not my school
    assert c.patch("/api/me", headers=B, json={"skin": site}).status_code == 400
    assert c.get(f"/api/users/{ann['id']}", headers=B).json()["skin"] == site    # others see it
    con.execute("UPDATE users SET is_founder = 1 WHERE id = ?", (bob["id"],))
    con.commit()
    assert c.patch("/api/me", headers=B, json={"skin": site}).json()["skin"] == site   # the creator wears any (Nov 2)
    con.execute("UPDATE students SET school = NULL WHERE user_id = ?", (ann["id"],))
    con.commit()
    assert c.get("/api/me", headers=A).json()["skin"] is None          # no school any more: KBTU's


def test_lanyard_by_name(env, con):
    """A drawn club made in the app under another slug wears its lanyard by its name (kbtu.mag, Nov 4)."""
    c, cfg = env
    login(c, 1, "ali")
    con.execute("""INSERT INTO orgs (id, slug, kind, name, short, emoji, official, created_at) VALUES
        (90, 'club-90', 'club', 'kbtu.mag', 'km', 'x', 0, 0), (91, 'club-91', 'club', 'kbtu news', 'km', 'x', 0, 0), (92, 'club-92', 'club', 'Mag', 'm', 'x', 0, 0)""")
    uid = c.get("/api/me", headers=tma(1)).json()["id"]
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (90, ?, 'member', 0), (91, ?, 'member', 0), (92, ?, 'member', 0)", (uid, uid, uid))
    assert logic.account._skin_ok(con, uid, 90) and logic.account._skin_ok(con, uid, 92) and not logic.account._skin_ok(con, uid, 91)


def test_archive(env):
    """The archive (owner, Nov 25): the web's ARCHIVE_LOOKS are the server's; anyone tries one on in the picker (the web
    alone), the creator alone wears one and others see it on his card; any other pick lets it go."""
    looks = re.search(r"export const ARCHIVE_LOOKS = \{(.*?)\n\} satisfies", AWARDS.read_text(), re.S).group(1)
    assert set(re.findall(r"^  (\w+): \{", looks, re.M)) == set(logic.ARCHIVE)
    c, cfg = env
    login(c, 82, "ann")
    bob = login(c, 83, "bob")
    A, B = tma(82, "Ann"), tma(83, "Bob")
    assert c.patch("/api/me", headers=A, json={"skin": "dota_rune"}).status_code == 400   # not the creator
    con = db.connect(cfg.db_path)
    con.execute("UPDATE users SET is_founder = 1 WHERE id = ?", (bob["id"],))
    con.commit()
    assert c.patch("/api/me", headers=B, json={"skin": "dota_nope"}).status_code == 400    # not in the archive
    assert c.patch("/api/me", headers=B, json={"skin": "dota_rune"}).json()["skin"] == "dota_rune"
    assert c.get("/api/me", headers=B).json()["skin"] == "dota_rune"
    assert c.get(f"/api/users/{bob['id']}", headers=A).json()["skin"] == "dota_rune"     # a stranger sees it too
    assert c.patch("/api/me", headers=B, json={"skin": "sower"}).json()["skin"] == "sower"  # back to his own
    c.patch("/api/me", headers=B, json={"skin": "dota_clash"})
    assert c.patch("/api/me", headers=B, json={"skin": None}).json()["skin"] is None
    assert con.execute("SELECT skin_look FROM users WHERE id = ?", (bob["id"],)).fetchone()[0] is None
    con.execute("UPDATE users SET skin_pick = 'sower', skin_look = 'dota_clash', is_founder = 0 WHERE id = ?", (bob["id"],))
    con.commit()
    assert c.get("/api/me", headers=B).json()["skin"] != "dota_clash"                     # no longer the creator: not his


def test_look_grant(env, monkeypatch, capsys):
    """An archived look the creator grants one person (admin look-grant): theirs to wear like the creator's, /me unlocks it
    in the picker, others see it; revoked, the pick falls back and is refused."""
    from kbtu import admin, config
    c, cfg = env
    monkeypatch.setattr(config, "load", lambda: cfg)
    login(c, 84, "cat")
    dan = login(c, 85, "dan")
    C, D = tma(84, "Cat"), tma(85, "Dan")
    assert c.get("/api/me", headers=D).json()["looks"] == []
    assert c.patch("/api/me", headers=D, json={"skin": "dota_rune"}).status_code == 400
    admin.main(["look-grant", "85", "all-dota"])
    assert "granted" in capsys.readouterr().out
    assert c.get("/api/me", headers=D).json()["looks"] == ["dota_ancient", "dota_clash", "dota_rune"]
    assert c.patch("/api/me", headers=D, json={"skin": "dota_rune"}).json()["skin"] == "dota_rune"
    assert c.get(f"/api/users/{dan['id']}", headers=C).json()["skin"] == "dota_rune"      # a stranger sees it too
    assert c.get("/api/me", headers=C).json()["looks"] == []                                # nobody else's
    admin.main(["look-revoke", "85", "dota_rune"])
    assert c.get("/api/me", headers=D).json()["looks"] == ["dota_ancient", "dota_clash"]
    assert c.get("/api/me", headers=D).json()["skin"] != "dota_rune"                       # revoked: it falls back
    assert c.get(f"/api/users/{dan['id']}", headers=C).json()["skin"] != "dota_rune"
    assert c.patch("/api/me", headers=D, json={"skin": "dota_rune"}).status_code == 400
    assert c.patch("/api/me", headers=D, json={"skin": "dota_clash"}).json()["skin"] == "dota_clash"
