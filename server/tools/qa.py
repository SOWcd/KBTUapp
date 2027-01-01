"""Screens on the real server with made-up people (the in-browser demo went on Oct 11: its copy of the server's rules
drifted and doubled every feature). Seeds a fresh database with a few made-up students and an official club with a
paid event, starts the real server on it with the postman off, and prints a link per person that opens the app as
them: Telegram's initData rides in the link's hash, signed with a made-up bot token, the way Telegram passes it, so
the real telegram-web-app.js reads it. Nothing leaves this machine.

    cd server && .venv/bin/python tools/qa.py [--port 8790] [--db /tmp/qa.db] [--fake-ai] [--big] [--clubs] [--now 1795582800] [--ako] [--covers DIR]

--ako: KBTU's Academy of Corporate Education takes applications (logic/ako.py): Dana runs them, Bota reviews; it
prints the applicant pages' paths (a manager's prefilled link, a sent package, the website's start).

--now sets the clock (the seed's and the server's) to that moment, running on from there: the same "in 2 days, 18:30"
on every run, for the web's screen snapshots (web/e2e/snap.spec.ts).

OCR of receipts runs if tesseract with the rus and kaz models is installed (TESSDATA_PREFIX for a local copy)."""
from __future__ import annotations

import argparse
import asyncio
import base64
import colorsys
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image  # noqa: E402

from kbtu import auth, db, logic, media  # noqa: E402

BOT = "1:" + "qa" * 18
SERVER = Path(__file__).resolve().parents[1]
PEOPLE = [(1, 1001, "Dana", "Seitova"), (2, 1002, "Ali", "Nurlanov"), (3, 1003, "Bota", "Askarova")]  # Dana runs the club


def store_seed_image(im: Image.Image, key: bytes, root: Path, cache: Path | None = None) -> dict:
    """Encode a fixed seed image once per E2E worker, then copy all three files into each test's own media folder.
    The cache belongs to one worker/run, never survives a code change, and contains only these synthetic seed images
    and bundled logos. Copies, not links: a test may replace or delete its files without changing another test."""
    if cache is None:
        return media.store(im, key, root)
    manifest = cache / f"{key.hex()}.json"
    if manifest.exists():
        saved = json.loads(manifest.read_text())
    else:
        saved = media.store(im, key, cache)
        manifest.write_text(json.dumps(saved))  # published only after all three images have been written
    for ext in (".webp", ".t.webp", ".jpg"):
        rel = f"{saved['path']}{ext}"
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(cache / rel, target)
    return saved


def seed(path: str, admissions: bool = False, media_cache: Path | None = None) -> None:
    if os.path.exists(path):
        os.remove(path)
    db.init(path)
    con = db.connect(path)
    now, day = int(time.time()), 86400
    for uid, tg, first, last in PEOPLE:
        con.execute("""INSERT INTO users (id, tg_id, tg_username, tg_first_name, tg_last_name, lang, can_dm, created_at, seen_at, qr_code, card_no)
            VALUES (?, ?, ?, ?, ?, 'ru', 1, ?, ?, ?, ?)""", (uid, tg, first.lower(), first, last, now - 30 * day, now, f"QAQAQAQAQ{'ABC'[uid - 1]}", uid))  # a badge code as the app makes them (10 of A-Z2-7: core.PROFILE_QR), so the door can scan it
        con.execute("""INSERT INTO students (user_id, student_id, first_name, last_name, email, course, school, consent_version, consent_at, verified_at, synced_at)
            VALUES (?, ?, ?, ?, ?, 2, 'SITE', ?, ?, ?, ?)""", (uid, f"24B{100000 + uid}", first, last, f"{first.lower()}@kbtu.kz", logic.CONSENT, now, now, now))
    con.execute("""INSERT INTO orgs (id, slug, kind, name, short, description, emoji, official, created_at)
        VALUES (1, 'openmic', 'club', 'Open Mic Club', 'OM', 'Stand-up and music nights.', 'microphone_3d', 1, ?)""", (now - 60 * day,))
    for rn, color, lv in logic.OFFICIAL_ROLES:  # what create_org makes
        con.execute("INSERT INTO org_roles (org_id, name, color, level, fixed, created_at) VALUES (1, ?, ?, ?, 1, ?)", (rn, color, lv, now))
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at, role_id) VALUES (1, 1, 'vice', ?, (SELECT id FROM org_roles WHERE org_id = 1 AND level = 'vice'))", (now - 50 * day,))
    start = ((now + 5 * 3600) // day + 2) * day + 13 * 3600 + 1800  # the day after tomorrow by Almaty's date, 18:30 there
    con.execute("""INSERT INTO events (id, org_id, status, title, description, place, starts_at, ends_at, emoji, color, tint, seats, price, pay_to_name, pay_phone,
            created_by, created_at, updated_at, published_at) VALUES (1, 1, 'published', 'Open Mic: stand-up and music',
            'Stand-up, songs and poetry by students. Come to listen, or take five minutes on stage: sign up at the door.', 'Atrium', ?, ?, 'microphone_3d',
            '#7A4A22', '#5C3719', 80, 2000, 'Arman A.', '+77071234567', 1, ?, ?, ?)""", (start, start + 3 * 3600, now - day, now - day, now - day))
    # Dana's friends go to a free event: her Friends page has its "where friends are going" cards
    con.execute("INSERT INTO friendships (a, b, created_at) VALUES (1, 2, ?), (1, 3, ?)", (now - 20 * day, now - 10 * day))
    con.execute("""INSERT INTO events (id, org_id, status, title, place, starts_at, ends_at, emoji, color, tint, seats, created_by, created_at,
            updated_at, published_at) VALUES (2, 1, 'published', 'Board games night', 'Room 305', ?, ?, 'popcorn_3d', '#2B4C9A', '#1E3770', 40, 1,
            ?, ?, ?)""", (start - day, start - day + 3 * 3600, now - day, now - day, now - day))
    for uid in (2, 3):
        con.execute("""INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at)
            VALUES (2, ?, 'going', ?, ?, ?)""", (uid, f"QA-T{uid}", now, now))
    con.execute("INSERT INTO help_staff (user_id, at) VALUES (3, ?)", (now,))  # the help desk (ASK)
    # old appeals to the Student Government: an anonymous one nobody answered, a named one answered; the third person has none
    for aid, uid, topic, body, anon, at, status, answer in (
            (1, 2, "dorm", "\u0412 \u043e\u0431\u0449\u0435\u0436\u0438\u0442\u0438\u0438 \u2116 2 \u043d\u0435\u0442 \u0433\u043e\u0440\u044f\u0447\u0435\u0439 \u0432\u043e\u0434\u044b \u0441 \u043f\u043e\u043d\u0435\u0434\u0435\u043b\u044c\u043d\u0438\u043a\u0430.", 1, now - 9 * day, "work", None),
            (2, 1, "food", "\u0412 \u0441\u0442\u043e\u043b\u043e\u0432\u043e\u0439 \u043d\u0430 2 \u044d\u0442\u0430\u0436\u0435 \u043d\u0435\u0442 \u0432\u0435\u0433\u0435\u0442\u0430\u0440\u0438\u0430\u043d\u0441\u043a\u0438\u0445 \u0431\u043b\u044e\u0434.", 0, now - 2 * day, "closed", "\u0421\u043f\u0430\u0441\u0438\u0431\u043e! \u0421 \u043f\u043e\u043d\u0435\u0434\u0435\u043b\u044c\u043d\u0438\u043a\u0430 \u0431\u0443\u0434\u0435\u0442 \u043e\u0432\u043e\u0449\u043d\u043e\u0439 \u0441\u0443\u043f.")):
        con.execute("""INSERT INTO appeals (id, topic, body, anon, status, answer, created_at, due_at, answered_at, closed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (aid, topic, body, anon, status, answer, at, logic.appeals.due(at),
                                                   at + day if answer else None, at + day if status == "closed" else None))
        con.execute("INSERT INTO appeal_authors (appeal_id, user_id) VALUES (?, ?)", (aid, uid))
    # Ali has today's timetable (made up), so the List's live stack shows its class card: one on now, two after it
    t0 = time.gmtime(now + 5 * 3600)  # Almaty, UTC+5
    base = min(max(t0.tm_hour * 60 + t0.tm_min, 20), 24 * 60 - 180)  # late at night the day still fits (classes end 23:59 at most)
    hm = lambda m: f"{(base + m) // 60:02d}:{(base + m) % 60:02d}"
    for b, e, subj, kind, room, who in ((-20, 30, "Algorithms and Data Structures", "practice", "403", "Kim D."),
                                       (40, 90, "Physics", "lab", "162a", None), (120, 170, "Linear Algebra", "lecture", "256", None)):
        con.execute("INSERT INTO schedule_classes (user_id, weekday, begins, ends, subject, kind, room, teacher, term) VALUES (2, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (t0.tm_wday + 1, hm(b), hm(e), subj, kind, room, who, logic.account.my_term(con, 2)))
    # yesterday's event with an album: Ali and Bota came and added 22 shots between them, wide, tall and square, so the
    # grid scrolls (pictures drawn here)
    con.execute("""INSERT INTO events (id, org_id, status, title, place, starts_at, ends_at, emoji, color, tint, seats, created_by, created_at,
            updated_at, published_at) VALUES (3, 1, 'published', 'Karaoke night', 'Atrium', ?, ?, 'microphone_3d', '#7A2253', '#5C193E', 60, 1,
            ?, ?, ?)""", (now - day - 3 * 3600, now - day, now - 3 * day, now - 3 * day, now - 3 * day))
    shots = [(2 if n % 3 else 3, tuple(int(c * 255) for c in colorsys.hsv_to_rgb(n / 22, 0.65, 0.9)), ((1200, 900), (900, 1200), (1000, 1000))[n % 3]) for n in range(22)]
    for n, (uid, rgb, size) in enumerate(shots):
        con.execute("""INSERT OR IGNORE INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at, checked_in_at)
            VALUES (3, ?, 'going', ?, ?, ?, ?)""", (uid, f"QA-K{uid}", now - 2 * day, now - 2 * day, now - day - 3 * 3600))
        im = Image.linear_gradient("L").resize(size).convert("RGB")
        im = Image.composite(Image.new("RGB", im.size, rgb), Image.new("RGB", im.size, (20, 20, 30)), Image.linear_gradient("L").resize(im.size))
        f = store_seed_image(im, f"qa-photo-{n}".encode(), Path(path).resolve().parent / "media", media_cache)
        fid = con.execute("""INSERT INTO files (sha256, kind, mime, bytes, width, height, path, owner_id, created_at, color)
            VALUES (?, 'event_photo', 'image/webp', ?, ?, ?, ?, ?, ?, ?)""", (f["sha256"], f["bytes"], f["width"], f["height"], f["path"], uid, now, f["color"])).lastrowid
        con.execute("INSERT INTO event_photos (event_id, file_id, sort, added_by) VALUES (3, ?, ?, ?)", (fid, n + 1, uid))
    # the Gallery's own (GALLERY on below): KBTU photos Dana and Bota posted over the last days, most with a place
    for n in range(8):
        uid, rgb = (1, 3)[n % 2], tuple(int(c * 255) for c in colorsys.hsv_to_rgb(0.55 + n / 12, 0.5, 0.85))
        im = Image.composite(Image.new("RGB", (1200, 900), rgb), Image.new("RGB", (1200, 900), (240, 240, 245)), Image.radial_gradient("L").resize((1200, 900)))
        f = store_seed_image(im, f"qa-gallery-{n}".encode(), Path(path).resolve().parent / "media", media_cache)
        fid = con.execute("""INSERT INTO files (sha256, kind, mime, bytes, width, height, path, owner_id, created_at, color)
            VALUES (?, 'event_photo', 'image/webp', ?, ?, ?, ?, ?, ?, ?)""", (f["sha256"], f["bytes"], f["width"], f["height"], f["path"], uid, now, f["color"])).lastrowid
        con.execute("INSERT INTO gallery_photos (file_id, user_id, created_at, place) VALUES (?, ?, ?, ?)",
                    (fid, uid, now - n * 20 * 3600, ("main", "main", "b2", "dorm", "main", "away", "b2", None)[n]))
    # a draft next week asking DMP for a room, guests and a speaker: Studio's memo card has a week to show
    memo = {"room": {"any": True, "projector": True, "board": True}, "guests": {"side": "tole", "list": "Ivanov Ivan, Satbayev University"},
            "provide": {"jbl": True, "chairs": 20}}
    con.execute("""INSERT INTO events (id, org_id, status, title, place, starts_at, emoji, color, tint, seats, memo, created_by, created_at, updated_at)
        VALUES (4, 1, 'draft', 'Stand-up workshop', 'Room 412', ?, 'microphone_3d', '#2B4C9A', '#1E3770', 40, ?, 1, ?, ?)""",
                (logic._next_week() + 86400 + 13 * 3600, json.dumps(memo), now, now))
    # the event editor's check (Nov 2): a trip left free while its text asks 7500 tenge and names 40 seats, no cover
    con.execute("""INSERT INTO events (id, org_id, status, title, description, place, starts_at, emoji, color, tint, created_by, created_at, updated_at)
        VALUES (5, 1, 'draft', ?, ?, 'Shymbulak', ?, 'camping_3d', '#2F7D6B', '#235E50', 1, ?, ?)""",
                ("\u041f\u043e\u0435\u0437\u0434\u043a\u0430 \u043d\u0430 \u0428\u044b\u043c\u0431\u0443\u043b\u0430\u043a",
                 "\u0415\u0434\u0435\u043c \u043d\u0430 \u0428\u044b\u043c\u0431\u0443\u043b\u0430\u043a \u0432\u0441\u0435\u043c \u043a\u043b\u0443\u0431\u043e\u043c! "
                 "\u0410\u0432\u0442\u043e\u0431\u0443\u0441 \u043e\u0442 \u0433\u043b\u0430\u0432\u043d\u043e\u0433\u043e \u043a\u043e\u0440\u043f\u0443\u0441\u0430 \u0432 9:00, "
                 "\u0432 \u0430\u0432\u0442\u043e\u0431\u0443\u0441\u0435 40 \u043c\u0435\u0441\u0442. \u0421\u0442\u043e\u0438\u043c\u043e\u0441\u0442\u044c 7 500 \u20b8: "
                 "\u0434\u043e\u0440\u043e\u0433\u0430 \u0438 \u043f\u043e\u0434\u044a\u0451\u043c\u043d\u0438\u043a.",
                 now + 9 * day + 4 * 3600, now, now))
    # the Forum tab (FORUM_CHANNEL on below): a few made-up channel posts, one of them Dana's anonymous one with its copy
    # in the group (her "Reply anonymously"), comments, faces and reactions
    for pid, uid, anon, body, ago, comments, rx in (
            (1, 2, 0, "Who wants to team up for the hackathon next weekend? We need a designer and one more backend person. "
                   "The theme is campus life, the teams are up to five, and the first prize is a trip to the finals in Astana. "
                   "We meet on Friday at six in the library to split the work.", 3 * 3600, 4,
             '{"\\ud83d\\udd25": 7, "\\ud83d\\udc4d": 3}'),
            (2, 1, 1, "Is the library open on Sunday during the exam weeks? The site says nothing.", 2 * 3600, 2, '{"\\ud83d\\udc4d": 5}'),
            (3, 3, 0, "Lost a black umbrella in room 256 yesterday. If you found it, leave it at the front desk please.", 40 * 60, 0, None)):
        con.execute("""INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at, sign, comments, rules_msg, rules_for, reactions, nick_a, nick_n)
            VALUES (?, ?, ?, ?, 'live', ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (pid, uid, body, anon, 100 + pid, now - ago, None if anon else PEOPLE[uid - 1][2],
                                                                  comments, 500 + pid, 100 + pid, rx, 3 if anon else None, 7 if anon else None))
        con.execute("INSERT INTO meta (key, value) VALUES (?, ?)", (f"fchcopy:{100 + pid}", str(400 + pid)))
    # comments written in the group: their words and Telegram display names, as the bot keeps them for the app's thread
    for mid, pid, uid, body in ((601, 1, 1, "I can do the design, count me in"), (602, 1, 3, "Is there a team chat already?"),
                                (603, 2, 2, "It was open last Sunday till six"), (604, 2, 3, "Same question here")):
        con.execute("INSERT INTO fchan_comments (msg_id, post_id, user_id, at, body, name) VALUES (?, ?, ?, ?, ?, ?)",
                    (mid, pid, uid, now - 1800 + mid % 10, body, f"{PEOPLE[uid - 1][2]} {PEOPLE[uid - 1][3][0]}."))
    # Admin's forum queue (Bota moderates): Ali's named post the AI held for naming a person, with its reason; Dana's
    # anonymous one the AI refused and she appealed; her anonymous reply the AI held
    con.execute("UPDATE users SET role = 'moderator' WHERE id = 3")
    for pid, uid, anon, body, why, reason in (
            (4, 2, 0, "Our physics teacher never comes on time and then blames us for being late.", "person",
             "It points at one teacher, so a person reads it first."),
            (5, 1, 1, "test of the new coffee machine on the 2nd floor: it finally works", "noise", None)):
        con.execute("""INSERT INTO fchan_posts (id, user_id, body, anon, status, why, created_at, sign, nick_a, nick_n, ai_reason, appealed_at)
            VALUES (?, ?, ?, ?, 'held', ?, ?, ?, ?, ?, ?, ?)""", (pid, uid, body, anon, why, now - 900, None if anon else PEOPLE[uid - 1][2],
                                                                   5 if anon else None, 11 if anon else None, reason, now - 600 if why == "noise" else None))
    con.execute("""INSERT INTO fchan_replies (post_id, comment_msg, body, status, why, created_at, ai_reason)
        VALUES (2, 603, 'Thanks! And the reading room on the third floor, is it open too?', 'held', 'ai', ?, 'It may read as a jab at someone.')""", (now - 700,))
    con.execute("UPDATE fchan_posts SET posted_at = created_at WHERE status = 'live'")  # when the channel got them (the feed's time)
    con.execute("UPDATE fchan_posts SET ai_quote = 'physics teacher', ai_fix = 'Say what happened, not who it was.' WHERE id = 4")
    # photos on the forum: Bota's umbrella post, one picture (an umbrella-ish shape on a desk colour), and one on Ali's
    for pid, n, bg, fg in ((3, 0, (52, 58, 72), (20, 22, 30)), (1, 0, (90, 140, 220), (240, 240, 245)), (1, 1, (240, 200, 90), (60, 60, 70))):
        im = Image.new("RGB", (1200, 900), bg)
        im.paste(Image.new("RGB", (500, 300), fg), (350, 300))
        raw = io.BytesIO()
        im.save(raw, "JPEG")
        saved = media.save(raw.getvalue(), Path(path).resolve().parent / "media", os.urandom(32))
        con.execute("INSERT INTO fchan_photos (post_id, n, path, width, height, color, msg, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (pid, n, saved["path"], saved["width"], saved["height"], saved["color"], 100 + pid if n == 0 else 900 + pid, now))
    if admissions:
        ako(con, path, now)
    con.close()


def big(path: str, n: int = 2000) -> None:
    """--big: n more made-up students, so every long list has a stress case: the guests of an event whose door is open
    now (going, holds, waitlist, cancelled; a third checked in), Open Mic's members in four departments (the club's
    people, its DMP roster, the door's team list), Dana's friends, a volunteers' session that ended an hour ago with
    nobody checked out (its door: VOLUNTEERS=openmic below), and a quarter of them banned (Admin's team list)."""
    con = db.connect(path)
    now, day = int(time.time()), 86400
    first = ("Aruzhan", "Dias", "Madina", "Nursultan", "Aigerim", "Temirlan", "Kamila", "Yerlan", "Zhansaya", "Arman", "Dilnaz", "Sanzhar")
    last = ("Akhmetov", "Bekova", "Zhanova", "Sadykov", "Omarova", "Tulegenov", "Ismailova", "Kenzhebekov", "Serikova", "Nurpeisov")
    ids = range(100, 100 + n)
    name = lambda i: (first[i % len(first)], last[i // len(first) % len(last)])  # noqa: E731
    con.executemany("""INSERT INTO users (id, tg_id, tg_first_name, tg_last_name, created_at, seen_at, banned_at, ban_reason) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    [(i, 10000 + i, *name(i), now - 40 * day, now, now - i * 60 if i % 4 == 0 else None, "QA: spam" if i % 4 == 0 else None) for i in ids])
    con.executemany("""INSERT INTO students (user_id, student_id, first_name, last_name, course, school, consent_version, consent_at, verified_at, synced_at)
        VALUES (?, ?, ?, ?, ?, ?, 'qa', ?, ?, ?)""", [(i, f"23B{200000 + i}", *name(i), 1 + i % 4, ("SITE", "BS", "SEOGI", "ISE")[i % 4], now, now, now) for i in ids])
    start = now - 3600  # on now: the door is open (Attendees' Mark, the door's People)
    con.execute("""INSERT INTO events (id, org_id, status, title, place, starts_at, ends_at, emoji, color, tint, seats, created_by, created_at, updated_at, published_at)
        VALUES (6, 1, 'published', 'Winter concert', 'Main hall', ?, ?, 'party_popper_3d', '#2B4C9A', '#1E3770', ?, 1, ?, ?, ?)""",
                (start, start + 4 * 3600, n, now - 7 * day, now - 7 * day, now - 7 * day))
    status = ("going",) * 14 + ("hold", "waitlist", "waitlist", "cancelled")  # one in 18 of each but going
    con.executemany("""INSERT INTO registrations (event_id, user_id, status, ticket_code, hold_until, created_at, updated_at, checked_in_at, checkin_manual)
        VALUES (6, ?, ?, ?, ?, ?, ?, ?, ?)""", [(i, s, f"QA-B{i}", now + day if s == "hold" else None, now - 7 * day + i * 60, now - day,
                                               start + i % 3000 if s == "going" and i % 3 == 0 else None, int(i % 9 == 0))
                                              for i in ids for s in [status[i % len(status)]]])
    for k, dept in enumerate(("Stand-up", "Music", "Media", "Hosts")):
        con.execute("INSERT INTO org_tags (id, org_id, name, color, created_at, department) VALUES (?, 1, ?, '#2B4C9A', ?, 1)", (k + 1, dept, now))
    con.executemany("INSERT INTO org_members (org_id, user_id, role, joined_at, role_id) VALUES (1, ?, 'member', ?, (SELECT id FROM org_roles WHERE org_id = 1 AND level = 'member'))",
                    [(i, now - i * 3600) for i in ids])
    con.executemany("INSERT INTO member_tags (tag_id, user_id) VALUES (?, ?)", [(1 + i % 4, i) for i in ids])
    con.executemany("INSERT INTO friendships (a, b, created_at) VALUES (1, ?, ?)", [(i, now - i * 600) for i in ids])
    # the volunteers' session: finished an hour ago, everyone checked in, a tenth already answered for (the migration's cutoff is "now")
    con.execute("REPLACE INTO meta (key, value) VALUES (?, ?)", (logic.vol.FROM, str(now - 30 * day)))
    con.execute("INSERT INTO qr_sessions (id, title, pin_hash, started_at, ended_at, created_at, org_id) VALUES (1, 'Volunteers: Saturday', 'qa-big', ?, ?, ?, 1)",
                (now - 6 * 3600, now - 3600, now - 6 * 3600))
    con.execute("INSERT INTO vol_meets (session_id, org_id, created_at) VALUES (1, 1, ?)", (now - 6 * 3600,))
    con.executemany("INSERT INTO vol_people (id, org_id, user_id, name, created_at) VALUES (?, 1, ?, ?, ?)", [(i, i, " ".join(name(i)), now - 30 * day) for i in ids])
    con.executemany("INSERT INTO vol_shifts (id, vol_id, session_id, in_at, out_at) VALUES (?, ?, 1, ?, ?)",
                    [(i, i, now - 6 * 3600 + i * 5, now - 2 * 3600 if i % 10 == 0 else None) for i in ids])
    con.executemany("INSERT INTO vol_edits (vol_id, what, ref, by, at) VALUES (?, 'resolve', ?, 1, ?)", [(i, i, now - 1800) for i in ids if i % 10 == 0])
    # QA accounts have accepted the current policy.
    con.execute("UPDATE students SET consent_version = ?", (logic.account.CONSENT,))
    con.commit()
    con.close()


def builds(path: str) -> None:
    """--forum-mc: the Minecraft server's place in the Forum (FORUM_MC=1 below) with three made-up builds in it, each
    with its coordinates' line; two with a picture (plain shapes: a skyline, a bridge)."""
    con = db.connect(path)
    now = int(time.time())
    for pid, uid, anon, at, world, body, ago, comments, rx in (
            (11, 2, 0, (120, 64, -340), "overworld", "Finished the library by the spawn: three floors, a reading hall under a glass roof "
                                                     "and a quiet corner with a map of the whole server. Come in, the doors are open.", 50 * 60, 3,
             '{"\\ud83d\\udd25": 9, "\\u2764": 4}'),
            (12, 3, 0, (-1508, 71, 2210), "overworld", "A bridge over the big canyon, 140 blocks long. Took two evenings and all my stone.", 5 * 3600, 1, '{"\\ud83d\\udc4d": 6}'),
            (13, 1, 1, (48, 110, -17), "nether", "A safe tunnel from the hub to the fortress. Mind the lava on the left near the end.", 26 * 3600, 0, None)):
        head = logic.fchannel.mc_head(True, {"topic": "mc", "mc": dict(zip("xyz", at), world=world)})
        con.execute("""INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at, posted_at, sign, comments, rules_msg, rules_for, reactions, nick_a, nick_n, topic)
            VALUES (?, ?, ?, ?, 'live', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'mc')""", (pid, uid, f"{head}\n\n{body}", anon, 100 + pid, now - ago, now - ago,
                                                                               None if anon else PEOPLE[uid - 1][2], comments, 500 + pid, 100 + pid, rx, 4 if anon else None, 9 if anon else None))
        con.execute("INSERT INTO meta (key, value) VALUES (?, ?)", (f"fchcopy:{100 + pid}", str(400 + pid)))
    for mid, uid, body in ((611, 1, "The glass roof is so good at sunset"), (612, 3, "Can I add a shelf with my books?"), (613, 1, "Of course, the second floor is free")):
        con.execute("INSERT INTO fchan_comments (msg_id, post_id, user_id, at, body, name) VALUES (?, 11, ?, ?, ?, ?)",
                    (mid, uid, now - 1500 + mid % 10, body, f"{PEOPLE[uid - 1][2]} {PEOPLE[uid - 1][3][0]}."))
    for pid, sky, ground, blocks in ((11, (148, 190, 232), (96, 132, 84), ((300, 380, 520, 700), (520, 300, 760, 700), (760, 440, 900, 700))),
                                     (12, (232, 176, 128), (70, 74, 86), ((0, 520, 1200, 580), (180, 580, 240, 700), (570, 580, 630, 700), (960, 580, 1020, 700)))):
        im = Image.new("RGB", (1200, 900), sky)
        im.paste(Image.new("RGB", (1200, 200), ground), (0, 700))
        for x0, y0, x1, y1 in blocks:
            im.paste(Image.new("RGB", (x1 - x0, y1 - y0), (58, 60, 68)), (x0, y0))
        raw = io.BytesIO()
        im.save(raw, "JPEG")
        saved = media.save(raw.getvalue(), Path(path).resolve().parent / "media", os.urandom(32))
        con.execute("INSERT INTO fchan_photos (post_id, n, path, width, height, color, msg, created_at) VALUES (?, 0, ?, ?, ?, ?, ?, ?)",
                    (pid, saved["path"], saved["width"], saved["height"], saved["color"], 100 + pid, now))
    con.close()


def clubs(path: str, media_cache: Path | None = None) -> None:
    """--clubs: a Clubs tab worth looking at (the screen snapshots): KBTU's clubs by their real names, lanyard slugs and
    logos (the app's own assets), each over the registry's size bar, with open rounds, quiet ones, Dana in two of them
    (Ali's friend, so her face is on their rows). Open Mic stays under the bar, as in the flows, which keep the plain seed."""
    con = db.connect(path)
    now, day = int(time.time()), 86400
    people = range(5000, 5050)  # clear of --big's 100..2099
    con.executemany("INSERT INTO users (id, tg_id, tg_first_name, tg_last_name, created_at, seen_at) VALUES (?, ?, 'Guest', ?, ?, ?)",
                    [(i, 20000 + i, str(i), now - 40 * day, now) for i in people])
    marks, root = SERVER.parent / "web" / "src" / "assets" / "lanyards", Path(path).resolve().parent / "media"
    # slug, name, its mark (and the ground a see-through one stands on, as a club's own logo would), category, official,
    # members, recruiting any time, a round closing in N days, with Dana
    for n, (slug, name, logo, ground, cat, official, size, anytime, due, dana) in enumerate((
            ("cybersportkbtu", "KBTU Cybersport", "cyber", None, "sport", 1, 46, 0, 2, 1),
            ("enactuskbtu", "Enactus KBTU", "enactus", "#0A0F55", "business", 1, 38, 0, 9, 0),
            ("tumarorchestrakbtu", "Tumar Orchestra", "tumar", "#0B2470", "art", 1, 31, 0, 0, 1),
            ("caseclubkbtu", "Case Club KBTU", "case", "#111A4B", "business", 1, 27, 1, 0, 0),
            ("diceanddestinykbtu", "Dice and Destiny", "dd", None, "art", 1, 22, 0, 0, 0),
            ("shadekbtu", "Shade", "shade", "#F6EEE2", "art", 1, 19, 0, 5, 0),
            ("web", "Web3 Club", None, None, "it", 1, 16, 1, 0, 0),
            ("literatureclub", "Literature Club", "literature", "#EDE6DC", "art", 1, 14, 0, 0, 0),
            ("qoloner", "Qoloner", "qoloner", None, "volunteer", 1, 12, 1, 0, 0),
            ("knlknolimits", "K|NO LIMITS", "knl", "#071A4A", "sport", 0, 9, 0, 0, 0),
            ("kbtucinema", "Cinema Club", None, None, "art", 0, 7, 0, 0, 0))):
        fid = None
        if logo:
            im = Image.open(marks / f"{logo}-logo.webp").convert("RGBA")
            if ground:
                im.thumbnail((340, 340))
                sq = Image.new("RGBA", (512, 512), ground)
                sq.alpha_composite(im, ((512 - im.width) // 2, (512 - im.height) // 2))
                im = sq
            f = store_seed_image(im.convert("RGB"), f"qa-logo-{slug}".encode(), root, media_cache)
            fid = con.execute("""INSERT INTO files (sha256, kind, mime, bytes, width, height, path, owner_id, created_at, color)
                VALUES (?, 'org_logo', 'image/webp', ?, ?, ?, ?, 1, ?, ?)""", (f["sha256"], f["bytes"], f["width"], f["height"], f["path"], now, f["color"])).lastrowid
        oid = con.execute("""INSERT INTO orgs (slug, kind, name, short, emoji, cover, logo_file_id, official, recruiting, category, created_at)
            VALUES (?, 'club', ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (slug, name, name[:2].upper(), "clapper_board_3d" if slug == "kbtucinema" else "laptop_3d",
                                                               n, fid, official, anytime, cat, now - 90 * day)).lastrowid
        for rn, color, lv in logic.OFFICIAL_ROLES:
            con.execute("INSERT INTO org_roles (org_id, name, color, level, fixed, created_at) VALUES (?, ?, ?, ?, 1, ?)", (oid, rn, color, lv, now))
        con.executemany("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, 'member', ?)",
                        [(oid, u, now - 30 * day) for u in [*people][:size - dana] + [1] * dana])
        if due:
            con.execute("INSERT INTO rounds (org_id, title, closes_at, created_by, created_at) VALUES (?, 'Winter recruitment', ?, 1, ?)", (oid, now + due * day - 3600, now - day))
    con.execute("INSERT INTO subscriptions (user_id, org_id, created_at) VALUES (2, (SELECT id FROM orgs WHERE slug = 'enactuskbtu'), ?)", (now - day,))  # Ali follows Enactus
    con.commit()
    con.close()


# KBTU's Academy of Corporate Education takes applications (logic/ako.py): Dana runs its admissions (head), Bota reviews
# (a member, as the Academic Programs department would). Interview days next week; two packages sent with their files, one
# passed on; and a link a manager made after a consultation, nothing filled in yet (AKO_LINK, printed for the e2e).
AKO_LINK = "QaAkoPrefilledLinkForTheE2eTests01234567890"
AKO_SENT = "QaAkoSentPackageLinkForTheE2eTests012345678"


def ako(con, path: str, now: int) -> None:
    from kbtu.logic import ako as admissions
    con.execute("""INSERT INTO orgs (id, slug, kind, name, short, description, emoji, official, created_at, i18n, lang)
        VALUES (2, 'ako', 'office', ?, 'A', '', 'briefcase_3d', 1, ?, ?, 'ru')""",
                ("\u0410\u043a\u0430\u0434\u0435\u043c\u0438\u044f \u043a\u043e\u0440\u043f\u043e\u0440\u0430\u0442\u0438\u0432\u043d\u043e\u0433\u043e \u043e\u0431\u0440\u0430\u0437\u043e\u0432\u0430\u043d\u0438\u044f \u041a\u0411\u0422\u0423", now - 400 * 86400,
                 json.dumps({"kk": {"name": "\u049a\u0411\u0422\u0423 \u041a\u043e\u0440\u043f\u043e\u0440\u0430\u0442\u0438\u0432\u0442\u0456\u043a \u0431\u0456\u043b\u0456\u043c \u0431\u0435\u0440\u0443 \u0430\u043a\u0430\u0434\u0435\u043c\u0438\u044f\u0441\u044b"}, "en": {"name": "KBTU Academy of Corporate Education"}})))
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (2, 1, 'head', ?), (2, 3, 'member', ?)", (now, now))
    con.execute("INSERT INTO ako_reviewers (org_id, user_id) VALUES (2, 3)")
    admissions.seed(con, 2)
    pid = {r[0]: r[1] for r in con.execute("SELECT key, id FROM ako_programs WHERE org_id = 2")}
    base = (now + 5 * 3600) // 86400 * 86400 - 5 * 3600  # today 00:00 in Almaty
    teams = "https://teams.microsoft.com/l/meetup-join/19%3ameeting_qa%40thread.v2/0"
    slots = []
    for d in (6, 7):
        day = time.strftime("%Y-%m-%d", time.gmtime(base + d * 86400 + 5 * 3600))
        con.execute("INSERT INTO ako_days (org_id, day, teams) VALUES (2, ?, ?)", (day, teams))
        for hm in ("10:00", "10:30", "11:00", "11:30", "12:00", "15:00", "15:30", "16:00"):
            h, m = map(int, hm.split(":"))
            slots.append(con.execute("""INSERT INTO ako_slots (org_id, starts_at, minutes, cap, who, created_by, created_at)
                VALUES (2, ?, 30, 1, ?, 1, ?)""", (base + d * 86400 + h * 3600 + m * 60, "Dr. Seitkali" if d == 6 else "Dr. Omarova", now)).lastrowid)
    page = Image.new("RGB", (1240, 1754), (250, 250, 247))
    for y in range(180, 1600, 64):
        page.paste((214, 214, 210), (140, y, 1100 - (y * 37 % 300), y + 14))
    shot = io.BytesIO()
    page.save(shot, "JPEG", quality=80)
    root = Path(path).resolve().parent / "ako"
    for n, (name, phone, key, status, slot) in enumerate([
            ("\u0415\u0440\u043b\u0430\u043d \u0421\u0430\u043f\u0430\u0440\u043e\u0432", "+77012345671", "emba", "sent", 1),
            ("\u0413\u0443\u043b\u044c\u043d\u0430\u0440\u0430 \u0410\u0445\u043c\u0435\u0442\u043e\u0432\u0430", "+77017778899", "dba", "review", 3),
            ("\u0422\u0438\u043c\u0443\u0440 \u041a\u0430\u0441\u044b\u043c\u043e\u0432", "+77052223344", "mba-law", "sent", None)]):
        at = now - (3 - n) * 86400
        aid = con.execute("""INSERT INTO ako_apps (org_id, token, program_id, name, phone, status, slot_id, consent, consent_at,
            created_by, created_at, updated_at, sent_at) VALUES (2, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)""",
                          (admissions._digest(AKO_SENT if n == 0 else f"qa-sent-{n}"), pid[key], name, phone, status,
                           slots[slot] if slot is not None else None, admissions.CONSENT, at, at, at, at)).lastrowid
        for doc in ("cv", "diploma", "id") if n == 1 else ("cv", "diploma"):
            rel = f"qa/{aid}-{doc}.jpg"
            (root / "qa").mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes(shot.getvalue())
            con.execute("INSERT INTO ako_files (app_id, doc, path, mime, bytes, created_at) VALUES (?, ?, ?, 'image/jpeg', ?, ?)",
                        (aid, doc, rel, len(shot.getvalue()), at))
    con.execute("""INSERT INTO ako_apps (org_id, token, program_id, name, phone, created_by, created_at, updated_at)
        VALUES (2, ?, ?, ?, ?, 1, ?, ?)""", (admissions._digest(AKO_LINK), pid["emba"], "\u0410\u0439\u0433\u0435\u0440\u0438\u043c \u041d\u0443\u0440\u043b\u0430\u043d\u043e\u0432\u0430", "+77071112233", now, now))


def link(port: int, tg: int, first: str, start: str = "") -> str:
    data = auth.sign_init_data({"id": tg, "first_name": first, "language_code": "ru"}, BOT)
    theme = json.dumps({"bg_color": "#000000", "text_color": "#ffffff"})
    return f"http://127.0.0.1:{port}/{f'?startapp={start}' if start else ''}#" + urllib.parse.urlencode({"tgWebAppData": data, "tgWebAppVersion": "9.1", "tgWebAppPlatform": "ios",
                                                                   "tgWebAppThemeParams": theme})


ABOUT = ("\u0412\u0435\u0447\u0435\u0440 \u0441\u0442\u0435\u043d\u0434\u0430\u043f\u0430 \u0438 \u0436\u0438\u0432\u043e\u0439 \u043c\u0443\u0437\u044b\u043a\u0438 \u0432 \u0410\u0442\u0440\u0438\u0443\u043c\u0435. "
         "\u041f\u044f\u0442\u044c \u043c\u0438\u043d\u0443\u0442 \u043d\u0430 \u0441\u0446\u0435\u043d\u0435 \u0434\u043b\u044f \u043a\u0430\u0436\u0434\u043e\u0433\u043e, \u043a\u0442\u043e \u0437\u0430\u043f\u0438\u0448\u0435\u0442\u0441\u044f, "
         "\u0438 \u0442\u0451\u043f\u043b\u044b\u0439 \u0437\u0430\u043b \u0434\u043b\u044f \u0442\u0435\u0445, \u043a\u0442\u043e \u043f\u0440\u0438\u0448\u0451\u043b \u043f\u043e\u0441\u043b\u0443\u0448\u0430\u0442\u044c. "
         "\u041d\u0430\u0447\u0438\u043d\u0430\u0435\u043c \u0440\u043e\u0432\u043d\u043e \u0432 18:30.")


POSTER_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic", ".heif", ".avif"}


def covers(path: str, folder: str) -> None:
    """--covers DIR: each picture in DIR (sorted by name) the cover of one more published Open Mic event, "Poster 1",
    "Poster 2", ... in the Atrium on the coming days, stored as an upload is (media.save, a files row as
    logic.add_photo makes it), for screens on real posters (web/tools/real-posters.mjs). A file that won't decode is skipped."""
    con = db.connect(path)
    now, day, root = int(time.time()), 86400, Path(path).resolve().parent / "media"
    n = 0
    for f in sorted(Path(folder).iterdir()):
        if f.suffix.lower() not in POSTER_EXT or not f.is_file():
            continue
        try:
            saved = media.save(f.read_bytes(), root)
        except Exception as e:  # noqa: BLE001 - one bad file doesn't stop the rest
            print(f"--covers: skipped a file that did not decode ({type(e).__name__})", file=sys.stderr, flush=True)
            continue
        fid = con.execute("""INSERT INTO files (sha256, kind, mime, bytes, width, height, path, owner_id, created_at, color)
            VALUES (?, 'event_cover', 'image/webp', ?, ?, ?, ?, 1, ?, ?)""", (saved["sha256"], saved["bytes"], saved["width"], saved["height"],
                                                                            saved["path"], now, saved["color"])).lastrowid
        n += 1
        start = (now // day + n) * day + 13 * 3600 + 1800  # 18:30 in Almaty, one a day from tomorrow on
        con.execute("""INSERT INTO events (org_id, status, title, place, starts_at, ends_at, emoji, color, tint, seats, cover_file_id,
                created_by, created_at, updated_at, published_at) VALUES (1, 'published', ?, 'Atrium', ?, ?, 'microphone_3d', '#7A4A22', '#5C3719',
                100, ?, 1, ?, ?, ?)""", (f"Poster {n}", start, start + 3 * 3600, fid, now - day, now - day, now - day))
    con.commit()
    con.close()
    print(f"Posters: {n}", flush=True)



# --spring: made-up spring courses, a group each "label u|s  day begins ends kind room, ..." (u: the university's, s: a
# student's, Dana's). No course, room or person here is real.
SPRING = [
    ("MATH102", "Calculus II", "01 u 1 09:00 10:50 L 305, 3 09:00 09:50 P 412", "02 u 2 11:00 12:50 L 305, 4 11:00 11:50 P 412", "03 s 1 14:00 15:50 L 201, 5 10:00 10:50 P 207"),
    ("PHYS102", "Physics II", "01 u 1 11:00 12:50 L 144, 3 14:00 15:50 B 121", "02 u 2 09:00 10:50 L 144, 4 14:00 15:50 B 121"),
    ("CSCI203", "Algorithms and Data Structures", "01 u 3 11:00 12:50 L 501, 5 11:00 12:50 B 268", "02 u 4 09:00 10:50 L 501, 5 14:00 15:50 B 268", "03 s 2 14:00 15:50 L 501, 6 10:00 11:50 B 268"),
    ("CSCI241", "Databases", "01 u 2 14:00 15:50 L 437, 4 16:00 17:50 B 262", "02 u 1 16:00 17:50 L 437, 3 16:00 17:50 B 262"),
    ("LANG112", "Academic Writing", "01 u 1 08:00 08:50 P 318, 4 08:00 08:50 P 318", "02 u 2 16:00 16:50 P 320, 5 09:00 09:50 P 320", "03 s 3 13:00 13:50 P 322, 5 13:00 13:50 P 322"),
    ("HIST101", "Modern History of Kazakhstan", "01 u 5 16:00 17:50 L 150", "02 u 6 09:00 10:50 L 150"),
    ("MATH204", "Discrete Mathematics", "01 u 4 11:00 12:50 L 310, 6 12:00 12:50 P 310", "02 u 5 08:00 08:50 L 310, 3 18:00 18:50 P 310"),
    ("KAZ102", "Kazakh Language", "01 u 2 13:00 13:50 P 226, 4 13:00 13:50 P 226", "02 u 1 13:00 13:50 P 226, 3 13:00 13:50 P 226"),
    ("STAT201", "Probability and Statistics", "01 u 1 11:00 12:50 L 229, 2 09:00 10:50 P 229"),
    ("ECON101", "Microeconomics"),
]


def spring(path: str, subjects_file: str) -> None:
    """--spring: the builder's catalogue (SUBJECTS_FILE) and this term's groups, the university's and Dana's."""
    from kbtu.logic import spring as sp
    Path(subjects_file).write_text(json.dumps({"subjects": [{"id": code.lower(), "codes": [code], "names": {"ru": title, "kk": title, "en": title}, "alt": [], "credits": None, "school": None}
                                                            for code, title, *_ in SPRING]}), encoding="utf-8")
    term, kind = sp.current_term(), {"L": "lecture", "P": "practice", "B": "lab"}
    if not term:
        return
    official, mine = [], []
    for code, title, *groups in SPRING:
        for g in groups:
            head, *rest = g.split(", ")
            label, by, *first = head.split(" ")
            meetings = [dict(zip(("weekday", "begins", "ends", "kind", "room"), m.split(" "))) for m in [" ".join(first), *rest]]
            for m in meetings:
                m["weekday"], m["kind"] = int(m["weekday"]), kind[m["kind"]]
            (official if by == "u" else mine).append({"term": term, "code": code, "subject": title, "group": label, "meetings": meetings})
    con = db.connect(path)
    sp.import_official(con, official, dry_run=False, subjects_file=subjects_file)
    with db.tx(con):
        for item in mine:
            sp._insert(con, sp.validate(item), 1)
    con.close()


def shift_clock() -> None:
    """--now: every time.time() runs QA_CLOCK seconds off the real one (the server's rules read time.time())."""
    off, real = float(os.environ.get("QA_CLOCK", "0")), time.time
    if off:
        time.time = lambda: real() + off


BDAY_DAY, BDAY_WEEK = "qa-birthday-today", "qa-birthdays-week"  # the greetings' keys


def bday(path: str) -> None:
    """--bday: the birthday card on. Dana's birthday is today, her friend Ali may sign, Bota has; the club's small group
    was greeted today and a big one no club holds this week (Dana and Bota). Nothing is ever sent (fake_telegram)."""
    con = db.connect(path)
    now = int(time.time())
    day = logic.core.day_of(now)
    md = lambda d: time.strftime("%m-%d", time.gmtime(d * 86400))  # noqa: E731
    small, large = -1009000001, -1009000002
    with db.tx(con):
        logic.bday.switch(con, True)
        con.execute("INSERT OR IGNORE INTO friendships (a, b, created_at) VALUES (1, 2, ?)", (now,))
        con.execute("INSERT INTO chats (title, kind, url, org_id, tg_chat_id, members, created_at) VALUES ('Open Mic crew', 'group', 'https://t.me/+qabday', 1, ?, 40, ?)", (small, now))
        con.executemany("INSERT INTO bday_chats (chat_id, title, lang, on_at, big, org_id, by_user) VALUES (?, ?, 'ru', ?, ?, ?, 1)",
                        ((small, "Open Mic crew", now, 0, 1), (large, "Campus talk", now, 1, None)))
        con.executemany("INSERT INTO chat_seen (chat_id, tg_id, org_id, seen_at) VALUES (?, ?, 1, ?)", [(small, tg, now) for _, tg, _, _ in PEOPLE])
        con.executemany("INSERT INTO chat_seen_free (chat_id, tg_id, seen_at) VALUES (?, ?, ?)", [(large, tg, now) for _, tg, _, _ in PEOPLE])
        con.executemany("INSERT INTO bday (user_id, md, consent, at, set_day, friends_at) VALUES (?, ?, ?, ?, ?, ?)",
                        ((1, md(day), logic.bday.CONSENT, now, day - 30, now), (3, md(day + 1), logic.bday.CONSENT, now, day - 30, None)))
        con.executemany("INSERT INTO bday_yes (user_id, chat_id, big, at, wrote) VALUES (?, ?, ?, ?, ?)",
                        ((1, small, 0, now, day), (1, large, 1, now, day), (3, large, 1, now, day)))
        con.executemany("INSERT INTO bday_cards (id, user_id, day) VALUES (?, ?, ?)", ((1, 1, day), (2, 3, day + 1)))
        con.execute("INSERT INTO bday_signs (card_id, user_id, wish, at) VALUES (1, 3, 2, ?)", (now,))
        con.executemany("INSERT INTO bday_posts (id, chat_id, day, big, lang, key) VALUES (?, ?, ?, ?, 'ru', ?)", ((1, small, day, 0, BDAY_DAY), (2, large, day, 1, BDAY_WEEK)))
        con.executemany("INSERT INTO bday_named (post_id, card_id) VALUES (?, ?)", ((1, 1), (2, 1), (2, 2)))
    con.close()


def fake_telegram() -> None:
    """--bday: the questions its screens ask Telegram answered here: our bot runs both groups, Dana too, everyone is in
    them, and Ali shows a birthday in his Telegram profile."""
    from kbtu import bot
    size = {-1009000001: 40, -1009000002: 900}

    async def call(cfg, http, method: str, params: dict, gap: float = 0) -> dict:
        chat = params.get("chat_id")
        if method == "getChatMember" and chat in size:
            return {"ok": True, "result": {"status": "administrator" if params["user_id"] in (int(BOT.split(":")[0]), 1001) else "member"}}
        if method == "getChatMemberCount" and chat in size:
            return {"ok": True, "result": size[chat]}
        if method == "getChat":
            return {"ok": True, "result": {"type": "supergroup", "title": "Open Mic crew" if size[chat] == 40 else "Campus talk"} if chat in size
                    else {"birthdate": {"day": 14, "month": 3}} if chat == 1002 else {}}
        return {"ok": False, "error_code": 400, "description": "qa: nothing leaves this machine"}
    bot._call = call


def real_app():
    from kbtu import app
    shift_clock()
    if os.environ.get("QA_BDAY"):
        fake_telegram()
    if os.environ.get("ENABLE_SIGNIN"):  # a made-up public app beside GPA Quest: the consent screen's own words
        from kbtu.logic import oidc
        oidc.APPS["notes"] = oidc.App("notes", "Study Notes", ("https://notes.example/back",), confidential=False, everyone=True)
    return app.create()


def fake_ai_app():
    """The app with a made-up assistant model (--fake-ai, no AI key here): it doesn't know, with a topic to vote on; a
    question the keyword backstop would catch comes back with the care flag, to see the help card."""
    from kbtu import app, llm
    from kbtu.logic import assistant
    shift_clock()

    async def typed(answer: dict, live=None, breaks: bool = False):
        """The answer, and for the streamed call (live) a pause to think, then its words as a model writes them; breaks:
        the first try dies halfway."""
        raw = json.dumps({"care": False, "support": False, "psychologist": False, **answer})
        for end in ((len(raw) * 2 // 3, len(raw)) if breaks else (len(raw),)) if live else ():
            await asyncio.sleep(2)
            for i in range(0, end, 5):
                await asyncio.sleep(0.04)
                shown = live(raw[:i])
            if end < len(raw) and shown:
                live(None)
        return raw, "qa"

    async def chat(cfg, http, msgs, **kw):
        q = msgs[-1]["content"]
        if "announcement" in msgs[0]["content"]:  # the event editor's fill: a made-up description (Russian, as the seed's people)
            return json.dumps({"description": ABOUT}), "qa"
        if "public Telegram" in msgs[0]["content"]:  # the forum's look: "teacher" is a person, the rest OK
            return ("PERSON" if "teacher" in q.lower() else "OK"), "qa"
        if '"quote"' in msgs[0]["content"]:  # why it was refused (ai.explain): the first word, made up
            post = json.loads(q)["post"]
            return json.dumps({"quote": post.split()[0], "reason": "QA: no model here, so the first word is marked.",
                               "fix": "QA: say what you need in a sentence."}), "qa"
        care = assistant.distress(q)
        if q.lower().startswith("how"):  # "How do I ...": steps and the screens' buttons (the server keeps those this person may open)
            return await typed({"text": "1. Open Studio of your club.\n2. Tap New event.\n3. Paste the announcement.", "known": True, "topic": "qa how to",
                               "actions": [{"type": "new_event"}, {"type": "tickets"}, {"type": "profile"}]}, kw.get("live"))
        if q.lower().startswith("compare"):  # a table, as a model draws one: it builds row by row
            return await typed({"text": "All three are open today.\n| Place | Floor | Open |\n|---|---|---|\n| Library | 2 | till 20 |\n"
                                        "| Reading hall | 3 | till 18 |\n| Coworking | 1 | all night |\nThe library is the quietest.",
                                "known": True, "topic": "qa places", "actions": [{"type": "timetable"}]}, kw.get("live"))
        return await typed({"text": "I'm sorry it's so hard right now." if care else f"QA answer, no model: I don't know \"{q[:40]}\".",
                           "actions": [] if care else [{"type": "ask"}], "known": False, "topic": "qa made up topic", "care": care},
                           kw.get("live"), breaks=q.lower().startswith("break"))
    llm.chat = chat
    return app.create()


QA_SECRET = "qa-gpaquest-secret-made-up-for-a-local-server-only"  # --signin: GPA Quest's client secret here
DEMO = "qa-demo-code-for-a-plain-browser-0123456789"  # --demo: PLAY_DEMO wants 32+ characters


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8790)
    ap.add_argument("--db", default=str(Path(os.environ.get("TMPDIR", "/tmp")) / "kbtu-qa.db"))
    ap.add_argument("--fake-ai", action="store_true", help="a made-up assistant model (fake_ai_app)")
    ap.add_argument("--big", action="store_true", help="2000 more people on the long lists (big); Dana is the app's admin")
    ap.add_argument("--clubs", action="store_true", help="a dozen real-looking clubs for the Clubs tab (clubs)")
    ap.add_argument("--now", type=int, help="the clock starts at this Unix time (stable screens for snapshots)")
    ap.add_argument("--ako", action="store_true", help="the Academy of Corporate Education takes applications (ako)")
    ap.add_argument("--mc", action="store_true", help="SMP intake for the made-up Open Mic org")
    ap.add_argument("--forum-mc", action="store_true", help="--mc, and its place in the Forum with a few builds (FORUM_MC=1, builds)")
    ap.add_argument("--reports", action="store_true", help="clubs' event reports and their consent switch (REPORTS=1)")
    ap.add_argument("--gpaquest", action="store_true", help="GPA Quest's entries on, for Ali alone (ENABLE_GPAQUEST=1, GPAQUEST_TESTERS=1002)")
    ap.add_argument("--gpaquest-signin", action="store_true", help="--gpaquest, and its sign-in with the app (ENABLE_GPAQUEST_SIGNIN=1)")
    ap.add_argument("--signin", action="store_true", help="Sign in with KBTU App for Ali (--gpaquest-signin, ENABLE_SIGNIN=1, a made-up key, GPA Quest's secret QA_SECRET, a made-up public app)")
    ap.add_argument("--gpaquest-notices", action="store_true", help="--gpaquest-signin, and the game's notices (ENABLE_GPAQUEST_NOTICES=1, a made-up game key)")
    ap.add_argument("--spring", action="store_true", help="the spring builder on (ENABLE_SPRING_BUILDER=1) with made-up courses and groups (spring)")
    ap.add_argument("--penpal", action="store_true", help="enable the New Year pen pal")
    ap.add_argument("--bday", action="store_true", help="the birthday card on: Dana's birthday today, two greeted chats (bday)")
    ap.add_argument("--mutual-names", action="store_true", help="name mutual friends who said yes (ENABLE_MUTUAL_NAMES=1)")
    ap.add_argument("--important-news", action="store_true", help="a post marked important till a day (IMPORTANT_NEWS=1)")
    ap.add_argument("--demo", action="store_true", help=f"the stores' demo sign-in on: a plain browser opens /play-demo?k={DEMO}")
    ap.add_argument("--covers", metavar="DIR", help="each picture in DIR the cover of one more published event (covers)")
    ap.add_argument("--media-cache", type=Path, metavar="DIR", help="E2E worker's temporary seed-image cache; never reuse across runs")
    a = ap.parse_args()
    if a.now:
        os.environ["QA_CLOCK"] = str(a.now - time.time())
        shift_clock()
    seed(a.db, a.ako, a.media_cache)
    if a.big:
        big(a.db)
    if a.bday:
        bday(a.db)
    if a.forum_mc:
        builds(a.db)
    if a.clubs:
        clubs(a.db, a.media_cache)
    if a.covers:
        covers(a.db, a.covers)
    if a.spring:
        spring(a.db, str(Path(a.db).with_name("subjects.json")))
    if os.environ.get("MEMBERS_MAIL_FROM"):  # a client's deployment (the brand workflow): Bota hasn't confirmed herself yet
        con = db.connect(a.db)
        with db.tx(con):
            con.execute("DELETE FROM students WHERE user_id = 3")
        con.close()
    for _, tg, first, _ in PEOPLE:
        print(f"{first}: {link(a.port, tg, first)}", flush=True)
    if a.bday:
        for name, key in (("today", BDAY_DAY), ("this week", BDAY_WEEK)):
            print(f"Birthday greeting, {name} (Ali): {link(a.port, 1002, 'Ali', f'bd_{key}')}", flush=True)
    if a.ako:  # the admissions' pages open in any browser, no Telegram: a manager's prefilled link, a sent package, the website's start
        print(f"AKO link: /ako#{AKO_LINK}", flush=True)
        print(f"AKO sent: /ako#{AKO_SENT}", flush=True)
        print("AKO start: /ako/o/ako", flush=True)
    env = {**os.environ, "DB_PATH": a.db, "BOT_TOKEN": BOT, "TOKEN_KEY": base64.b64encode(os.urandom(32)).decode(), "BACKGROUND": "0",
           "ADMIN_TG_IDS": os.environ.get("QA_ADMIN_TG_IDS", "1001" if a.big else ""), "WEB_DIST": str(SERVER.parent / "web" / "dist"),
           "BOARD": os.environ.get("BOARD", "1"), "FORUM_CHANNEL": os.environ.get("FORUM_CHANNEL", "-1001"), "FORUM_GROUP": os.environ.get("FORUM_GROUP", "-1002"),
           "ASK": os.environ.get("ASK", "1"), "GALLERY": os.environ.get("GALLERY", "1"),  # the student forum on, as it will be after its policy part
           "VOLUNTEERS": os.environ.get("VOLUNTEERS", "openmic" if a.big else ""),
           "STT_URL": os.environ.get("STT_URL", "http://127.0.0.1:9/"),  # the assistant's mic on show (nothing listens there: a recording says "busy")
           "REPORTS": "1" if a.reports else os.environ.get("REPORTS", "")}  # --big: the volunteers' door (big)
    if a.forum_mc:
        env["FORUM_MC"] = "1"
    if a.mc or a.forum_mc:
        env.update(ENABLE_MC_SMP="1", MC_SMP_ORG="openmic")
    if a.bday:
        env["QA_BDAY"] = "1"
    if a.penpal:
        env["ENABLE_PENPAL"] = "1"
    if a.spring:
        env.update(ENABLE_SPRING_BUILDER="1", SUBJECTS_FILE=str(Path(a.db).with_name("subjects.json")))
    if a.gpaquest or a.gpaquest_signin or a.gpaquest_notices or a.signin:
        env.update(ENABLE_GPAQUEST="1", GPAQUEST_TESTERS="1002")
    if a.gpaquest_signin or a.gpaquest_notices or a.signin:
        env["ENABLE_GPAQUEST_SIGNIN"] = "1"
    if a.gpaquest_notices:
        env.update(ENABLE_GPAQUEST_NOTICES="1", GPAQUEST_EVENT_KEY=json.dumps(logic.gpaquest.public_jwk(b"qa-game")))
    if a.signin:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        pem = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
        env.update(ENABLE_SIGNIN="1", SIGNIN_TESTERS="1002", SIGNIN_KEY=pem,
                   SIGNIN_SECRET_GPAQUEST=hashlib.sha256(QA_SECRET.encode()).hexdigest())
    if a.mutual_names:
        env["ENABLE_MUTUAL_NAMES"] = "1"
    if a.important_news:
        env["IMPORTANT_NEWS"] = "1"
    if a.demo:
        env["PLAY_DEMO"] = DEMO
    subprocess.run([sys.executable, "-m", "uvicorn", "tools.qa:fake_ai_app" if a.fake_ai else "tools.qa:real_app", "--factory", "--host", "127.0.0.1", "--port", str(a.port),
                    "--log-level", "warning"], cwd=SERVER, env=env)


if __name__ == "__main__":
    main()
