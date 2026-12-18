"""App notifications (texts/push.py): each personal kind has its own short title in every language, a body that
fills from the bot's own fields, and the push providers send both."""
import string

from kbtu import texts
from kbtu.apns import words
from kbtu.texts.push import NO_PUSH, PUSH


def _names(template: str) -> set[str]:
    return {n for _, n, _, _ in string.Formatter().parse(template) if n}


def test_every_bot_kind_is_titled_or_never_pushed():
    for lang, table in PUSH.items():
        assert set(table) == set(PUSH["ru"]), lang
        assert not set(table) & NO_PUSH
        assert set(table) | NO_PUSH == set(texts.BOT[lang]), lang


def test_each_notification_renders_a_title_and_a_body_of_its_own():
    for lang, table in PUSH.items():
        for kind, p in table.items():
            bot = texts.BOT[lang][kind][0]
            if isinstance(p, tuple):
                assert _names(p[1]) <= _names(bot), (lang, kind)  # only the fields the bot's template gets
            title, body = words(texts.bot_message(lang, kind, **{n: "X" for n in _names(bot)})[0])
            assert 0 < len(title) <= 32 and body and (body[0].isalnum() or body[0] in "\u00ab\u201c#"), (lang, kind, body)
            assert "<" not in body and title.lower() not in body.lower(), (lang, kind)


def test_friends_example_and_fallback():
    assert words(texts.bot_message("ru", "friend_new", name="\u0415\u0440\u043d\u04b1\u0440 \u0422")[0]) == ("\u041d\u043e\u0432\u044b\u0439 \u0434\u0440\u0443\u0433", "\u0415\u0440\u043d\u04b1\u0440 \u0422 \u2014 \u0442\u0435\u043f\u0435\u0440\u044c \u0432\u0438\u0434\u043d\u043e, \u043a\u0442\u043e \u043a\u0443\u0434\u0430 \u0438\u0434\u0451\u0442")
    assert words(texts.bot_message("en", "friend_new", name="A & B")[0]) == ("New friend", "A & B \u2014 now you see who's going where")
    assert words(texts.bot_message("ru", "backup_ok")[0])[1].startswith("\u041a\u043e\u043f\u0438\u044f \u0431\u0430\u0437\u044b")  # a title alone: the bot's words, no emoji
    assert words("<b>Hi</b> &amp; bye") == ("", "Hi & bye")  # no template: the app's name stays the title (sw.ts)
    assert words(texts.chat_approved("ru", "channel", "Q&A")[0]) == ("\u0427\u0430\u0442 \u0434\u043e\u0431\u0430\u0432\u043b\u0435\u043d", "\u041a\u0430\u043d\u0430\u043b \u00abQ&A\u00bb \u0442\u0435\u043f\u0435\u0440\u044c \u0432 \u043f\u0440\u0438\u043b\u043e\u0436\u0435\u043d\u0438\u0438 \u2014 \u0441\u043f\u0430\u0441\u0438\u0431\u043e!")
