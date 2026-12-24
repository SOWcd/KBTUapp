"""A source's posts into the org's news for mirror.py: a new post, an edit, an album piece, a translation (folded in or
the channel's own comment), a deletion. Only the database: the userbot hands over Msg."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import ai, media
from .logic import now, one, photo_free, rows, tx, wipe_post
from .logic import autoev
from .logic.clubs import stories_open
from .mirror_join import _link, _source, seen

FIRST_TAKE = 5            # on a first link: at most the last 5 posts ...
FIRST_DAYS = 30           # ... of the last 30 days
COUNT_DAYS = 7            # views and reactions refreshed for the posts of the last week
TITLE, BODY = 120, 2000   # what an app post holds (logic.create_post)
FOLD_GAP = 1800           # the same announcement in another language: posted within half an hour (SITE posts kk/ru/en)
PIC_GAP = 60              # a picture or video without words: part of a wordless post posted this close to it (the channel's
                          # kk/ru/en each come with their own copy of the picture)
COMMENT_DAYS = 2          # how long the channel's own comments are looked at for a post's translations

Entity = tuple[str, int, int, str | None]


@dataclass
class Msg:
    """A channel post as the userbot read it. photo: media.save's answer for its photo (saved by the caller); media:
    'video' or 'file' when it carries one the app only links to; reactions: [(emoji, count)], a custom emoji as '★'."""
    id: int
    date: int
    text: str = ""
    grouped: int | None = None
    photo: dict | None = None
    media: str | None = None
    views: int | None = None
    reactions: list[tuple[str, int]] | None = field(default=None)
    entities: list[Entity] = field(default_factory=list)  # Telegram's UTF-16 offsets
    # a group's message: the topic it opens a post in (None: a reply, or no topic) and whether its sender may announce
    # there (an admin, or the group itself); a channel's post is always the channel's own
    topic: int | None = None
    own: bool = True


def _slice_fmt(text: bytes, start: int, end: int, entities: list[Entity]) -> list[Entity]:
    out = []
    for kind, offset, length, url in entities:
        left, right = max(start, offset), min(end, offset + length)
        if left >= right:
            continue
        if kind == "text_link" and not re.match(r"https?://[^/\s?#]+", url or "", re.I):
            continue
        if kind == "url" and (left, right) != (offset, offset + length):
            url = text[2 * offset:2 * (offset + length)].decode("utf-16-le", errors="replace")
        out.append((kind, left - start, right - left, url))
    return out


def _split(text: str, fallback: str, entities: list[Entity] | None = None) -> dict:
    """A post's title and text: its first line, the rest under it; a long first line is cut at a word and the whole
    text follows it, so nothing is lost; past what a post holds, the rest is a tap away in Telegram."""
    start = len(text) - len(text.lstrip())
    text = text.rstrip()
    if start >= len(text):
        return {"title": fallback[:TITLE], "body": ""}
    first, _, rest = text[start:].partition("\n")
    first = first.rstrip()
    if len(first) <= TITLE:
        title, body = first, rest.lstrip()
        title_end = start + len(title)
        body_start = len(text) - len(body)
    else:
        cut = first[:TITLE - 1].rsplit(" ", 1)[0] or first[:TITLE - 1]
        cut = cut.rstrip(" ,.;:-")
        title, body = cut + "…", text[start:]
        title_end, body_start = start + len(cut), start
    body_end = len(text)
    if len(body) > BODY:
        cut = body[:BODY - 1].rsplit(" ", 1)[0]
        body, body_end = cut + "…", body_start + len(cut)
    post = {"title": title, "body": body}
    if entities:
        encoded = text.encode("utf-16-le")
        for key, left, right in (("titleFmt", start, title_end), ("fmt", body_start, body_end)):
            # The split uses Python string indices; Telegram counts UTF-16 code units.
            left_units = len(text[:left].encode("utf-16-le")) // 2
            right_units = left_units + len(text[left:right].encode("utf-16-le")) // 2
            if fmt := _slice_fmt(encoded, left_units, right_units, entities):
                post[key] = fmt
    return post


def _photo(con, saved: dict) -> int:
    """A copied photo's file row (one per picture: the same one twice is one file)."""
    if f := one(con, "SELECT id FROM files WHERE sha256 = ? AND kind = 'post_photo' AND owner_id IS NULL", saved["sha256"]):
        return f["id"]
    return con.execute("""INSERT INTO files (sha256, kind, mime, bytes, width, height, path, owner_id, created_at, color)
        VALUES (?, 'post_photo', 'image/webp', ?, ?, ?, ?, NULL, ?, ?)""", (saved["sha256"], saved["bytes"], saved["width"], saved["height"],
                                                                         saved["path"], now(), saved.get("color"))).lastrowid


def _counts(m: Msg) -> dict:
    out = {}
    if m.views is not None:
        out["tg_views"] = m.views
    if m.reactions is not None:
        out["tg_reactions"] = json.dumps(sorted(([str(e)[:8], int(n)] for e, n in m.reactions if n > 0), key=lambda x: -x[1]), ensure_ascii=False)
    return out


def needs_photo(con, channel: int, m_id: int, grouped: int | None) -> bool:
    """Whether a message's photo is worth downloading: a new post, or one (or its album) without a photo yet; never
    one taken down (an edit in Telegram doesn't bring a deleted post's photo back)."""
    p = one(con, """SELECT p.photo_file_id, p.hidden_at FROM tg_post_msgs t JOIN posts p ON p.id = t.post_id
        WHERE t.channel = ? AND (t.msg_id = ? OR (? IS NOT NULL AND t.grouped = ?)) LIMIT 1""", channel, m_id, grouped, grouped)
    return not p or p["photo_file_id"] is None and p["hidden_at"] is None


def legacy_album_siblings(con, channel: int, m: Msg) -> list[int] | None:
    """The other mirrored members of an album whose caption source was never recorded."""
    p = one(con, """SELECT p.id FROM tg_post_msgs t JOIN posts p ON p.id = t.post_id
        WHERE t.channel = ? AND t.msg_id = ? AND t.lang IS NULL AND p.tg_fmt IS NULL AND p.hidden_at IS NULL""", channel, m.id)
    return [r[0] for r in rows(con, """SELECT msg_id FROM tg_post_msgs WHERE post_id = ? AND channel = ?
        AND grouped = ? AND lang IS NULL AND msg_id != ? ORDER BY msg_id DESC""", p[0], channel, m.grouped, m.id)] if p else None


def take(con, channel: int, m: Msg, *, album_empty: bool = False, advance: bool = True) -> int | None:
    """A new channel post, an edit of one, or one more piece of an album: the org's post for it (a post without text
    is titled by the channel). The post's id; None when the channel is no mirror now, or (a group) the message is not
    an admin's post opening in the picked topic. An individual refresh leaves the history cursor where it was."""
    s = _source(con, channel)
    if s is None or s["topic"] is not None and not (s["topic"] and m.topic == s["topic"] and m.own):
        return None
    oid, title = s["org"], s["title"]
    with tx(con):
        if advance:
            seen(con, channel, m.id)
        had = one(con, "SELECT post_id, lang FROM tg_post_msgs WHERE channel = ? AND msg_id = ?", channel, m.id)
        album = one(con, "SELECT post_id FROM tg_post_msgs WHERE channel = ? AND grouped = ?", channel, m.grouped) if m.grouped and not had else None
        pid = (had or album)["post_id"] if (had or album) else None
        lang = ai.lang_of(m.text) if m.text.strip() else None
        if pid and one(con, "SELECT hidden_at FROM posts WHERE id = ?", pid)["hidden_at"]:
            # taken down here (by its club or a moderator): an edit in Telegram brings back neither its text nor its photo
            if not had:
                con.execute("INSERT INTO tg_post_msgs (channel, msg_id, post_id, grouped, lang) VALUES (?, ?, ?, ?, NULL)", (channel, m.id, pid, m.grouped))
            _counted(con, pid, m)
            return pid
        post = _split(m.text, title, m.entities)
        if had and had["lang"]:  # a translation folded into another post: its edit is that language's text
            if m.text.strip():
                _set_tr(con, pid, had["lang"], post)
            _counted(con, pid, m)
            return pid
        if pid is None and lang and (into := _fold_target(con, channel, m.date, lang)):
            # the same announcement in another language: one post, this text as its translation
            con.execute("INSERT INTO tg_post_msgs (channel, msg_id, post_id, grouped, lang) VALUES (?, ?, ?, ?, ?)", (channel, m.id, into, m.grouped, lang))
            _set_tr(con, into, lang, post)
            if m.photo and not one(con, "SELECT photo_file_id FROM posts WHERE id = ?", into)["photo_file_id"]:
                con.execute("UPDATE posts SET photo_file_id = ? WHERE id = ?", (_photo(con, m.photo), into))
                autoev.cover(con, into)  # the photo after the text: the draft found in it gets it too
            _counted(con, into, m)
            return into
        if album and lang and not one(con, "SELECT 1 FROM posts WHERE id = ? AND body != ''", pid) and _untitled(con, pid, title) \
                and (into := _fold_target(con, channel, m.date, lang, but=pid)):
            # an album's caption came after its photos: the whole album is a translation of an earlier post
            con.execute("UPDATE tg_post_msgs SET post_id = ?, lang = ? WHERE post_id = ?", (into, lang, pid))
            con.execute("INSERT INTO tg_post_msgs (channel, msg_id, post_id, grouped, lang) VALUES (?, ?, ?, ?, ?)", (channel, m.id, into, m.grouped, lang))
            gone_photo = one(con, "SELECT photo_file_id FROM posts WHERE id = ?", pid)["photo_file_id"]
            if gone_photo and not one(con, "SELECT photo_file_id FROM posts WHERE id = ?", into)["photo_file_id"]:
                con.execute("UPDATE posts SET photo_file_id = ? WHERE id = ?", (gone_photo, into))
                autoev.cover(con, into)
            con.execute("DELETE FROM posts WHERE id = ?", (pid,))  # made a moment ago, nobody saw it yet
            _set_tr(con, into, lang, post)
            _counted(con, into, m)
            return into
        if pid is None and not m.text.strip() and not m.grouped and (into := _fold_target(con, channel, m.date, None, gap=PIC_GAP)):
            # one more wordless picture of a post already there: the same post, nothing new
            con.execute("INSERT INTO tg_post_msgs (channel, msg_id, post_id, grouped, lang) VALUES (?, ?, ?, ?, NULL)", (channel, m.id, into, m.grouped))
            sets = {k: v for k, v in (("photo_file_id", _photo(con, m.photo) if m.photo else None), ("tg_media", m.media)) if v}
            sets = {k: v for k, v in sets.items() if not one(con, f"SELECT {k} FROM posts WHERE id = ?", into)[0]}  # keys from above
            if sets:
                con.execute(f"UPDATE posts SET {', '.join(k + ' = ?' for k in sets)} WHERE id = ?", (*sets.values(), into))
                if "photo_file_id" in sets:
                    autoev.cover(con, into)
            _counted(con, into, m)
            return into
        t, b = post["title"], post["body"]
        fmt = {k: post[k] for k in ("titleFmt", "fmt") if k in post}
        # An album's caption source survives formatting changes and caption removal.
        tg_fmt = json.dumps({"msg": m.id, **fmt}, ensure_ascii=False) if fmt or m.grouped else None
        if pid is None:
            if not stories_open(con, one(con, "SELECT * FROM orgs WHERE id = ?", oid)):
                return None  # a student initiative below the Ascent's collab step posts no stories, mirrored ones neither
            pid = con.execute("""INSERT INTO posts (org_id, author_id, audience, title, body, tg_fmt, photo_file_id, comments_on,
                    created_at, tg_channel, tg_url, tg_media) VALUES (?, NULL, 'public', ?, ?, ?, ?, 0, ?, ?, ?, ?)""",
                              (oid, t, b, tg_fmt, _photo(con, m.photo) if m.photo else None, m.date, channel,
                               _link(s, channel, m.id), m.media)).lastrowid
        else:
            p = one(con, "SELECT * FROM posts WHERE id = ?", pid)
            sets = {}
            caption = json.loads(p["tg_fmt"])["msg"] == m.id if p["tg_fmt"] else album_empty
            if m.text.strip() or (had and (not m.grouped or caption)):
                text_changed = (t, b) != (p["title"], p["body"])
                if text_changed or tg_fmt != p["tg_fmt"]:
                    sets.update(title=t, body=b, tg_fmt=tg_fmt)
                    if had:
                        sets["edited_at"] = now()
                    if text_changed and p["tr_by"] == "ai":  # our translation was of the old text: done again
                        sets.update(i18n=None, lang=None, tr_by=None, ai_tries=0)
            if m.photo and not p["photo_file_id"]:
                sets["photo_file_id"] = _photo(con, m.photo)
            if m.media and not p["tg_media"]:
                sets["tg_media"] = m.media
            if sets:
                con.execute(f"UPDATE posts SET {', '.join(k + ' = ?' for k in sets)} WHERE id = ?", (*sets.values(), pid))  # keys from above
                if "photo_file_id" in sets:
                    autoev.cover(con, pid)
        if not had:
            con.execute("INSERT INTO tg_post_msgs (channel, msg_id, post_id, grouped) VALUES (?, ?, ?, ?)", (channel, m.id, pid, m.grouped))
        _counted(con, pid, m)
    return pid


def _counted(con, pid: int, m: Msg) -> None:
    """Views and reactions from the post's first message (the one its link opens; Telegram keeps them per message: an
    album's other pieces, a folded translation)."""
    if (c := _counts(m)) and not one(con, "SELECT 1 FROM tg_post_msgs WHERE post_id = ? AND msg_id < ?", pid, m.id):
        con.execute(f"UPDATE posts SET {', '.join(k + ' = ?' for k in c)} WHERE id = ?", (*c.values(), pid))  # keys from _counts


def _untitled(con, pid: int, fallback: str) -> bool:
    return one(con, "SELECT title FROM posts WHERE id = ?", pid)["title"] == fallback[:TITLE]


def _bare(con, p) -> bool:
    """A post with no words of its own (a picture or video; its texts may be folded in as translations)."""
    s = _source(con, p["tg_channel"]) if p["tg_channel"] else None
    return not p["body"].strip() and _untitled(con, p["id"], s["title"] if s else "")


def _langs(con, p) -> tuple[str | None, set[str]]:
    """A post's own language and the ones the channel itself gave it (folded posts, its comments); our AI's don't count.
    A picture with no words of its own (SITE posts the photo, then the kk, ru and en texts) has none: all three fold in."""
    own = None if _bare(con, p) else ai.lang_of(f"{p['title']} {p['body']}")
    tr = set(json.loads(p["i18n"])) if p["i18n"] and p["tr_by"] == "tg" else set()
    return own, tr | ({own} if own else set())


def _fold_target(con, channel: int, date: int, lang: str | None, but: int | None = None, gap: int = FOLD_GAP) -> int | None:
    """The channel's post this one translates: posted within the gap of it, up, and without this language yet
    (two posts in one language are two announcements); the nearest in time. No language (a wordless picture): a
    wordless post."""
    for p in rows(con, """SELECT * FROM posts WHERE tg_channel = ? AND hidden_at IS NULL AND id IS NOT ? AND abs(created_at - ?) <= ?
            ORDER BY abs(created_at - ?)""", channel, but, date, gap, date):
        if _bare(con, p) if lang is None else lang not in _langs(con, p)[1]:
            return p["id"]
    return None


def _set_tr(con, pid: int, lang: str, post: dict) -> None:
    """One language of a post from the channel itself; an AI translation it had is dropped (official only)."""
    p = one(con, "SELECT * FROM posts WHERE id = ?", pid)
    have = json.loads(p["i18n"]) if p["i18n"] and p["tr_by"] == "tg" else {}
    have[lang] = post
    con.execute("UPDATE posts SET i18n = ?, lang = ?, tr_by = 'tg' WHERE id = ?",
                (json.dumps(have, ensure_ascii=False), _langs(con, p)[0], pid))


def to_comment(con, channel: int) -> list[int]:
    """Posts that may still get their translations as the channel's own comments: a few days old at most, past the
    folding half hour, one language short at least. The message the comments hang under (the post's own first one)."""
    out = []
    for p in rows(con, """SELECT p.*, (SELECT MIN(msg_id) FROM tg_post_msgs t WHERE t.post_id = p.id AND t.lang IS NULL) AS first
            FROM posts p WHERE p.tg_channel = ? AND p.hidden_at IS NULL AND p.created_at BETWEEN ? AND ?""",
                      channel, now() - COMMENT_DAYS * 86400, now() - FOLD_GAP):
        if p["first"] and len(_langs(con, p)[1]) < len(ai.LANGS) and (p["title"].strip() or p["body"].strip()):
            out.append(p["first"])
    return out


def comments(con, channel: int, msg_id: int, texts: list[str]) -> int:
    """The channel's own comments under its post (only those: the caller drops everyone else's unread): one in a language
    the post lacks is that language's text. How many languages it gave."""
    n = 0
    with tx(con):
        t = one(con, """SELECT post_id FROM tg_post_msgs WHERE channel = ? AND msg_id = ? AND lang IS NULL
            AND post_id IN (SELECT id FROM posts WHERE hidden_at IS NULL)""", channel, msg_id)  # a post deleted meanwhile stays wiped
        if not t:
            return 0
        for text in texts:
            p = one(con, "SELECT * FROM posts WHERE id = ?", t["post_id"])
            lang = ai.lang_of(text) if text.strip() else None
            if lang and lang not in _langs(con, p)[1]:
                _set_tr(con, p["id"], lang, _split(text, p["title"]))
                n += 1
    return n


def gone(con, channel: int, ids: list[int], root: Path | None = None) -> list[int]:
    """Channel posts deleted: a post whose every message went is taken down (hidden: our reactions and the audit stay)
    and wiped: its text emptied, its copied photo deleted (from disk too, under root, when nothing else shows it).
    The posts taken down."""
    down, paths = [], []
    with tx(con):
        for t in rows(con, f"SELECT post_id, lang FROM tg_post_msgs WHERE channel = ? AND lang IS NOT NULL AND msg_id IN ({','.join('?' * len(ids))})",
                      channel, *ids) if ids else []:
            p = one(con, "SELECT i18n FROM posts WHERE id = ?", t["post_id"])
            left = {k: x for k, x in (json.loads(p["i18n"]) if p["i18n"] else {}).items() if k != t["lang"]}
            con.execute("UPDATE posts SET i18n = ?, lang = CASE WHEN ? THEN lang END, tr_by = CASE WHEN ? THEN tr_by END WHERE id = ?",
                        (json.dumps(left, ensure_ascii=False) if left else None, bool(left), bool(left), t["post_id"]))
        for pid in {r[0] for r in rows(con, f"SELECT post_id FROM tg_post_msgs WHERE channel = ? AND msg_id IN ({','.join('?' * len(ids))})",
                                           channel, *ids)} if ids else set():
            con.execute(f"DELETE FROM tg_post_msgs WHERE channel = ? AND post_id = ? AND msg_id IN ({','.join('?' * len(ids))})", (channel, pid, *ids))
            if not one(con, "SELECT 1 FROM tg_post_msgs WHERE post_id = ?", pid):
                con.execute("UPDATE posts SET hidden_at = COALESCE(hidden_at, ?) WHERE id = ?", (now(), pid))
                paths += wipe_post(con, pid)
                down.append(pid)
    if root:
        media.drop(root, [p for p in paths if photo_free(con, p)])
    return down
