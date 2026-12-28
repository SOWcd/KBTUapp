"""The bot's own words besides BOT's messages (bot_ru, bot_kk, bot_en): Stars, receipts' reasons, the comment group's
rules, swear warnings, chats' replies, an event group's lines, and the helpers that fill a template."""
from __future__ import annotations

import html
import re

from .bot_en import EN
from .bot_kk import KK
from .bot_ru import RU
from .push import PUSH


# Bot messages: kind → (HTML text, button or None). Fields: title, when, place, org, room.
BOT = {"ru": RU, "kk": KK, "en": EN}

# why a receipt looks wrong, as the student reads it (the flags of logic.seats._receipt_flags)
# "Support the app" in Telegram Stars (logic/stars.py): the invoice's title (32 characters at most) and description (255)
STARS_INVOICE = {
    "ru": ("Поддержка KBTU App", "Добровольная поддержка. Сумма и платёж сохраняются в твоём личном итоге для медали SPONSOR. Публикация имени — только с твоего согласия."),
    "kk": ("KBTU App-ты қолдау", "Ерікті қолдау. Сома мен төлем SPONSOR медалі үшін жеке қорытындыңда сақталады. Атың тек келісіміңмен жарияланады."),
    "en": ("Support KBTU App", "Voluntary support. Your payment and amount are saved in your private total for the SPONSOR medal. Your name is published only with your consent."),
}
# shown by Telegram when a pre-checkout is refused (bot_ears._checkouts)
STARS_REFUSED = {"ru": "Не получилось. Попробуй ещё раз.", "kk": "Болмады. Қайта көр.", "en": "That didn't work. Please try again."}


RECEIPT_WHY = {
    "ru": {"ocr_unavailable": "распознавание чеков недоступно, организатору нужно проверить платёж",
           "duplicate": "этот чек уже присылали", "unreadable": "не похоже на чек Kaspi", "amount_short": "сумма меньше цены",
           "amount_over": "сумма не совпадает с ценой", "recipient_mismatch": "другой получатель", "too_early": "чек старше самого события"},
    "kk": {"ocr_unavailable": "чекті автоматты түрде оқу қолжетімсіз, төлемді ұйымдастырушы тексеруі керек",
           "duplicate": "бұл чек бұрын жіберілген", "unreadable": "Kaspi чегіне ұқсамайды", "amount_short": "сома бағадан аз",
           "amount_over": "сома бағаға сай емес", "recipient_mismatch": "алушы басқа", "too_early": "чек іс-шарадан ескі"},
    "en": {"ocr_unavailable": "automatic receipt reading is unavailable, an organizer needs to check the payment",
           "duplicate": "this receipt was sent before", "unreadable": "it doesn't look like a Kaspi receipt", "amount_short": "the sum is less than the price",
           "amount_over": "the sum doesn't match the price", "recipient_mismatch": "another recipient", "too_early": "it's older than the event itself"},
}


# why the organizer rejected a receipt (seats.REJECT_WHY), in the bot's receipt_rejected_why
REJECT_WHY = {
    "ru": {"short": "сумма меньше цены билета", "other_event": "это чек за другую оплату", "used": "этот чек уже использовали",
           "unclear": "на чеке не видно оплаты"},
    "kk": {"short": "сома билет бағасынан аз", "other_event": "бұл басқа төлемнің чегі", "used": "бұл чек бұрын қолданылған",
           "unclear": "чекте төлем көрінбейді"},
    "en": {"short": "the sum is less than the ticket price", "other_event": "it's for another payment", "used": "this receipt was already used",
           "unclear": "the payment isn't visible on it"},
}


# the clause of the terms' section 3 a removed Telegram comment broke (tgcomments.RULES), in its author's verdict (tgc.render)
TGC_RULES = {
    "ru": {"abuse": "оскорбления, угрозы, травля (п. 3 Правил)", "fake": "выдача себя за другого (п. 3 Правил)",
           "spam": "спам, реклама, обман (п. 3 Правил)", "pdata": "чужие личные данные (п. 3 Правил)",
           "disrupt": "помехи работе сервиса (п. 3 Правил)", "other": "правила обсуждения"},
    "kk": {"abuse": "қорлау, қоқан-лоққы, қудалау (Ережелердің 3-т.)", "fake": "өзін басқа адам ретінде көрсету (Ережелердің 3-т.)",
           "spam": "спам, жарнама, алдау (Ережелердің 3-т.)", "pdata": "бөтен жеке деректер (Ережелердің 3-т.)",
           "disrupt": "сервис жұмысына кедергі (Ережелердің 3-т.)", "other": "талқылау ережелері"},
    "en": {"abuse": "insults, threats, harassment (Rules, s. 3)", "fake": "pretending to be someone else (Rules, s. 3)",
           "spam": "spam, ads, deceit (Rules, s. 3)", "pdata": "others' personal data (Rules, s. 3)",
           "disrupt": "disrupting the service (Rules, s. 3)", "other": "the discussion rules"},
}


# a team "Form teams" made (evteams.form) is named this and a number, in the organizer's language
TEAM_NAME = {"ru": "Команда", "kk": "Команда", "en": "Team"}


# the founder's message about forum texts the AI doubts (fch_flag): the kinds, the place, the buttons, what a tap on Remove did
FORUM_FLAG = {
    "ru": {"p": "Пост", "r": "Комментарий", "open": "Открыть", "remove": "Убрать", "more": "И ещё: {n}, все в Админке", "admin": "Админка",
           "removed": "Убрано. Вернуть можно в Админке.", "gone": "Уже убрано.",
           "why": {"ai": "ненависть, обман или незаконное", "person": "грубо о человеке, автор под маской", "ad": "реклама или спам",
                   "threat": "угроза", "private": "чужие личные данные", "sexual": "сексуальный текст о человеке"}},
    "kk": {"p": "Пост", "r": "Пікір", "open": "Ашу", "remove": "Алып тастау", "more": "Тағы: {n}, бәрі Әкімші панелінде", "admin": "Әкімші панелі",
           "removed": "Алынды. Әкімші панелінде қайтаруға болады.", "gone": "Бұрын алынған.",
           "why": {"ai": "өшпенділік, алдау немесе заңсыз", "person": "адам туралы дөрекі, авторы маскада", "ad": "жарнама немесе спам",
                   "threat": "қоқан-лоққы", "private": "бөтеннің жеке деректері", "sexual": "адам туралы сексуалды мәтін"}},
    "en": {"p": "Post", "r": "Comment", "open": "Open", "remove": "Remove", "more": "And {n} more, all in the Admin panel", "admin": "Admin panel",
           "removed": "Removed. You can bring it back in the Admin panel.", "gone": "Already gone.",
           "why": {"ai": "hate, a scam or something illegal", "person": "rude about a person, the author is masked", "ad": "an ad or spam",
                   "threat": "a threat", "private": "someone's private data", "sexual": "sexual words about a person"}},
}


# why a forum request was hidden, said to its author (forum.hide_ask)
# a post's topic in a smart notice (ai.POST_TAGS); None: none was named
FCH_TOPICS = {
    "ru": {None: "Форум", "study": "Учёба", "campus": "Кампус", "events": "События", "career": "Карьера", "market": "Объявления", "life": "Жизнь"},
    "kk": {None: "Форум", "study": "Оқу", "campus": "Кампус", "events": "Іс-шаралар", "career": "Мансап", "market": "Хабарландырулар", "life": "Өмір"},
    "en": {None: "Forum", "study": "Studies", "campus": "Campus", "events": "Events", "career": "Careers", "market": "Classifieds", "life": "Life"},
}


ASK_WHY = {
    "ru": {"reports": "на него пожаловались, и проверка это подтвердила", "moderator": "так решил модератор"},
    "kk": {"reports": "оған шағымданды, тексеру мұны растады", "moderator": "модератор осылай шешті"},
    "en": {"reports": "people reported it and the check agreed", "moderator": "a moderator decided so"},
}


def pick(table: dict, lang: str):
    """A table's entry for the language, Russian when it has none."""
    return table[lang if lang in table else "ru"]


def receipt_why(lang: str, flags: list[str]) -> str:
    words = pick(RECEIPT_WHY, lang)
    return ", ".join(words[f] for f in flags if f in words)


class Text(str):
    """A bot message's HTML that also carries its app notification (push.py): (title, body), or None for push.py's
    fallback. A str, so the Telegram side never notices; a renderer that rebuilds the string drops it (the fallback)."""
    push: tuple[str, str] | None = None


def _text(lang: str, kind: str, text: str, fields: dict) -> Text:
    out = Text(text)
    if p := pick(PUSH, lang).get(kind):
        title, body = p if isinstance(p, tuple) else (p, None)
        # a title alone: the bot's words under it, their opening emoji (and a bold first line, the title's own job) off
        out.push = (title, body.format(**{k: str(v) for k, v in fields.items()}) if body else _bare(text))
    return out


def _bare(text: str) -> str:
    lines = text.split("\n")
    if len(lines) > 1 and re.fullmatch(r"\W*<b>[^<]*</b>\W*", lines[0]):
        lines = lines[1:]
    plain = html.unescape(re.sub(r"<[^>]+>", "", "\n".join(lines))).strip()
    return re.sub(r"^[^\w«\"#@(]+", "", plain)


def bot_message(lang: str, kind: str, **fields: object) -> tuple[str, str | None]:
    text, button = pick(BOT, lang)[kind]
    return _text(lang, kind, text.format(**{k: html.escape(str(v)) for k, v in fields.items()}), fields), button


# the templates `admin notice` may send to a list of people: fixed words, only the creator's --param fields fill them
NOTICES = ("senate_note", "senate_note_solo")


def broadcast_message(lang: str, name: str) -> tuple[str, str] | None:
    try:
        text, button = bot_message(lang, name)
    except (KeyError, ValueError, IndexError):  # missing template or a field the CLI cannot supply
        return None
    return (text, button) if button else None


# a club's group moderated for swearing (bot_swear._swear, logic/chatmod.py): warn and mute name nobody and count nothing in
# public (a "2 of 3" under a name shames); on, off: the President's or Vice's language, the rest: the sender's
SWEAR = {
    "ru": {"on": "🧹 Фильтр мата включён. Сообщения с матом удаляются, за каждое — предупреждение. Три за неделю — час без сообщений.",
           "off": "Фильтр мата выключен.",
           "warn": "Сообщение удалено: в нём мат. За повторный мат — час без сообщений.",
           "mute": "Сообщение удалено: в нём мат. Его автор час не сможет писать."},
    "kk": {"on": "🧹 Балағат сүзгісі қосылды. Балағаты бар хабарламалар өшіріледі, әрқайсысына — ескерту. Аптасына үш ескерту — бір сағат хабарламасыз.",
           "off": "Балағат сүзгісі өшірілді.",
           "warn": "Хабарлама өшірілді: онда балағат бар. Балағат қайталанса — бір сағат хабарламасыз.",
           "mute": "Хабарлама өшірілді: онда балағат бар. Авторы бір сағат жаза алмайды."},
    "en": {"on": "🧹 Swear filter on. Messages with swear words are removed, each with a warning. Three in a week: an hour without messages.",
           "off": "Swear filter off.",
           "warn": "A message was removed for foul language. Repeated swearing means an hour without messages.",
           "mute": "A message was removed for foul language. Its author can't write for an hour."},
}


def swear(lang: str, kind: str) -> str:
    return pick(SWEAR, lang)[kind]


# the birthday greeting in a chat that asked for it (bday_send.py), in the language of whoever switched it on: day, a small
# chat (days: several people that day); week, a big one on Monday; gone, the last person in it took their name back. Names
# alone, never an age or a date
BDAY_CHAT = {
    "ru": {"day": ("🎂 Сегодня день <b>{names}</b>! С тебя подпись на открытке", "Подписать открытку"),
           "days": ("🎂 Сегодня день <b>{names}</b>! С тебя подписи на открытках", "Подписать открытку"),
           "week": ("🍰 Кого поздравляем на этой неделе: <b>{names}</b>", "Подписать открытку"),
           "gone": ("🤫 Тут было поздравление", ""), "and": " и "},
    "kk": {"day": ("🎂 Бүгін <b>{names}</b> туған күнін тойлайды! Ашықхатқа қолтаңба сенен", "Ашықхатқа қол қою"),
           "days": ("🎂 Бүгін <b>{names}</b> туған күнін тойлайды! Ашықхаттарға қолтаңба сенен", "Ашықхатқа қол қою"),
           "week": ("🍰 Осы аптада кімді құттықтаймыз: <b>{names}</b>", "Ашықхатқа қол қою"),
           "gone": ("🤫 Мұнда құттықтау болған", ""), "and": " және "},
    "en": {"day": ("🎂 It’s <b>{names}</b>’s day! The card needs your name on it", "Sign the card"),
           "days": ("🎂 It’s <b>{names}</b>’s day! Their cards need your name", "Sign the card"),
           "week": ("🍰 Who we’re celebrating this week: <b>{names}</b>", "Sign the card"),
           "gone": ("🤫 There was a birthday greeting here", ""), "and": " and "},
}


def bday_chat(lang: str, kind: str, names: list[str]) -> tuple[str, str]:
    """(text, button); names: already escaped. A day's names read as a sentence ("A, B and C"), a week's as a list."""
    said = pick(BDAY_CHAT, lang)
    listed = ", ".join(names)
    if kind == "day" and len(names) > 1:
        kind, listed = "days", ", ".join(names[:-1]) + said["and"] + names[-1]
    text, button = said[kind]
    return text.format(names=listed), button


CHAT_KIND = {  # a chat as Telegram calls it, in the bot's answer to links (chat_reply); q: the quotes around its title
    "ru": {"channel": "канал", "group": "группа", "forum": "группа с темами", "invite": "чат по ссылке-приглашению", "q": "«{}»"},
    "kk": {"channel": "арна", "group": "топ", "forum": "тақырыптары бар топ", "invite": "шақыру сілтемесі бар чат", "q": "«{}»"},
    "en": {"channel": "channel", "group": "group", "forum": "group with topics", "invite": "chat by invite link", "q": "“{}”"},
}


def chat_item(lang: str, kind: str, title: str, first: bool = False) -> str:
    """'канал «Title»' (the title escaped for HTML); first: capitalised, to open a sentence."""
    words = pick(CHAT_KIND, lang)
    word = words.get(kind) or words["group"]
    word = word[:1].upper() + word[1:] if first else word
    return f"{word} {words['q'].format(html.escape(title))}" if title else word


def chat_approved(lang: str, kind: str, title: str) -> tuple[str, str | None]:
    """To each student who suggested a chat, once staff approved it: what it is and its title, and the Chats button."""
    text, button = pick(BOT, lang)["chat_approved"]
    item = chat_item(lang, kind, title, True)
    return _text(lang, "chat_approved", text.format(item=item), {"item": html.unescape(item)}), button


def chat_reply(lang: str, got: list[tuple[str, str, str]]) -> str:
    """The bot's one answer to the chats a message linked (bot_dm.suggest's (outcome, title, kind) each): what each is and
    its title from Telegram or the directory, never the sender's words; several: grouped by outcome, the rest counted."""
    said = pick(BOT, lang)
    item = lambda kind, title: chat_item(lang, kind, title)  # noqa: E731
    if len(got) == 1:
        out, title, kind = got[0]
        return said[{"slow": "chat_later", "org": "chat_exists"}.get(out, f"chat_{out}")][0].format(item=item(kind, title))
    parts = []
    for out, key in (("sent", "chats_sent"), ("exists", "chats_exists"), ("waiting", "chats_waiting")):
        if names := [item(k, t) for o, t, k in got if o == out or (out, o) == ("exists", "org")]:
            parts.append(said[key][0] + "\n" + "\n".join(f"• {n}" for n in names))
    for outs, key in ((("notchat",), "chats_notchat"), (("limit",), "chats_limit"), (("later", "slow"), "chats_later")):
        if n := sum(o in outs for o, _, _ in got):
            parts.append(said[key][0].format(n=n))
    return "\n\n".join(parts)



# "you're in" (join_yes, round_yes): the second button, into the club's own chat (outbox._deliver)
CLUB_CHAT = {"ru": "Вступить в чат", "kk": "Чатқа қосылу", "en": "Join the chat"}

# an event's Telegram group (bot_groups.py _group): what the bot says there, in Russian (a group has no one language)
CHAT_LINKED = "✅ Чат привязан к событию «{title}». Записавшиеся найдут ссылку в приложении, бот пускает только их."
CHAT_BAD = "Эта ссылка устарела или не твоя. Нажми «Создать чат» в приложении ещё раз."
CHAT_NO_RIGHTS = "Мне нужны права админа «Пригласительные ссылки». Дай их и нажми «Создать чат» в приложении ещё раз."
