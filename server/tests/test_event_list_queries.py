"""School visibility has a fixed read count and preserves each single-event decision.

Uses the same source/SQLite harness as test_hot_scan_indexes; no HTTP dependencies needed.
"""
import builtins
import json
import sqlite3
import unittest
from dataclasses import dataclass, field
from types import SimpleNamespace

from test_hot_scan_indexes import KBTU, source_parts


def visibility():
    # Only resolve the two local imports; execute the real school normalizer and permission functions.
    imports = {}

    def local_import(name, globals=None, locals=None, fromlist=(), level=0):
        return imports[name] if level and name in imports else builtins.__import__(name, globals, locals, fromlist, level)

    namespace = {"__builtins__": {**vars(builtins), "__import__": local_import}}
    imports["clubs"] = SimpleNamespace(SCHOOLS=json.loads((KBTU / "i18n" / "schools.json").read_text()))
    badges = source_parts(KBTU / "logic/account/badges.py", {"_norm", "_SCHOOL_ALIAS", "school_slug"}, namespace.copy())
    imports["account"] = SimpleNamespace(school_slug=badges["school_slug"])
    imports["cohosts"] = SimpleNamespace(**source_parts(KBTU / "logic/cohosts.py", {"ACCEPTED"}))
    namespace.update(dataclass=dataclass, field=field)
    source_parts(KBTU / "logic/core.py", {"Viewer", "RANK", "one", "rows", "_roles", "role_in", "at_least", "deleting"}, namespace)
    # Tests use ordinary members-only events with no tags/board filter, so for_me does not need can().
    return source_parts(KBTU / "logic/seats.py", {"for_me", "school_ok", "_hidden_orgs", "_visible", "visible_events"}, namespace)


class EventListQueries(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.addCleanup(self.con.close)
        self.con.row_factory = sqlite3.Row
        self.con.executescript((KBTU / "schema.current.sql").read_text())
        self.con.execute("PRAGMA foreign_keys = ON")
        self.ns = visibility()
        self.v = self.ns["Viewer"](1, "user", True)
        self.con.execute("INSERT INTO users (id, tg_id, created_at, seen_at) VALUES (1, 1, 0, 0)")
        self.con.execute("""INSERT INTO students (user_id, student_id, first_name, last_name, school,
            consent_version, consent_at, verified_at, synced_at) VALUES (1, 'synthetic', 'Test', 'Student', 'SITE', 'test', 0, 0, 0)""")
        for oid in (1, 2, 3):
            self.con.execute("""INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at)
                VALUES (?, ?, 'school', 'School', 'S', 'laptop_3d', 0)""", (oid, f"school{oid}"))
        for eid in range(1, 61):
            self.con.execute("""INSERT INTO events (id, org_id, status, title, place, starts_at, created_at, updated_at, school)
                VALUES (?, 1, 'published', 'Synthetic', 'Hall', 1, 0, 0, 'site')""", (eid,))

    def found(self):
        return self.con.execute("SELECT * FROM events ORDER BY id").fetchall()

    def test_reads_stay_constant_as_the_school_list_grows(self):
        self.con.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 20)
        for school, count in (("SITE", 3), ("Business School", 4), (None, 4)):
            self.con.execute("UPDATE students SET school = ?", (school,))
            for n in (1, 60):
                with self.subTest(school=school, size=n):
                    found = self.found()[:n]
                    queries = []
                    self.con.set_trace_callback(queries.append)
                    try:
                        visible = self.ns["visible_events"](self.con, self.v, found)
                    finally:
                        self.con.set_trace_callback(None)
                    self.assertEqual(len(queries), count)
                    self.assertEqual(len(visible), n if school == "SITE" else 0)

    def test_batch_matches_single_event_rules_for_every_viewer(self):
        con = self.con
        con.execute("UPDATE students SET school = 'Business School'")
        for eid, status in ((1, "going"), (2, "hold"), (3, "waitlist"), (4, "cancelled")):
            con.execute("""INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at)
                VALUES (?, 1, ?, ?, 0, 0)""", (eid, status, f"synthetic-{eid}"))
        con.execute("INSERT INTO event_crew (event_id, user_id, org_id, kind, created_at) VALUES (5, 1, 1, 'door', 0)")
        con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (2, 1, 'member', 0)")
        for eid, status in ((6, "accepted"), (7, "pending"), (8, "declined")):
            con.execute("INSERT INTO event_cohosts (event_id, org_id, status, created_at) VALUES (?, 2, ?, 0)", (eid, status))
        con.execute("UPDATE events SET visibility = 'members' WHERE id = 5")  # crew cannot bypass team visibility
        con.execute("UPDATE events SET school = 'business' WHERE id = 9")
        con.execute("UPDATE events SET org_id = 2 WHERE id = 10")  # the host's member
        con.execute("UPDATE events SET org_id = 3 WHERE id = 11")
        con.execute("UPDATE orgs SET status = 'hidden' WHERE id = 3")
        Viewer = self.ns["Viewer"]
        viewers = [self.v, Viewer(1, "user", False), Viewer(1, "admin", True),
                   Viewer(1, "admin", True, staff_org=1), Viewer(1, "admin", False, staff_org=1, lent_full=True),
                   Viewer(1, "admin", True, staff_org=3)]
        for status in ("active", "hidden", "archived"):
            con.execute("UPDATE orgs SET status = ? WHERE id = 2", (status,))
            for v in viewers:
                with self.subTest(cohost=status, viewer=v):
                    found = self.found()
                    expected = [e["id"] for e in found if self.ns["_visible"](con, v, e)]
                    actual = [e["id"] for e in self.ns["visible_events"](con, v, found)]
                    self.assertEqual(actual, expected)
                    self.assertNotIn(11, actual)
                    if not v.student and not v.staff_org:
                        self.assertEqual(actual, [])
                    if v == self.v and status == "active":
                        self.assertEqual(actual, [1, 2, 3, 6, 9, 10])


if __name__ == "__main__":
    unittest.main()
