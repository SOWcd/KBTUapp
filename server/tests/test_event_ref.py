""""My link" to an event carries a code of its own: it credits the sign-up, and is no friend invite."""
from __future__ import annotations

import json
import re
import time

from kbtu import db, logic
from test_core import env, login, tma  # noqa: F401  (env: the fixture)


def test_event_link_is_no_friend_invite(env, monkeypatch):
    import httpx
    from kbtu import app as server
    real, sent = httpx.AsyncClient, []

    def answer(r):
        sent.append(r.content.decode())
        return httpx.Response(200, json={"ok": True, "result": {"id": "prep1"}})
    monkeypatch.setattr(server.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(answer)))
    c, cfg = env
    pres, zhan = login(c, 90, "pres"), login(c, 92, "zhan")
    con = db.connect(cfg.db_path)
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', 0)")
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (1, ?, 'president', 0)", (pres["id"],))
    con.execute("""INSERT INTO events (id, org_id, status, title, place, starts_at, emoji, color, created_by, created_at, updated_at)
        VALUES (1, 1, 'published', 'Hack', '305', ?, 'laptop_3d', '#3B6BFF', ?, 0, 0)""", (int(time.time()) + 86400, pres["id"]))
    assert c.post("/api/share", headers=tma(90), json={"kind": "ev", "id": 1, "mine": True}).status_code == 200
    code = re.search(r"startapp=ev_1_([A-Z2-7]{10})", json.dumps(json.loads(sent[-1]))).group(1)
    assert code != logic._qr_code(con, pres["id"], "link_code")
    assert c.get(f"/api/invite/{code}", headers=tma(92)).status_code == 404       # no friend card by it
    assert c.post(f"/api/invite/{code}", headers=tma(92)).status_code == 404      # and no friendship
    c.post("/api/events/1/registration", headers=tma(92), json={"ref": code})
    assert con.execute("SELECT invited_by FROM registrations WHERE user_id = ?", (zhan["id"],)).fetchone()[0] == pres["id"]
    assert code not in c.get("/api/me", headers=tma(90)).json()["qr"]  # never the badge's code


def test_a_shared_card_is_a_referral(env):
    """Every share card a student sends carries their share code (seats.ev_ref): an open of it is their referral
    (account.refer, the same rules as r_: the first link wins, only before the KBTU sign-in, never myself), and it
    is no friend link (no card, no friend add); the old links (r_ by the link code, u_ by the badge's) still count."""
    from kbtu.logic.seats import ev_ref
    c, cfg = env
    con = db.connect(cfg.db_path)
    ann, bob = login(c, 300, "ann"), login(c, 301, "bob")
    by = lambda tg: con.execute("SELECT referred_by FROM users WHERE tg_id = ?", (tg,)).fetchone()[0]  # noqa: E731
    refer = lambda tg, code: c.post("/api/referral", headers=tma(tg), json={"code": code}).status_code  # noqa: E731
    share = ev_ref(ann["id"])
    assert share != logic._qr_code(con, ann["id"], "link_code") and share != logic._qr_code(con, ann["id"])
    assert c.get(f"/api/invite/{share}", headers=tma(302)).status_code == 404     # names nobody
    assert c.post(f"/api/invite/{share}", headers=tma(301)).status_code == 404    # adds no friend
    assert refer(300, share) == 204 and by(300) is None                          # not myself
    assert refer(301, share) == 204 and by(301) is None                          # signed in already
    c.get("/api/me", headers=tma(302))
    assert refer(302, share) == 204 and by(302) == ann["id"]                      # a guest: Ann's
    assert refer(302, ev_ref(bob["id"])) == 204 and by(302) == ann["id"]          # the first link wins
    assert refer(303, "AAAAAAAAAA") == 204 and by(303) is None                   # nobody's code
    assert refer(303, logic._qr_code(con, bob["id"], "link_code")) == 204 and by(303) == bob["id"]  # an old r_ link
    assert refer(304, f"{bob['id']}_{logic._qr_code(con, bob['id'])}") == 204 and by(304) == bob["id"]  # a profile QR
