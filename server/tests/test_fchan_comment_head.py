"""A comment from the app in the discussion group: its author in bold on the first line, the words right under it
(tgc._reply_text); the post author's mask marked "\u00b7 \u0430\u0432\u0442\u043e\u0440"; posing in the new and the old form is caught (tgc.posing)."""
from __future__ import annotations

import pytest

from kbtu import texts, tgc
from test_core import env, login, tma  # noqa: F401  (env: the fixture)
from test_fchan_replies import clock, group_sends, tick, world
from test_fchannel import tick as photo_tick
from test_fchannel_photos import TG
from test_forum_comment_photos import upload

AUTHOR = " \u00b7 \u0430\u0432\u0442\u043e\u0440"
OLD_TAIL = " \u00b7 \u043a\u043e\u043c\u043c\u0435\u043d\u0442\u0430\u0440\u0438\u0439"  # the anonymous commenter's tail before Jan 2027


def post_nick(w) -> str:
    return texts.nick(*w.con.execute("SELECT nick_a, nick_n FROM fchan_posts WHERE id = ?", (w.pid,)).fetchone())


def test_mask_masked_author_and_signed_name_lead(env, monkeypatch):
    w = world(env, monkeypatch)
    t = clock(monkeypatch)
    w.con.execute("UPDATE students SET first_name = '<Sam & Co>', last_name = 'Nur' WHERE user_id = ?", (w.bob["id"],))
    thread = f"/api/forum-posts/{w.pid}/thread"
    w.c.post(thread, headers=tma(2), json={"body": "Masked <b>words</b> & more", "anon": True})
    tick(w.cfg, w.tg, w.con)
    a, n = w.con.execute("SELECT nick_a, nick_n FROM fchan_signed WHERE anon = 1").fetchone()
    assert texts.nick(a, n) != post_nick(w)                                                    # a mask of its own, never the post's
    assert group_sends(w.tg)[-1]["text"] == f"<b>\U0001f3ad {texts.nick(a, n)}</b>\nMasked &lt;b&gt;words&lt;/b&gt; &amp; more"
    t[0] += 61
    w.c.post(thread, headers=tma(2), json={"body": "Signed\nin two lines"})
    tick(w.cfg, w.tg, w.con)
    assert group_sends(w.tg)[-1]["text"] == "<b>&lt;Sam &amp; Co&gt; N</b>\nSigned\nin two lines"     # the name escaped, no dash, no tail
    t[0] += 61
    w.c.post(f"/api/forum-posts/{w.pid}/replies", headers=tma(1), json={"body": "Thanks"})        # the anonymous author's own
    tick(w.cfg, w.tg, w.con)
    assert group_sends(w.tg)[-1]["text"] == f"<b>\U0001f3ad {post_nick(w)}{AUTHOR}</b>\nThanks"
    t[0] += 61
    w.c.post(thread, headers=tma(1), json={"body": "Now by my name"})                            # the author, signed (#1571)
    tick(w.cfg, w.tg, w.con)
    said = group_sends(w.tg)[-1]["text"]
    assert said.endswith("</b>\nNow by my name") and "\U0001f3ad" not in said and "\u00b7" not in said and post_nick(w) not in said
    assert not any(tgc.posing({"first_name": "Bob"}, s["text"].replace("<b>", "").replace("</b>", "")) for s in group_sends(w.tg)
                   if "\U0001f3ad" not in s["text"])                                            # a signed comment never reads as a mask


def test_photo_caption_leads_with_the_author(env, monkeypatch):
    w = world(env, monkeypatch)
    now = clock(monkeypatch)
    thread = f"/api/forum-posts/{w.pid}/thread"
    assert w.c.post(thread, headers=tma(2), json={"anon": True, "photos": [upload(w, 2)]}).status_code == 200
    assert w.c.post(thread, headers=tma(2), json={"body": "Under a photo", "photos": [upload(w, 2)]}).status_code == 200
    now[0] += 120
    telegram = TG()
    photo_tick(w.cfg, telegram, w.con)
    caps = [b["caption"] for b in telegram.of("sendPhoto") if b["chat_id"] == str(w.cfg.tgc_chat)]
    a, n = w.con.execute("SELECT nick_a, nick_n FROM fchan_signed WHERE anon = 1").fetchone()
    assert f"<b>\U0001f3ad {texts.nick(a, n)}</b>" in caps                                       # a photo alone: the name alone
    assert any(c.startswith("<b>") and c.endswith("</b>\nUnder a photo") and "\U0001f3ad" not in c for c in caps)


def test_an_old_comment_edited_later_takes_the_new_form(env, monkeypatch):
    w = world(env, monkeypatch)
    now = clock(monkeypatch)
    old = tgc._reply_text
    monkeypatch.setattr(tgc, "_reply_text", lambda body, sign: (f"{body}\n\n" if body else "") + f"<i>\u2014 {sign}</i>")  # as sent before
    rid = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "They close early", "anon": True}).json()["id"]
    tick(w.cfg, w.tg, w.con)
    mid = w.con.execute("SELECT tg_msg FROM fchan_replies WHERE id = ?", (rid,)).fetchone()[0]
    assert group_sends(w.tg)[-1]["text"].endswith("</i>")
    monkeypatch.setattr(tgc, "_reply_text", old)
    now[0] += 121
    assert w.c.post(f"/api/forum-replies/{rid}/edit", headers=tma(2), json={"body": "Open until seven", "anon": False}).status_code == 200
    tick(w.cfg, w.tg, w.con)
    a, n = w.con.execute("SELECT nick_a, nick_n FROM fchan_signed WHERE reply_id = ?", (rid,)).fetchone()
    edits = [m for m in w.tg.of("editMessageText") if m["message_id"] == mid]
    assert edits and edits[-1]["text"] == f"<b>\U0001f3ad {texts.nick(a, n)}</b>\nOpen until seven"
    assert w.con.execute("SELECT edit_sync FROM fchan_replies WHERE id = ?", (rid,)).fetchone()[0] is None


# the tails a Telegram member might write after a nick: the bot's ("\u0430\u0432\u0442\u043e\u0440", the old "\u043a\u043e\u043c\u043c\u0435\u043d\u0442\u0430\u0440\u0438\u0439") and their kk and en words
TAILS = ["", AUTHOR, OLD_TAIL, " \u00b7 \u0430\u0432\u0442\u043e\u0440\u044b", " \u00b7 \u043f\u0456\u043a\u0456\u0440",
         " \u00b7 author", " - comment", " (\u043f\u043e\u0441\u0442 \u0430\u0432\u0442\u043e\u0440\u044b)"]


@pytest.mark.parametrize("tail", TAILS)
def test_posing_new_and_old_form_in_three_languages(env, tail):
    nick = texts.nick(1, 0)
    mark = f"\U0001f3ad {nick}{tail}"
    assert tgc.posing({"first_name": "Bob"}, f"{mark}\nI wrote the post")                       # new form: the first line
    assert tgc.posing({"first_name": "Bob"}, f"I wrote the post\n\n\u2014 {mark}")               # old form: the last line
    assert tgc.posing({"first_name": "Bob"}, f"{mark.upper()}\nhi")     # case and a Latin look-alike
    assert tgc.posing({"first_name": f"{nick}{tail}"}) and tgc.posing({"first_name": "\U0001f3ad", "last_name": nick})
    assert not tgc.posing({"first_name": "Bob"}, f"{nick}{tail}, you are right")                 # no mask: words in a sentence stay
    assert not tgc.posing({"first_name": "Bob"}, f"{nick}{tail}, you are right \U0001f3ad")       # a mask after the words: no signature
    assert tgc.posing({"first_name": "Bob"}, f"\U0001f3ad \u3164{nick}{tail}\nhi")              # an invisible Hangul filler
    assert tgc.posing({"first_name": "Bob"}, f"\U0001f3ad {nick.replace(chr(0x451), chr(0x435))}{tail}\nhi")  # yo typed as ye
    assert nick != nick.replace(chr(0x451), chr(0x435)) and tgc.posing({"first_name": "\u3164" + nick.replace(chr(0x451), chr(0x435))})
    if tail.strip():
        assert tgc.posing({"first_name": "Bob"}, f"{nick}{tail}\nI wrote the post")             # a mark's tail claims it without the mask


def test_posing_as_the_plain_author_mark(env):
    for text in (f"{texts.FCH_REPLY_SIGN}\nhi", f"{texts.FCH_REPLY_SIGN}, \u043e\u0442\u0432\u0435\u0447\u0430\u044e\nhi", f"hi\n\n\u2014 {texts.FCH_REPLY_SIGN}", f"{texts.FCH_REPLY_SIGN[2:]}\nhi"):
        assert tgc.posing({"first_name": "Bob"}, text), text
    assert not tgc.posing({"first_name": "Bob"}, "\U0001f3ad party tonight\nwho is in?") and not tgc.posing({"first_name": "\U0001f3ad Bob"})
