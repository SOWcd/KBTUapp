"""Admin reports, service diagnostics, campus data and forms."""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

from . import config, db, texts
from .admin_common import CLI_ID, print
from .logic import ApiError, Viewer, now, one, rows
from .logic.core import TZ, staff_sql


def run(con, cfg: config.Config, args: list[str], gz: bytes | None, usage: str | None) -> None:
    cmd = args[0]
    if cmd == "docs-qa" and len(args) == 1:  # the students' Q&A set (kbtu/kbtu-qa) into the built docs file
        from . import docs
        print(docs.add_qa(Path(cfg.docs_db)))
    elif cmd == "form" and args[1:2] in (["new"], ["close"], ["answers"], ["list"]):  # public forms (logic/forms.py)
        from .logic import forms
        try:
            if args[1] == "new" and len(args) == 3 and gz is not None:
                forms.create(con, args[2], json.loads(gz))
                print(f"form /f/{args[2]}")
            elif args[1] == "close" and len(args) == 3:
                forms.close(con, args[2])
                print(f"closed /f/{args[2]}")
            elif args[1] == "answers" and len(args) == 3:
                sys.stdout.write(forms.export(con, args[2]))  # CSV as is: its control characters went at the door
            elif args[1] == "list" and len(args) == 2:
                for slug, is_open, n in forms.listing(con):
                    print(f"{'open' if is_open else 'closed':<6} {n:>5}  /f/{slug}")
            else:
                sys.exit(usage)
        except ValueError:
            sys.exit("the spec: JSON expected")
        except ApiError as exc:
            sys.exit(f"{exc.code} {exc.message}".strip())
    elif cmd == "mapflaws":  # the map's open flaws for a map session: floor, the plan's units, the words
        for r in rows(con, "SELECT * FROM map_flaws WHERE done_at IS NULL ORDER BY floor, created_at"):
            at = f"plan {r['px']:.1f},{r['py']:.1f}" if r["px"] is not None else f"sheet {r['u']:.4f},{r['v']:.4f}"
            print(f"#{r['id']}  {r['ver']} floor {r['floor']}  {at}  {r['body']}")
    elif cmd == "mapflaws-done" and len(args) > 1 and all(CLI_ID.fullmatch(a) for a in args[1:]):
        with db.tx(con):
            for fid in args[1:]:
                if not con.execute("UPDATE map_flaws SET done_at = ? WHERE id = ? AND done_at IS NULL", (now(), int(fid))).rowcount:
                    sys.exit(f"no open flaw #{fid}")
        print("done", " ".join(args[1:]))
    elif cmd == "ai-health" and (len(args) == 1 or len(args) == 2 and re.fullmatch(r"[1-7]", args[1])):  # the AI chain's links: names, counts and reasons, never a key
        from . import llm
        got = llm.health(con, int(args[1]) if args[1:] else 2)
        for link, h in sorted(got.items(), key=lambda x: (x[1]["state"] != "dead", x[0])):
            whys = ", ".join(f"{k} {n}" for k, n in sorted(h["why"].items(), key=lambda x: -x[1])[:3])
            print(f"{h['state']:<5} {link:<52} ok {h['ok']:>4}  fail {h['fail']:>4} (bad answers {h['bad']})  {h['ms'] / 1000:.1f} s  {whys}")
        print(f"{len(got)} links, {sum(h['state'] == 'dead' for h in got.values())} dead")
    elif cmd == "places":  # the assistant's campus facts: what to check on campus
        from .logic import assistant
        got = assistant.places(con, Viewer(0, "admin", False))
        for f in got:
            names = " / ".join(x for x in (f["nameEn"], f["nameRu"], f["nameKk"]) if x) + (f" (also: {f['aliases']})" if f["aliases"] else "")
            checked = time.strftime("%Y-%m-%d", time.gmtime(f["verifiedAt"] + TZ)) if f["verifiedAt"] else "never"
            print(f"{'STALE' if f['stale'] else '':<5}  {f['code']:<12} {f['kind']:<6} {f['school'] or '':<6} {assistant.where(f):<28} checked {checked:<10}  {names}")
        print(f"{len(got)} facts, {sum(f['stale'] for f in got)} stale")
    elif cmd == "stats-hot":  # FORUM_GROW: holdout against the notified, and the notices' counts, last 7 days
        from .logic import fchannel_hot
        print(fchannel_hot.report(con))
    elif cmd == "stats":  # people are students only: staff aren't counted
        real = f"user_id NOT IN (SELECT user_id FROM students s WHERE {staff_sql()})"
        for name, sql in (("opened the app", "SELECT count(*) FROM users WHERE tg_id > 0"),
                          ("signed in with KBTU", f"SELECT count(*) FROM students WHERE {real}"),
                          ("staff", f"SELECT count(*) FROM students s WHERE {staff_sql()}"),
                          ("clubs", "SELECT count(*) FROM orgs WHERE kind = 'club' AND status = 'active'"),
                          ("official clubs", "SELECT count(*) FROM orgs WHERE kind = 'club' AND status = 'active' AND official"),
                          ("people in a club's team", f"SELECT count(DISTINCT user_id) FROM org_members WHERE {real}"),
                          ("events published", "SELECT count(*) FROM events WHERE status = 'published' AND hidden_at IS NULL"),
                          ("sign-ups (going)", f"SELECT count(*) FROM registrations WHERE status = 'going' AND {real}"),
                          ("came (checked in)", f"SELECT count(*) FROM registrations WHERE checked_in_at IS NOT NULL AND {real}"),
                          ("posts", "SELECT count(*) FROM posts WHERE hidden_at IS NULL"),
                          ("first KBTU sign-in", f"SELECT date(min(verified_at), 'unixepoch', '+5 hours') FROM students WHERE {real}")):
            print(f"{one(con, sql)[0]!s:>10}  {name}")
    elif cmd == "achstats":  # levels set by real numbers, not guesses (some need too many, some too few)
        from .logic.profiles import ACHIEVEMENTS, _counts
        counts = [_counts(con, uid) for (uid,) in rows(con, f"SELECT user_id FROM students s WHERE NOT {staff_sql()}")]
        came = [c for c in counts if c["regular"]]
        print(f"{len(counts)} students, {len(came)} came to an event at least once; each level: share of all / of those who came")
        for code, _, needs, _ in ACHIEVEMENTS:
            if code in ("first50", "creator_laugh", "creator_found", "bugs", "dmp", "init26", "init26f", "sponsor"):
                continue  # given by hand or at sign-in: no counter to tune
            vals = sorted(c[code] for c in counts)
            at = lambda q: vals[min(len(vals) - 1, int(q * len(vals)))] if vals else 0  # noqa: E731
            share = lambda n, of: f"{sum(c[code] >= n for c in of) * 100 / max(1, len(of)):.1f}%"  # noqa: E731
            print(f"{code:>8}  p50 {at(.5)}  p90 {at(.9)}  p99 {at(.99)}  max {vals[-1] if vals else 0}  |  "
                  + "  ".join(f"{n}: {share(n, counts)} / {share(n, came)}" for n in needs))
    elif cmd == "fill-categories" and len(args) == 1:
        import asyncio
        import httpx
        from . import ai

        async def fill():
            async with httpx.AsyncClient() as http:
                return await ai.fill_categories(con, cfg, http)
        print("filled %d, left empty %d" % asyncio.run(fill()))
    elif cmd == "errors":
        from . import server_errors
        days = 7
        if args[1:]:
            if len(args) != 3 or args[1] != "--days" or not re.fullmatch(r"[0-9]{1,2}", args[2]):
                sys.exit(f"usage: admin errors [--days 1..{server_errors.DAYS}]")
            days = int(args[2])
            if not 1 <= days <= server_errors.DAYS:
                sys.exit(f"--days must be between 1 and {server_errors.DAYS}")
        grouped = server_errors.groups(con, days)
        for route, frame, count in grouped:
            print(count, route, frame, sep="\t")
        if not grouped:
            print("No server errors in that time range.")
    elif cmd in ("stats-week", "stats-layout", "stats-usage") and len(args) <= 1 + (cmd != "stats-week") and all(a.isdigit() for a in args[1:]):
        from .logic import stats
        days = int(args[1]) if args[1:] else 7
        print(stats.week(con) if cmd == "stats-week" else stats.layout(con, days) if cmd == "stats-layout"
              else texts.bot_message("en", "usage_week", **stats.fields(con, days))[0])
    else:
        sys.exit(usage)
