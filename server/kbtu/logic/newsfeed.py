"""News: posts, the feed, reactions."""
from __future__ import annotations

import json
import math
import re
import sqlite3

from ..db import tx

from .core import (FULL_TOOLS, ApiError, Viewer, _by_id, _may, _org, _qs, _rights, can, log_action, media_shape, need_student, one,
    org_ref, rows)


# ---------------------------------------------------------------- news

def post_shape(con, v: Viewer, p: sqlite3.Row) -> dict:
    return post_shapes(con, v, [p])[0]


def post_shapes(con, v: Viewer, found: list[sqlite3.Row]) -> list[dict]:
    """Posts (types.ts Post), counts and my marks read once for the whole list (per post, News is 900 queries)."""
    if not found:
        return []
    ids = [p["id"] for p in found]
    q = _qs(ids)
    reactions = {(r[0], r[1]): r[2] for r in rows(con, f"SELECT post_id, kind, COUNT(*) FROM post_reactions WHERE post_id IN ({q}) GROUP BY post_id, kind", *ids)}
    mine = {(r[0], r[1]) for r in rows(con, f"SELECT post_id, kind FROM post_reactions WHERE user_id = ? AND post_id IN ({q})", v.id, *ids)}
    comments = dict(rows(con, f"SELECT post_id, COUNT(*) FROM comments WHERE post_id IN ({q}) AND deleted_at IS NULL GROUP BY post_id", *ids))
    read = {r[0] for r in rows(con, f"SELECT post_id FROM post_reads WHERE user_id = ? AND post_id IN ({q})", v.id, *ids)}
    rights, orgs = _rights(con, v), _by_id(con, "orgs", (p["org_id"] for p in found))
    files = _by_id(con, "files", [*(p["photo_file_id"] for p in found), *(o["logo_file_id"] for o in orgs.values())])
    oq = _qs(orgs)
    sources = dict(rows(con, f"""SELECT post_id, 'youtube' FROM yt_videos WHERE org_id IN ({oq}) AND post_id IN ({q})
        UNION ALL SELECT post_id, 'instagram' FROM ig_media WHERE org_id IN ({oq}) AND post_id IN ({q})
        UNION ALL SELECT post_id, 'tiktok' FROM tt_videos WHERE org_id IN ({oq}) AND post_id IN ({q})""", *orgs, *ids, *orgs, *ids, *orgs, *ids))
    return [{
        "id": p["id"], "org": org_ref(con, orgs[p["org_id"]], files), "audience": p["audience"], "title": p["title"], "body": p["body"],
        "tag": p["tag"], "photo": media_shape(files[p["photo_file_id"]]) if p["photo_file_id"] in files else None,
        "pinned": bool(p["pinned"]), "featured": bool(p["featured_until"] and p["featured_until"] > core.now()),
        # the club's own writers; the app's staff take a post down in Admin, not in the feed
        "canDelete": "posts" in rights.get(p["org_id"], ()) and not p["hidden_at"] and casting_state(p, core.now()) not in ("scheduled", "open"),  # a live casting is cancelled, not deleted
        # a channel's post (mirror.py) is edited in Telegram, and its reactions and comments live there
        "canEdit": "posts" in rights.get(p["org_id"], ()) and not p["tg_url"] and not p["hidden_at"], "editedAt": p["edited_at"], "tg": _tg_shape(p),
        "sourceKind": "telegram" if p["tg_url"] else sources.get(p["id"]),
        "commentsOn": bool(p["comments_on"]),
        "comments": comments.get(p["id"], 0),
        "reactions": {k: reactions.get((p["id"], k), 0) for k in ("fire", "heart")}, "mine": {k: (p["id"], k) in mine for k in ("fire", "heart")},
        "read": p["id"] in read, "createdAt": p["created_at"],
        "casting": _casting_shape(p),
        **({"importantUntil": p["important_until"]} if IMPORTANT else {}),
        **({k: v for k, v in json.loads(p["tg_fmt"]).items() if k in ("titleFmt", "fmt")} if p["tg_fmt"] else {}),
        **({"i18n": _tg_i18n(p)} if p["i18n"] else {}),  # a channel's post in the viewer's language (mirror.py)
    } for p in found]


def _tg_shape(p: sqlite3.Row) -> dict | None:
    from .. import mirror  # mirror.py imports this module
    return mirror.shape(p)


def _tg_i18n(p: sqlite3.Row) -> dict | None:
    from .. import mirror
    return mirror.i18n(p)


# who a club's post reaches outside its own page: an official org's everyone, a student initiative's its members and followers
_REACH = f"""(org_id IN (SELECT id FROM orgs WHERE {FULL_TOOLS}) OR org_id IN (SELECT org_id FROM subscriptions WHERE user_id = ?)
    OR org_id IN (SELECT org_id FROM org_members WHERE user_id = ?))"""


def posts(con, v: Viewer, scope: str) -> list[dict]:
    # the club's page is a casting's stable address: one its club deleted before the end reads "Cancelled" there till then
    # (the text is wiped, the time and place stay; hide_post marks it so); a moderator's takedown just goes
    live, args = ("(hidden_at IS NULL OR (casting_cancelled_at = hidden_at AND casting_to > ?))", [core.now()]) if scope.startswith("org:") else ("hidden_at IS NULL", [])
    sql = f"SELECT * FROM posts WHERE {live} AND org_id NOT IN (SELECT id FROM orgs WHERE status = 'hidden')"
    if scope == "clubs":  # broadcasts reach club members only
        if not v.student or not one(con, "SELECT 1 FROM org_members WHERE user_id = ?", v.id):
            return []
        sql += " AND audience = 'clubs'"
    else:
        sql += " AND audience = 'public'"
        if scope == "subs":
            sql += " AND (org_id IN (SELECT org_id FROM subscriptions WHERE user_id = ?) OR org_id IN (SELECT org_id FROM org_members WHERE user_id = ?))"
            args += [v.id, v.id]
        elif scope.startswith("org:"):
            sql += " AND org_id = ?"; args.append(int(scope[4:]))
        elif scope == "all":
            sql += f" AND (featured_until > ? OR {_REACH})"  # a featured post is for everyone
            args += [core.now(), v.id, v.id]
        else:
            raise ApiError("bad_input")
    if scope == "all":  # News: a wider window, ranked, so a good older video is not buried under a busy channel
        top = rank(con, v, rows(con, sql + f" ORDER BY created_at DESC LIMIT {RANK_POOL}", *args))[:100]
        # then the newest videos that did not get in: the Feed stands them between the events (web lib/feedMix.ts)
        # +audience: driven by the few video rows, not by posts_recent over every public post
        more = rows(con, sql.replace(" audience =", " +audience =") + f""" AND id IN (SELECT post_id FROM yt_videos UNION ALL SELECT post_id FROM tt_videos)
            AND id NOT IN ({_qs(top)}) ORDER BY created_at DESC, id DESC LIMIT {MORE_VIDEOS}""", *args, *(p["id"] for p in top))
        return post_shapes(con, v, top + rank(con, v, more))
    return post_shapes(con, v, rows(con, sql + " ORDER BY pinned DESC, created_at DESC LIMIT 100", *args))


def get_post(con, v: Viewer, pid: int) -> dict:
    """One post by its id (the bot's button), however many newer ones its club has."""
    return post_shape(con, v, _thread(con, v, "post", pid))


RANK_POOL = 400  # the newest posts News ranks; the top 100 are sent
MORE_VIDEOS = 20  # older videos sent after them


def rank(con, v: Viewer, found: list) -> list:
    """News order, one transparent score: (1 + log(1 + engagement)) x 1.5 for a video x 1.5 for the viewer's own or
    followed club, over (hours old + 2) ^ 1.5 (Hacker News' gravity). Engagement: a channel post's Telegram views / 50,
    our reactions, comments twice. A featured post first. Then variety: never two of one club in a row while another waits."""
    if not found:
        return []
    ids = [p["id"] for p in found]
    q = _qs(ids)
    eng = dict(rows(con, f"""SELECT post_id, SUM(n) FROM (SELECT post_id, COUNT(*) AS n FROM post_reactions WHERE post_id IN ({q}) GROUP BY post_id
        UNION ALL SELECT post_id, 2 * COUNT(*) FROM comments WHERE post_id IN ({q}) AND deleted_at IS NULL GROUP BY post_id) GROUP BY post_id""", *ids, *ids))
    oids = list({p["org_id"] for p in found})
    oq = _qs(oids)  # by club first: the tables' index
    videos = {r[0] for r in rows(con, f"""SELECT post_id FROM yt_videos WHERE org_id IN ({oq}) AND post_id IN ({q})
        UNION SELECT post_id FROM tt_videos WHERE org_id IN ({oq}) AND post_id IN ({q})""", *oids, *ids, *oids, *ids)}
    mine = {r[0] for r in rows(con, "SELECT org_id FROM subscriptions WHERE user_id = ? UNION SELECT org_id FROM org_members WHERE user_id = ?", v.id, v.id)}
    t = core.now()

    def score(p) -> float:
        e = (p["tg_views"] or 0) / 50 + eng.get(p["id"], 0)
        boost = (1.5 if p["tg_media"] == "video" or p["id"] in videos else 1) * (1.5 if p["org_id"] in mine else 1)
        return (1 + math.log1p(e)) * boost / ((max(t - p["created_at"], 0) / 3600 + 2) ** 1.5)

    left = sorted(found, key=lambda p: (bool(p["featured_until"] and p["featured_until"] > t), score(p)), reverse=True)
    out = []
    while left:
        i = next((i for i, p in enumerate(left) if not out or p["org_id"] != out[-1]["org_id"]), 0)
        out.append(left.pop(i))
    return out


def casting_state(p: sqlite3.Row, now: int) -> str | None:
    """scheduled, open, ended or cancelled; None for an ordinary post. Computed, never stored (web lib/posts.ts: the same
    rule on the phone's clock, for the copy it holds)."""
    if p["casting_to"] is None:
        return None
    if p["casting_cancelled_at"] is not None:
        return "cancelled"
    return "ended" if now >= p["casting_to"] else "open" if now >= p["casting_from"] else "scheduled"


def _casting_shape(p: sqlite3.Row) -> dict | None:
    return None if p["casting_to"] is None else {
        "from": p["casting_from"], "to": p["casting_to"], "place": p["casting_place"], "cancelled": p["casting_cancelled_at"] is not None}


CASTING_DAYS, CASTING_AHEAD_DAYS = 14, 180  # a casting's longest run and how far ahead it can be announced


def _casting_input(c: object) -> tuple[int, int, str]:
    """(from, to, place) of the composer's casting; it must not be over already."""
    if not isinstance(c, dict):
        raise ApiError("bad_input")
    start, end, place = c.get("from"), c.get("to"), " ".join(str(c.get("place") or "").split())
    if type(start) is not int or type(end) is not int or not 2 <= len(place) <= 80 or not start < end <= start + CASTING_DAYS * 86400 \
            or not core.now() < end <= core.now() + CASTING_AHEAD_DAYS * 86400:
        raise ApiError("bad_input")
    return start, end, place


def castings(con, v: Viewer) -> list[dict]:
    """The Clubs tab's "Recruiting" strip: castings not over yet, soonest first, the same for every viewer: the strip is how students
    find a casting, an initiative's too."""
    return post_shapes(con, v, rows(con, f"""SELECT * FROM posts INDEXED BY posts_casting WHERE hidden_at IS NULL AND audience = 'public'
        AND casting_to > ? AND casting_cancelled_at IS NULL
        AND org_id IN (SELECT id FROM orgs WHERE status = 'active' AND kind NOT IN ('office','app'))
        ORDER BY casting_from, id LIMIT 30""", core.now()))


def cancel_casting(con, v: Viewer, pid: int) -> dict:
    """The club's writers call a casting off: the post stays, marked. Ended ones can't be; a second tap changes nothing."""
    with tx(con):
        need_student(v)
        p = one(con, "SELECT * FROM posts WHERE id = ? AND hidden_at IS NULL AND casting_to IS NOT NULL", pid)
        if not p:
            raise ApiError("not_found")
        _may(con, v, p["org_id"], "posts")
        if casting_state(p, core.now()) == "ended":
            raise ApiError("bad_input")
        con.execute("UPDATE posts SET casting_cancelled_at = ? WHERE id = ? AND casting_cancelled_at IS NULL AND hidden_at IS NULL", (core.now(), pid))
    return post_shape(con, v, one(con, "SELECT * FROM posts WHERE id = ?", pid))


POST_TAGS = ("important", "recruiting", "results", "news")  # the composer's chips; the UI names them per language
_LINK = re.compile(r"(https?://|www\.|t\.me/)\S+", re.I)


def _worded(title: str) -> bool:
    """A title says something besides a link (not a bare invite link): links go in the text,
    where the app turns them into a button."""
    return len(re.findall(r"\w", _LINK.sub("", title))) >= 2


IMPORTANT = False  # IMPORTANT_NEWS (app.py): off, "important" messages the club's members alone and no last day is taken
NOTICES = ("important_news", "important_last")  # the notice when a post is marked, the reminder a day before its last day
IMPORTANT_EVERY = 7 * 86400   # one important post a club in this time, a taken-down one counted: the notice stays worth reading
IMPORTANT_MAX = 180           # days ahead its last day may be
# who a notice is for: a follower (s) of the post's (p) club, not banned from it, who hasn't opened the post
_UNHEARD = """NOT EXISTS (SELECT 1 FROM post_reads r WHERE r.post_id = p.id AND r.user_id = s.user_id)
    AND NOT EXISTS (SELECT 1 FROM org_bans b WHERE b.org_id = p.org_id AND b.user_id = s.user_id)"""


def _until(value) -> int:
    """The end of the Almaty day this moment falls in: today or later, within IMPORTANT_MAX. From 21:00 today is too late: what
    a big club's queue or a broadcast's hour (outbox.AFTER_BROADCAST) leaves at 23:00 waits for the morning (core.night)."""
    if not isinstance(value, int) or isinstance(value, bool) or not 0 <= core.day_of(value) - core.day_of(core.now() + 3 * 3600) <= IMPORTANT_MAX:
        raise ApiError("bad_input", "important_day")
    return core.day_start(value) + 86399


def _mark_important(con, p: sqlite3.Row, until: int) -> None:
    """Post p is important till `until`: at its first marking the club's followers (not the author, nor who got the members'
    message of it) hear it, at night from the morning on. A later edit only moves the day: it queues nothing (remind()), and a
    reminder the old day left unsaid makes room for the new day's. Who still should hear is asked again at the send
    (notice()). Inside the caller's tx."""
    ref = f"post:{p['id']}"
    con.execute("DELETE FROM bot_outbox WHERE kind = 'important_last' AND ref = ? AND sent_at IS NULL AND (error IS NULL OR error = 'gone')", (ref,))
    if p["important_at"] is None:
        if one(con, "SELECT 1 FROM posts WHERE org_id = ? AND important_at > ?", p["org_id"], core.now() - IMPORTANT_EVERY):
            raise ApiError("rate_limited", "important_week")
        notify_many(con, "important_news", ref, f"""SELECT s.user_id FROM posts p JOIN subscriptions s ON s.org_id = p.org_id
            WHERE p.id = ? AND s.user_id IS NOT p.author_id AND {_UNHEARD}
            AND NOT EXISTS (SELECT 1 FROM bot_outbox m WHERE m.user_id = s.user_id AND m.kind = 'important' AND m.ref = ?
                AND (m.error IS NULL OR m.error IN ('attempted', 'lost')))""", p["id"], ref, after=core.night(core.now()))
    con.execute("UPDATE posts SET important_until = ?, important_at = COALESCE(important_at, ?) WHERE id = ?", (until, core.now(), p["id"]))


def remind(con) -> None:
    """From noon on the day before a post's last day, every ten minutes: its reminder to who was told of it before today and
    hasn't opened it. Queued only now, so a moved day leaves nothing behind; one a club in seven days to a person."""
    t = core.now()
    today = core.day_start(t)
    if not IMPORTANT or t < today + 43200 or core.night(t) or not core._once(con, "important_last", str(t // 600)):
        return
    for p in rows(con, "SELECT id FROM posts WHERE important_until = ? AND hidden_at IS NULL ORDER BY important_at", today + 2 * 86400 - 1):
        ref = f"post:{p['id']}"
        notify_many(con, "important_last", ref, f"""SELECT s.user_id FROM posts p JOIN subscriptions s ON s.org_id = p.org_id
            JOIN bot_outbox n ON n.user_id = s.user_id AND n.kind IN ('important_news', 'important') AND n.ref = ?
            WHERE p.id = ? AND n.send_after < ? AND (n.sent_at IS NOT NULL OR n.error IN ('attempted', 'lost')) AND {_UNHEARD}
            AND NOT EXISTS (SELECT 1 FROM bot_outbox l JOIN posts q ON q.id = CAST(substr(l.ref, 6) AS INTEGER)
                WHERE l.user_id = s.user_id AND l.kind = 'important_last' AND q.org_id = p.org_id AND l.send_after >= ?
                AND (l.error IS NULL OR l.error IN ('attempted', 'lost')))""", ref, p["id"], today, today - 6 * 86400)


def dated(m) -> bool:
    """This queued message is an important post's with a last day: a follower's notice, or the members' own line of it
    (create_post's payload). notice() is asked again as it leaves, never at night."""
    return m["kind"] in NOTICES or m["kind"] == "important" and json.loads(m["payload"]).get("dated") == 1


def notice(con, uid: int, pid: int, kind: str) -> sqlite3.Row | None:
    """The post a dated() message still tells this person of, else None: read, over, unmarked, taken down, banned from the
    club, unfollowed or muted (the members' line: left the club). The reminder only on the day before the last one."""
    who = "org_members" if kind == "important" else "(SELECT f.* FROM subscriptions f JOIN users u ON u.id = f.user_id AND u.n_new_events = 1)"
    p = one(con, f"""SELECT p.*, o.name FROM posts p JOIN orgs o ON o.id = p.org_id AND o.status = 'active'
        JOIN {who} s ON s.org_id = p.org_id AND s.user_id = ?
        WHERE p.id = ? AND p.hidden_at IS NULL AND p.important_until > ? AND {_UNHEARD}""", uid, pid, core.now()) if IMPORTANT else None
    if p and kind == "important_last" and core.day_of(p["important_until"]) - core.day_of(core.now()) != 1:
        return None
    return p


def read_notice(con, uid: int, pid: int) -> bool:
    """The bot's Read button: the post is read, as if opened. Only by someone it was sent to (callback data is the client's)."""
    if not one(con, "SELECT 1 FROM bot_outbox WHERE user_id = ? AND ref = ? AND kind IN (?, ?)", uid, f"post:{pid}", *NOTICES):
        return False
    con.execute("INSERT OR IGNORE INTO post_reads (post_id, user_id, read_at) SELECT id, ?, ? FROM posts WHERE id = ?", (uid, core.now(), pid))
    return True


def create_post(con, v: Viewer, oid: int, body: dict) -> dict:
    """A club's post (Head+): public — its members and subscribers see it in News and on the club page; a
    broadcast org (DMP, KBTU App) may write to every member of every club instead (`clubs`), and the bot tells them.
    The photo is one of the caller's own uploads; one pinned post per club."""
    need_student(v)
    apple.need_terms(con, v)
    _may(con, v, oid, "posts")
    key = body.get("createKey")
    if key is not None and (not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", key)):
        raise ApiError("bad_input", "createKey")
    with tx(con):
        _may(con, v, oid, "posts")  # again under the lock: a removal or a demotion a moment ago stands
        o = _org(con, oid)
        if o["status"] != "active":  # hidden by the admin: its team keeps Studio, but no post (nor its bot message) goes out
            raise ApiError("not_found")
        # A retry can arrive after the casting ended or its photo changed. The committed post takes precedence.
        if key is not None and (made := one(con, "SELECT * FROM posts WHERE org_id = ? AND author_id = ? AND create_key = ?", oid, v.id, key)):
            if made["hidden_at"] is not None:
                raise ApiError("not_found")
            return post_shape(con, v, made)
        if not stories_open(con, o) and body.get("casting") is None:  # a casting is open to every club: it's how an initiative finds people
            raise ApiError("forbidden", "ascent")  # Studio's composer says which Ascent step opens them
        title, text = str(body.get("title") or "").strip(), str(body.get("body") or "").strip()
        tag, audience = body.get("tag"), body.get("audience") or "public"
        if title and not _worded(title):
            raise ApiError("bad_input", "link_title")
        if not 2 <= len(title) <= 120 or len(text) > 2000 or (tag is not None and tag not in POST_TAGS) \
                or audience not in ("public", "clubs") or (audience == "clubs" and not o["can_broadcast"]):
            raise ApiError("bad_input")
        # to the followers, with a last day (_mark_important): whoever writes the club's posts; else to the members, so Vice+ only
        followed = IMPORTANT and tag == "important" and audience == "public" and body.get("casting") is None
        vice = core.can_vice_team(con, v, oid)
        if tag == "important" and not followed and not vice:
            raise ApiError("forbidden")
        if not followed and body.get("importantUntil") is not None:
            raise ApiError("bad_input")
        until = _until(body.get("importantUntil")) if followed else None
        pic = None
        if body.get("photoId") is not None:
            try:
                pic = one(con, "SELECT id FROM files WHERE id = ? AND kind = 'event_cover' AND owner_id = ?", int(body["photoId"]), v.id)
            except (TypeError, ValueError):
                pic = None
            if not pic:
                raise ApiError("bad_input")
        pinned = body.get("pinned") is True
        start, end, place = _casting_input(body["casting"]) if body.get("casting") is not None else (None, None, None)
        if end is not None and one(con, "SELECT 1 FROM posts WHERE org_id = ? AND hidden_at IS NULL AND casting_cancelled_at IS NULL AND casting_to > ?", oid, core.now()):
            raise ApiError("conflict", "casting_live")  # one at a time: the strip's first place is no permanent pin
        core.rate_attempt(con, v.id, "club_post", 12)
        if audience == "clubs":
            core.rate_attempt(con, v.id, "club_broadcast", 4)
        if pinned:
            con.execute("UPDATE posts SET pinned = 0 WHERE org_id = ?", (oid,))
        pid = con.execute("""INSERT INTO posts (org_id, author_id, audience, title, body, tag, photo_file_id, pinned, created_at, casting_from, casting_to, casting_place, create_key)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (oid, v.id, audience, title, text, tag, pic["id"] if pic else None, int(pinned), core.now(), start, end, place, key)).lastrowid
        con.execute("INSERT INTO post_reads (post_id, user_id, read_at) VALUES (?, ?, ?)", (pid, v.id, core.now()))
        if followed:
            _mark_important(con, one(con, "SELECT * FROM posts WHERE id = ?", pid), until)
        if end is not None and audience == "public":  # its followers outside it hear it once, as for a round (casting.open_round)
            notify_many(con, "casting_open", f"cst:{pid}", "SELECT user_id FROM subscriptions WHERE org_id = ? AND user_id NOT IN (SELECT user_id FROM org_members WHERE org_id = ?)", oid, oid)
        if audience == "clubs":  # every member of every club hears it (a broadcast), except the author
            notify_many(con, "broadcast", f"post:{pid}", "SELECT DISTINCT user_id FROM org_members WHERE user_id != ?", v.id)
        elif tag == "important" and vice and not one(con, """SELECT 1 FROM bot_outbox b JOIN posts p ON b.ref = 'post:' || p.id
                WHERE b.kind = 'important' AND p.org_id = ? AND p.created_at > ?""", oid, core.now() - 86400):
            # the club's members hear an "Important" post (not its followers), one a day per club at most: the only club post
            # the bot sends, so nobody mutes it; who follows the club too hears it as a follower, once
            notify_many(con, "important", f"post:{pid}", """SELECT user_id FROM org_members WHERE org_id = ? AND user_id != ?
                AND user_id NOT IN (SELECT user_id FROM bot_outbox WHERE kind = 'important_news' AND ref = ?)""", oid, v.id, f"post:{pid}",
                **({"payload": '{"dated": 1}', "after": core.night(core.now())} if followed else {}))
    return post_shape(con, v, one(con, "SELECT * FROM posts WHERE id = ?", pid))


def update_post(con, v: Viewer, pid: int, body: dict) -> dict:
    """Edit a club's post or pin it (its Head+): the title, text, label and photo as in the composer — then it
    reads "edited" — and the pin (one per club). Who sees it stays: a broadcast has already gone out."""
    need_student(v)
    apple.need_terms(con, v)
    p = one(con, "SELECT * FROM posts WHERE id = ? AND hidden_at IS NULL", pid)
    if not p:
        raise ApiError("not_found")
    _may(con, v, p["org_id"], "posts")
    if p["tg_url"] and body.keys() - {"pinned"}:
        raise ApiError("bad_input")  # a channel's post is edited in Telegram; here it is only pinned
    bad, sets = object(), {}
    followed = IMPORTANT and p["audience"] == "public" and p["casting_to"] is None  # create_post's
    text = lambda k: str(body.get(k) or "").strip()  # noqa: E731
    if "title" in body:
        if text("title") and not _worded(text("title")):
            raise ApiError("bad_input", "link_title")
        sets["title"] = text("title") if 2 <= len(text("title")) <= 120 else bad
    if "body" in body:
        sets["body"] = text("body") if len(text("body")) <= 2000 else bad
    if "tag" in body:
        sets["tag"] = body["tag"] if body["tag"] is None or body["tag"] in POST_TAGS else bad
        if body["tag"] == "important" and p["tag"] != "important" and not followed and not core.can_vice_team(con, v, p["org_id"]):
            raise ApiError("forbidden")
        if body["tag"] != "important":
            sets["important_until"] = None  # its notices stop; important_at stays: the week's one is spent
    until = None
    if "importantUntil" in body or followed and body.get("tag") == "important" and p["tag"] != "important":
        if not followed or body.get("tag", p["tag"]) != "important":
            raise ApiError("bad_input")
        until = _until(body.get("importantUntil"))
    if "photoId" in body and body["photoId"] != p["photo_file_id"]:  # the photo it has stays, whoever uploaded it
        ph = body["photoId"]
        own = one(con, "SELECT id FROM files WHERE id = ? AND kind = 'event_cover' AND owner_id = ?", ph, v.id) \
            if isinstance(ph, int) and not isinstance(ph, bool) else None
        sets["photo_file_id"] = None if ph is None else own["id"] if own else bad
    if "casting" in body:  # its time and place, while it's on; an ordinary post stays one
        if casting_state(p, core.now()) not in ("scheduled", "open"):
            raise ApiError("bad_input")
        sets["casting_from"], sets["casting_to"], sets["casting_place"] = _casting_input(body["casting"])
    if "pinned" in body:
        sets["pinned"] = int(body["pinned"]) if isinstance(body["pinned"], bool) else bad
    if not body or any(x is bad for x in sets.values()):
        raise ApiError("bad_input")
    if until:
        sets["important_until"] = until
    if sets.keys() - {"pinned"}:
        sets["edited_at"] = core.now()
    with tx(con):  # checked again under the write lock: a delete meanwhile wiped it, and an edit mustn't refill it
        _may(con, v, p["org_id"], "posts")
        if not one(con, "SELECT 1 FROM posts WHERE id = ? AND hidden_at IS NULL", pid):
            raise ApiError("not_found")
        if sets.get("pinned"):
            con.execute("UPDATE posts SET pinned = 0 WHERE org_id = ? AND id != ?", (p["org_id"], pid))
        if sets:
            con.execute(f"UPDATE posts SET {', '.join(k + ' = ?' for k in sets)} WHERE id = ? AND hidden_at IS NULL", (*sets.values(), pid))  # keys from above
        if until:
            _mark_important(con, one(con, "SELECT * FROM posts WHERE id = ?", pid), until)
        if "photo_file_id" in sets:
            retire(con, p["photo_file_id"])
    return post_shape(con, v, one(con, "SELECT * FROM posts WHERE id = ?", pid))


def hide_post(con, v: Viewer, pid: int) -> list[str]:
    """Take a post down (whoever has its club's posts right, or an admin or moderator). Its club's delete wipes it at once (wipe_post); an admin's or
    moderator's without the club's right only hides it (a moderation act, undone within 30 days; daily wipes it then).
    The row stays for reactions and the audit trail. Returns files to remove from disk."""
    p = one(con, "SELECT * FROM posts WHERE id = ? AND hidden_at IS NULL", pid)
    if not p:
        raise ApiError("not_found")
    with tx(con):
        club = can(con, v, p["org_id"], "posts")
        if v.role not in ("admin", "moderator") and not club:
            raise ApiError("forbidden")
        at = core.now()
        # its club's delete of a casting not over yet is a cancellation (posts(): hidden_at matches it there)
        con.execute("UPDATE posts SET hidden_at = ?, casting_cancelled_at = CASE WHEN ? AND casting_to > ? THEN ? ELSE casting_cancelled_at END WHERE id = ?",
                    (at, bool(club), at, at, pid))
        log_action(con, v.id, "post_hide", f"post:{pid}")
        return wipe_post(con, pid) if club else []


def wipe_post(con, pid: int) -> list[str]:
    """A taken-down post erased: its text, translations and photo (the file too when nothing else shows it) and the
    comments under it. The row stays (reactions, the audit). Inside the caller's tx; returns files to remove from disk."""
    fid = one(con, "SELECT photo_file_id FROM posts WHERE id = ?", pid)[0]
    gone = uncover(con, pid) if fid else []  # a channel post's untouched draft wearing its picture (autoev.py)
    con.execute("UPDATE posts SET title = '', body = '', tg_fmt = NULL, i18n = NULL, lang = NULL, tr_by = NULL, photo_file_id = NULL WHERE id = ?", (pid,))
    con.execute("DELETE FROM comments WHERE post_id = ?", (pid,))
    return gone + _drop_unused(con, fid)


def read_posts(con, v: Viewer, ids: list) -> None:
    """Posts seen in News: their unread marks go, and the club tab's dot with them."""
    with tx(con):
        need_student(v)
        for pid in [i for i in ids if isinstance(i, int) and not isinstance(i, bool)][:100]:
            con.execute("INSERT OR IGNORE INTO post_reads (post_id, user_id, read_at) SELECT id, ?, ? FROM posts WHERE id = ?", (v.id, core.now(), pid))


def unread_broadcasts(con, v: Viewer) -> int:
    """Broadcasts of the last 30 days a club member hasn't opened yet (the dot on tab 2)."""
    if not v.student or not one(con, "SELECT 1 FROM org_members WHERE user_id = ?", v.id):
        return 0
    return one(con, """SELECT COUNT(*) FROM posts p WHERE p.audience = 'clubs' AND p.hidden_at IS NULL AND p.created_at > ?
        AND p.org_id NOT IN (SELECT id FROM orgs WHERE status = 'hidden')
        AND NOT EXISTS (SELECT 1 FROM post_reads r WHERE r.post_id = p.id AND r.user_id = ?)""", core.now() - 30 * 86400, v.id)[0]


def react(con, v: Viewer, pid: int, kind: str, on: bool) -> dict:
    with tx(con):
        need_student(v)
        if kind not in ("fire", "heart"):
            raise ApiError("not_found")
        p = _thread(con, v, "post", pid)  # it answers with the post: only one the viewer may read
        if p["tg_url"]:
            raise ApiError("bad_input")  # a channel's post shows Telegram's reactions; a tap opens it there
        if on:
            con.execute("INSERT OR IGNORE INTO post_reactions (post_id, user_id, kind) VALUES (?, ?, ?)", (pid, v.id, kind))
        else:
            con.execute("DELETE FROM post_reactions WHERE post_id = ? AND user_id = ? AND kind = ?", (pid, v.id, kind))
    return post_shape(con, v, p)


# the other domains', imported last: they import this one too, and each needs the other's names only
# when a function runs
from . import apple, clubs, core  # noqa: E402
from .account.settings import _drop_unused, retire  # noqa: E402
from .autoev import uncover  # noqa: E402
from .clubs import orgs, stories_open  # noqa: E402
from .moderation import _thread, comments  # noqa: E402
from .seats import notify_many  # noqa: E402
