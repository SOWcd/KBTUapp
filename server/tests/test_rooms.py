"""The map's "free now": tools/rooms.py reads a made-up timetable scrape into busy hours by room (the main building's
numbered rooms the map has, nothing else), and /api/map/rooms serves the file, or 404 without it (the feature is off)."""
from __future__ import annotations

import calendar
import dataclasses
import json
import os
import sys
from pathlib import Path

from test_core import env, tma  # noqa: F401  (env: the fixture)

sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))
import rooms  # noqa: E402

L, P = "\u041b", "\u041f"  # lecture, practice
ONLINE = "\u041e\u043d\u043b\u0430\u0439\u043d"
BLDG2 = "(\u043a\u043e\u0440\u043f\u0443\u0441 \u21162)"


def ev(day, start, hours, raw):
    return {"day": day, "start": start, "hours": hours, "room": "", "teacher": "Ivanov I.", "raw": raw}


PROGRESS = {"done": {
    "MATH101": {"name": "Calculus", "events": [
        ev(1, 9, 2, f"Calculus Ivanov I. {L} 305 (40/60)"),
        ev(1, 14, 1, f"Calculus Ivanov I. {P} 251\u0430 (12/30)"),     # a Cyrillic letter: the map's 251a
        ev(3, 10, 1, f"Calculus Ivanov I. {P} 251 \u0410 (12/30)"),    # "251 A": the same room
        ev(2, 9, 1, f"Calculus Ivanov I. {L} {ONLINE} (40/60)"),       # online: no room
        ev(2, 9, 1, f"Calculus Ivanov I. {P} 312 {BLDG2} (10/20)"),     # the second building's 312
        ev(2, 9, 1, f"Calculus Ivanov I. {P} 999 (10/20)"),            # not on the map: listed, skipped
        ev(None, None, 1, f"Calculus Ivanov I. {L} 305 (40/60)"),      # no time
    ]},
}}


def test_tool_parses_and_keeps_only_hours():
    assert rooms.room_of(f"X Y {L} 251\u0430 (1/2)") == "251a" and rooms.room_of(f"X Y {P} 312 {BLDG2}") is None
    got, missing = rooms.busy(PROGRESS, {"305", "251a", "312"})
    assert got == {"305": {"1": [9, 10]}, "251a": {"1": [14], "3": [10]}}
    assert missing == ["999"]
    assert "Ivanov" not in json.dumps(got) and "Calculus" not in json.dumps(got)


def test_tool_dates_the_file_by_its_scrape(tmp_path, monkeypatch):
    """Made again in January from autumn's scrape, it stays autumn's."""
    src, out = tmp_path / "progress.json", tmp_path / "rooms.json"
    src.write_text('{"done": {}}')
    at = calendar.timegm((2026, 11, 14, 10, 0, 0))
    os.utime(src, (at, at))
    monkeypatch.setattr(sys, "argv", ["rooms.py", str(src), str(out)])
    rooms.main()
    assert json.loads(out.read_text())["updated"][:10] == "2026-11-14"


def test_endpoint_with_and_without_the_file(env, tmp_path, monkeypatch):  # noqa: F811
    from kbtu.logic import assistant_campus
    c, cfg = env
    day = lambda *d: monkeypatch.setattr(assistant_campus, "now", lambda: calendar.timegm((*d, 0, 0, 0)) - assistant_campus.TZ)  # noqa: E731
    day(2026, 11, 14)
    path = tmp_path / "rooms.json"
    c.app.state.cfg = dataclasses.replace(cfg, rooms_file=str(path))
    assert c.get("/api/map/rooms", headers=tma(1)).status_code == 404  # no file: off
    path.write_text(json.dumps({"updated": "2026-11-13T10:00:00", "rooms": {"305": {"1": [9]}}}))
    assert c.get("/api/map/rooms", headers=tma(1)).json()["rooms"] == {"305": {"1": [9]}}
    assert c.get("/api/map/rooms").status_code == 403  # signed-in users only
    path.write_text(json.dumps({"updated": "2026-11-14T10:00:00", "rooms": {}}))
    os.utime(path, (1, 1))  # a new file: read again
    assert c.get("/api/map/rooms", headers=tma(1)).json()["rooms"] == {}
    # autumn's file until the first spring term begins (ISE's, Jan 4), then off until a new one
    day(2027, 1, 3)
    assert c.get("/api/map/rooms", headers=tma(1)).status_code == 200
    day(2027, 1, 4)
    assert c.get("/api/map/rooms", headers=tma(1)).status_code == 404
    path.write_text(json.dumps({"updated": "2027-01-04T10:00:00", "rooms": {"305": {"1": [9]}}}))
    assert c.get("/api/map/rooms", headers=tma(1)).status_code == 200


def test_kri_free_rooms(tmp_path, monkeypatch):
    from kbtu.logic import assistant, assistant_campus
    path = tmp_path / "rooms.json"
    # Monday: 305 busy now, 307 in the next hour, 303 later; 310 is an office, 999 isn't on the map
    path.write_text(json.dumps({"rooms": {"305": {"1": [9]}, "307": {"1": [10]}, "303": {"1": [11]}, "310": {}, "999": {}}}))
    at = lambda *t: monkeypatch.setattr(assistant_campus, "now", lambda: calendar.timegm(t) - assistant_campus.TZ)  # noqa: E731
    at(2026, 11, 16, 9, 30, 0)
    line, free = assistant.free_rooms(str(path))
    assert free == {"303"} and "floor 3: 303." in line
    assert assistant.free_rooms(str(tmp_path / "none.json")) is None
    for t in ((2026, 11, 22, 10, 0, 0), (2026, 11, 16, 23, 0, 0), (2026, 8, 3, 10, 0, 0)):  # Sunday, the night, no term
        at(*t)
        assert assistant.free_rooms(str(path)) is None
