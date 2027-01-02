"""Nov 6: club socials without Telegram, "Message the club" to the President, no emoji in org names."""
from __future__ import annotations

from test_core import env, login, tma  # noqa: F401  (env: the fixture)
from test_team_link import _club


def test_no_telegram_socials(env):
    """t.me, telegram.me, tg:// refused on edit and application; old stored ones stay stored, unseen."""
    c, cfg = env
    pres = login(c, 20, "pres")
    con = _club(cfg, pres["id"])
    P = tma(20, "Pres")
    for bad in ("https://t.me/itclub", "https://telegram.me/x", "https://www.T.me/x", "tg://resolve?domain=x"):
        assert c.patch("/api/orgs/1", headers=P, json={"links": [bad]}).status_code == 400, bad
    assert c.patch("/api/orgs/1", headers=P, json={"links": ["https://instagram.com/it"]}).status_code == 200
    con.execute("""UPDATE orgs SET links = '["https://t.me/old", "https://instagram.com/it"]' WHERE id = 1""")
    assert c.get("/api/orgs/1", headers=P).json()["links"] == ["https://instagram.com/it"]
    assert all("t.me" not in x for o in c.get("/api/orgs", headers=P).json() if o["id"] == 1 for x in o["links"])
    login(c, 30, "ali")
    body = {"name": "Go Players", "short": "GP", "description": "We play go every week.", "emoji": "trophy_3d", "cover": 1}
    assert c.post("/api/club-applications", headers=tma(30), json={**body, "links": ["https://t.me/go"]}).status_code == 400


def test_contact_by_rank(env):
    """The President's @username, else a Vice's; never a Head's; none for a club hiding its members; a guest gets none."""
    c, cfg = env
    pres, vice, head = login(c, 20, "pres"), login(c, 21, "vice"), login(c, 22, "head")
    login(c, 30, "ali")
    con = _club(cfg, pres["id"], **{f"u{vice['id']}": "vice", f"u{head['id']}": "head"})
    name = lambda uid, u: con.execute("UPDATE users SET tg_username = ? WHERE id = ?", (u, uid))  # noqa: E731
    def contact(h=tma(30)):
        o = c.get("/api/orgs/1", headers=h).json()
        assert o["writable"] is (o["contact"] is not None)  # its yes or no, what the list carries for the sheet's footer
        return o["contact"]
    for uid in (pres, vice, head):
        name(uid["id"], None)
    name(head["id"], "head_u")
    assert contact() is None
    name(vice["id"], "vice_u")
    assert contact() == "vice_u"
    name(pres["id"], "pres_u")
    assert contact() == "pres_u"
    assert contact(tma(99, "Guest")) is None
    assert [o["writable"] for o in c.get("/api/orgs", headers=tma(30)).json() if o["id"] == 1] == [True]
    con.execute("UPDATE orgs SET members_hidden = 1 WHERE id = 1")
    assert contact() is None


def test_contact_skips_a_leader_blocked_either_way(env):
    """A leader who blocked me, or whom I blocked, is never whom "Message the club" opens (their profile hides the
    @username too): the next leader instead, else nobody, and the list's writable says the same."""
    c, cfg = env
    pres, vice = login(c, 20, "pres"), login(c, 21, "vice")
    ali = login(c, 30, "ali")["id"]
    con = _club(cfg, pres["id"], **{f"u{vice['id']}": "vice"})
    con.execute("UPDATE users SET tg_username = 'pres_u' WHERE id = ?", (pres["id"],))
    con.execute("UPDATE users SET tg_username = 'vice_u' WHERE id = ?", (vice["id"],))
    def seen():
        o = c.get("/api/orgs/1", headers=tma(30)).json()
        listed = [x["writable"] for x in c.get("/api/orgs", headers=tma(30)).json() if x["id"] == 1]
        assert listed == [o["contact"] is not None] and o["writable"] is (o["contact"] is not None)
        return o["contact"]
    assert seen() == "pres_u"
    con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, 0)", (pres["id"], ali))
    assert seen() == "vice_u"
    con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, 0)", (ali, vice["id"]))
    assert seen() is None
    # a second club with a leader I may write to changes nothing for the first (each club is read on its own)
    con.execute("INSERT INTO orgs (id, kind, name, short, emoji, slug, status, created_at) SELECT 2, kind, 'Other', short, emoji, 'other', status, created_at FROM orgs WHERE id = 1")
    other = login(c, 22, "other")["id"]
    con.execute("UPDATE users SET tg_username = 'other_u' WHERE id = ?", (other,))
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (2, ?, 'president', 0)", (other,))
    assert seen() is None
    assert [x["writable"] for x in c.get("/api/orgs", headers=tma(30)).json() if x["id"] == 2] == [True]
    # a blocked president's @username left on the vice's row (they held it once) is still theirs: not opened through the vice
    con.execute("DELETE FROM blocks WHERE user_id = ?", (ali,))
    con.execute("UPDATE users SET tg_username = 'PRES_u' WHERE id = ?", (vice["id"],))
    assert seen() is None
    con.execute("DELETE FROM blocks")
    assert seen() == "pres_u"

def test_no_emoji_in_names(env):
    """Refused at rename, application and the admin's create, with "emoji" for the app's text."""
    c, cfg = env
    pres = login(c, 20, "pres")
    con = _club(cfg, pres["id"])
    r = c.patch("/api/orgs/1", headers=tma(20, "Pres"), json={"name": "IT \U0001f525"})
    assert r.status_code == 400 and "emoji" in r.text
    login(c, 30, "ali")
    body = {"name": "Chess larpers\U0001f976", "short": "CL", "description": "We play chess all day.", "emoji": "trophy_3d", "cover": 1}
    assert "emoji" in c.post("/api/club-applications", headers=tma(30), json=body).text
    con.execute("UPDATE users SET role = 'admin' WHERE id = ?", (pres["id"],))
    r = c.post("/api/admin/orgs", headers=tma(20, "Pres"), json={"name": "Art \u2728", "short": "AR", "emoji": "trophy_3d"})
    assert r.status_code == 400 and "emoji" in r.text
    assert c.post("/api/admin/orgs", headers=tma(20, "Pres"), json={"name": "Caf\u00e9 \u00d8rsted", "short": "CO", "emoji": "trophy_3d"}).status_code == 200
