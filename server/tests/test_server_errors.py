import json
import re
from contextlib import closing

from fastapi.testclient import TestClient

from kbtu import admin, app, config, db, logic, server_errors
from helpers import env  # noqa: F401


def test_server_errors_survive_restart_with_bounded_records(env, monkeypatch, capsys):
    client, cfg = env
    at = 2_000_000_000
    monkeypatch.setattr(config, "load", lambda: cfg)
    monkeypatch.setattr(server_errors, "time", lambda: at)

    def fail(con, slug, body, visitor):
        raise RuntimeError(f"message-marker {slug} {body}")

    monkeypatch.setattr(logic.forms, "submit", fail)
    with closing(db.connect(cfg.db_path)) as con, db.tx(con):
        insert = "INSERT INTO server_errors (at, route, exception, frames) VALUES (?, ?, ?, ?)"
        con.executemany(insert, [(at - 2 * 86400, "/older", "ValueError", "[]")] * 5000)
        con.execute(insert, (at - 31 * 86400, "/expired", "ValueError", "[]"))

    def request_failure(application, slug):
        with TestClient(application, raise_server_exceptions=False) as running:
            response = running.post(f"/api/f/{slug}?q=query-marker", json={"user_id": "body-marker"})
            assert response.status_code == 500 and response.text == "Internal Server Error"

    assert client.post("/api/f/test", content="{").status_code == 400
    request_failure(client.app, "path-marker-one")
    request_failure(app.create(cfg), "path-marker-two")

    with closing(db.connect(cfg.db_path)) as con:
        assert con.execute("SELECT COUNT(*) FROM server_errors").fetchone()[0] == 5000
        assert not con.execute("SELECT 1 FROM server_errors WHERE route = '/expired'").fetchone()
        errors = con.execute("SELECT at, route, exception, frames FROM server_errors ORDER BY id DESC LIMIT 2").fetchall()
    for saved_at, route, exception, encoded in errors:
        assert (saved_at, route, exception) == (at, "/api/f/{slug}", "RuntimeError")
        frames = json.loads(encoded)
        assert 1 <= len(frames) <= 3
        assert re.fullmatch(r"kbtu/routes/pages\.py:[0-9]+", frames[0])
        assert all(re.fullmatch(r"kbtu/[\w/]+\.py:[0-9]+", frame) for frame in frames)
        assert "marker" not in encoded

    first_frame = json.loads(errors[0]["frames"])[0]
    admin.main(["errors", "--days", "1"])
    assert capsys.readouterr().out == f"2\t/api/f/{{slug}}\t{first_frame}\n"
    admin.main(["errors"])
    assert capsys.readouterr().out.splitlines() == [
        "4998\t/older\t(no app frame)",
        f"2\t/api/f/{{slug}}\t{first_frame}",
    ]


def test_a_failed_booking_leaves_no_line(env, monkeypatch):
    """The psychologist's booking (the privacy policy, section 18): not even its time in a log table the backups carry."""
    import dataclasses
    from kbtu import bookings
    from helpers import login, tma
    client, cfg = env
    login(client, 2, "ann")
    client.app.state.cfg = dataclasses.replace(cfg, psych="1")

    async def fail(con, v):
        raise RuntimeError("boom")
    monkeypatch.setattr(bookings, "state", fail)
    quiet = TestClient(client.app, raise_server_exceptions=False)
    assert quiet.get("/api/slots", headers=tma(2)).status_code == 500
    with closing(db.connect(cfg.db_path)) as con:
        assert not con.execute("SELECT 1 FROM server_errors").fetchone()
