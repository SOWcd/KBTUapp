"""Share cards: an event, an invite, an award or a badge, a forum post, a round; the dates they print, achievement names,
the calendar page and the help card."""
from __future__ import annotations

import html
import re
import time

from .bot import pick


MONTHS = {
    "ru": ("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"),
    "kk": ("қаңтар", "ақпан", "наурыз", "сәуір", "мамыр", "маусым", "шілде", "тамыз", "қыркүйек", "қазан", "қараша", "желтоқсан"),
    "en": ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"),
}

# (the ask, the button, free, "{n} going", a place that means "unknown")
SHARE_EVENT = {
    "ru": ("Пойдёшь со мной? 👀", "🎟 Открыть в KBTU App", "Бесплатно", "идут {n}", "уточняется"),
    "kk": ("Менімен барасың ба? 👀", "🎟 KBTU App-та ашу", "Тегін", "баратындар {n}", "нақтыланады"),
    "en": ("Coming with me? 👀", "🎟 Open in KBTU App", "Free", "{n} going", "to be confirmed"),
}


# Invites shared from the app (no bare links in chats — a line of text and our bot's button under it)
SHARE_REFER = {  # Use one invite link so it can connect existing students and credit new sign-ins.
    "ru": ("Добавляйся в друзья", "👋 <b>{name}</b> зовёт тебя в друзья!\n\n👀 Смотри, кто куда идёт\n🎟 Все события и клубы", "🤝 Добавить в друзья"),
    "kk": ("Мені досқа қос", "👋 <b>{name}</b> сені досқа шақырады!\n\n👀 Кім қайда баратынын көр\n🎟 Барлық іс-шаралар мен клубтар", "🤝 Досқа қосу"),
    "en": ("Add me as a friend", "👋 <b>{name}</b> wants to be friends with you!\n\n👀 See who's going where\n🎟 All events and clubs", "🤝 Add friend"),
}
SHARE_PRES = {  # the admin's one-time President link: a new club's President opens it
    "ru": ("Клуб ждёт президента", "👑 <b>Президент клуба {club}</b>\nТебя назначают в KBTU App\n\n🔐 Войди через KBTU\n🔒 Одноразовая · ⏳ 7 дней", "Стать президентом"),
    "kk": ("Клуб президентін күтеді", "👑 <b>{club} клубының президенті</b>\nСені KBTU App-та тағайындайды\n\n🔐 KBTU арқылы кір\n🔒 Бір реттік · ⏳ 7 күн", "Президент болу"),
    "en": ("A club awaits its President", "👑 <b>President of {club}</b>\nYou're being appointed in KBTU App\n\n🔐 Sign in with KBTU\n🔒 One use · ⏳ 7 days", "Become President"),
}
SHARE_GRANT = {  # Admin → Awards: an award link (logic.grant_link), from any admin
    "ru": ("Тебе награда", "🏅 <b>{award}</b>\nНаграда от KBTU App. Спасибо!\n\n⏳ До {until}", "🏅 Забрать награду"),
    "kk": ("Саған марапат", "🏅 <b>{award}</b>\nKBTU App-тан марапат. Рақмет!\n\n⏳ Мерзімі: {until}", "🏅 Марапатты алу"),
    "en": ("An award for you", "🏅 <b>{award}</b>\nAn award from KBTU App. Thank you!\n\n⏳ Until {until}", "🏅 Claim the award"),
}
SHARE_BADGE = {  # Admin → Awards: a one-person link for a badge's variant (logic.grant_link)
    "ru": ("Тебе знак", "🎖 <b>{award}</b>\nЗнак для тебя\n\n🔒 Одноразовая · ⏳ до {until}", "🏅 Получить"),
    "kk": ("Саған белгі", "🎖 <b>{award}</b>\nСаған арналған белгі\n\n🔒 Бір реттік · ⏳ Мерзімі: {until}", "🏅 Алу"),
    "en": ("A pin for you", "🎖 <b>{award}</b>\nA pin for you\n\n🔒 One use · ⏳ until {until}", "🏅 Get it"),
}
SHARE_BADGE_MANY = {  # Admin → Awards: a badge's link for many (logic.grant_link): forwarded from hand to hand
    "ru": ("Знак", "🎖 <b>{award}</b>\n👉 Забери и перешли тем, кому он положен\n\n⏳ До {until}", "🏅 Получить"),
    "kk": ("Белгі", "🎖 <b>{award}</b>\n👉 Өзіңе ал да, оны алуға тиіс адамдарға жібер\n\n⏳ Мерзімі: {until}", "🏅 Алу"),
    "en": ("A pin", "🎖 <b>{award}</b>\n👉 Get yours and pass it to those it's meant for\n\n⏳ Until {until}", "🏅 Get it"),
}
BADGE_TITLES = {  # a badge's variant by its badge and variant, as the app's Admin → Badges says it (web ach.<badge>.v.<code>)
    "ru": {"init26f": "Посвящение 2026 · Гость", "init26": "Посвящение 2026 · Волонтёр", "init26p": "Посвящение 2026 · Выступающий"},
    "kk": {"init26f": "Бағыштау 2026 · Қонақ", "init26": "Бағыштау 2026 · Волонтер", "init26p": "Бағыштау 2026 · Өнер көрсетуші"},
    "en": {"init26f": "Initiation 2026 · Guest", "init26": "Initiation 2026 · Volunteer", "init26p": "Initiation 2026 · Performer"},
}
SHARE_POST = {  # a live forum post (share_post): the template, then the post's opening words (already public in the channel)
    "ru": ("Пост в форуме KBTU", "💬 <b>Пост в форуме KBTU</b>{words}", "Открыть пост"),
    "kk": ("KBTU форумындағы пост", "💬 <b>KBTU форумындағы пост</b>{words}", "Постты ашу"),
    "en": ("Post on the KBTU forum", "💬 <b>Post on the KBTU forum</b>{words}", "Open the post"),
}
SHARE_ROUND = {  # a club's open recruitment round (casting.py)
    "ru": ("Набор в клуб", "📣 <b>{club}</b> набирает людей\n⚡ Заявка за минуту\n\n⏳ До {until}", "📝 Подать заявку"),
    "kk": ("Клубқа қабылдау", "📣 <b>{club}</b> адам қабылдайды\n⚡ Өтінім бір минутта\n\n⏳ Мерзімі: {until}", "📝 Өтінім беру"),
    "en": ("Club recruiting", "📣 <b>{club}</b> is recruiting\n⚡ Applying takes a minute\n\n⏳ Until {until}", "📝 Apply"),
}
SHARE_JOIN_MANY = {  # Studio → Team, the link for the whole team (logic.team_link): one card for the club's chat
    "ru": ("Вступай в команду", "🎉 <b>Команда {club}</b>\nОткрой и вступай в KBTU App\n\n⏳ До {until}", "Вступить в команду"),
    "kk": ("Командаға қосыл", "🎉 <b>{club} командасы</b>\nKBTU App-та аш та, қосыл\n\n⏳ Мерзімі: {until}", "Командаға қосылу"),
    "en": ("Join the team", "🎉 <b>The {club} team</b>\nOpen it to join in KBTU App\n\n⏳ Until {until}", "Join the team"),
}
SHARE_JOIN = {
    "ru": ("Вступай в клуб", "🎉 <b>{club}</b> зовёт тебя в команду\n\n🤝 Вступай в KBTU App", "Вступить в клуб"),
    "kk": ("Клубқа қосыл", "🎉 <b>{club}</b> сені командаға шақырады\n\n🤝 KBTU App-та қосыл", "Клубқа қосылу"),
    "en": ("Join the club", "🎉 <b>{club}</b> invites you to the team\n\n🤝 Join in KBTU App", "Join the club"),
}


# An achievement shared from its card: first person (the user sends it), its name and tier as the app names them
# (web i18n ach.<code>.name / ach.tier.N), how rare it is; the button opens the reader's own progress toward it.
SHARE_AWARD = {
    "ru": ("Моя награда в KBTU App", "🏅 <b>{name}</b>{tier}\nМоя новая награда в KBTU App\n\n💎 Есть у {p}% студентов. Получится так же?", "🏅 Посмотреть награду"),
    "kk": ("KBTU App-тағы марапатым", "🏅 <b>{name}</b>{tier}\nKBTU App-тағы жаңа марапатым\n\n💎 Студенттердің {p}%-ында бар. Сен де аласың ба?", "🏅 Марапатты көру"),
    "en": ("My award in KBTU App", "🏅 <b>{name}</b>{tier}\nMy new award in KBTU App\n\n💎 {p}% of students have it. Can you get one too?", "🏅 See the award"),
}
SHARE_SEND = {  # under a card the app made outside Telegram (bot_dm._share_start): Telegram's chat picker, then the same card there
    "ru": "📤 Отправить в чат",
    "kk": "📤 Чатқа жіберу",
    "en": "📤 Send to a chat",
}
ACH_NAMES = {
    "ru": {"activist": "Главный активист", "regular": "Абонемент", "streak": "Серия", "first_in": "Ранняя пташка", "soul": "Душа тусовки", "season": "Сезон", "first50": "Первые 500",
           "creator_laugh": "Стендапер", "creator_found": "Встреча века", "bugs": "Охотник за багами", "ideas": "Генератор идей", "coder": "Вайб-кодер", "dmp": "Явка обязательна", "team": "Гроза тимбилдинга", "referral": "Зазывала",
           "init26": "Волонтёр посвящения", "init26f": "Посвящение 2026", "init26p": "Выступающий на посвящении", "anthem": "Абсолютный слух", "sunday": "Воскресенье в КБТУ", "critic": "Диванный критик", "forum": "Голос форума", "supporter": "Топливо", "club_founder": "Основатель клуба"},
    "kk": {"activist": "Бас белсенді", "regular": "Абонемент", "streak": "Серия", "first_in": "Ерте тұрған", "soul": "Ортаның сәні", "season": "Маусым", "first50": "Алғашқы 500",
           "creator_laugh": "Стендапшы", "creator_found": "Ғасыр кездесуі", "bugs": "Баг аңшысы", "ideas": "Идея генераторы", "coder": "Вайб-кодер", "dmp": "Келу міндетті", "team": "Тимбилдинг шебері", "referral": "Шақырушы",
           "init26": "Бағыштау волонтері", "init26f": "Бағыштау 2026", "init26p": "Бағыштауда өнер көрсетуші", "anthem": "Абсолюттік есту", "sunday": "ҚБТУ-дағы жексенбі", "critic": "Диван сыншысы", "forum": "Форум дауысы", "supporter": "Отын", "club_founder": "Клуб негізін қалаушы"},
    "en": {"activist": "Chief activist", "regular": "Season ticket", "streak": "Streak", "first_in": "Early bird", "soul": "Life of the party", "season": "Season", "first50": "First 500",
           "creator_laugh": "Stand-up comic", "creator_found": "Meeting of the century", "bugs": "Bug hunter", "ideas": "Idea generator", "coder": "Vibe coder", "dmp": "Attendance required", "team": "Team-building terror", "referral": "Recruiter",
           "init26": "Initiation volunteer", "init26f": "Initiation 2026", "init26p": "Initiation performer", "anthem": "Perfect pitch", "sunday": "Sunday at KBTU", "critic": "Couch critic", "forum": "Voice of the Forum", "supporter": "Fuel", "club_founder": "Club founder"},
}
SCHED_LANG = {  # a schedule's languages in the bot's words ({language} and {languages} in sched_same, sched_added)
    "ru": {"ru": "русский", "kk": "казахский", "en": "английский"},
    "kk": {"ru": "орысша", "kk": "қазақша", "en": "ағылшынша"},
    "en": {"ru": "Russian", "kk": "Kazakh", "en": "English"},
}
SCHED_TERM = {  # a week whose page doesn't say its term: (the answer's last line, the button that takes the week for this term)
    "ru": {"fall": ("🍂 Записано как осенний семестр.", "🍂 Это осенний"), "spring": ("🌱 Записано как весенний семестр.", "🌱 Это весенний"),
           "summer": ("☀️ Записано как летний семестр.", "☀️ Это летний")},
    "kk": {"fall": ("🍂 Күзгі семестр ретінде сақталды.", "🍂 Бұл күзгі"), "spring": ("🌱 Көктемгі семестр ретінде сақталды.", "🌱 Бұл көктемгі"),
           "summer": ("☀️ Жазғы семестр ретінде сақталды.", "☀️ Бұл жазғы")},
    "en": {"fall": ("🍂 Saved as the autumn semester.", "🍂 This is the autumn one"), "spring": ("🌱 Saved as the spring semester.", "🌱 This is the spring one"),
           "summer": ("☀️ Saved as the summer semester.", "☀️ This is the summer one")},
}
LEGEND = {"ru": "Легенда", "kk": "Аңыз", "en": "Legend"}
ROMAN = ("I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX")


def tier_name(lang: str, level: int, tiers: int) -> str:
    """A level as the app names it (web lib/awards.ts tierLabel): Roman numerals, the last one of four or more is Legend."""
    return pick(LEGEND, lang) if level == tiers >= 4 else ROMAN[level - 1]
BAN = {"ru": " с баном", "kk": " (бұғаттаумен)", "en": " and ban them"}


# The page between the app and the phone's calendar (/cal/<token>, calpage.py): Apple's calendar gets the feed at once
# (the button for a dismissed prompt), the rest lead with Google and can copy the address for another app.
CAL_PAGE = {  # (title, text, subscribe: Apple's button, Google's, copy the address, copied); \u00a0 keeps a dash off the start of a line
    "ru": ("Календарь KBTU App", "Все события, на которые ты идёшь,\u00a0— в календаре телефона. Новые появятся сами.", "Подписаться",
           "Добавить в Google Календарь", "Скопировать ссылку", "Скопировано"),
    "kk": ("KBTU App күнтізбесі", "Баратын барлық іс-шараң\u00a0— телефон күнтізбесінде. Жаңалары өздігінен қосылады.", "Жазылу",
           "Google Күнтізбесіне қосу", "Сілтемені көшіру", "Көшірілді"),
    "en": ("KBTU App calendar", "Every event you're going to, in your phone's calendar. New ones show up on their own.", "Subscribe",
           "Add to Google Calendar", "Copy link", "Copied"),
}

# The assistant's offers and crisis card are fixed: a model cannot invent contacts or repeat the offer.
# Verified Dec 12, 2026: 150 (free, children/youth), 112 (emergencies):
# Rooms and roles: owner's campus correction, Dec 12; not emergency walk-in hours.
SUPPORT_ACK = {
    "ru": "Похоже, тебе сейчас тяжело. Я могу выслушать.",
    "kk": "Қазір саған қиын сияқты. Мен сені тыңдай аламын.",
    "en": "It sounds hard right now. I can listen.",
}
PSYCH_OFFER = {
    "ru": "Если захочешь, в КБТУ есть бесплатная конфиденциальная помощь: кабинет 149 — главный психолог Мелита, 155 — остальные психологи.",
    "kk": "Қаласаң, ҚБТУ-да тегін әрі құпия көмек бар: 149-кабинетте бас психолог Мелита, 155-те басқа психологтар.",
    "en": "If you'd like, KBTU offers free, confidential support: room 149 — chief psychologist Melita; room 155 — the other psychologists.",
}
PSYCH_BOOK = {
    "ru": "В профиле психологической службы — «Записаться к психологу».",
    "kk": "Психологиялық қызмет профилінде «Психологқа жазылу» батырмасы бар.",
    "en": 'Open the psychological service profile and tap "Book a psychologist".',
}
HELP_CARD = {
    "ru": "Мне жаль, что тебе так тяжело. Если сейчас есть опасность для жизни — звони 112; по возможности побудь рядом с тем, кому доверяешь.\n"
          "150 — бесплатный телефон доверия для детей и молодёжи в Казахстане.\n" + PSYCH_OFFER["ru"],
    "kk": "Саған осыншалық қиын болғанына өкінемін. Қазір өміріңе қауіп төнсе, 112-ге қоңырау шал; мүмкін болса, сенетін адамыңның жанында бол.\n"
          "150 — Қазақстандағы балалар мен жастарға арналған тегін сенім телефоны.\n" + PSYCH_OFFER["kk"],
    "en": "I'm sorry things feel so hard. If your life is in danger now, call 112; if you can, stay with someone you trust.\n"
          "150 — Kazakhstan's free helpline for children and young people.\n" + PSYCH_OFFER["en"],
}


def share_award(lang: str, code: str, level: int, tiers: int, rarity: float) -> tuple[str, str, str]:
    """(title, HTML text, button) for an achievement card; the tier only when the achievement has levels."""
    lang = lang if lang in SHARE_AWARD else "ru"
    title, text, button = SHARE_AWARD[lang]
    p = "<1" if 0 < rarity < 0.01 else str(round(rarity * 100))
    label = "IV" if code == "activist" and level == 4 else tier_name(lang, level, tiers)
    tier = f" · {label}" if tiers > 1 else ""
    return title, text.format(name=html.escape(ACH_NAMES[lang][code]), tier=tier, p=html.escape(p)), button


SHARE_RECAP = {  # the semester recap: an invitation to one's own, nothing of the sender's
    "ru": ("Итоги семестра", "🎓 Мой семестр посчитан. Интересно, что вышло у тебя?", "✨ Мои итоги"),
    "kk": ("Семестр қорытындысы", "🎓 Менің семестрім саналды. Сенікі қандай екен?", "✨ Менің қорытындым"),
    "en": ("Semester recap", "🎓 My semester is all counted up. What does yours look like?", "✨ My recap"),
}


SHARE_CHESS_TOURNAMENT = {
    "ru": ("Шахматный турнир", "♟️ Chess Larpers приглашает на шахматный турнир.", "Открыть турнир"),
    "kk": ("Шахмат турнирі", "♟️ Chess Larpers шахмат турниріне шақырады.", "Турнирді ашу"),
    "en": ("Chess tournament", "♟️ Chess Larpers invites you to a chess tournament.", "Open tournament"),
}


def share_invite(kind: str, lang: str, **fields: str) -> tuple[str, str, str]:
    """(title, HTML text, button) for my invite ('rf'), a club ('join') or a President ('pres') invite card."""
    title, text, button = {"cht": SHARE_CHESS_TOURNAMENT, "rf": SHARE_REFER, "join": SHARE_JOIN, "jm": SHARE_JOIN_MANY, "pres": SHARE_PRES, "rc": SHARE_ROUND, "gl": SHARE_GRANT, "gb": SHARE_BADGE, "gm": SHARE_BADGE_MANY}[kind][lang if lang in SHARE_REFER else "ru"]
    return title, text.format(**{k: html.escape(v) for k, v in fields.items()}), button


def share_post(lang: str, body: str) -> tuple[str, str, str, str]:
    """(title, HTML text, button, the opening words) for a forum post's card. Only for a post live in the public channel:
    its words are what the bot already published there (plain text), so quoting their start
    repeats public text; never a signature, so an anonymous post's card tells no one who wrote it."""
    title, text, button = SHARE_POST[lang if lang in SHARE_POST else "ru"]
    flat = " ".join(body.split())
    words = flat if len(flat) <= SHARE_POST_WORDS else flat[:SHARE_POST_WORDS].rsplit(" ", 1)[0] + "…"
    return title, text.format(words=f"\n\n{html.escape(words)}" if words else ""), button, words


SHARE_POST_WORDS = 160


def plain(text: str) -> str:
    """A card's HTML as plain words (only <b>-like tags and escapes): the same card, shared outside Telegram."""
    return html.unescape(re.sub(r"<[^>]*>", "", text))


def when(ts: int, lang: str) -> str:
    """'4 октября, 18:00' in Almaty time (UTC+5, as lib/time.ts)."""
    t = time.gmtime(ts + 5 * 3600)
    month = MONTHS[lang][t.tm_mon - 1]
    day = f"{month} {t.tm_mday}" if lang == "en" else f"{t.tm_mday} {month}"
    return f"{day}, {t.tm_hour:02d}:{t.tm_min:02d}"


def when_span(ts: int, end: int, lang: str) -> str:
    """'4 октября, 14:00–18:00': a walk-in window's start and end, Almaty time."""
    e = time.gmtime(end + 5 * 3600)
    return f"{when(ts, lang)}–{e.tm_hour:02d}:{e.tm_min:02d}"


# Secret Santa's terms under an invite (outbox_render.events._santa): budget and date, each only when set
SANTA_TERMS = {"ru": ("подарок до {budget}\u00a0₸", "вишлисты до {until}"), "kk": ("сыйлық: ең көбі {budget}\u00a0₸", "тілек тізімдерінің мерзімі: {until}"),
               "en": ("gift up to {budget}\u00a0₸", "wishlists until {until}")}


def santa_terms(lang: str, budget: int | None, until: int | None) -> str:
    """"\n📌 gift up to 5 000 ₸ · wishlists until December 11, 18:00", or a part of it, or nothing."""
    gift, by = pick(SANTA_TERMS, lang)
    parts = [*([gift.format(budget=f"{budget:,}".replace(",", "\u00a0"))] if budget else []), *([by.format(until=when(until, lang))] if until else [])]
    return "\n📌 " + " · ".join(parts) if parts else ""


ROOM = re.compile(r"(?i)^(?:аудитория|ауд\.?|auditorium|room|aud\.?)\s+(\S{1,6})$")


def event_org(e: dict, lang: str) -> str:
    """The hosts as a card prints them: each one's short name in the language (a school's МШЭ/ХЭМ/ISE) when it has one, else its name."""
    def one(o: dict) -> str:
        tr = (o.get("i18n") or {}).get(lang) or {}
        return tr.get("abbr") or o.get("abbr") or tr.get("name") or o["name"]
    return " × ".join(one(o) for o in (e["org"], e["coHost"]) if o)


def share_event(lang: str, title: str, starts_at: int, place: str, org: str = "", price: int | None = None, going: int = 0) -> tuple[str, str]:
    """(HTML caption, button text) for an event card, one fact a line: only the event's own public fields, each line only
    when its data exists; a room prints as its number alone."""
    ask, button, free, n_going, tba = SHARE_EVENT[lang]
    e = html.escape
    room = ROOM.match(place.strip())
    where = [f"📍 {e(room.group(1) if room else place)}"] if place and tba not in place.lower() else []
    cost = f"🎟 {price:,}".replace(",", "\u00a0") + "\u00a0₸" if price else f"🎟 {free}"
    caption = "\n".join([f"<b>{e(title)}</b>", *([e(org)] if org else []), f"📅 {when(starts_at, lang)}", *where, cost,
                         *([f"👥 {n_going.format(n=going)}"] if going >= 10 else []), ask])
    return caption, button
