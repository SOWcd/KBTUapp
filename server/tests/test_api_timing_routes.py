"""Request timing uses the registered template, including errors, and flushes on shutdown."""
import logging

from fastapi.testclient import TestClient

from helpers import env, tma  # noqa: F401


def test_route_timing_redacts_input_and_counts_errors(env, caplog):
    c, _ = env

    @c.app.post("/api/timing-test/{value}")  # the frontend fallback handles all unmatched GETs
    def timed(value: int):
        if value == 2:
            raise RuntimeError("synthetic failure")
        return {"ok": True}

    c.app.state.timings.flush()
    assert c.post("/api/timing-test/1?secret=private-query").status_code == 200
    assert c.post("/api/timing-test/private-path").status_code == 400
    with TestClient(c.app, raise_server_exceptions=False) as client:
        assert client.post("/api/timing-test/2").status_code == 500
        assert client.get("/api/me").status_code == 403
        assert client.get("/api/me", headers=tma(123)).status_code == 200
        assert client.get("/healthz").status_code == 200
        assert client.get("/api/not-a-registered-route").status_code == 404
        with caplog.at_level(logging.INFO, logger="uvicorn.error"):
            rows = {r["route"]: r for r in c.app.state.timings.flush()}
        assert rows["/api/timing-test/{value}"]["count"] == 3
        assert rows["/api/me"]["count"] == 2
        assert len(rows) == 2
        assert "private-query" not in caplog.text and "private-path" not in caplog.text
        assert "Authorization" not in caplog.text
        # The final partial interval is reported even with background bot jobs disabled.
        assert client.post("/api/timing-test/1").status_code == 200
        caplog.set_level(logging.INFO, logger="uvicorn.error")
    assert c.app.state.timings.flush() == []
    assert "route=/api/timing-test/{value} count=1" in caplog.text
