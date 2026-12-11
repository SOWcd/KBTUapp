"""Migration 320: club 45 (SITE Senate) into the school's org 5, hidden, its people and posts moved; elsewhere nothing."""
from kbtu import db


def _run(con):
    con.executescript(f"BEGIN;{dict(db.MIGRATIONS)[320]}COMMIT;")


def _setup(tmp_path, slug="sitesenate"):
    db.init(str(tmp_path / "m.db"))
    con = db.connect(str(tmp_path / "m.db"))
    con.execute("DELETE FROM orgs")
    for oid, s, links in ((5, "site", '["https://a.kz"]'), (45, slug, '["https://b.kz", "https://a.kz"]')):
        con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, links, created_at) VALUES (?, ?, 'club', ?, 'S', 'trophy_3d', ?, 0)", (oid, s, s, links))
    for u in range(1, 6):
        con.execute("INSERT INTO users (id, tg_id, tg_first_name, created_at, seen_at) VALUES (?, ?, 'x', 0, 0)", (u, u))
    for oid, u, role in ((5, 1, "president"), (5, 2, "member"), (45, 2, "head"), (45, 3, "president"), (45, 4, "head"), (45, 5, "member")):
        con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, ?, 0)", (oid, u, role))
    con.execute("INSERT INTO org_bans (org_id, user_id, created_at) VALUES (5, 5, 0)")
    con.execute("INSERT INTO posts (id, org_id, title, created_at) VALUES (1, 45, 'p', 0)")
    con.execute("INSERT INTO subscriptions VALUES (4, 45, 7)")
    for n, oid in ((1, 5), (2, 45)):
        con.execute("INSERT INTO chats (id, title, kind, url, tg_chat_id, org_id, main, created_at) VALUES (?, 'g', 'group', ?, ?, ?, 1, 0)", (n, f"u{n}", -n, oid))
    con.execute("INSERT INTO chat_sync (chat_id, org_id, kind, created_at) VALUES (-2, 45, 'main', 0)")
    return con


def test_merged_once(tmp_path):
    con = _setup(tmp_path)
    for _ in range(2):  # again: the club is hidden already, nothing more
        _run(con)
        assert dict(con.execute("SELECT user_id, role FROM org_members WHERE org_id = 5").fetchall()) == {1: "president", 2: "member", 3: "vice", 4: "head"}
        assert con.execute("SELECT COUNT(*) FROM org_members WHERE org_id = 45").fetchone()[0] == 4
        assert con.execute("SELECT status FROM orgs WHERE id = 45").fetchone()[0] == "hidden"
        assert con.execute("SELECT links FROM orgs WHERE id = 5").fetchone()[0] == '["https://a.kz","https://b.kz"]'
        assert con.execute("SELECT org_id FROM posts").fetchone()[0] == 5
        assert con.execute("SELECT org_id, main FROM chats WHERE id = 2").fetchone()[:] == (5, 0)
        assert con.execute("SELECT user_id FROM subscriptions WHERE org_id = 5").fetchone()[0] == 4
        assert not con.execute("SELECT 1 FROM chat_sync").fetchone()
        got = [r[0] for r in con.execute("SELECT action FROM audit_log ORDER BY action")]
        assert got == ["chat_sync_unlink", "org_hide", "org_merge", "role_change", "role_change"]
    con.close()


def test_other_orgs_untouched(tmp_path):
    con = _setup(tmp_path, "chess")
    _run(con)
    assert con.execute("SELECT status FROM orgs WHERE id = 45").fetchone()[0] == "active"
    assert con.execute("SELECT COUNT(*) FROM org_members WHERE org_id = 5").fetchone()[0] == 2
    assert not con.execute("SELECT 1 FROM audit_log").fetchone()
    con.close()
