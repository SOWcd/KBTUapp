"""Plan the actual SQL literals on the generated schema, without booting the HTTP app.

These app-open/check-in lookups used to walk unrelated users' rows. Keep SQL in its
own module: a changed predicate must still fit the index, including partial indexes.
Run alone with python3 -m unittest discover -s server/tests -p test_hot_scan_indexes.py.
"""
import ast
import re
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace


KBTU = Path(__file__).resolve().parents[1] / "kbtu"


def query(module, function, fragment, replacements=None):
    path = KBTU / (f"{module[1:]}.py" if module.startswith("/") else f"logic/{module}.py")
    tree = ast.parse(path.read_text())
    scope = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == function) if function else tree
    parts = {id(p) for n in ast.walk(scope) if isinstance(n, ast.JoinedStr) for p in n.values}
    found = set()
    for n in ast.walk(scope):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in parts:
            sql = n.value
        elif isinstance(n, ast.JoinedStr) and replacements is not None:
            try:
                sql = "".join(p.value if isinstance(p, ast.Constant) else replacements[ast.unparse(p.value)] for p in n.values)
            except KeyError:
                continue
        else:
            continue
        if sql.lstrip().startswith(("SELECT ", "DELETE ", "INSERT ", "UPDATE ")) and fragment in sql:
            found.add(sql)
    assert len(found) == 1, (module, function, fragment, len(found))
    return found.pop()


def args(sql):
    """Placeholders for a plan: named (:me), numbered (?1) or plain."""
    if named := set(re.findall(r":([a-z_]+)", sql)):
        return {n: 1 for n in named}
    return [1] * max([int(n) for n in re.findall(r"\?(\d+)", sql)] or [sql.count("?")])


def source_parts(path, names, namespace=None):
    """Load selected SQL helpers without importing the HTTP application."""
    tree = ast.parse(path.read_text())
    nodes = [n for n in tree.body if
             isinstance(n, (ast.ClassDef, ast.FunctionDef)) and n.name in names
             or isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in names for t in n.targets)]
    future = ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0)
    namespace = {} if namespace is None else namespace
    exec(compile(ast.fix_missing_locations(ast.Module(body=[future, *nodes], type_ignores=[])), str(path), "exec"), namespace)
    return namespace


class HotScanIndexes(unittest.TestCase):
    def test_club_contacts_seek_only_leaders(self):
        with closing(sqlite3.connect(":memory:")) as con:
            con.executescript((KBTU / "schema.current.sql").read_text())
            sql = query("clubs", "_org_parts", "SELECT DISTINCT m.org_id", {"q": "?,?"})
            plan = " | ".join(r[3] for r in con.execute("EXPLAIN QUERY PLAN " + sql, (1, 2)))
            self.assertIn("COVERING INDEX members_by_org_role (org_id=? AND role=?)", plan)
            self.assertEqual([r[2] for r in con.execute("PRAGMA index_info(members_by_org_role)")],
                             ["org_id", "role", "user_id"])

    def test_reachable_leaders_seek_each_club(self):
        # a viewer with a block: which clubs still have a leader to write to, each club by its own leaders, each handle by its index
        sql_parts = source_parts(KBTU / "logic/clubs.py", {"_WRITES", "_APART"})
        with closing(sqlite3.connect(":memory:")) as con:
            con.executescript((KBTU / "schema.current.sql").read_text())
            sql = query("clubs", "org_shapes", "SELECT DISTINCT m.org_id", {"q": "?,?", **{n: sql_parts[n] for n in ("_WRITES", "_APART")}})
            plan = " | ".join(r[3] for r in con.execute("EXPLAIN QUERY PLAN " + sql, (1, 2, 3, 3)))
            self.assertIn("SEARCH m USING COVERING INDEX members_by_org_role (org_id=? AND role=?)", plan)
            self.assertIn("users_handle", plan)
            self.assertNotIn("SCAN", plan)

    def test_news_reactions_group_without_a_sort(self):
        with closing(sqlite3.connect(":memory:")) as con:
            con.executescript((KBTU / "schema.current.sql").read_text())
            sql = query("newsfeed", "post_shapes", "SELECT post_id, kind, COUNT", {"q": "?,?"})
            plan = " | ".join(r[3] for r in con.execute("EXPLAIN QUERY PLAN " + sql, (1, 2)))
            self.assertIn("COVERING INDEX reactions_by_kind (post_id=?)", plan)
            self.assertNotIn("TEMP B-TREE", plan)
            self.assertEqual([r[2] for r in con.execute("PRAGMA index_info(reactions_by_kind)")],
                             ["post_id", "kind"])

    def test_filtered_queries_use_indexes(self):
        cases = [
            ("chatlist", "chats", "FROM chats", "chats_by_status"),
            ("chatlist", "pending_chats", "FROM chats", "chats_by_status"),
            ("inbox", "count", "FROM chats", "chats_by_status"),
            ("inbox", "count", "FROM tgc_comments", "tgc_comments_pending"),
            ("moderation", "report_queue", "GROUP_CONCAT(reason)", "reports_open_by_target"),
            ("moderation", "_urgent_event", "FROM reports", "reports_open_by_target"),
            ("guests", "claim_username", "FROM event_guests g", "event_guests_by_username"),
            ("tgcomments", None, "FROM tgc_comments c JOIN users", "tgc_comments_by_author"),
            ("medals_board", "board", "FROM blocks", "blocks_by_blocked"),
            ("teams", "_team_link", "FROM org_invites", "org_invites_live_team"),
            ("vol_ledger", "ledger", "SELECT * FROM vol_people", "vol_people_by_org"),
            ("vol_ledger", "ledger", "SELECT m.*, s.title", "vol_meets_by_org"),
            ("daily", "admin_stats", "FROM users WHERE seen_at", "users_by_seen"),
            ("daily", "admin_stats", "FROM users WHERE created_at", "users_by_created"),
            ("clubs_join", "club_applications", "FROM club_applications", "club_applications_queue"),
            ("clubs_official", "official_requests", "FROM official_requests r", "official_requests_pending"),
            ("/roster", "mine", "FROM roster_toasts", "roster_toasts_by_user"),
            ("/roster", "requests", "FROM roster_pending r", "roster_claimed"),
            ("/roster", "join", "FROM qr_hand_marks h", "qr_hand_marks_by_who"),
            ("/checkin", "_club", "COUNT(*) FILTER", "qr_sessions_club_day"),
            ("moderation", "add_comment", "FROM comments WHERE user_id", "comments_by_user"),
            ("moderation", "report", "FROM reports WHERE reporter_id", "reports_by_reporter"),
            ("forum", "contacts", "FROM contacts WHERE (from_id", "contacts_by_recipient"),
            ("clubs_join", "my_club_application", "FROM club_applications", "club_applications_by_user"),
            ("fchannel_bot", "reacted", "UPDATE fchan_posts SET reactions", "fchan_posts_by_tg"),
            ("core", "chat_owners", "FROM events WHERE chat_id", "events_by_chat"),
            ("evchats", "chat_join", "FROM events WHERE chat_id", "events_by_chat"),
            ("evchannel", "channel_discussion", "FROM events WHERE channel_msg", "events_by_channel_msg"),
            ("receipts", "add_receipt", "FROM files WHERE path", "files_by_path"),
            ("/casting_slots", "_full", "FROM round_apps", "round_apps_by_slot"),
            ("gallery", "album_gone", "DELETE FROM gallery_photos", "gallery_by_event"),
            ("/mirror_post", "_fold_target", "FROM posts WHERE tg_channel", "posts_by_tg_channel"),
            # list imports: one lookup per row, so a walk per row was quadratic
            ("memberlist", "load", "WHERE lower(email)", "students_by_email"),
            ("/logic/account/prefill", "prefill_import", "WHERE lower(email)", "students_by_email"),
            ("/logic/account/prefill", "prefill_import", "FROM prefill WHERE student_id", "prefill_by_sid"),
            ("/logic/account/prefill", "prefill_rest_import", "SELECT * FROM students WHERE lower(email)", "students_by_email"),
            ("/logic/account/prefill", "prefill_rest_import", "SELECT 1 FROM students WHERE lower(email)", "students_by_email"),
            ("/logic/account/prefill", "prefill_rest_import", "FROM prefill WHERE student_id", "prefill_by_sid"),
            ("guests", "_name", "FROM event_guests WHERE event_id = ? AND name = ?", "event_guests_by_name"),
        ]
        with tempfile.TemporaryDirectory() as directory, closing(sqlite3.connect(f"{directory}/plans.db")) as con:
            con.executescript((KBTU / "schema.current.sql").read_text())
            for module, function, fragment, index in cases:
                with self.subTest(module=module, function=function, index=index):
                    sql = query(module, function, fragment)
                    plan = " | ".join(r[3] for r in con.execute("EXPLAIN QUERY PLAN " + sql, args(sql)))
                    self.assertIn(index, plan)

    def test_the_inbox_badge_seeks_waiting_and_noted_replies(self):
        harm = source_parts(KBTU / "logic/fchannel.py", {"HARM_SQL"})
        rules = source_parts(KBTU / "logic/fchannel_mod.py", {"REPLY_WAITING", "REPLY_NOTED"}, harm)
        with closing(sqlite3.connect(":memory:")) as con:
            con.executescript((KBTU / "schema.current.sql").read_text())
            sql = query("inbox", "count", "FROM fchan_replies r",
                        {f"fchannel_mod.{name}": rules[name] for name in ("REPLY_WAITING", "REPLY_NOTED")})
            plan = " | ".join(r[3] for r in con.execute("EXPLAIN QUERY PLAN " + sql, args(sql)))
            self.assertIn("SEARCH r USING INDEX fchan_replies_by_status (status=?)", plan)
            self.assertIn("fchan_replies_noted", plan)

    def test_recruitment_questions_seek_each_round(self):
        with closing(sqlite3.connect(":memory:")) as con:
            con.executescript((KBTU / "schema.current.sql").read_text())
            sql = query("clubs", "_org_parts", "FROM round_questions", {"_qs(live)": "?,?"})
            plan = " | ".join(r[3] for r in con.execute("EXPLAIN QUERY PLAN " + sql, (1, 2)))
            self.assertIn("SEARCH round_questions USING COVERING INDEX questions_by_round (round_id=?)", plan)

    def test_an_asks_offers_seek_the_ask(self):
        with closing(sqlite3.connect(":memory:")) as con:
            con.executescript((KBTU / "schema.current.sql").read_text())
            sql = query("forum", "_ask_shapes", "FROM contacts WHERE ask_id", {"_qs(own)": "?,?"})
            plan = " | ".join(r[3] for r in con.execute("EXPLAIN QUERY PLAN " + sql, [1] * sql.count("?")))
            self.assertIn("contacts_by_ask (ask_id=?)", plan)

    def test_sessions_skip_old_finished_rows(self):
        with closing(sqlite3.connect(":memory:")) as con:
            con.executescript((KBTU / "schema.current.sql").read_text())
            sql = query("/checkin", "sessions", "FROM qr_sessions", {"mine": ""})
            plan = " | ".join(r[3] for r in con.execute("EXPLAIN QUERY PLAN " + sql, (1,)))
            self.assertIn("qr_sessions_by_ended (ended_at=?)", plan)
            self.assertIn("qr_sessions_by_ended (ended_at>?)", plan)
            self.assertNotIn("SCAN qr_sessions", plan)

    def test_a_sign_up_seeks_its_own_pending_marks(self):
        current = source_parts(KBTU / "checkin.py", {"_CURRENT"})["_CURRENT"]
        with closing(sqlite3.connect(":memory:")) as con:
            con.executescript((KBTU / "schema.current.sql").read_text())
            sql = query("/checkin", "became_student", "FROM qr_marks m", {"_CURRENT": current})
            plan = " | ".join(r[3] for r in con.execute("EXPLAIN QUERY PLAN " + sql, args(sql)))
            self.assertIn("qr_marks_pending_user", plan)

    def test_running_skips_unstarted_sessions(self):
        # An empty answer stops the real function before response shaping; its SQL is captured unchanged.
        captured = []

        def capture(con, sql, *params):
            captured.append((sql, params))
            return None

        core = source_parts(KBTU / "logic/core.py", {"DOOR_LATE"})
        logic = SimpleNamespace(DOOR_LATE=core["DOOR_LATE"], _rights=lambda con, v: {1: {"events"}},
                                _qs=lambda values: ",".join("?" for _ in values))
        namespace = source_parts(KBTU / "checkin.py", {"NO_EVENT_LIVE", "_CURRENT", "running"},
                                 {"logic": logic, "one": capture, "now": lambda: 1})
        namespace["running"](None, SimpleNamespace(id=1, student=True))
        [(sql, params)] = captured
        with closing(sqlite3.connect(":memory:")) as con:
            con.executescript((KBTU / "schema.current.sql").read_text())
            plan = " | ".join(r[3] for r in con.execute("EXPLAIN QUERY PLAN " + sql, params))
            # ended_at alone makes this app-open lookup walk every unstarted session.
            self.assertIn("qr_sessions_by_ended (ended_at=? AND started_at>?)", plan)

    def test_open_reports_still_seek_the_target(self):
        # An index on status alone wins over reports_by_target on an unanalyzed DB,
        # turning one target's abuse check into a walk of every open report.
        with closing(sqlite3.connect(":memory:")) as con:
            con.executescript((KBTU / "schema.current.sql").read_text())
            sql = query("moderation", "_urgent_event", "FROM reports")
            plan = " | ".join(r[3] for r in con.execute("EXPLAIN QUERY PLAN " + sql, [1] * sql.count("?")))
            self.assertIn("SEARCH reports USING INDEX reports_open_by_target (target=? AND target_id=?)", plan)


if __name__ == "__main__":
    unittest.main()
