"""GPA Quest's switch: /api/me says `gpaquest` only with ENABLE_GPAQUEST=1 and to a Telegram id in GPAQUEST_TESTERS."""
from __future__ import annotations

import base64
from dataclasses import replace

from fastapi.testclient import TestClient

from helpers import BOT, env, tma  # noqa: F401  (env is a fixture)
from kbtu import app, config


def test_config_reads_the_switch_and_its_testers(monkeypatch):
    monkeypatch.setattr(config, "_dotenv", lambda: {})
    monkeypatch.setenv("BOT_TOKEN", BOT)
    monkeypatch.setenv("TOKEN_KEY", base64.b64encode(b"0" * 32).decode())
    monkeypatch.delenv("ENABLE_GPAQUEST", raising=False)
    monkeypatch.delenv("GPAQUEST_TESTERS", raising=False)
    cfg = config.load()
    assert (cfg.enable_gpaquest, cfg.gpaquest_testers) == (False, frozenset())  # off by default
    monkeypatch.setenv("ENABLE_GPAQUEST", "1")
    monkeypatch.setenv("GPAQUEST_TESTERS", "7, 8 x9")
    cfg = config.load()
    assert (cfg.enable_gpaquest, cfg.gpaquest_testers) == (True, frozenset({7, 8}))  # a typo is left out


def test_me_says_it_to_a_tester_alone(env):
    c, cfg = env
    assert "gpaquest" not in c.get("/api/me", headers=tma(7)).json()  # off: nobody
    listed = TestClient(app.create(replace(cfg, gpaquest_testers=frozenset({7}))))
    assert "gpaquest" not in listed.get("/api/me", headers=tma(7)).json()  # listed, the switch off: nothing
    on = TestClient(app.create(replace(cfg, enable_gpaquest=True, gpaquest_testers=frozenset({7}))))
    assert on.get("/api/me", headers=tma(7)).json()["gpaquest"] is True
    assert "gpaquest" not in on.get("/api/me", headers=tma(8)).json()  # not a tester
