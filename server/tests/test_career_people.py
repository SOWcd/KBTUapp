"""The retired career suggestions keep their old data covered by account deletion."""
from kbtu import db
from helpers import delete_now, env, login, tma  # noqa: F401


def test_retired_career_data_is_erased_with_account(env):
    c, cfg = env
    uid = login(c, 10, "ann")["id"]
    con = db.connect(cfg.db_path)
    try:
        with db.tx(con):
            con.execute("INSERT INTO career_people (user_id, version, at) VALUES (?, 'career_people4', 0)", (uid,))
            con.execute("INSERT INTO career_tracks (user_id, track) VALUES (?, 'site-data-science')", (uid,))
        delete_now(c, cfg, tma(10))
        assert not con.execute("SELECT 1 FROM career_people WHERE user_id = ?", (uid,)).fetchone()
        assert not con.execute("SELECT 1 FROM career_tracks WHERE user_id = ?", (uid,)).fetchone()
    finally:
        con.close()
