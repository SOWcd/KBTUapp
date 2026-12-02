"""Texts the server writes itself: share cards now, bot messages next. Like the app's i18n, ru is
the source and kk/en follow it; a user's language comes from users.lang. Only server templates reach
Telegram: from the client we take ids, never text."""
from __future__ import annotations

import calendar
import csv
import html
import io
import json
import re
import time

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
    "kk": ("Дос бол", "👋 <b>{name}</b> сені досқа шақырады!\n\n👀 Кім қайда баратынын көр\n🎟 Барлық іс-шаралар мен клубтар", "🤝 Досқа қосу"),
    "en": ("Be my friend", "👋 <b>{name}</b> wants to be friends!\n\n👀 See who's going where\n🎟 All events and clubs", "🤝 Add friend"),
}
SHARE_PRES = {  # the admin's one-time President link: a new club's President opens it
    "ru": ("Клуб ждёт президента", "👑 <b>Президент клуба {club}</b>\nТебя назначают в KBTU App\n\n🔐 Войди через KBTU\n🔒 Одноразовая · ⏳ 7 дней", "Стать президентом"),
    "kk": ("Клуб президентін күтеді", "👑 <b>{club} клубының президенті</b>\nСені KBTU App-та тағайындайды\n\n🔐 KBTU арқылы кір\n🔒 Бір реттік · ⏳ 7 күн", "Президент болу"),
    "en": ("A club awaits its President", "👑 <b>President of {club}</b>\nYou're being appointed on KBTU App\n\n🔐 Sign in with KBTU\n🔒 One use · ⏳ 7 days", "Become President"),
}
SHARE_GRANT = {  # Admin → Awards: an award link (logic.grant_link), from any admin
    "ru": ("Тебе награда", "🏅 <b>{award}</b>\nНаграда от KBTU App. Спасибо!\n\n⏳ До {until}", "🏅 Забрать награду"),
    "kk": ("Саған марапат", "🏅 <b>{award}</b>\nKBTU App-тан марапат. Рақмет!\n\n⏳ {until} дейін", "🏅 Марапатты алу"),
    "en": ("An award for you", "🏅 <b>{award}</b>\nAn award from KBTU App. Thank you!\n\n⏳ Until {until}", "🏅 Claim the award"),
}
SHARE_BADGE = {  # Admin → Awards: a one-person link for a badge's variant (logic.grant_link)
    "ru": ("Тебе знак", "🎖 <b>{award}</b>\nЗнак для тебя\n\n🔒 Одноразовая · ⏳ до {until}", "🏅 Получить"),
    "kk": ("Саған белгі", "🎖 <b>{award}</b>\nСаған арналған белгі\n\n🔒 Бір реттік · ⏳ {until} дейін", "🏅 Алу"),
    "en": ("A pin for you", "🎖 <b>{award}</b>\nA pin for you\n\n🔒 One use · ⏳ until {until}", "🏅 Get it"),
}
SHARE_BADGE_MANY = {  # Admin → Awards: a badge's link for many (logic.grant_link): forwarded from hand to hand
    "ru": ("Знак", "🎖 <b>{award}</b>\n👉 Забери и перешли тем, кому он положен\n\n⏳ До {until}", "🏅 Получить"),
    "kk": ("Белгі", "🎖 <b>{award}</b>\n👉 Өзіңе ал да, оны алуға тиіс адамдарға жібер\n\n⏳ {until} дейін", "🏅 Алу"),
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
    "kk": ("Клубқа қабылдау", "📣 <b>{club}</b> адам қабылдайды\n⚡ Өтінім бір минутта\n\n⏳ {until} дейін", "📝 Өтінім беру"),
    "en": ("Club recruiting", "📣 <b>{club}</b> is recruiting\n⚡ Applying takes a minute\n\n⏳ Until {until}", "📝 Apply"),
}
SHARE_JOIN_MANY = {  # Studio → Team, the link for the whole team (logic.team_link): one card for the club's chat
    "ru": ("Вступай в команду", "🎉 <b>Команда {club}</b>\nОткрой и вступай в KBTU App\n\n⏳ До {until}", "Вступить в команду"),
    "kk": ("Командаға қосыл", "🎉 <b>{club} командасы</b>\nKBTU App-та аш та, қосыл\n\n⏳ {until} дейін", "Командаға қосылу"),
    "en": ("Join the team", "🎉 <b>The {club} team</b>\nOpen it to join on KBTU App\n\n⏳ Until {until}", "Join the team"),
}
SHARE_JOIN = {
    "ru": ("Вступай в клуб", "🎉 <b>{club}</b> зовёт тебя в команду\n\n🤝 Вступай в KBTU App", "Вступить в клуб"),
    "kk": ("Клубқа қосыл", "🎉 <b>{club}</b> сені командаға шақырады\n\n🤝 KBTU App-та қосыл", "Клубқа қосылу"),
    "en": ("Join the club", "🎉 <b>{club}</b> invites you to the team\n\n🤝 Join on KBTU App", "Join the club"),
}


# An achievement shared from its card: first person (the user sends it), its name and tier as the app names them
# (web i18n ach.<code>.name / ach.tier.N), how rare it is; the button opens the reader's own progress toward it.
SHARE_AWARD = {
    "ru": ("Моя награда в KBTU App", "🏅 <b>{name}</b>{tier}\nМоя новая награда в KBTU App\n\n💎 Есть у {p}% студентов. Получится так же?", "🏅 Посмотреть награду"),
    "kk": ("KBTU App-тағы марапатым", "🏅 <b>{name}</b>{tier}\nKBTU App-тағы жаңа марапатым\n\n💎 Студенттердің {p}%-ында бар. Сен де аласың ба?", "🏅 Марапатты көру"),
    "en": ("My award on KBTU App", "🏅 <b>{name}</b>{tier}\nMy new award on KBTU App\n\n💎 {p}% of students have it. Can you get one too?", "🏅 See the award"),
}
SHARE_SEND = {  # under a card the app made outside Telegram (bot_dm._share_start): Telegram's chat picker, then the same card there
    "ru": "📤 Отправить в чат",
    "kk": "📤 Чатқа жіберу",
    "en": "📤 Send to a chat",
}
ACH_NAMES = {
    "ru": {"activist": "Главный активист", "regular": "Абонемент", "streak": "Серия", "first_in": "Ранняя пташка", "soul": "Душа тусовки", "season": "Сезон", "first50": "Первые 500",
           "creator_laugh": "Стендапер", "creator_found": "Встреча века", "bugs": "Охотник за багами", "ideas": "Генератор идей", "coder": "Вайб-кодер", "dmp": "Явка обязательна", "team": "Гроза тимбилдинга", "referral": "Зазывала",
           "init26": "Волонтёр посвящения", "init26f": "Посвящение 2026", "init26p": "Выступающий на посвящении", "anthem": "Абсолютный слух", "critic": "Диванный критик", "supporter": "Топливо", "honor": "Почётная медаль", "club_founder": "Основатель клуба"},
    "kk": {"activist": "Бас белсенді", "regular": "Абонемент", "streak": "Серия", "first_in": "Ерте тұрған", "soul": "Ортаның сәні", "season": "Маусым", "first50": "Алғашқы 500",
           "creator_laugh": "Стендапшы", "creator_found": "Ғасыр кездесуі", "bugs": "Баг аңшысы", "ideas": "Идея генераторы", "coder": "Вайб-кодер", "dmp": "Келу міндетті", "team": "Тимбилдинг шебері", "referral": "Шақырушы",
           "init26": "Бағыштау волонтері", "init26f": "Бағыштау 2026", "init26p": "Бағыштауда өнер көрсетуші", "anthem": "Абсолюттік есту", "critic": "Диван сыншысы", "supporter": "Отын", "honor": "Құрмет медалі", "club_founder": "Клуб негізін қалаушы"},
    "en": {"activist": "Chief activist", "regular": "Season ticket", "streak": "Streak", "first_in": "Early bird", "soul": "Life of the party", "season": "Season", "first50": "First 500",
           "creator_laugh": "Stand-up comic", "creator_found": "Meeting of the century", "bugs": "Bug hunter", "ideas": "Idea generator", "coder": "Vibe coder", "dmp": "Attendance required", "team": "Teambuilding thunder", "referral": "Recruiter",
           "init26": "Initiation volunteer", "init26f": "Initiation 2026", "init26p": "Initiation performer", "anthem": "Perfect pitch", "critic": "Couch critic", "supporter": "Fuel", "honor": "Honor medal", "club_founder": "Club founder"},
}
SCHED_LANG = {  # a schedule's languages in the bot's words ({language} and {languages} in sched_same, sched_added)
    "ru": {"ru": "русский", "kk": "казахский", "en": "английский"},
    "kk": {"ru": "орысша", "kk": "қазақша", "en": "ағылшынша"},
    "en": {"ru": "Russian", "kk": "Kazakh", "en": "English"},
}
LEGEND = {"ru": "Легенда", "kk": "Аңыз", "en": "Legend"}
ROMAN = ("I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX")


def tier_name(lang: str, level: int, tiers: int) -> str:
    """A level as the app names it (web lib/awards.ts tierLabel): Roman numerals, the last one of four or more is Legend."""
    return pick(LEGEND, lang) if level == tiers >= 4 else ROMAN[level - 1]
BAN = {"ru": " с баном", "kk": " (бан)", "en": " and ban them"}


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

# The assistant's help card (logic/assistant.py): shown under the answer when the model (or, with no model, the keyword
# backstop) sees a student in distress. A fixed template, never model-written, so a model's mistake can't drop the
# numbers. Put the 24-hour service first and avoid diagnoses or promises of contact.
HELP_CARD = {
    "ru": "Похоже, тебе сейчас очень тяжело. Мне жаль, что так.\nЯ всего лишь бот, но есть люди, которые выслушают прямо сейчас — бесплатно и анонимно:\n"
          "1303 — психологическая помощь в Алматы, круглосуточно\n150 — телефон доверия для молодёжи, можно и написать в чат\n"
          "Если ты в опасности прямо сейчас — звони 112.\nИ если можешь, напиши тому, кому доверяешь.",
    "kk": "Қазір саған өте ауыр сияқты. Осылай болғанына өкінемін.\nМен жай ғана ботпын, бірақ сені дәл қазір тыңдайтын адамдар бар — тегін және анонимді:\n"
          "1303 — Алматыдағы психологиялық көмек, тәулік бойы\n150 — жастарға арналған сенім телефоны, чатқа да жазуға болады\n"
          "Дәл қазір қауіп төніп тұрса — 112-ге қоңырау шал.\nМүмкін болса, өзің сенетін адамға жаз.",
    "en": "It sounds like things are really hard right now. I'm sorry it's like this.\nI'm only a bot, but there are people who will listen right now — free and anonymous:\n"
          "1303 — psychological help in Almaty, around the clock\n150 — the helpline for young people; you can write to their chat too\n"
          "If you're in danger right now, call 112.\nAnd if you can, message someone you trust.",
}


def share_award(lang: str, code: str, level: int, tiers: int, rarity: float) -> tuple[str, str, str]:
    """(title, HTML text, button) for an achievement card; the tier only when the achievement has levels."""
    lang = lang if lang in SHARE_AWARD else "ru"
    title, text, button = SHARE_AWARD[lang]
    p = "<1" if 0 < rarity < 0.01 else str(round(rarity * 100))
    label = "IV" if code == "activist" and level == 4 else tier_name(lang, level, tiers)
    tier = f" · {label}" if tiers > 1 else ""
    return title, text.format(name=html.escape(ACH_NAMES[lang][code]), tier=tier, p=html.escape(p)), button


def share_invite(kind: str, lang: str, **fields: str) -> tuple[str, str, str]:
    """(title, HTML text, button) for my invite ('rf'), a club ('join') or a President ('pres') invite card."""
    title, text, button = {"rf": SHARE_REFER, "join": SHARE_JOIN, "jm": SHARE_JOIN_MANY, "pres": SHARE_PRES, "rc": SHARE_ROUND, "gl": SHARE_GRANT, "gb": SHARE_BADGE, "gm": SHARE_BADGE_MANY}[kind][lang if lang in SHARE_REFER else "ru"]
    return title, text.format(**{k: html.escape(v) for k, v in fields.items()}), button


def share_post(lang: str, body: str) -> tuple[str, str, str, str]:
    """(title, HTML text, button, the opening words) for a forum post's card. Only for a post live in the public channel:
    its words are what the bot already published there (plain text, no links or mentions), so quoting their start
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


# Secret Santa's terms under an invite (outbox._santa): the budget a number, the date the server's; each only when set
SANTA_TERMS = {"ru": ("подарок до {budget}\u00a0₸", "вишлисты до {until}"), "kk": ("сыйлық {budget}\u00a0₸ дейін", "тілек тізімдері {until} дейін"),
               "en": ("gift up to {budget}\u00a0₸", "wishlists until {until}")}


def santa_terms(lang: str, budget: int | None, until: int | None) -> str:
    """"\n📌 gift up to 5 000 ₸ · wishlists until December 11, 18:00", or a part of it, or nothing."""
    gift, by = pick(SANTA_TERMS, lang)
    parts = [*([gift.format(budget=f"{budget:,}".replace(",", "\u00a0"))] if budget else []), *([by.format(until=when(until, lang))] if until else [])]
    return "\n📌 " + " · ".join(parts) if parts else ""


def share_event(lang: str, title: str, starts_at: int, place: str, org: str = "", price: int | None = None, going: int = 0) -> tuple[str, str]:
    """(HTML caption, button text) for an event card: only the event's own public fields, each line only when its data exists."""
    ask, button, free, n_going, tba = SHARE_EVENT[lang]
    e = html.escape
    when_where = " · ".join([f"📅 {when(starts_at, lang)}", *([f"📍 {e(place)}"] if place and tba not in place.lower() else [])])
    cost = " · ".join([f"🎟 {price:,}".replace(",", "\u00a0") + "\u00a0₸" if price else f"🎟 {free}", *([n_going.format(n=going)] if going >= 10 else [])])
    caption = "\n".join([f"<b>{e(title)}</b>", *([e(org)] if org else []), when_where, cost, ask])
    return caption, button


# Bot messages: kind → (HTML text, button or None). Fields: title, when, place, org, room.
BOT = {
    "ru": {
        "paysupport": ("💬 <b>Поддержка по платежам</b>\nЗвёзды — добровольная поддержка приложения, взамен ничего не выдаётся.\nЕсли заплатил по ошибке и хочешь вернуть их, напиши в поддержку: @Sowers. Приложи чек Telegram и свой Telegram ID: <code>{tg_id}</code>", None),
        "exit": ("🚪 <b>Ищешь выход?</b>\nНажми кнопку, введи номер ближайшей аудитории — приложение доведёт до открытого выхода.", "🚪 Найти выход"),
        "welcome": ("👋 Это <b>KBTU App</b>: мероприятия и клубы, твоё расписание и карта корпуса.\nВсё внутри приложения — открывай 👇", "🚀 Открыть KBTU App"),
        "web_login": ("🔐 Вход на {domain}\nПодтверди, только если ты сам начал вход в своём браузере. Не подтверждай чужие ссылки.", "✅ Подтвердить вход"),
        "web_login_done": ("✅ Вход подтверждён. Вернись в свой браузер.", None),
        "web_login_gone": ("⏳ Ссылка уже не работает. Начни вход заново в браузере.", None),
        "share_gone": ("⏳ Эта ссылка уже не работает.\nНажми «Поделиться» в приложении ещё раз 👇", "🚀 Открыть KBTU App"),
        "remind_2h": ("⏰ Через 2 часа — <b>{title}</b>\n📍 {place}\nБилет уже в приложении.", "🎟 Открыть билет"),
        # admissions (logic/ako.py): to an applicant, formal; the button is the org's Teams link
        "ako_linked": ("🔔 Готово! Напомню о собеседовании за сутки и за час.", None),
        "ako_gone": ("⏳ Эта ссылка уже не работает.\nОткройте страницу заявки и нажмите «Напомнить в Telegram» ещё раз.", None),
        "ako_d1": ("⏰ Собеседование через сутки — <b>{program}</b>\n📅 {when}", "💻 Войти в Teams"),
        "ako_h1": ("⏰ Собеседование через час — <b>{program}</b>\n📅 {when}", "💻 Войти в Teams"),
        "remind_2h_team": ("⏰ Через 2 часа — <b>{title}</b>\n📍 {place}", "Открыть событие"),
        "group_on": ("👋 Я на месте. Этот чат подключён к KBTU App, заявки на вход проверяю сам.", "Открыть KBTU App"),
        "all_none": ("👀 Пока некого звать: я никого здесь не знаю. Запомню тех, кто напишет.", ""),
        "all_soon": ("⏳ Всех только что звали. Попробуй через несколько минут.", ""),
        "all_app": ("📲 Звать всех могут те, кто зарегистрирован в KBTU App.", ""),
        "group_off": ("👋 Привет! Этот чат пока не подключён. Админ чата делает меня админом, а потом в приложении открывает Студия → Чаты → «Привязать группу».", "Открыть KBTU App"),
        "meet_call": ("⏰ Через час — <b>{title}</b>\n📍 {place}\nЕсли в это время нет занятий, явка обязательна.", "Открыть событие"),
        "door_open": ("🚪 Вход на <b>{title}</b> открыт — приходите\n📍 {place}", "🎟 Открыть билет"),
        "door_open_team": ("🚪 Вход на <b>{title}</b> открыт — приходите\n📍 {place}", "Открыть событие"),
        "end_ask": ("🏁 <b>{title}</b>\nМероприятие уже закончилось?", None),
        "end_ask_buttons": ("✅ Да", "⏳ Ещё идёт"),
        "end_thanks": ("🙏 Спасибо!", None),
        "seat_free_team": ("🎉 Освободилось место — ты идёшь на <b>{title}</b>!\n🗓 {when} · {place}", "Открыть событие"),
        "event_changed": ("✏️ Изменения: <b>{title}</b>\n🗓 {when} · {place}", "Посмотреть"),
        "event_cancelled": ("😔 <b>{title}</b> ({when}) отменили. В афише есть и другие события.", "Открыть афишу"),
        "new_event": ("✨ {org}: <b>{title}</b>\n🗓 {when} · {place}", "🎟 Подробнее"),
        "going_ok": ("✅ Ты записан на <b>{title}</b>\n🗓 {when} · {place}\nБилет уже в приложении.", "🎟 Открыть билет"),
        "going_ok_team": ("✅ Ты записан на <b>{title}</b>\n🗓 {when} · {place}", "Открыть событие"),
        "seat_free": ("🎉 Освободилось место — ты идёшь на <b>{title}</b>!\n🗓 {when} · {place}", "🎟 Мой билет"),
        "seat_hold": ("🎉 Освободилось место на <b>{title}</b>!\n🗓 {when} · {place}\nОплати и загрузи чек за 30 минут, иначе место уйдёт следующему.", "💳 Оплатить"),
        "receipt_rejected": ("😔 Организаторы <b>{title}</b> ({org}) отклонили твой чек, билет больше не действует. Если это ошибка, напиши им.", "Открыть событие"),
        "receipt_rejected_why": ("😔 Организаторы <b>{title}</b> ({org}) отклонили твой чек: {why}. Билет больше не действует. Если запись ещё открыта, можно записаться снова и прикрепить новый чек. Если это ошибка, напиши им.", "Открыть событие"),
        "org_ask": ("✉️ Организатор <b>{title}</b> ({org}) просит написать ему по твоему билету.", "✍️ Написать организатору"),
        "seat_removed": ("😔 Организаторы <b>{title}</b> ({org}) убрали тебя из списка участников. Если ты платил(а), по возврату напиши им. Пока запись открыта, можно записаться снова.", "Открыть событие"),
        "receipt_ok": ("🎟 Чек принят — ты идёшь на <b>{title}</b>!\nБилет уже в приложении.", "🎟 Открыть билет"),
        "receipt_ok_team": ("🎟 Чек принят — ты идёшь на <b>{title}</b>!\nДальше команда: создай свою, вступи по ссылке друга или жди — приложение подберёт.", "Открыть событие"),
        "casting_open": ("📣 <b>{org}</b> проводит кастинг: {when}. Без записи, просто приходи.", "Открыть"),
        "club_hidden": ("👥 <b>{org}</b> пока не виден в списке клубов: нужно {need} участников, сейчас {n}. Позови своих, и клуб появится сам.", "Открыть"),
        "round_open": ("📣 <b>{org}</b> набирает людей! Заявка — минута: всё, что клуб знает о тебе, уже заполнено. Набор до {until}.", "📝 Подать заявку"),
        "round_interview": ("🎤 Ты прошёл первый этап набора в <b>{org}</b>! Выбери время собеседования.", "🗓 Выбрать время"),
        "round_iv_nudge": ("⏰ <b>{org}</b> ждёт: ты ещё не выбрал время собеседования.", "🗓 Выбрать время"),
        "round_iv_remind": ("🎤 Собеседование в <b>{org}</b>: {when}\n📍 {place}", "Открыть"),
        "round_place": ("📍 <b>{org}</b>: место собеседования изменилось\n🗓 {when}\n📍 {place}", "Открыть"),
        "round_call": ("🙋 <b>{org}</b> ждёт тебя на собеседование, приходи\n🗓 {when}\n📍 {place}", "Открыть"),
        "round_yes": ("🎉 Тебя приняли в <b>{org}</b>! Добро пожаловать в команду.", "Открыть клуб"),
        "round_yes_dept": ("🎉 Тебя приняли в <b>{org}</b>, твой департамент — <b>{dept}</b>! Добро пожаловать в команду.", "Открыть клуб"),
        "round_yes_group": ("🎉 Тебя приняли в <b>{org}</b>! Добро пожаловать в команду. Ссылка на группу клуба ждёт в приложении.", "Вступить в группу"),
        "round_yes_dept_group": ("🎉 Тебя приняли в <b>{org}</b>, твой департамент — <b>{dept}</b>! Добро пожаловать в команду. Ссылка на группу клуба ждёт в приложении.", "Вступить в группу"),
        "round_no": ("💙 Спасибо, что подал заявку в <b>{org}</b>. В этот раз не получилось — попробуй в следующем наборе. Другие клубы набирают прямо сейчас.", "Клубы"),
        "round_no_why": ("💙 Спасибо, что подал заявку в <b>{org}</b>. В этот раз не получилось — попробуй в следующем наборе. Клуб оставил тебе пару слов — они в приложении.", "Открыть"),
        "usage_week": ("📊 Статистика за {days} дн.\nАктивных: {active}\nЗа день / неделю / месяц: {dau} / {wau} / {mau}\n\nВозвращаемость (за 30 дн.):\n{retention}\n\nДней с приложением за 30 дн., доля людей:\n{spread}\n\nДлина сессии:\n{sessions}\n\nВремя в день:\n{day_times}\n\nИз активных пользовались:\n{uses}\n\nЧаще всего:\n{top}\n\nРеже всего:\n{bottom}\n\nДействия:\n{actions}\n\nОткуда приходят:\n{sources}\n\nОшибки по экранам:\n{errors}\n\nГлавная карточка Афиши, нажали/показали:\n{hero}\n\nОткрытие, с (p50 / p75, запусков):\n{opens}\n\nТест на Android, по шагам:\n{android}", None),
        "memo_ready": ("📝 Служебка в ДМП на следующую неделю готова: «{org}», событий: {n}. ДМП принимает её сегодня до 18:00 — проверь и отправь с почты КБТУ.", "📝 Открыть служебку"),
        "saved_tomorrow": ("🔖 Ты сохранял — это уже завтра:\n{list}\nЕщё есть места, если надумаешь.", "🎟 Посмотреть"),
        "place_tba": ("📍 У события ещё нет места:\n{list}\nКогда ДМП даст аудиторию, впиши её в событие — участники увидят её в напоминании.", "Открыть событие"),
        "receipt_check": ("🎟 Билет на <b>{title}</b> уже твой.\n⚠️ Но чек не похож на оплату этого события: {why}. Если ошибся файлом, замени чек в билете — организатор увидит новый.", "🎟 Открыть билет"),
        "receipt_which": ("🧾 За какое событие этот чек?", None),
        "receipt_none": ("🧾 Не нашёл, за что этот чек. Сначала нажми «Иду» на платном событии в приложении, потом пришли чек сюда.\n\n📅 Если это расписание: скриншот или PDF не подойдёт — сохрани страницу «Расписание» с портала (iPhone: «Веб-архив», Android: «Скачать страницу») и пришли тот файл.", "🚀 Открыть KBTU App"),
        "receipt_late": ("⌛ Бронь на <b>{title}</b> истекла, и чек не к чему привязать. Если места остались, нажми «Иду» ещё раз и пришли чек снова. Если мест нет, напиши организаторам о возврате.", "Открыть событие"),
        "receipt_not": ("😕 Это не чек Kaspi. Пришли сам чек: Kaspi → платёж → «Поделиться» → Telegram, или его скриншот.\n\n📅 Если это расписание: скриншот или PDF не подойдёт — сохрани страницу «Расписание» с портала (iPhone: «Веб-архив», Android: «Скачать страницу») и пришли тот файл.", None),
        "receipt_wait": ("⏳ Слишком много попыток отправить чек. Попробуй через 10 минут.", None),
        "receipt_bad": ("😕 Не получилось открыть файл. Пришли чек из Kaspi («Поделиться» → Telegram) или его скриншот.", None),
        "receipt_signin": ("🧾 Чтобы чек засчитался, сначала войди в KBTU App со своим аккаунтом КБТУ.", "🚀 Открыть KBTU App"),
        "join_request": ("🙋 Новая заявка в <b>{org}</b>: {name}", "Открыть заявки"),
        "roster_claim": ("📋 {name} просит подтвердить запись в списке клуба <b>{org}</b>. Это тот же человек?", "Открыть"),
        "join_yes": ("🎉 Тебя приняли в <b>{org}</b>! Добро пожаловать в команду.", "Открыть клуб"),
        "join_no": ("💙 <b>{org}</b> пока не может тебя принять. Загляни в другие клубы — их много.", None),
        "team_ask": ("🙋 {name} из команды просит разрешения прийти гостем на <b>{title}</b>", "Ответить"),
        "team_ask_yes": ("✅ Разрешили — можно записаться на <b>{title}</b>\n🗓 {when} · {place}", "Записаться"),
        "donation_confirmed": ('💙 Поддержка подтверждена. Спасибо! Медаль SPONSOR — в приложении.', 'Открыть поддержку'),
        "donation_rejected": ('🧾 Чек поддержки отклонён. Проверь его и при необходимости прикрепи другой.', 'Открыть поддержку'),
        "credit_ask": ("💡 Твоя идея, находка или код уже в KBTU App.\nПоказать твоё имя на экране «Люди приложения»? Решаешь ты.", "Ответить"),
        "santa_news": ("🎅 Тайный Санта уже в KBTU App\n🎁 Запусти для <b>{org}</b> одной кнопкой", "🎄 Запустить"),
        "app_home": ("📱 <b>KBTU App почти как отдельное приложение!</b>", "🎬 Смотреть"),
        "acoustic": ("🎸 <b>Acoustic Evening</b>: живая музыка в баре «Танцы»\n📅 26 ноября, 19:30 · 18+\n🔥 <b>Только сегодня с 20:00 до 22:00 билеты на 1000 ₸ дешевле</b>\nВ 22:00 скидка сгорит, успей забрать свой 👇", "🎟 Забрать билет со скидкой"),
        "android_test": ("🤖 <b>KBTU App выходит в Google Play!</b>\nНужны тестировщики с Android: поставь приложение раньше всех и помоги с запуском 👇", "📲 Стать тестировщиком"),
        "android_welcome": ("🎉 <b>Спасибо за установку KBTU App из Google Play!</b>\n🤖 Ты помогаешь приложению выйти в Play для всех 💙", "🚀 Открыть"),
        "vote_1": ("👍 Интересно", None), "vote_0": ("🔕 Не присылать", None),
        "santa_drawn": ("🎅 Жеребьёвка прошла: <b>{title}</b>\n🎁 Узнай, кому даришь", "🎁 Узнать"),
        "santa_open": ("🎅 <b>{org}</b> играет в Тайного Санту\n🎁 Напиши вишлист, и ты в игре{terms}", "🎄 Играть"),
        "santa_soon": ("⏳ Тайный Санта <b>{org}</b>: вишлисты до {until}\n🎁 Напиши свой, и ты в игре{terms}", "🎄 Играть"),
        "santa_nudge": ("🎅 <b>{org}</b> ждёт твой вишлист для Тайного Санты\n🎁 Напиши его, и ты в игре{terms}", "🎄 Играть"),
        "santa_few": ("🎅 Вишлисты на <b>{title}</b> закрылись, а в игре только {n}\n⏳ Нужно хотя бы трое: продли срок, и жеребьёвка пройдёт сама", "Открыть"),
        "santa_eve": ("🎄 Завтра дарим подарки: <b>{title}</b>\n🗓 {when}{where}", "🎁 Кому я дарю"),
        "santa_changed": ("🎅 <b>{title}</b>: тот, кому ты даришь, сменился\n🎁 Узнай, кому даришь теперь", "🎁 Узнать"),
        "santa_wish": ("🎅 <b>{title}</b>: вишлист того, кому ты даришь, обновился\n🎁 Посмотри, что там теперь", "🎁 Посмотреть"),
        "santa_msg": ("🎅 <b>{title}</b>: тебе написал твой Тайный Санта\n💬 Прочитай и ответь в игре", "💬 Открыть"),
        "santa_reply": ("🎅 <b>{title}</b>: тебе написал тот, кому ты даришь\n💬 Прочитай и ответь в игре", "💬 Открыть"),
        "santa_two": ("🎅 <b>{title}</b>: в игре остались двое\n🎁 Вы дарите друг другу", "🎁 Открыть"),
        "santa_alone": ("🎅 <b>{title}</b>: в игре никого не осталось, кроме тебя\n🎁 Для тебя игра закончилась, напиши организатору", "Открыть"),
        "santa_wait": ("🎅 Вишлисты на <b>{title}</b> закрыты, а жеребьёвки не было\n⏳ Проведи её сам или продли срок: тогда она пройдёт сама", "Открыть"),
        "santa_late": ("🎅 Настал день подарков <b>{title}</b>, а жеребьёвки не было\n⏳ Проведи её в игре, если все на месте", "Открыть"),
        "team_ask_no": ("💙 На <b>{title}</b> тебя пока не отпустили гостем — ты в команде.", "Открыть событие"),
        "friend_request": ("🙋 <b>{name}</b> хочет добавить тебя в друзья в KBTU App", "Ответить"),
        "crew_added": ("🎫 <b>{org}</b> зовёт тебя помочь на входе: <b>{title}</b>\n🗓 {when} · {place}\nСканер — в карточке события.", "Открыть"),
        "volunteer_yes": ("🙌 Ты волонтёр на <b>{title}</b> ({org})!\n🗓 {when} · {place}\nОрганизаторы напишут, что делать.", "Открыть"),
        "volunteer_no": ("🙏 На <b>{title}</b> ({org}) волонтёров уже хватает. Спасибо, что откликнулся! Приходи гостем.", "Открыть"),
        "team_placed": ("🤝 У тебя есть команда на <b>{title}</b>\n🗓 {when} · {place}\nПосмотри, кто в ней.", "Моя команда"),
        "team_removed": ("💙 Капитан убрал тебя из команды на <b>{title}</b>. Ты по-прежнему записан(а): создай команду или жди, приложение найдёт тебе другую.", "Открыть событие"),
        "team_missed": ("💙 Билет на <b>{title}</b> твой, но в команде по ссылке мест уже нет: она заполнилась или распалась. Создай свою команду или жди, приложение подберёт тебе другую.", "Открыть событие"),
        "team_left": ("💙 Из твоей команды на <b>{title}</b> вышел игрок. Позови нового по своей ссылке.", "Открыть событие"),
        "team_consent": ("🤝 Чтобы попасть в команду на <b>{title}</b>, согласись на участие в командах.\nЭто одно нажатие в приложении.", "Открыть"),
        "leaders_invite": ("📣 {org} приглашает руководителей клубов: <b>{title}</b>\n🗓 {when} · {place}\nОтветь в приложении: будешь или нет.", "Ответить"),
        "cohost_invite": ("🤝 Клуб <b>{host}</b> зовёт <b>{org}</b> провести событие вместе. Подробности и ответ — в Студии.", "Открыть Студию"),
        "cohost_changed": ("✏️ <b>{host}</b> изменил событие, которое вы проводите вместе.", "Открыть"),
        "cohost_yes": ("🤝 <b>{org}</b> проводит <b>{title}</b> вместе с <b>{host}</b>. Теперь событие видно на страницах обоих клубов.", "Открыть"),
        "cohost_no": ("🙏 <b>{org}</b> не сможет провести <b>{title}</b> вместе с <b>{host}</b>.", "Открыть"),
        "cohost_removed": ("✂️ <b>{host}</b> проводит <b>{title}</b> без <b>{org}</b>.", "Открыть"),
        "cohost_left": ("✂️ <b>{org}</b> больше не проводит <b>{title}</b> вместе с <b>{host}</b>.", "Открыть"),
        "meeting_invite": ("📌 {org}: обязательная встреча <b>{title}</b>\n🗓 {when} · {place}\nОтветь в приложении: будешь или нет (если нет, напиши почему).", "Ответить"),
        "friend_invite": ("🎟 <b>{name}</b> зовёт тебя на <b>{title}</b>\n🗓 {when} · {place}", "Посмотреть"),
        "friend_new": ("🤝 Вы с <b>{name}</b> теперь друзья — видно, кто куда идёт", "Открыть"),
        "broadcast": ("📣 {org}: <b>{title}</b>", "Читать"),
        "important": ("❗️ {org}: <b>{title}</b>", "Читать"),
        "event_update": ("📣 Обновление по <b>{title}</b> от {org}", "Открыть"),
        "rate": ("💬 Как прошло <b>{title}</b>? Оцени в одно касание — клуб увидит только среднюю оценку.", "Оценить"),
        "anon_feedback": ("📝 Новый анонимный отзыв о приложении", "Открыть отзывы"),
        "helper_offer": ("🤝 Кто-то хочет помочь приложению", "Открыть"),
        "ai_pace": ("⚠️ <b>{name}</b>: в таком темпе к сбросу будет {pct}%. Начать до {by}", "Открыть"),
        "ai_act": ("⏰ <b>{name}</b>: пора начинать, запаса меньше суток. В таком темпе к сбросу будет {pct}%", "Открыть"),
        "ai_late": ("🚨 <b>{name}</b>: к сбросу уже не успеть, будет около {pct}%", "Открыть"),
        "research_launch": ("📊 В KBTU App появились исследования: пройди первый опрос и предложи свой", "Исследования"),
        "club_application": ("🆕 Заявка на новый клуб: <b>{name}</b>", "Открыть заявки"),
        "club_path": ("✅ <b>{name}</b> на вершине и просит официальный статус", "Открыть заявки"),
        "event_reported": ("🚨 На событие пожаловались 3 человека. Открой и реши: оставить его или снять.", "Открыть жалобы"),
        "santa_reported": ("🚨 Жалоба на переписку в Тайном Санте. Открой и разберись.", "Открыть жалобы"),
        "club_top": ("🏔 <b>{name}</b> достиг вершины: пора сделать ему ланьярд", "Открыть клуб"),
        "club_yes": ("🎉 Клуб <b>{name}</b> открыт, ты его президент! Зови команду и публикуй первое событие.", "Открыть клуб"),
        "club_emoji": ("✏️ В названиях клубов больше нельзя использовать эмодзи, поэтому мы убрали их из названия: теперь это <b>{name}</b>. Извини за неудобство! Эмодзи клуба можно выбрать в его оформлении.", "Открыть клуб"),
        "club_handover": ("👑 Ты теперь президент <b>{name}</b>: прежний президент удалил аккаунт.", "Открыть клуб"),
        "club_official": ("✅ <b>{name}</b> теперь официальный клуб. Поздравляем команду!", "Открыть клуб"),
        "club_unofficial": ("ℹ️ <b>{name}</b> снова студенческая инициатива: отметку официального клуба сняли. События и команда остаются; платные события, канал событий и сообщение подписчикам о каждом событии — с отметкой.", "Открыть клуб"),
        "club_no": ("📝 Заявку на клуб <b>{name}</b> пока не одобрили. Причина — в приложении.", "Посмотреть"),
        "achievement": ("🏅 Новая награда: <b>{name}</b>{tier}", "Посмотреть"),
        "photo_report": ("📸 Фото с <b>{title}</b> уже в альбоме — {n} шт. Добавь свои!", "Смотреть фото"),
        "photo_call": ("📸 Были на <b>{title}</b>? Добавь свои фото в альбом события — их увидят все, кто был.", "Добавить фото"),
        "u18_leave": ("🔞 Организаторы просят гостей младше 18 лет покинуть площадку сейчас. Спасибо за понимание.", "Открыть событие"),
        "comment_question": ("💬 Новый вопрос под <b>{title}</b>", "Ответить"),
        "comment_answer": ("💬 Ответ на твой вопрос под <b>{title}</b> — от {org}", "Посмотреть"),
        "comment_reply": ("💬 Тебе ответили в комментариях под <b>{title}</b>", "Посмотреть"),
        "delete_soon": ("🗑 Твой аккаунт KBTU App удалится <b>{when}</b>: билеты, награды, друзья, клубы. Передумал — открой приложение и нажми «Оставить аккаунт».", "Оставить аккаунт"),
        "chat_pick": ("💬 Выбери канал или группу, которые стоит добавить в каталог чатов — кнопкой ниже. Или просто пришли сюда @username.", None),
        "chat_buttons": ("📢 Выбрать канал", "👥 Выбрать группу"),
        "chat_signin": ("🔑 Чтобы предложить чат, сначала войди в KBTU App.", "🚀 Открыть KBTU App"),
        "chat_sent": ("✅ Понял: {item}. Отправил на модерацию — скоро появится в приложении.", None),
        "chat_exists": ("👌 Уже есть в приложении: {item}.", None),
        "chat_waiting": ("⏳ Уже на модерации: {item}. Скоро появится в приложении.", None),
        "chat_limit": ("⏳ На сегодня хватит — завтра можно предложить ещё 🙂", None),
        "chat_private": ("🔗 Пришли @username чата или ссылку на него — подойдёт и приглашение t.me/+…", None),
        "chat_invite": ("🔒 Это закрытый чат — пришли сюда ссылку-приглашение на него (t.me/+…), и я передам его на проверку.", None),
        "chat_later": ("⏳ Telegram сейчас не ответил — попробуй через минуту.", None),
        "chat_notchat": ("🤔 Не нашёл такой канал или группу. Проверь @username.", None),
        "chats_sent": ("✅ Понял, отправил на модерацию — скоро появятся в приложении:", None),
        "chats_exists": ("👌 Уже есть в приложении:", None),
        "chats_waiting": ("⏳ Уже на модерации:", None),
        "chats_notchat": ("🤔 Не нашёл в Telegram: {n}. Проверь ссылки.", None),
        "chats_limit": ("⏳ На сегодня хватит — остальные ({n}) можно прислать завтра 🙂", None),
        "chats_later": ("⏳ Telegram не ответил про {n} — пришли их ещё раз через минуту.", None),
        "ask_match": ("🙋 Есть запрос по твоим навыкам. Подробности — в приложении.", "Открыть"),
        "ask_stopped": ("🔕 Хорошо, такие запросы больше не пришлю. Включить снова можно в KBTU App.", None),
        "feedback_off": ("🔕 Не присылать", None),
        "feedback_disabled": ("🔕 Уведомления этого типа выключены.", "Отменить"),
        "feedback_enabled": ("🔔 Уведомления этого типа снова включены.", None),
        "contact_ask": ("🤝 {name} хочет помочь с «{title}». Примешь — и вы оба получите контакты друг друга.", None),
        "contact_subj": ("📚 {name} хочет учить «{title}» вместе с тобой. Примешь — и вы оба получите контакты друг друга.", None),
        "contact_ask_plain": ("🤝 {name} хочет с тобой связаться. Примешь — и вы оба получите контакты друг друга.", None),
        "contact_buttons": ("✅ Принять", "Отклонить"),
        "contact_ok": ("✅ Ты на связи с {name}. Можно писать!", "✍️ Написать"),
        "contact_yes": ("✅ Принято — контакты отправлены вам обоим.", None),
        "contact_no": ("🙅 Отклонено. Человек об этом не узнает.", None),
        "contact_gone": ("🚪 Этот запрос уже неактуален.", None),
        "contact_withdrawn": ("↩️ Предложение отменено.", None),
        "announce_yes": ("🙌 Спасибо! Будем присылать такие сообщения.", None),
        "announce_no": ("👌 Спасибо, понятно — не будем присылать.", None),
        "ask_hidden": ("🙈 Твой запрос «{title}» скрыт: {why}.", "Открыть"),
        "appeal_answer": ("📮 Студсовет ответил на твоё обращение.", "Открыть"),
        "ask_answer": ("💬 На твой вопрос ответили.", "Открыть"),
        "sched_signin": ("🔑 Чтобы загрузить расписание, сначала войди в KBTU App через Microsoft.", "🚀 Открыть KBTU App"),
        "sched_ok": ("🗓 Готово — занятий в неделе: {n}. Проверь их в приложении.", "🗓 Проверить в приложении"),
        "sched_not": ("🤔 В этом файле нет расписания на неделю. Открой на портале «Расписание» и сохрани именно эту страницу.", None),
        "sched_bad": ("⚠️ Не получилось прочитать файл. Сохрани страницу ещё раз (iPhone: «Веб-архив», Android: «Скачать страницу») и пришли сюда.", None),
        "sched_other": ("🔒 Это расписание другого студента: имя на странице не совпадает с твоим. Загрузить можно только своё.", None),
        "sid_page_clash": ("🪪 Номер студенческого на странице расписания занят другим аккаунтом. Смотри журнал: sid_page_taken.", None),
        "sched_big": ("📦 Файл слишком большой — сохрани только страницу расписания.", None),
        # Report counts only so the bot need not echo the schedule.
        "sched_same": ("🗓 Это тот же язык — {language}.", None),
        "sched_added": ("🗓 Добавлен язык: {language}. Языки расписания: {languages}.", None),
        "sched_nochange": ("🗓 В неделе ничего не изменилось.", None),
        "sched_changed": ("🗓 Неделя обновлена, изменений: {n}.", None),
        "chat_suggested": ("💬 Предложенные чаты ждут проверки: {n}", "Открыть"),
        "chat_approved": ("✅ {item} теперь в приложении — спасибо!", "💬 Открыть чаты"),
        "backup_failed": ("⚠️ Вторую ночь подряд копия базы не ушла в облако (R2). Посмотри логи сервера: строки «offsite».", None),
        "backup_ok": ("✅ Копия базы снова дошла до облака (R2): резервное копирование работает.", None),
        "userbot_off": ("⚠️ Юзербот каналов молчит больше двух часов: посты из каналов клубов не копируются в новости. Посмотри логи сервера (строки «userbot»); если сессия слетела, войди заново: tools/userbot_login.py.", None),
        "userbot_ok": ("✅ Юзербот каналов снова на связи: посты из каналов клубов опять копируются.", None),
        "prefill_other_id": ("⚠️ Список посвящения: пользователь #{user} вошёл через Microsoft с почтой из списка, но номер студенческого у него другой, чем в списке. Данные из списка всё равно подставлены: проверь, тот ли это человек.", None),
        "prefill_id_held": ("⚠️ Список посвящения: пользователь #{user} вошёл через Microsoft с почтой из списка, а номер студенческого из списка уже у пользователя #{holder}. Данные из списка подставлены: проверь, кто из них кто.", None),
        "auto_event": ("🗓 В канале <b>{org}</b> нашлось событие. Мы сделали черновик в Студии: проверь дату и место и опубликуй.", "Проверить"),
        "group_event": ("🗓 В группе <b>{org}</b> договорились о встрече. Черновик уже в Студии: проверь и опубликуй.", "Проверить"),
        "event_review": ("📝 В <b>{org}</b> участник предложил событие. Посмотри и одобри или верни.", "Посмотреть"),
        "event_approved": ("✅ Твоё событие в <b>{org}</b> одобрено и опубликовано.", "Открыть"),
        "event_returned": ("↩️ Событие в <b>{org}</b> вернули на доработку. Причина в Студии.", "Открыть"),
        "fwd_draft": ("✅ Принял! Черновик события в <b>{org}</b> готов, все поля заполнены. Проверь их и опубликуй.", "✏️ Открыть редактор"),
        "fwd_published": ("✅ Принял! Это событие <b>{org}</b> уже в Афише.", "Открыть"),
        "fwd_suggested": ("📨 Принял! Отправили событие команде <b>{org}</b>: опубликуют они. Если одобрят, напишу.", "Клуб"),
        "fwd_pick": ("🗂 В какой клуб добавить это событие?", None),
        "fwd_noclub": ("🤔 Не понял, чей это анонс. Перешли его из канала клуба.", "Открыть"),
        "fwd_not": ("🤔 Не нашёл здесь события с датой и временем впереди. Создай его в Студии.", "Открыть"),
        "fwd_limit": ("⏳ На сегодня анонсов хватит. Пришли завтра.", None),
        "fwd_full": ("⏳ У <b>{org}</b> много предложенных событий ждут ответа. Попробуй позже.", None),
        "fwd_later": ("⏳ Не получилось прочитать анонс. Перешли его ещё раз чуть позже.", None),
        "fwd_signin": ("👋 Чтобы присылать анонсы, войди в приложение через KBTU.", "Войти"),
        "fwd_suggest": ("📨 Клубу <b>{org}</b> переслали анонс события. Черновик ждёт в Студии: проверь и опубликуй или верни.", "Посмотреть"),
        "channel_ask": ("📢 У <b>{name}</b> есть публичный Telegram-канал? Подключи его в профиле клуба, и его посты будут появляться в новостях приложения сами, без повторной публикации.", "📢 Подключить канал"),
        "sid_free": ("🪪 Номер студенческого <b>{sid}</b> освободился. Открой приложение и введи его снова.", "Открыть"),
        # library seats (logic/library.py): the seat's number and its table's label, never a name
        "lib_report": ("🪑 Тебя не видят на месте <b>{seat}</b> за столом <b>{table}</b>.\nТы здесь? Ответь за 10 минут, иначе место освободится.", "🙋 Я здесь"),
        "lib_soon": ("⏳ Место <b>{seat}</b> за столом <b>{table}</b> освободится через 10 минут. Ещё сидишь? Отсканируй QR на столе.", "Открыть"),
        "lib_still": ("🪑 Место <b>{seat}</b> за столом <b>{table}</b> освободили: тебя там не нашли. Ты на месте? Отсканируй QR на столе.", "Открыть"),
        "lib_freed": ("✅ Место <b>{seat}</b> за столом <b>{table}</b> свободно: никто не ответил. Отсканируй QR, чтобы сесть.", "Открыть"),
        "lib_stickers": ("🖨 Наклейки для столов: {room}. Печать на A4, по одной на стол.", None),
        "sid_check": ("🪪 Твой номер студенческого <b>{sid}</b> указал ещё один студент.\n\nПроверь его в профиле → Мои данные. Если там опечатка, исправь: номер освободится.", "Проверить"),
        "id_clash": ("🪪 Номер студенческого <b>{sid}</b> указали двое:\n1. {aname}, {amail}, <a href=\"tg://user?id={aid}\">{atg}</a> — вошёл сейчас\n2. {bname}, {bmail}, <a href=\"tg://user?id={bid}\">{btg}</a> — был раньше\nСпроси обоих. Отдать номер: unlink у второго, первый вводит номер заново.", None),
        "probation_passed": ("🎉 Испытательный срок в <b>{org}</b> пройден — ты полноправный участник!", "Открыть клуб"),
        "meetup_review": ("🧐 На собрашке отдела {dept} отметились люди не из отдела. Открой и разберись.", "Открыть Студию"),
        "meetup_ask": ("🧐 На собрашке отдела {dept} отметился участник без отдела. Это твой человек? Остальные отметки тоже в Студии.", "Открыть Студию"),
        "removal_ask": ("🙋 {by} просит убрать <b>{name}</b> из {org}{ban}. Реши в приложении.", "Открыть команду"),
        # Use the formal form of address for commenters unfamiliar with the app.
        "tgc_warn": ("🎓 Комментировать могут только студенты, зарегистрированные в KBTU App. Твой комментарий сохранён на 1 час — зарегистрируйся, и он будет ждать тебя в приложении.", "Зарегистрироваться"),
        "tgc_warn_plain": ("🎓 Комментировать могут только студенты, зарегистрированные в KBTU App.", "Зарегистрироваться"),
        "tgc_report_ok": ("🛡 Жалоба принята, модераторы посмотрят комментарий. Кто пожаловался, никто не узнает.", None),
        "tgc_closed": ("🚫 Ты злоупотреблял жалобами — подача жалоб закрыта. Если это ошибка, напиши в поддержку: @Sowers.", None),
        "tgc_removed": ("🛡 Твой комментарий в обсуждении канала удалён после жалоб и сейчас на проверке у модератора.", None),
        "tgc_confirmed": ("🛡 Твой комментарий удалён, нарушение: {rule}.", None),
        "tgc_back": ("↩️ Модератор проверил: твой комментарий удалили по ошибке. Можешь опубликовать его снова — вот текст:", None),
        "tgc_queue": ("🛡 Комментарии в Telegram ждут решения модератора: {n}. Дольше суток: {old}.", "Открыть"),
        "tgc_delete_failed": ("🛡 Бот не смог удалить комментарий. Проверь, остался ли он в обсуждении, и удали вручную в Telegram.", "Открыть"),
        "tgc_raid": ("⚠️ Набег на комментарии канала: больше 5 чужих аккаунтов за минуту. Бот молча удаляет их комментарии и банит, без предупреждений.", None),
        "tgc_good": ("🏅 {name} часто жалуется на комментарии в Telegram, и модераторы каждый раз соглашались. Можно предложить статус модератора — решать тебе.", "Профиль"),
        # the forum channel (tgc.post_tick): a taken-down post's words
        "fch_gone": ("🗑 Автор удалил этот пост.", None),
        "fch_removed": ("🚫 Модератор снял этот пост.", None),
        "fch_moved": ("🔁 Этот пост опубликован в канале заново.", None),
        # an anonymous post's author replying in its comments (fchannel.reply_*, tgc._replies): to the author; the group's template
        "fch_reply_answer": ("💬 Тебе ответили на твой анонимный ответ в комментариях.", "Открыть пост"),
        "fch_comments": ("💬 Под твоим постом появились новые комментарии.", "Открыть форум"),
        # the Forum's week (fchannel.digest_week): counts only, never anyone's words
        "forum_week": ("🗞 Неделя на форуме: новых постов — {posts}.", "Открыть форум"),
        "forum_week_polls": ("🗞 Неделя на форуме: новых постов — {posts}.\n📊 Открытых опросов — {polls}.", "Открыть форум"),
        "forum_week_only_polls": ("📊 На форуме открытых опросов — {polls}.", "Открыть форум"),
        "fch_reply_gone": ("🗑 Комментарий, на который ты отвечал(а) анонимно, удалён — ответ не отправлен.", "Открыть пост"),
        # my own post: out in the channel, or declined by a moderator (one fixed reason line; to the author alone)
        "fch_posted": ("🙌 Модератор одобрил твой пост: он вышел в канале форума.", "Открыть пост"),
        "fch_declined": ("🚫 Модератор не пропустил твой пост: он не подходит под правила форума.", "Открыть форум"),
        "fch_reply_removed": ("🚫 Модератор снял этот ответ.", None),
        "fch_reply_deleted": ("🗑 Автор удалил этот ответ.", None),
        "fch_reply_queue": ("🛡 Анонимные ответы авторов в комментариях ждут модератора (жалобы или проверка): {n}.", "Открыть"),
        # by Russian plural (outbox._appeal_kind): exactly one; 21, 31…; 2–4; the rest
        "fch_appeal": ("🛡 {n} пост ждёт твоего решения: автор не согласен с ИИ. Открой и реши: выпустить его или нет.", "Открыть"),
        "fch_appeal_one": ("🛡 {n} пост ждёт твоего решения: авторы не согласны с ИИ. Открой и реши по каждому: выпустить или нет.", "Открыть"),
        "fch_appeal_few": ("🛡 {n} поста ждут твоего решения: авторы не согласны с ИИ. Открой и реши по каждому: выпустить или нет.", "Открыть"),
        "fch_appeal_many": ("🛡 {n} постов ждут твоего решения: авторы не согласны с ИИ. Открой и реши по каждому: выпустить или нет.", "Открыть"),
    },
    "kk": {
        "paysupport": ("💬 <b>Төлем бойынша қолдау</b>\nЖұлдыздар — қосымшаны ерікті қолдау, орнына ештеңе берілмейді.\nҚателесіп төлеген болсаң және оларды қайтарғың келсе, қолдауға жаз: @Sowers. Telegram чегін және Telegram ID-іңді қоса жібер: <code>{tg_id}</code>", None),
        "exit": ("🚪 <b>Шығатын жол керек пе?</b>\nБатырманы бас, жақын аудиторияның нөмірін жаз — қосымша ашық шығу есігіне дейін апарады.", "🚪 Шығу жолын табу"),
        "welcome": ("👋 Бұл — <b>KBTU App</b>: іс-шаралар мен клубтар, сабақ кестең және корпус картасы.\nБәрі қосымшада — ашып көр 👇", "🚀 KBTU App ашу"),
        "web_login": ("🔐 {domain} сайтына кіру\nКіруді өз браузеріңде өзің бастаған болсаң ғана раста. Бөтен сілтемелерді растама.", "✅ Кіруді растау"),
        "web_login_done": ("✅ Кіру расталды. Өз браузеріңе орал.", None),
        "web_login_gone": ("⏳ Сілтеме енді жұмыс істемейді. Браузерде кіруді қайта баста.", None),
        "share_gone": ("⏳ Бұл сілтеме енді жұмыс істемейді.\nҚосымшада «Бөлісу» батырмасын қайта бас 👇", "🚀 KBTU App ашу"),
        "remind_2h": ("⏰ 2 сағаттан кейін — <b>{title}</b>\n📍 {place}\nБилет қосымшада.", "🎟 Билетті ашу"),
        "ako_linked": ("🔔 Дайын! Сұхбат туралы бір тәулік және бір сағат бұрын еске саламын.", None),
        "ako_gone": ("⏳ Бұл сілтеме енді жұмыс істемейді.\nӨтінім бетін ашып, «Telegram-да еске салу» батырмасын қайта басыңыз.", None),
        "ako_d1": ("⏰ Сұхбатқа бір тәулік қалды — <b>{program}</b>\n📅 {when}", "💻 Teams-ке кіру"),
        "ako_h1": ("⏰ Сұхбатқа бір сағат қалды — <b>{program}</b>\n📅 {when}", "💻 Teams-ке кіру"),
        "remind_2h_team": ("⏰ 2 сағаттан кейін — <b>{title}</b>\n📍 {place}", "Іс-шараны ашу"),
        "group_on": ("👋 Мен осындамын. Бұл чат KBTU App-қа қосылған, кіру өтінімдерін өзім тексеремін.", "KBTU App ашу"),
        "all_none": ("👀 Әзірге шақыратын ешкім жоқ: мұнда ешкімді танымаймын. Чатқа жазғандарды есте сақтап отырамын.", ""),
        "all_soon": ("⏳ Бәрі жаңа ғана шақырылды. Бірнеше минуттан соң қайталап көр.", ""),
        "all_app": ("📲 Бәрін KBTU App-қа тіркелгендер ғана шақыра алады.", ""),
        "group_off": ("👋 Сәлем! Бұл чат әлі қосылмаған. Чат әкімшісі мені әкімші етсін, сосын қосымшада Студия → Чаттар → «Топты байланыстыру» бөлімін ашсын.", "KBTU App ашу"),
        "meet_call": ("⏰ Бір сағаттан кейін — <b>{title}</b>\n📍 {place}\nОсы уақытта сабағың болмаса, келу міндетті.", "Іс-шараны ашу"),
        "door_open": ("🚪 <b>{title}</b> — кіру ашық, келе беріңдер\n📍 {place}", "🎟 Билетті ашу"),
        "door_open_team": ("🚪 <b>{title}</b> — кіру ашық, келе беріңдер\n📍 {place}", "Іс-шараны ашу"),
        "end_ask": ("🏁 <b>{title}</b>\nІс-шара аяқталды ма?", None),
        "end_ask_buttons": ("✅ Иә", "⏳ Әлі жүріп жатыр"),
        "end_thanks": ("🙏 Рақмет!", None),
        "seat_free_team": ("🎉 Орын босады — сен <b>{title}</b> іс-шарасына барасың!\n🗓 {when} · {place}", "Іс-шараны ашу"),
        "event_changed": ("✏️ Өзгеріс: <b>{title}</b>\n🗓 {when} · {place}", "Қарау"),
        "event_cancelled": ("😔 <b>{title}</b> ({when}) болмайды. Афишада басқа іс-шаралар да бар.", "Афишаны ашу"),
        "new_event": ("✨ {org}: <b>{title}</b>\n🗓 {when} · {place}", "🎟 Толығырақ"),
        "going_ok": ("✅ Сен <b>{title}</b> іс-шарасына тіркелдің\n🗓 {when} · {place}\nБилет қосымшада.", "🎟 Билетті ашу"),
        "going_ok_team": ("✅ Сен <b>{title}</b> іс-шарасына тіркелдің\n🗓 {when} · {place}", "Іс-шараны ашу"),
        "seat_free": ("🎉 Орын босады — сен <b>{title}</b> іс-шарасына барасың!\n🗓 {when} · {place}", "🎟 Менің билетім"),
        "seat_hold": ("🎉 <b>{title}</b> іс-шарасында орын босады!\n🗓 {when} · {place}\n30 минут ішінде төлеп, чекті жүкте, әйтпесе орын кезектегі адамға өтеді.", "💳 Төлеу"),
        "receipt_rejected": ("😔 <b>{title}</b> ұйымдастырушылары ({org}) чегіңді қабылдамады, билет енді жарамсыз. Қателік деп ойласаң, оларға жаз.", "Іс-шараны ашу"),
        "receipt_rejected_why": ("😔 <b>{title}</b> ұйымдастырушылары ({org}) чегіңді қабылдамады: {why}. Билет енді жарамсыз. Тіркеу әлі ашық болса, қайта тіркеліп, жаңа чек жіберуге болады. Қателік деп ойласаң, оларға жаз.", "Іс-шараны ашу"),
        "org_ask": ("✉️ <b>{title}</b> ұйымдастырушысы ({org}) билетің бойынша өзіне жазуыңды сұрайды.", "✍️ Ұйымдастырушыға жазу"),
        "seat_removed": ("😔 <b>{title}</b> ұйымдастырушылары ({org}) сені қатысушылар тізімінен алып тастады. Төлеген болсаң, ақшаны қайтару үшін оларға жаз. Жазылу ашық тұрғанда қайта жазылуға болады.", "Іс-шараны ашу"),
        "receipt_ok": ("🎟 Чек қабылданды — сен <b>{title}</b> іс-шарасына барасың!\nБилет қосымшада.", "🎟 Билетті ашу"),
        "receipt_ok_team": ("🎟 Чек қабылданды — сен <b>{title}</b> іс-шарасына барасың!\nЕнді команда: өзіңдікін құр, досыңның сілтемесімен қосыл немесе күт — қосымша өзі тауып береді.", "Іс-шараны ашу"),
        "casting_open": ("📣 <b>{org}</b> кастинг өткізеді: {when}. Жазылудың қажеті жоқ, жай ғана кел.", "Ашу"),
        "club_hidden": ("👥 <b>{org}</b> клубтар тізімінде әзірге көрінбейді: {need} қатысушы керек, қазір {n}. Өз адамдарыңды шақыр, сонда клуб тізімде көрінеді.", "Ашу"),
        "round_open": ("📣 <b>{org}</b> адам қабылдап жатыр! Өтінім — бір минут: клубқа керегінің бәрі алдын ала толтырылған. Өтінім {until} дейін қабылданады.", "📝 Өтінім беру"),
        "round_interview": ("🎤 Сен <b>{org}</b> қабылдауының бірінші кезеңінен өттің! Сұхбат уақытын таңда.", "🗓 Уақыт таңдау"),
        "round_iv_nudge": ("⏰ <b>{org}</b> күтіп отыр: сен әлі сұхбат уақытын таңдамадың.", "🗓 Уақыт таңдау"),
        "round_iv_remind": ("🎤 <b>{org}</b> сұхбаты: {when}\n📍 {place}", "Ашу"),
        "round_place": ("📍 <b>{org}</b>: сұхбат өтетін орын өзгерді\n🗓 {when}\n📍 {place}", "Ашу"),
        "round_call": ("🙋 <b>{org}</b> сені сұхбатқа күтіп отыр, кел\n🗓 {when}\n📍 {place}", "Ашу"),
        "round_yes": ("🎉 Сені <b>{org}</b> қабылдады! Командаға қош келдің.", "Клубты ашу"),
        "round_yes_dept": ("🎉 Сені <b>{org}</b> қабылдады, бөлімің — <b>{dept}</b>! Командаға қош келдің.", "Клубты ашу"),
        "round_yes_group": ("🎉 Сені <b>{org}</b> қабылдады! Командаға қош келдің. Клуб тобының сілтемесі қосымшада күтіп тұр.", "Топқа қосылу"),
        "round_yes_dept_group": ("🎉 Сені <b>{org}</b> қабылдады, бөлімің — <b>{dept}</b>! Командаға қош келдің. Клуб тобының сілтемесі қосымшада күтіп тұр.", "Топқа қосылу"),
        "round_no": ("💙 <b>{org}</b> клубына өтінім бергенің үшін рақмет. Бұл жолы болмады — келесі қабылдауда байқап көр. Басқа клубтар дәл қазір адам қабылдап жатыр.", "Клубтар"),
        "round_no_why": ("💙 <b>{org}</b> клубына өтінім бергенің үшін рақмет. Бұл жолы болмады — келесі қабылдауда байқап көр. Клуб саған бірер сөз жазып қалдырды — қосымшада оқы.", "Ашу"),
        "usage_week": ("📊 {days} күндік статистика\nБелсенді қолданушылар: {active}\nКүн / апта / ай: {dau} / {wau} / {mau}\n\nҚайта оралғандар (30 күнде):\n{retention}\n\n30 күнде қосымшаны ашқан күндер, адамдар үлесі:\n{spread}\n\nСессия ұзақтығы:\n{sessions}\n\nКүніне жұмсалған уақыт:\n{day_times}\n\nБелсенділердің ішінде қолданғандар:\n{uses}\n\nЕң жиі:\n{top}\n\nЕң сирек:\n{bottom}\n\nӘрекеттер:\n{actions}\n\nҚайдан келеді:\n{sources}\n\nЭкрандардағы қателер:\n{errors}\n\nАфишаның басты карточкасы, басқан/көрсетілген:\n{hero}\n\nАшылу уақыты, с (p50 / p75, іске қосулар саны):\n{opens}\n\nAndroid тесті, қадамдар бойынша:\n{android}", None),
        "memo_ready": ("📝 Келесі аптаға ЖСД-ға қызметтік хат дайын: «{org}», іс-шаралар: {n}. ЖСД оны бүгін 18:00-ге дейін қабылдайды — тексеріп, ҚБТУ поштасынан жібер.", "📝 Қызметтік хатты ашу"),
        "saved_tomorrow": ("🔖 Сақтаған іс-шараларың ертең өтеді:\n{list}\nБарғың келсе, орын әлі бар.", "🎟 Қарау"),
        "place_tba": ("📍 Мына іс-шаралардың әлі орны жоқ:\n{list}\nЖСД аудитория бергенде, оны іс-шараға қос — қатысушылар оны еске салу хабарламасында көреді.", "Іс-шараны ашу"),
        "receipt_check": ("🎟 <b>{title}</b> билеті енді сенікі.\n⚠️ Бірақ чек бұл іс-шараның төлеміне ұқсамайды: {why}. Басқа файл жіберіп қойсаң, чекті билетте ауыстыр — ұйымдастырушы жаңасын көреді.", "🎟 Билетті ашу"),
        "receipt_which": ("🧾 Бұл чек қай іс-шара үшін?", None),
        "receipt_none": ("🧾 Бұл чектің қай іс-шара үшін екенін таба алмадым. Алдымен қосымшада ақылы іс-шарадағы «Барамын» батырмасын бас, содан кейін чекті осында жібер.\n\n📅 Егер бұл кесте болса: скриншот не PDF жарамайды — порталдағы «Кесте» бетін сақта (iPhone: «Веб-архив», Android: «Бетті жүктеу») да, сол файлды жібер.", "🚀 KBTU App ашу"),
        "receipt_late": ("⌛ <b>{title}</b> бронының мерзімі өтті, чекті тіркейтін билет жоқ. Орын қалса, «Барамын» батырмасын қайта басып, чекті тағы жібер. Орын болмаса, ақшаны қайтару үшін ұйымдастырушыларға жаз.", "Іс-шараны ашу"),
        "receipt_not": ("😕 Бұл Kaspi чегі емес. Чектің өзін жібер: Kaspi → төлем → «Бөлісу» → Telegram, немесе оның скриншотын.\n\n📅 Егер бұл кесте болса: скриншот не PDF жарамайды — порталдағы «Кесте» бетін сақта (iPhone: «Веб-архив», Android: «Бетті жүктеу») да, сол файлды жібер.", None),
        "receipt_wait": ("⏳ Чек жіберу әрекеті тым көп. 10 минуттан кейін қайталап көр.", None),
        "receipt_bad": ("😕 Файлды аша алмадым. Kaspi-дегі чекті («Бөлісу» → Telegram) немесе оның скриншотын жібер.", None),
        "receipt_signin": ("🧾 Чек қабылдануы үшін алдымен KBTU App-қа ҚБТУ аккаунтыңмен кір.", "🚀 KBTU App ашу"),
        "join_request": ("🙋 Жаңа өтінім — <b>{org}</b>: {name}", "Өтінімдерді ашу"),
        "roster_claim": ("📋 {name} <b>{org}</b> клубының тізіміндегі жазбаны растауды сұрайды. Бұл сол адам ба?", "Ашу"),
        "join_yes": ("🎉 Сен <b>{org}</b> құрамына қабылдандың! Командаға қош келдің.", "Клубты ашу"),
        "join_no": ("💙 <b>{org}</b> әзірге сені қабылдай алмайды. Басқа клубтарды қарап шық — таңдау көп.", None),
        "team_ask": ("🙋 Командадан {name} <b>{title}</b> іс-шарасына қонақ ретінде баруға рұқсат сұрайды", "Жауап беру"),
        "team_ask_yes": ("✅ Рұқсат берілді — <b>{title}</b> іс-шарасына жазылуға болады\n🗓 {when} · {place}", "Жазылу"),
        "donation_confirmed": ('💙 Қолдауың расталды. Рақмет! SPONSOR медалі қосымшада.', 'Қолдауды ашу'),
        "donation_rejected": ('🧾 Қолдау чегі қабылданбады. Тексеріп, қажет болса басқа чек тірке.', 'Қолдауды ашу'),
        "credit_ask": ("💡 Сенің идеяң, тапқаның немесе кодың енді KBTU App-та.\n«Қосымша адамдары» бетінде атыңды көрсетейік пе? Өзің шешесің.", "Жауап беру"),
        "santa_news": ("🎅 Құпия Санта енді KBTU App-та\n🎁 <b>{org}</b> үшін бір батырмамен баста", "🎄 Бастау"),
        "app_home": ("📱 <b>KBTU App енді жеке қосымшаға ұқсас!</b>", "🎬 Көру"),
        "acoustic": ("🎸 <b>Acoustic Evening</b>: «Танцы» барында тірі музыка\n📅 26 қараша, 19:30 · 18+\n🔥 <b>Тек бүгін 20:00–22:00 билеттер 1000 ₸ арзан</b>\n22:00-де жеңілдік бітеді, үлгеріп қал 👇", "🎟 Жеңілдікпен алу"),
        "android_test": ("🤖 <b>KBTU App Google Play-ге шығады!</b>\nAndroid-пен тестерлер керек: қосымшаны бәрінен бұрын орнатып, іске қосуға көмектес 👇", "📲 Тестер болу"),
        "android_welcome": ("🎉 <b>KBTU App-ты Google Play-ден орнатқаның үшін рақмет!</b>\n🤖 Сен қосымшаның Play-ге бәріне шығуына көмектесесің 💙", "🚀 Ашу"),
        "vote_1": ("👍 Қызық", None), "vote_0": ("🔕 Жібермеу", None),
        "santa_drawn": ("🎅 Жеребе тартылды: <b>{title}</b>\n🎁 Кімге сыйлайтыныңды біл", "🎁 Білу"),
        "santa_open": ("🎅 <b>{org}</b> Құпия Санта ойынын ойнап жатыр\n🎁 Тілек тізіміңді жаз, сонда ойындасың{terms}", "🎄 Ойнау"),
        "santa_soon": ("⏳ <b>{org}</b> Құпия Сантасы: тілек тізімдері {until} дейін\n🎁 Өзіңдікін жаз, сонда ойындасың{terms}", "🎄 Ойнау"),
        "santa_nudge": ("🎅 <b>{org}</b> Құпия Сантаға тілек тізіміңді күтіп тұр\n🎁 Жаз, сонда ойындасың{terms}", "🎄 Ойнау"),
        "santa_few": ("🎅 <b>{title}</b> тілек тізімдері жабылды, ойында тек {n} адам\n⏳ Кемінде үшеу керек: мерзімді ұзарт, жеребе өзі тартылады", "Ашу"),
        "santa_eve": ("🎄 Ертең сыйлық береміз: <b>{title}</b>\n🗓 {when}{where}", "🎁 Кімге сыйлаймын"),
        "santa_changed": ("🎅 <b>{title}</b>: сен сыйлайтын адам ауысты\n🎁 Енді кімге сыйлайтыныңды біл", "🎁 Білу"),
        "santa_wish": ("🎅 <b>{title}</b>: сен сыйлайтын адамның тілек тізімі жаңарды\n🎁 Енді не жазылғанын қара", "🎁 Қарау"),
        "santa_msg": ("🎅 <b>{title}</b>: саған Құпия Сантаң жазды\n💬 Ойында оқып, жауап бер", "💬 Ашу"),
        "santa_reply": ("🎅 <b>{title}</b>: саған сен сыйлайтын адам жазды\n💬 Ойында оқып, жауап бер", "💬 Ашу"),
        "santa_two": ("🎅 <b>{title}</b>: ойында екеуің қалдыңдар\n🎁 Бір-біріңе сыйлайсыңдар", "🎁 Ашу"),
        "santa_alone": ("🎅 <b>{title}</b>: ойында сенен басқа ешкім қалмады\n🎁 Сен үшін ойын аяқталды, ұйымдастырушыға жаз", "Ашу"),
        "santa_wait": ("🎅 <b>{title}</b> тілек тізімдері жабылды, ал жеребе тартылмады\n⏳ Жеребені өзің тарт немесе мерзімді ұзарт — сонда ол автоматты түрде тартылады", "Ашу"),
        "santa_late": ("🎅 <b>{title}</b> сыйлық күні келді, ал жеребе тартылмады\n⏳ Бәрі жиналса, жеребені ойында тарт", "Ашу"),
        "team_ask_no": ("💙 <b>{title}</b> іс-шарасына бұл жолы қонақ ретінде бара алмайсың — сен командадасың.", "Іс-шараны ашу"),
        "friend_request": ("🙋 <b>{name}</b> сені KBTU App-та досқа қосқысы келеді", "Жауап беру"),
        "crew_added": ("🎫 <b>{org}</b> сені кіреберісте көмектесуге шақырады: <b>{title}</b>\n🗓 {when} · {place}\nСканер — іс-шара карточкасында.", "Ашу"),
        "volunteer_yes": ("🙌 Сен <b>{title}</b> ({org}) іс-шарасының волонтерісің!\n🗓 {when} · {place}\nҰйымдастырушылар не істеу керегін жазады.", "Ашу"),
        "volunteer_no": ("🙏 <b>{title}</b> ({org}) іс-шарасына волонтерлер жеткілікті. Рақмет! Қонақ болып кел.", "Ашу"),
        "team_placed": ("🤝 <b>{title}</b> іс-шарасында сенің командаң бар\n🗓 {when} · {place}\nКім бар екенін қара.", "Менің командам"),
        "team_removed": ("💙 Капитан сені <b>{title}</b> командасынан шығарды. Тіркелуің сақталды: команда құр немесе күт, қосымша саған басқасын табады.", "Іс-шараны ашу"),
        "team_missed": ("💙 <b>{title}</b> билеті сенікі, бірақ сілтемедегі командада орын қалмады: ол толды немесе тарады. Өз командаңды құр немесе күт, қосымша саған басқасын табады.", "Іс-шараны ашу"),
        "team_left": ("💙 <b>{title}</b> командаңнан бір ойыншы шықты. Жаңасын өз сілтемеңмен шақыр.", "Іс-шараны ашу"),
        "team_consent": ("🤝 <b>{title}</b> командасына кіру үшін командаларға қатысуға келісім бер.\nҚосымшада бір рет басу жеткілікті.", "Ашу"),
        "leaders_invite": ("📣 {org} клуб жетекшілерін шақырады: <b>{title}</b>\n🗓 {when} · {place}\nҚосымшада жауап бер: келесің бе, жоқ па.", "Жауап беру"),
        "cohost_invite": ("🤝 <b>{host}</b> клубы <b>{org}</b> клубын іс-шараны бірге өткізуге шақырады. Толығын қарап, жауап беру — Студияда.", "Студияны ашу"),
        "cohost_changed": ("✏️ <b>{host}</b> бірге өткізетін іс-шараңды өзгертті.", "Ашу"),
        "cohost_yes": ("🤝 <b>{org}</b> <b>{title}</b> іс-шарасын <b>{host}</b> клубымен бірге өткізеді. Енді іс-шара екі клубтың да бетінде көрінеді.", "Ашу"),
        "cohost_no": ("🙏 <b>{org}</b> <b>{title}</b> іс-шарасын <b>{host}</b> клубымен бірге өткізе алмайды.", "Ашу"),
        "cohost_removed": ("✂️ <b>{host}</b> <b>{title}</b> іс-шарасын <b>{org}</b> клубының қатысуынсыз өткізеді.", "Ашу"),
        "cohost_left": ("✂️ <b>{org}</b> енді <b>{title}</b> іс-шарасын <b>{host}</b> клубымен бірге өткізбейді.", "Ашу"),
        "meeting_invite": ("📌 {org}: міндетті жиналыс <b>{title}</b>\n🗓 {when} · {place}\nҚосымшада жауап бер: келесің бе, жоқ па (келмесең, себебін жаз).", "Жауап беру"),
        "friend_invite": ("🎟 <b>{name}</b> сені <b>{title}</b> іс-шарасына шақырады\n🗓 {when} · {place}", "Қарау"),
        "friend_new": ("🤝 Сен <b>{name}</b> екеуің енді доссыңдар — бір-біріңнің қайда баратындарыңды көресіңдер", "Ашу"),
        "broadcast": ("📣 {org}: <b>{title}</b>", "Оқу"),
        "important": ("❗️ {org}: <b>{title}</b>", "Оқу"),
        "event_update": ("📣 <b>{title}</b> бойынша {org} хабарландыруы", "Ашу"),
        "rate": ("💬 <b>{title}</b> қалай өтті? Бір түртумен бағала — клуб тек орташа бағаны көреді.", "Бағалау"),
        "anon_feedback": ("📝 Қосымша туралы жаңа анонимді пікір", "Пікірлерді ашу"),
        "helper_offer": ("🤝 Біреу қосымшаға көмектескісі келеді", "Ашу"),
        "ai_pace": ("⚠️ <b>{name}</b>: осы қарқынмен жаңарғанға дейін {pct}% болады. {by} дейін бастау керек", "Ашу"),
        "ai_act": ("⏰ <b>{name}</b>: бастайтын уақыт, қор бір тәуліктен аз. Осы қарқынмен жаңарғанға дейін {pct}% болады", "Ашу"),
        "ai_late": ("🚨 <b>{name}</b>: жаңарғанға дейін үлгермейді, шамамен {pct}% болады", "Ашу"),
        "research_launch": ("📊 KBTU App-та зерттеулер пайда болды: алғашқы сауалнамаға қатысып, өз зерттеуіңді ұсын", "Зерттеулер"),
        "club_application": ("🆕 Жаңа клубқа өтінім: <b>{name}</b>", "Өтінімдерді ашу"),
        "club_path": ("✅ <b>{name}</b> шыңда, ресми мәртебе сұрайды", "Өтінімдерді ашу"),
        "event_reported": ("🚨 Іс-шараға 3 адам шағымданды. Ашып, шеш: қалдыру керек пе, әлде алып тастау керек пе.", "Шағымдарды ашу"),
        "santa_reported": ("🚨 Құпия Сантадағы хат алмасуға шағым түсті. Ашып, қарап шық.", "Шағымдарды ашу"),
        "club_top": ("🏔 <b>{name}</b> шыңға жетті: ланьярд жасататын уақыт келді", "Клубты ашу"),
        "club_yes": ("🎉 <b>{name}</b> клубы ашылды, сен оның президентісің! Команда жина да, алғашқы іс-шараны жарияла.", "Клубты ашу"),
        "club_emoji": ("✏️ Клуб атауларында енді эмодзи қолдануға болмайды, сондықтан біз оларды атаудан алып тастадық: енді ол <b>{name}</b>. Қолайсыздық үшін кешір! Клуб эмодзиін клубты безендіру бөлімінде таңдауға болады.", "Клубты ашу"),
        "club_handover": ("👑 Енді <b>{name}</b> президенті сенсің: бұрынғы президент аккаунтын өшірді.", "Клубты ашу"),
        "club_official": ("✅ <b>{name}</b> енді ресми клуб. Команданы құттықтаймыз!", "Клубты ашу"),
        "club_unofficial": ("ℹ️ <b>{name}</b> қайтадан студенттік бастама: ресми клуб белгісі алынды. Іс-шаралар мен команда қалады; ал ақылы іс-шаралар, іс-шаралар арнасы және жазылушыларға хабарлама тек ресми белгісі бар клубтарға қолжетімді.", "Клубты ашу"),
        "club_no": ("📝 <b>{name}</b> клубына өтінім әзірге мақұлданбады. Себебі — қосымшада.", "Қарау"),
        "achievement": ("🏅 Жаңа марапат: <b>{name}</b>{tier}", "Қарау"),
        "photo_report": ("📸 <b>{title}</b> фотолары альбомда — {n} дана. Өзіңдікін де қос!", "Фотоларды көру"),
        "photo_call": ("📸 <b>{title}</b> іс-шарасында болдың ба? Фотоларыңды альбомға қос — оларды келгендердің бәрі көреді.", "Фото қосу"),
        "u18_leave": ("🔞 Ұйымдастырушылар 18 жасқа толмаған қонақтардан іс-шара өтетін жерден қазір шығуларын сұрайды. Түсіністіктерің үшін рақмет.", "Іс-шараны ашу"),
        "comment_question": ("💬 <b>{title}</b> астында жаңа сұрақ", "Жауап беру"),
        "comment_answer": ("💬 {org} <b>{title}</b> астындағы сұрағыңа жауап берді", "Қарау"),
        "comment_reply": ("💬 <b>{title}</b> астындағы пікіріңе жауап келді", "Қарау"),
        "delete_soon": ("🗑 KBTU App аккаунтың <b>{when}</b> өшіріледі: билеттер, марапаттар, достар, клубтар. Ойыңнан айныдың ба — қосымшаны ашып, «Аккаунтты қалдыру» бас.", "Аккаунтты қалдыру"),
        "chat_pick": ("💬 Чаттар каталогына қосқың келетін арнаны не топты төмендегі батырмамен таңда. Немесе мұнда жай ғана @username жібер.", None),
        "chat_buttons": ("📢 Арнаны таңдау", "👥 Топты таңдау"),
        "chat_signin": ("🔑 Чат ұсыну үшін алдымен KBTU App-қа кір.", "🚀 KBTU App ашу"),
        "chat_sent": ("✅ Қабылдадым: {item}. Модерацияға жібердім — жақында қосымшада шығады.", None),
        "chat_exists": ("👌 Қосымшада бар: {item}.", None),
        "chat_waiting": ("⏳ Модерацияда тұр: {item}. Жақында қосымшада шығады.", None),
        "chat_limit": ("⏳ Бүгінге жетеді — ертең тағы ұсына аласың 🙂", None),
        "chat_private": ("🔗 Чаттың @username-ін не сілтемесін жібер — t.me/+… шақыру сілтемесі де жарайды.", None),
        "chat_invite": ("🔒 Бұл жабық чат — оның шақыру сілтемесін (t.me/+…) осында жібер, мен оны тексеруге жіберемін.", None),
        "chat_later": ("⏳ Telegram қазір жауап бермеді — бір минуттан кейін қайтала.", None),
        "chat_notchat": ("🤔 Мұндай арна не топ табылмады. @username-ді тексер.", None),
        "chats_sent": ("✅ Қабылдадым, модерацияға жібердім — жақында қосымшада шығады:", None),
        "chats_exists": ("👌 Қосымшада бар:", None),
        "chats_waiting": ("⏳ Модерацияда тұр:", None),
        "chats_notchat": ("🤔 Telegram-нан табылмады: {n}. Сілтемелерді тексер.", None),
        "chats_limit": ("⏳ Бүгінге жетеді — қалғанын ({n}) ертең жібере аласың 🙂", None),
        "chats_later": ("⏳ Telegram {n} чат туралы жауап бермеді — бір минуттан кейін қайта жібер.", None),
        "ask_match": ("🙋 Дағдыларыңа сай сұрау бар. Толығырақ — қосымшада.", "Ашу"),
        "ask_stopped": ("🔕 Жақсы, мұндай сұраулар енді келмейді. Қайта қосу — KBTU App-та.", None),
        "feedback_off": ("🔕 Жібермеу", None),
        "feedback_disabled": ("🔕 Бұл түрдегі хабарландырулар өшірілді.", "Болдырмау"),
        "feedback_enabled": ("🔔 Бұл түрдегі хабарландырулар қайта қосылды.", None),
        "contact_ask": ("🤝 {name} «{title}» бойынша көмектескісі келеді. Қабылдасаң — екеуің де бір-біріңнің байланыс деректерін аласыңдар.", None),
        "contact_subj": ("📚 {name} «{title}» пәнін сенімен бірге оқығысы келеді. Қабылдасаң — екеуің де бір-біріңнің байланыс деректерін аласыңдар.", None),
        "contact_ask_plain": ("🤝 {name} сенімен байланысқысы келеді. Қабылдасаң — екеуің де бір-біріңнің байланыс деректерін аласыңдар.", None),
        "contact_buttons": ("✅ Қабылдау", "Бас тарту"),
        "contact_ok": ("✅ {name} екеуің байланыстасыңдар. Жаза бер!", "✍️ Жазу"),
        "contact_yes": ("✅ Қабылданды — байланыстар екеуіңе де жіберілді.", None),
        "contact_no": ("🙅 Бас тартылды. Ол адам бұл туралы білмейді.", None),
        "contact_gone": ("🚪 Бұл сұрау енді өзекті емес.", None),
        "contact_withdrawn": ("↩️ Ұсыныс қайтарып алынды.", None),
        "announce_yes": ("🙌 Рақмет! Осындай хабарламаларды жіберіп отырамыз.", None),
        "announce_no": ("👌 Рақмет, түсіндік — жібермейміз.", None),
        "ask_hidden": ("🙈 «{title}» сұрауың жасырылды: {why}.", "Ашу"),
        "appeal_answer": ("📮 Студенттік үкімет өтінішіңе жауап берді.", "Ашу"),
        "ask_answer": ("💬 Сұрағыңа жауап берілді.", "Ашу"),
        "sched_signin": ("🔑 Кестені жүктеу үшін алдымен KBTU App-қа Microsoft арқылы кір.", "🚀 KBTU App ашу"),
        "sched_ok": ("🗓 Дайын — аптадағы сабақтар: {n}. Қосымшада тексер.", "🗓 Қосымшада тексеру"),
        "sched_not": ("🤔 Бұл файлда апталық кесте жоқ. Порталда «Кестені» ашып, дәл сол бетті сақта.", None),
        "sched_bad": ("⚠️ Файлды оқи алмадым. Бетті қайта сақта (iPhone: «Веб-архив», Android: «Бетті жүктеу») да, осында жібер.", None),
        "sched_other": ("🔒 Бұл басқа студенттің кестесі: беттегі аты сенің атыңмен сәйкес келмейді. Тек өз кестеңді жүктей аласың.", None),
        "sid_page_clash": ("🪪 Кесте бетіндегі студент нөмірін басқа аккаунт алып қойған. Журналды қара: sid_page_taken.", None),
        "sched_big": ("📦 Файл тым үлкен — тек кесте бетін сақта.", None),
        "sched_same": ("🗓 Бұл тіл бұрыннан бар — {language}.", None),
        "sched_added": ("🗓 Жаңа тіл қосылды: {language}. Кесте тілдері: {languages}.", None),
        "sched_nochange": ("🗓 Аптада ештеңе өзгерген жоқ.", None),
        "sched_changed": ("🗓 Апта жаңартылды, өзгерістер: {n}.", None),
        "chat_suggested": ("💬 Ұсынылған чаттар тексеруді күтуде: {n}", "Ашу"),
        "chat_approved": ("✅ {item} енді қосымшада — рақмет!", "💬 Чаттарды ашу"),
        "backup_failed": ("⚠️ Қатарынан екінші түн дерекқор көшірмесі бұлтқа (R2) жіберілмеді. Сервер логтарын қара: «offsite» жолдары.", None),
        "backup_ok": ("✅ Дерекқор көшірмесі қайтадан бұлтқа (R2) жетті: резервтік көшіру жұмыс істеп тұр.", None),
        "userbot_off": ("⚠️ Арналар юзерботы екі сағаттан астам үнсіз: клуб арналарының посттары жаңалықтарға көшірілмей тұр. Сервер логтарын қара («userbot» жолдары); сессия үзілсе, қайта кір: tools/userbot_login.py.", None),
        "userbot_ok": ("✅ Арналар юзерботы қайта байланыста: клуб арналарының посттары қайтадан көшіріліп жатыр.", None),
        "prefill_other_id": ("⚠️ Бағыштау тізімі: #{user} пайдаланушы тізімдегі поштамен Microsoft арқылы кірді, бірақ оның студенттік билет нөмірі тізімдегіден басқа. Тізімдегі деректер бәрібір енгізілді: сол адам ба, тексер.", None),
        "prefill_id_held": ("⚠️ Бағыштау тізімі: #{user} пайдаланушы тізімдегі поштамен Microsoft арқылы кірді, ал тізімдегі студенттік билет нөмірі #{holder} пайдаланушыда тұр. Тізімдегі деректер енгізілді: кім кім екенін тексер.", None),
        "auto_event": ("🗓 <b>{org}</b> арнасынан іс-шара табылды. Студияда нобайын жасадық: күні мен орнын тексеріп, жарияла.", "Тексеру"),
        "group_event": ("🗓 <b>{org}</b> тобында кездесу белгіленді. Нобайы Студияда дайын: тексеріп, жарияла.", "Тексеру"),
        "event_review": ("📝 <b>{org}</b> клубында мүше іс-шара ұсынды. Қарап, мақұлда немесе қайтар.", "Қарау"),
        "event_approved": ("✅ <b>{org}</b> клубындағы іс-шараң мақұлданып, жарияланды.", "Ашу"),
        "event_returned": ("↩️ <b>{org}</b> клубындағы іс-шараң түзетуге қайтарылды. Себебі Студияда.", "Ашу"),
        "fwd_draft": ("✅ Қабылдадым! <b>{org}</b> іс-шарасының нобайы дайын, барлық өрісі толтырылды. Тексеріп, жарияла.", "✏️ Редакторды ашу"),
        "fwd_published": ("✅ Қабылдадым! <b>{org}</b> іс-шарасы Афишада тұр.", "Ашу"),
        "fwd_suggested": ("📨 Қабылдадым! Іс-шараны <b>{org}</b> командасына жібердік: олар жариялайды. Мақұлдаса, жазамын.", "Клуб"),
        "fwd_pick": ("🗂 Бұл іс-шараны қай клубқа қосайын?", None),
        "fwd_noclub": ("🤔 Бұл кімнің анонсы екенін түсінбедім. Оны клубтың арнасынан жібер.", "Ашу"),
        "fwd_not": ("🤔 Мұнда алда күні мен уақыты бар іс-шара таппадым. Оны Студияда жаса.", "Ашу"),
        "fwd_limit": ("⏳ Бүгінге анонс жеткілікті. Ертең жібер.", None),
        "fwd_full": ("⏳ <b>{org}</b> клубында көп ұсыныс жауап күтіп тұр. Кейінірек көр.", None),
        "fwd_later": ("⏳ Анонсты оқи алмадым. Сәлден соң қайта жібер.", None),
        "fwd_signin": ("👋 Анонс жіберу үшін қосымшаға KBTU арқылы кір.", "Кіру"),
        "fwd_suggest": ("📨 <b>{org}</b> клубына іс-шара анонсы жіберілді. Нобайы Студияда күтіп тұр: тексеріп, жарияла немесе қайтар.", "Қарау"),
        "channel_ask": ("📢 <b>{name}</b> клубының ашық Telegram-арнасы бар ма? Оны клуб профилінде қос, сонда оның посттары қосымшаның жаңалықтарында өздігінен шығады, қайта жариялаудың қажеті жоқ.", "📢 Арнаны қосу"),
        "sid_free": ("🪪 <b>{sid}</b> студент нөмірі босады. Қосымшаны ашып, оны қайта енгіз.", "Ашу"),
        "lib_report": ("🪑 Сені <b>{table}</b> үстеліндегі <b>{seat}</b> орында көрмеді.\nОсындасың ба? 10 минут ішінде жауап бер, әйтпесе орын босайды.", "🙋 Осындамын"),
        "lib_soon": ("⏳ <b>{table}</b> үстеліндегі <b>{seat}</b> орын 10 минуттан кейін босайды. Әлі отырсың ба? Үстелдегі QR-ды сканерле.", "Ашу"),
        "lib_still": ("🪑 <b>{table}</b> үстеліндегі <b>{seat}</b> орын босатылды: сені таппады. Орныңдасың ба? Үстелдегі QR-ды сканерле.", "Ашу"),
        "lib_freed": ("✅ <b>{table}</b> үстеліндегі <b>{seat}</b> орын бос: ешкім жауап бермеді. Отыру үшін QR-ды сканерле.", "Ашу"),
        "lib_stickers": ("🖨 Үстелдерге арналған жапсырмалар: {room}. A4-ке басып шығар, әр үстелге біреуден.", None),
        "sid_check": ("🪪 Сенің <b>{sid}</b> студент нөміріңді тағы бір студент көрсетті.\n\nОны профильде → Менің деректерім бөлімінде тексер. Қате болса, түзет: нөмір босайды.", "Тексеру"),
        "id_clash": ("🪪 <b>{sid}</b> студент нөмірін екі адам көрсетті:\n1. {aname}, {amail}, <a href=\"tg://user?id={aid}\">{atg}</a> — қазір кірді\n2. {bname}, {bmail}, <a href=\"tg://user?id={bid}\">{btg}</a> — бұрын болған\nЕкеуінен де сұра. Нөмірді беру: екіншісіне unlink, біріншісі нөмірді қайта енгізеді.", None),
        "probation_passed": ("🎉 <b>{org}</b> клубындағы сынақ мерзімі аяқталды — сен толыққанды мүшесің!", "Клубты ашу"),
        "meetup_review": ("🧐 {dept} бөлімінің жиынында бөлімнен тыс адамдар белгіленді. Студияда қарап шық.", "Студияны ашу"),
        "meetup_ask": ("🧐 {dept} бөлімінің жиынында бөлімі жоқ мүше белгіленді. Бұл сенің адамың ба? Қалған белгілер де Студияда.", "Студияны ашу"),
        "removal_ask": ("🙋 {by} <b>{name}</b> мүшесін {org} клубынан шығаруды сұрайды{ban}. Қосымшада шеш.", "Команданы ашу"),
        "tgc_warn": ("🎓 Пікірді тек KBTU App-та тіркелген студенттер жаза алады. Пікірің 1 сағатқа сақталды — тіркел, ол сені қосымшада күтеді.", "Тіркелу"),
        "tgc_warn_plain": ("🎓 Пікірді тек KBTU App-та тіркелген студенттер жаза алады.", "Тіркелу"),
        "tgc_report_ok": ("🛡 Шағым қабылданды, модераторлар пікірді қарайды. Кім шағымданғанын ешкім білмейді.", None),
        "tgc_closed": ("🚫 Сен шағымдарды теріс пайдаландың — шағым беру жабылды. Қате болса, қолдауға жаз: @Sowers.", None),
        "tgc_removed": ("🛡 Арна талқылауындағы пікірің шағымдардан кейін өшірілді және қазір модератордың тексеруінде.", None),
        "tgc_confirmed": ("🛡 Пікірің өшірілді, бұзушылық: {rule}.", None),
        "tgc_back": ("↩️ Модератор тексерді: пікірің қателікпен өшірілген. Оны қайта жариялай аласың — мәтіні мынау:", None),
        "tgc_queue": ("🛡 Telegram-дағы пікірлер модератор шешімін күтуде: {n}. Бір тәуліктен ұзақ: {old}.", "Ашу"),
        "tgc_delete_failed": ("🛡 Бот пікірді жоя алмады. Пікір талқылауда әлі тұрса, оны Telegram-да қолмен жой.", "Ашу"),
        "tgc_raid": ("⚠️ Арна пікірлеріне шабуыл: бір минутта 5-тен көп бөтен аккаунт. Бот олардың пікірлерін ескертусіз өшіріп, бұғаттайды.", None),
        "tgc_good": ("🏅 {name} Telegram-дағы пікірлерге жиі шағымданады, модераторлар әр жолы онымен келісті. Модератор мәртебесін ұсынуға болады — шешім сенде.", "Профиль"),
        "fch_gone": ("🗑 Бұл постты авторы өшірді.", None),
        "fch_removed": ("🚫 Бұл постты модератор алып тастады.", None),
        "fch_moved": ("🔁 Бұл пост арнада қайта жарияланды.", None),
        "fch_reply_answer": ("💬 Пікірлердегі анонимді жауабыңа біреу жауап жазды.", "Постты ашу"),
        "fch_comments": ("💬 Постыңа жаңа пікірлер жазылды.", "Форумды ашу"),
        "forum_week": ("🗞 Форумдағы апта: жаңа посттар — {posts}.", "Форумды ашу"),
        "forum_week_polls": ("🗞 Форумдағы апта: жаңа посттар — {posts}.\n📊 Ашық сауалнамалар — {polls}.", "Форумды ашу"),
        "forum_week_only_polls": ("📊 Форумдағы ашық сауалнамалар — {polls}.", "Форумды ашу"),
        "fch_reply_gone": ("🗑 Сен анонимді жауап берген пікір өшірілген — жауап жіберілмеді.", "Постты ашу"),
        "fch_posted": ("🙌 Модератор постыңды мақұлдады: ол форум арнасында жарияланды.", "Постты ашу"),
        "fch_declined": ("🚫 Модератор постыңды өткізбеді: ол форум ережелеріне сай емес.", "Форумды ашу"),
        "fch_reply_removed": ("🚫 Бұл жауапты модератор алып тастады.", None),
        "fch_reply_deleted": ("🗑 Бұл жауапты авторы өшірді.", None),
        "fch_reply_queue": ("🛡 Пікірлердегі авторлардың анонимді жауаптары модераторды күтуде (шағым немесе тексеру): {n}.", "Ашу"),
        "fch_appeal": ("🛡 {n} пост сенің шешіміңді күтуде: авторы ЖИ-мен келіспейді. Ашып, шеш: жариялау керек пе, жоқ па.", "Ашу"),
        "fch_appeal_one": ("🛡 {n} пост сенің шешіміңді күтуде: авторлары ЖИ-мен келіспейді. Ашып, әрқайсысын шеш: жариялау керек пе, жоқ па.", "Ашу"),
        "fch_appeal_few": ("🛡 {n} пост сенің шешіміңді күтуде: авторлары ЖИ-мен келіспейді. Ашып, әрқайсысын шеш: жариялау керек пе, жоқ па.", "Ашу"),
        "fch_appeal_many": ("🛡 {n} пост сенің шешіміңді күтуде: авторлары ЖИ-мен келіспейді. Ашып, әрқайсысын шеш: жариялау керек пе, жоқ па.", "Ашу"),
    },
    "en": {
        "paysupport": ("💬 <b>Payment support</b>\nStars here are voluntary support for the app: nothing is given in return.\nIf you paid by mistake and want them back, write to support: @Sowers. Attach Telegram's receipt and your Telegram ID: <code>{tg_id}</code>", None),
        "exit": ("🚪 <b>Looking for the way out?</b>\nTap the button, type the nearest room number — the app leads you to an open exit.", "🚪 Find the exit"),
        "welcome": ("👋 This is <b>KBTU App</b>: events and clubs, your class schedule and the campus map.\nIt's all inside the app — open it 👇", "🚀 Open KBTU App"),
        "web_login": ("🔐 Sign in to {domain}\nConfirm only if you started sign-in in your own browser. Do not confirm someone else’s link.", "✅ Confirm sign-in"),
        "web_login_done": ("✅ Sign-in confirmed. Return to your browser.", None),
        "web_login_gone": ("⏳ This link no longer works. Start sign-in again in your browser.", None),
        "share_gone": ("⏳ This link no longer works.\nTap Share in the app again 👇", "🚀 Open KBTU App"),
        "remind_2h": ("⏰ In 2 hours — <b>{title}</b>\n📍 {place}\nYour ticket is in the app.", "🎟 Open ticket"),
        "ako_linked": ("🔔 Done! I'll remind you of your interview a day and an hour before.", None),
        "ako_gone": ("⏳ This link no longer works.\nOpen your application page and tap “Remind me in Telegram” again.", None),
        "ako_d1": ("⏰ Your interview is in a day — <b>{program}</b>\n📅 {when}", "💻 Join in Teams"),
        "ako_h1": ("⏰ Your interview is in an hour — <b>{program}</b>\n📅 {when}", "💻 Join in Teams"),
        "remind_2h_team": ("⏰ In 2 hours — <b>{title}</b>\n📍 {place}", "Open the event"),
        "group_on": ("👋 On duty. This chat is linked to KBTU App, I check join requests myself.", "Open KBTU App"),
        "all_none": ("👀 Nobody to call yet: I don't know anyone here. I'll remember whoever writes.", ""),
        "all_soon": ("⏳ Everyone was just called. Try again in a few minutes.", ""),
        "all_app": ("📲 Only people signed up in KBTU App can call everyone.", ""),
        "group_off": ("👋 Hi! This chat is not linked yet. A chat admin makes me an admin, then opens Studio → Chats → “Link a group” in the app.", "Open KBTU App"),
        "meet_call": ("⏰ In an hour — <b>{title}</b>\n📍 {place}\nIf you have no class at that time, attendance is required.", "Open the event"),
        "door_open": ("🚪 The door to <b>{title}</b> is open — come in\n📍 {place}", "🎟 Open ticket"),
        "door_open_team": ("🚪 The door to <b>{title}</b> is open — come in\n📍 {place}", "Open the event"),
        "end_ask": ("🏁 <b>{title}</b>\nHas the event ended?", None),
        "end_ask_buttons": ("✅ Yes", "⏳ Still on"),
        "end_thanks": ("🙏 Thanks!", None),
        "seat_free_team": ("🎉 A seat opened up — you're going to <b>{title}</b>!\n🗓 {when} · {place}", "Open the event"),
        "event_changed": ("✏️ Changed: <b>{title}</b>\n🗓 {when} · {place}", "View"),
        "event_cancelled": ("😔 <b>{title}</b> ({when}) is cancelled. There's more in the events list.", "Open events"),
        "new_event": ("✨ {org}: <b>{title}</b>\n🗓 {when} · {place}", "🎟 Details"),
        "going_ok": ("✅ You're going to <b>{title}</b>\n🗓 {when} · {place}\nYour ticket is in the app.", "🎟 Open ticket"),
        "going_ok_team": ("✅ You're going to <b>{title}</b>\n🗓 {when} · {place}", "Open the event"),
        "seat_free": ("🎉 A seat opened up — you're going to <b>{title}</b>!\n🗓 {when} · {place}", "🎟 My ticket"),
        "seat_hold": ("🎉 A seat opened up at <b>{title}</b>!\n🗓 {when} · {place}\nPay and upload the receipt within 30 minutes, or it goes to the next person.", "💳 Pay"),
        "receipt_rejected": ("😔 The organizers of <b>{title}</b> ({org}) rejected your receipt; the ticket no longer works. If it's a mistake, write to them.", "Open the event"),
        "receipt_rejected_why": ("😔 The organizers of <b>{title}</b> ({org}) rejected your receipt: {why}. The ticket no longer works. If sign-up is still open, you can sign up again and attach a new receipt. If it's a mistake, write to them.", "Open the event"),
        "org_ask": ("✉️ The organizer of <b>{title}</b> ({org}) asks you to write to them about your ticket.", "✍️ Write to the organizer"),
        "seat_removed": ("😔 The organizers of <b>{title}</b> ({org}) took you off the list. If you paid, write to them about a refund. While sign-up is open, you can sign up again.", "Open the event"),
        "receipt_ok": ("🎟 Receipt accepted — you're going to <b>{title}</b>!\nYour ticket is in the app.", "🎟 Open the ticket"),
        "receipt_ok_team": ("🎟 Receipt accepted — you're going to <b>{title}</b>!\nNext, your team: make one, join by a friend's link, or wait and the app will find you one.", "Open the event"),
        "casting_open": ("📣 <b>{org}</b> is holding a casting: {when}. No sign-up, just come.", "Open"),
        "club_hidden": ("👥 <b>{org}</b> isn't in the clubs list yet: it needs {need} members and has {n}. Invite your people and it will appear by itself.", "Open"),
        "round_open": ("📣 <b>{org}</b> is recruiting! Applying takes a minute: what the club knows about you is filled in already. Until {until}.", "📝 Apply"),
        "round_interview": ("🎤 You passed the first stage of recruiting at <b>{org}</b>! Pick a time for the interview.", "🗓 Pick a time"),
        "round_iv_nudge": ("⏰ <b>{org}</b> is waiting: you haven't picked an interview time yet.", "🗓 Pick a time"),
        "round_iv_remind": ("🎤 Interview at <b>{org}</b>: {when}\n📍 {place}", "Open"),
        "round_place": ("📍 <b>{org}</b>: the interview venue has changed\n🗓 {when}\n📍 {place}", "Open"),
        "round_call": ("🙋 <b>{org}</b> is waiting for you at the interview, come over\n🗓 {when}\n📍 {place}", "Open"),
        "round_yes": ("🎉 You're in <b>{org}</b>! Welcome to the team.", "Open the club"),
        "round_yes_dept": ("🎉 You're in <b>{org}</b>, your department is <b>{dept}</b>! Welcome to the team.", "Open the club"),
        "round_yes_group": ("🎉 You're in <b>{org}</b>! Welcome to the team. The club's group link is waiting in the app.", "Join the group"),
        "round_yes_dept_group": ("🎉 You're in <b>{org}</b>, your department is <b>{dept}</b>! Welcome to the team. The club's group link is waiting in the app.", "Join the group"),
        "round_no": ("💙 Thank you for applying to <b>{org}</b>. It didn't work out this time: try the next round. Other clubs are recruiting right now.", "Clubs"),
        "round_no_why": ("💙 Thank you for applying to <b>{org}</b>. It didn't work out this time: try the next round. The club left you a few words: they're in the app.", "Open"),
        "usage_week": ("📊 Usage, {days} days\nActive: {active}\nDay / week / month: {dau} / {wau} / {mau}\n\nRetention (within 30 days):\n{retention}\n\nDays active in the last 30, share of people:\n{spread}\n\nSession length:\n{sessions}\n\nTime per day:\n{day_times}\n\nOf those active, used:\n{uses}\n\nMost opened:\n{top}\n\nLeast opened:\n{bottom}\n\nActions:\n{actions}\n\nSources:\n{sources}\n\nErrors by screen:\n{errors}\n\nAfisha hero, taps/shows:\n{hero}\n\nOpen time, s (p50 / p75, launches):\n{opens}\n\nAndroid test, step by step:\n{android}", None),
        "memo_ready": ("📝 Next week's memo for DMP is ready: {org}, events: {n}. DMP takes it today until 18:00: check it and send it from your KBTU mail.", "📝 Open the memo"),
        "saved_tomorrow": ("🔖 Saved for later, and it's tomorrow:\n{list}\nSeats are still left if you want to go.", "🎟 Have a look"),
        "place_tba": ("📍 Your event still has no place:\n{list}\nWhen DMP gives you a room, put it in the event: the participants will see it in their reminder.", "Open the event"),
        "receipt_check": ("🎟 The ticket to <b>{title}</b> is yours.\n⚠️ But the receipt doesn't look like this event's payment: {why}. If you sent the wrong file, replace the receipt in the ticket: the organizer will see the new one.", "🎟 Open the ticket"),
        "receipt_which": ("🧾 Which event is this receipt for?", None),
        "receipt_none": ("🧾 I couldn't find what this receipt is for. First tap “I'm going” on a paid event in the app, then send the receipt here.\n\n📅 If it's your schedule: a screenshot or PDF won't do — save the portal's Schedule page (iPhone: Web Archive, Android: Download page) and send that file.", "🚀 Open KBTU App"),
        "receipt_late": ("⌛ Your hold on <b>{title}</b> has expired, so there's nothing to attach the receipt to. If seats are left, tap “I'm going” again and send the receipt again. If not, ask the organizers for a refund.", "Open the event"),
        "receipt_not": ("😕 That isn't a Kaspi receipt. Send the receipt itself: Kaspi → the payment → “Share” → Telegram, or a screenshot of it.\n\n📅 If it's your schedule: a screenshot or PDF won't do — save the portal's Schedule page (iPhone: Web Archive, Android: Download page) and send that file.", None),
        "receipt_wait": ("⏳ Too many receipt attempts. Try again in 10 minutes.", None),
        "receipt_bad": ("😕 I couldn't open the file. Send the receipt from Kaspi (“Share” → Telegram) or a screenshot of it.", None),
        "receipt_signin": ("🧾 To count your receipt, first sign in to KBTU App with your KBTU account.", "🚀 Open KBTU App"),
        "join_request": ("🙋 New application to <b>{org}</b>: {name}", "Open applications"),
        "roster_claim": ("📋 {name} asks you to confirm their entry on the <b>{org}</b> roster. Is it the same person?", "Open"),
        "join_yes": ("🎉 You're in <b>{org}</b>! Welcome to the team.", "Open the club"),
        "join_no": ("💙 <b>{org}</b> can't take you in right now. Have a look at the other clubs — there are plenty.", None),
        "team_ask": ("🙋 {name} from the team asks to come to <b>{title}</b> as a guest", "Answer"),
        "team_ask_yes": ("✅ You're allowed — you can sign up for <b>{title}</b>\n🗓 {when} · {place}", "Sign up"),
        "donation_confirmed": ('💙 Your support is confirmed. Thank you! Your SPONSOR medal is in the app.', 'Open support'),
        "donation_rejected": ('🧾 Your support receipt was rejected. Check it and attach another if needed.', 'Open support'),
        "credit_ask": ("💡 Your idea, find or code is now in KBTU App.\nShow your name on the “People of the app” screen? It's your call.", "Answer"),
        "santa_news": ("🎅 Secret Santa is now in KBTU App\n🎁 Start it for <b>{org}</b> with one button", "🎄 Start"),
        "app_home": ("📱 <b>KBTU App is now almost a real app!</b>", "🎬 Watch"),
        "acoustic": ("🎸 <b>Acoustic Evening</b>: live music at Tantsy bar\n📅 Nov 26, 19:30 · 18+\n🔥 <b>Today only, 20:00-22:00: tickets 1000 ₸ off</b>\nThe deal ends at 22:00, grab yours 👇", "🎟 Grab a discounted ticket"),
        "android_test": ("🤖 <b>KBTU App is coming to Google Play!</b>\nWe need testers on Android: get the app before everyone and help us launch 👇", "📲 Become a tester"),
        "android_welcome": ("🎉 <b>Thanks for installing KBTU App from Google Play!</b>\n🤖 You're helping the app launch on Play for everyone 💙", "🚀 Open"),
        "vote_1": ("👍 Interesting", None), "vote_0": ("🔕 Don't send", None),
        "santa_drawn": ("🎅 The draw is done: <b>{title}</b>\n🎁 See who you're giving to", "🎁 See"),
        "santa_open": ("🎅 <b>{org}</b> is playing Secret Santa\n🎁 Write your wishlist and you are in{terms}", "🎄 Play"),
        "santa_soon": ("⏳ <b>{org}</b>'s Secret Santa: wishlists until {until}\n🎁 Write yours and you are in{terms}", "🎄 Play"),
        "santa_nudge": ("🎅 <b>{org}</b> is waiting for your Secret Santa wishlist\n🎁 Write it and you are in{terms}", "🎄 Play"),
        "santa_few": ("🎅 Wishlists for <b>{title}</b> are closed, and only {n} are in\n⏳ It takes at least three: extend the deadline and the draw runs by itself", "Open"),
        "santa_eve": ("🎄 Gift day is tomorrow: <b>{title}</b>\n🗓 {when}{where}", "🎁 Who I'm giving to"),
        "santa_changed": ("🎅 <b>{title}</b>: the person you're giving to has changed\n🎁 See who you're giving to now", "🎁 See"),
        "santa_wish": ("🎅 <b>{title}</b>: the wishlist of the person you're giving to was updated\n🎁 See what it says now", "🎁 See"),
        "santa_msg": ("🎅 <b>{title}</b>: your Secret Santa wrote to you\n💬 Read it and reply in the game", "💬 Open"),
        "santa_reply": ("🎅 <b>{title}</b>: the person you're giving to wrote to you\n💬 Read it and reply in the game", "💬 Open"),
        "santa_two": ("🎅 <b>{title}</b>: two of you are left in the game\n🎁 You give to each other", "🎁 Open"),
        "santa_alone": ("🎅 <b>{title}</b>: nobody but you is left in the game\n🎁 The game is over for you, write to the organizer", "Open"),
        "santa_wait": ("🎅 Wishlists for <b>{title}</b> are closed, and there was no draw\n⏳ Run it yourself or extend the deadline: then it runs by itself", "Open"),
        "santa_late": ("🎅 It's gift day for <b>{title}</b>, and there was no draw\n⏳ Run it in the game if everyone is there", "Open"),
        "team_ask_no": ("💙 You can't come to <b>{title}</b> as a guest this time: you're on the team.", "Open the event"),
        "friend_request": ("🙋 <b>{name}</b> wants to be friends on KBTU App", "Reply"),
        "crew_added": ("🎫 <b>{org}</b> asks you to help at the door: <b>{title}</b>\n🗓 {when} · {place}\nThe scanner is on the event's card.", "Open"),
        "volunteer_yes": ("🙌 You're a volunteer at <b>{title}</b> ({org})!\n🗓 {when} · {place}\nThe organizers will tell you what to do.", "Open"),
        "volunteer_no": ("🙏 <b>{title}</b> ({org}) has enough volunteers already. Thanks for offering! Come as a guest.", "Open"),
        "team_placed": ("🤝 You have a team for <b>{title}</b>\n🗓 {when} · {place}\nSee who's in it.", "My team"),
        "team_removed": ("💙 The captain took you off the team for <b>{title}</b>. You're still signed up: make a team or wait, the app will find you another.", "Open the event"),
        "team_missed": ("💙 The ticket for <b>{title}</b> is yours, but the team from the link has no room left: it filled up or broke up. Make your own team or wait, the app will find you another.", "Open the event"),
        "team_left": ("💙 A player left your team for <b>{title}</b>. Invite someone new by your link.", "Open the event"),
        "team_consent": ("🤝 To get into a team at <b>{title}</b>, agree to taking part in teams.\nIt's one tap in the app.", "Open"),
        "leaders_invite": ("📣 {org} invites club leaders: <b>{title}</b>\n🗓 {when} · {place}\nAnswer in the app: coming or not.", "Answer"),
        "cohost_invite": ("🤝 <b>{host}</b> invites <b>{org}</b> to host an event together. The details and your answer are in Studio.", "Open Studio"),
        "cohost_changed": ("✏️ <b>{host}</b> changed the event you're hosting together.", "Open"),
        "cohost_yes": ("🤝 <b>{org}</b> hosts <b>{title}</b> together with <b>{host}</b>. The event now shows on both clubs' pages.", "Open"),
        "cohost_no": ("🙏 <b>{org}</b> can't host <b>{title}</b> together with <b>{host}</b>.", "Open"),
        "cohost_removed": ("✂️ <b>{host}</b> hosts <b>{title}</b> without <b>{org}</b> now.", "Open"),
        "cohost_left": ("✂️ <b>{org}</b> no longer hosts <b>{title}</b> together with <b>{host}</b>.", "Open"),
        "meeting_invite": ("📌 {org}: a required meeting, <b>{title}</b>\n🗓 {when} · {place}\nAnswer in the app: coming or not (if not, say why).", "Answer"),
        "friend_invite": ("🎟 <b>{name}</b> invites you to <b>{title}</b>\n🗓 {when} · {place}", "Take a look"),
        "friend_new": ("🤝 You and <b>{name}</b> are friends now — you'll each see where the other is going", "Open"),
        "broadcast": ("📣 {org}: <b>{title}</b>", "Read"),
        "important": ("❗️ {org}: <b>{title}</b>", "Read"),
        "event_update": ("📣 An update on <b>{title}</b> from {org}", "Open"),
        "rate": ("💬 How was <b>{title}</b>? Rate it in one tap — the club only sees the average.", "Rate"),
        "anon_feedback": ("📝 New anonymous feedback about the app", "Open feedback"),
        "helper_offer": ("🤝 Someone wants to help the app", "Open"),
        "ai_pace": ("⚠️ <b>{name}</b>: at this pace it will be at {pct}% by the reset. Start by {by}", "Open"),
        "ai_act": ("⏰ <b>{name}</b>: time to start, under a day of slack. At this pace it will be at {pct}% by the reset", "Open"),
        "ai_late": ("🚨 <b>{name}</b>: too late to finish by the reset, about {pct}% expected", "Open"),
        "research_launch": ("📊 Studies are now in KBTU App: take the first survey and propose your own", "Research"),
        "club_application": ("🆕 An application for a new club: <b>{name}</b>", "Open applications"),
        "club_path": ("✅ <b>{name}</b> is at the top and is asking for official status", "Open applications"),
        "event_reported": ("🚨 3 people reported an event. Open it and decide: keep it or take it down.", "Open reports"),
        "santa_reported": ("🚨 A Secret Santa chat was reported. Open it and look into it.", "Open reports"),
        "club_top": ("🏔 <b>{name}</b> reached the top: time to make its lanyard", "Open the club"),
        "club_yes": ("🎉 <b>{name}</b> is open and you're its President! Gather your team and publish the first event.", "Open the club"),
        "club_emoji": ("✏️ Emoji are no longer allowed in club names, so we removed them from yours: it is now <b>{name}</b>. Sorry for the trouble! You can pick the club's emoji in its look instead.", "Open the club"),
        "club_handover": ("👑 You are now the President of <b>{name}</b>: the previous President deleted their account.", "Open the club"),
        "club_official": ("✅ <b>{name}</b> is now an official club. Congratulations to the team!", "Open the club"),
        "club_unofficial": ("ℹ️ <b>{name}</b> is a student initiative again: the official club mark was taken off. Events and the team stay; paid events, the events channel and a message to followers about every event come with the mark.", "Open the club"),
        "club_no": ("📝 The application for <b>{name}</b> wasn't approved for now. The reason is in the app.", "See"),
        "achievement": ("🏅 A new award: <b>{name}</b>{tier}", "See it"),
        "photo_report": ("📸 Photos from <b>{title}</b> are in the album: {n} so far. Add yours!", "See the photos"),
        "photo_call": ("📸 Were you at <b>{title}</b>? Add your photos to its album: everyone who came will see them.", "Add photos"),
        "u18_leave": ("🔞 The organizers ask guests under 18 to leave the venue now. Thank you for understanding.", "Open the event"),
        "comment_question": ("💬 A new question under <b>{title}</b>", "Answer"),
        "comment_answer": ("💬 {org} answered your question under <b>{title}</b>", "See"),
        "comment_reply": ("💬 Someone replied to your comment under <b>{title}</b>", "View"),
        "delete_soon": ("🗑 Your KBTU App account will be deleted on <b>{when}</b>: tickets, awards, friends, clubs. Changed your mind? Open the app and tap “Keep my account”.", "Keep my account"),
        "chat_pick": ("💬 Pick a channel or group worth adding to the chats catalog with the buttons below. Or just send its @username here.", None),
        "chat_buttons": ("📢 Pick a channel", "👥 Pick a group"),
        "chat_signin": ("🔑 To suggest a chat, sign in to KBTU App first.", "🚀 Open KBTU App"),
        "chat_sent": ("✅ Got it: {item}. Sent for moderation — it'll show up in the app soon.", None),
        "chat_exists": ("👌 Already in the app: {item}.", None),
        "chat_waiting": ("⏳ Already in moderation: {item}. It'll show up in the app soon.", None),
        "chat_limit": ("⏳ That's enough for today — you can suggest more tomorrow 🙂", None),
        "chat_private": ("🔗 Send the chat's @username or a link to it — an invite link t.me/+… works too.", None),
        "chat_invite": ("🔒 That's a private chat — send its invite link here (t.me/+…) and I'll pass it on for review.", None),
        "chat_later": ("⏳ Telegram didn't answer just now — try again in a minute.", None),
        "chat_notchat": ("🤔 Couldn't find such a channel or group. Check the @username.", None),
        "chats_sent": ("✅ Got it, sent for moderation — they'll show up in the app soon:", None),
        "chats_exists": ("👌 Already in the app:", None),
        "chats_waiting": ("⏳ Already in moderation:", None),
        "chats_notchat": ("🤔 Not found in Telegram: {n}. Check the links.", None),
        "chats_limit": ("⏳ That's enough for today — send the rest ({n}) tomorrow 🙂", None),
        "chats_later": ("⏳ Telegram didn't answer about {n} — send them again in a minute.", None),
        "ask_match": ("🙋 A request matches your skills. Details are in the app.", "Open"),
        "ask_stopped": ("🔕 Got it, no more requests like this. You can turn them back on in KBTU App.", None),
        "feedback_off": ("🔕 Don't send", None),
        "feedback_disabled": ("🔕 Notifications of this type are off.", "Undo"),
        "feedback_enabled": ("🔔 Notifications of this type are back on.", None),
        "contact_ask": ("🤝 {name} wants to help with “{title}”. Accept, and you both get each other's contact details.", None),
        "contact_subj": ("📚 {name} wants to study “{title}” with you. Accept, and you both get each other's contact details.", None),
        "contact_ask_plain": ("🤝 {name} wants to get in touch. Accept, and you both get each other's contact details.", None),
        "contact_buttons": ("✅ Accept", "Decline"),
        "contact_ok": ("✅ You're in touch with {name}. Go ahead and write!", "✍️ Write"),
        "contact_yes": ("✅ Accepted: you both have each other's contact details now.", None),
        "contact_no": ("🙅 Declined. They won't be told.", None),
        "contact_gone": ("🚪 This one isn't open any more.", None),
        "contact_withdrawn": ("↩️ The offer was withdrawn.", None),
        "announce_yes": ("🙌 Thanks! We'll send you more like this.", None),
        "announce_no": ("👌 Thanks, got it — we won't.", None),
        "ask_hidden": ("🙈 Your request “{title}” is hidden: {why}.", "Open"),
        "appeal_answer": ("📮 The Student Government answered your appeal.", "Open"),
        "ask_answer": ("💬 Your question has an answer.", "Open"),
        "sched_signin": ("🔑 To load your schedule, sign in to KBTU App with Microsoft first.", "🚀 Open KBTU App"),
        "sched_ok": ("🗓 Done: {n} classes in your week. Check them in the app.", "🗓 Check in the app"),
        "sched_not": ("🤔 There's no week's schedule in this file. Open Schedule on the portal and save that page.", None),
        "sched_bad": ("⚠️ Couldn't read the file. Save the page again (iPhone: Web Archive, Android: Download page) and send it here.", None),
        "sched_other": ("🔒 This is another student's schedule: the name on the page isn't yours. Only your own can be loaded.", None),
        "sid_page_clash": ("🪪 A schedule page carries a student ID another account holds. See the audit log: sid_page_taken.", None),
        "sched_big": ("📦 The file is too big: save just the schedule page.", None),
        "sched_same": ("🗓 Same language: {language}.", None),
        "sched_added": ("🗓 New language added: {language}. Your schedule's languages: {languages}.", None),
        "sched_nochange": ("🗓 Nothing changed in your week.", None),
        "sched_changed": ("🗓 Your week is updated, changes: {n}.", None),
        "chat_suggested": ("💬 Suggested chats waiting for review: {n}", "Open"),
        "chat_approved": ("✅ {item} is in the app now — thanks!", "💬 Open chats"),
        "backup_failed": ("⚠️ For the second night in a row the database copy didn't reach the cloud (R2). Check the server logs: the \"offsite\" lines.", None),
        "backup_ok": ("✅ The database copy reaches the cloud (R2) again: backups are working.", None),
        "userbot_off": ("⚠️ The channels' userbot has been quiet for over two hours: club channel posts aren't being copied into the news. Check the server logs (the \"userbot\" lines); if the session ended, sign in again: tools/userbot_login.py.", None),
        "userbot_ok": ("✅ The channels' userbot is back: club channel posts are being copied again.", None),
        "prefill_other_id": ("⚠️ Initiation list: user #{user} signed in with Microsoft using an email address from the list, but their student ID differs from the list's. The list's data was filled in anyway: check it's the same person.", None),
        "prefill_id_held": ("⚠️ Initiation list: user #{user} signed in with Microsoft using an email address from the list, and the list's student ID is held by user #{holder}. The list's data was filled in: check who is who.", None),
        "auto_event": ("🗓 We found an event in <b>{org}</b>'s channel and made a draft in Studio: check the date and place, then publish.", "Check"),
        "group_event": ("🗓 <b>{org}</b>'s group planned a meetup. Its draft is in Studio: check it, then publish.", "Check"),
        "event_review": ("📝 A member proposed an event in <b>{org}</b>. Have a look, then approve or return it.", "Review"),
        "event_approved": ("✅ Your event in <b>{org}</b> is approved and published.", "Open"),
        "event_returned": ("↩️ Your event in <b>{org}</b> was returned for changes. The reason is in Studio.", "Open"),
        "fwd_draft": ("✅ Got it! A draft event for <b>{org}</b> is ready, every field filled. Check them, then publish.", "✏️ Open the editor"),
        "fwd_published": ("✅ Got it! This <b>{org}</b> event is in Afisha already.", "Open"),
        "fwd_suggested": ("📨 Got it! We sent the event to <b>{org}</b>'s team: they publish it. I'll tell you if they approve.", "Club"),
        "fwd_pick": ("🗂 Which club is this event for?", None),
        "fwd_noclub": ("🤔 I couldn't tell whose announcement this is. Forward it from the club's channel.", "Open"),
        "fwd_not": ("🤔 I found no upcoming event with a date and time here. Create it in Studio.", "Open"),
        "fwd_limit": ("⏳ That's enough announcements for today. Send more tomorrow.", None),
        "fwd_full": ("⏳ <b>{org}</b> has many suggested events waiting for an answer. Try later.", None),
        "fwd_later": ("⏳ I couldn't read the announcement. Forward it again a bit later.", None),
        "fwd_signin": ("👋 To send announcements, sign in to the app with KBTU.", "Sign in"),
        "fwd_suggest": ("📨 Someone forwarded an event announcement to <b>{org}</b>. The draft waits in Studio: check it, then publish or return it.", "Review"),
        "channel_ask": ("📢 Does <b>{name}</b> have a public Telegram channel? Link it in the club profile and its posts will show up in the app's news by themselves, no reposting needed.", "📢 Link the channel"),
        "sid_free": ("🪪 Student ID <b>{sid}</b> is free now. Open the app and enter it again.", "Open"),
        "lib_report": ("🪑 Someone can't see you at seat <b>{seat}</b>, table <b>{table}</b>.\nAre you here? Answer within 10 minutes or the seat frees up.", "🙋 I'm here"),
        "lib_soon": ("⏳ Seat <b>{seat}</b> at table <b>{table}</b> frees up in 10 minutes. Still there? Scan the QR on the table.", "Open"),
        "lib_still": ("🪑 Seat <b>{seat}</b> at table <b>{table}</b> was freed: nobody found you there. Are you there? Scan the QR on the table.", "Open"),
        "lib_freed": ("✅ Seat <b>{seat}</b> at table <b>{table}</b> is free: nobody answered. Scan the QR to sit.", "Open"),
        "lib_stickers": ("🖨 Table stickers: {room}. Print on A4, one per table.", None),
        "sid_check": ("🪪 Another student gave your student ID <b>{sid}</b>.\n\nCheck it in your profile → My data. If it has a typo, fix it: the ID frees up.", "Check"),
        "id_clash": ("🪪 Two people gave student ID <b>{sid}</b>:\n1. {aname}, {amail}, <a href=\"tg://user?id={aid}\">{atg}</a> — signing in now\n2. {bname}, {bmail}, <a href=\"tg://user?id={bid}\">{btg}</a> — had it before\nAsk both. To move the ID: unlink the second, the first types it again.", None),
        "probation_passed": ("🎉 You passed probation in <b>{org}</b>: you're a full member now!", "Open the club"),
        "meetup_review": ("🧐 People outside {dept} checked in at its meetup. Open Studio to review.", "Open Studio"),
        "meetup_ask": ("🧐 A member with no department checked in at the {dept} meetup. Are they yours? Other scans are in Studio too.", "Open Studio"),
        "removal_ask": ("🙋 {by} asks to remove <b>{name}</b> from {org}{ban}. Decide in the app.", "Open the team"),
        "tgc_warn": ("🎓 Only students registered in KBTU App can comment here. Your comment is saved for 1 hour: register, and it will be waiting for you in the app.", "Register"),
        "tgc_warn_plain": ("🎓 Only students registered in KBTU App can comment here.", "Register"),
        "tgc_report_ok": ("🛡 Report received, the moderators will look at the comment. Nobody will know who reported it.", None),
        "tgc_closed": ("🚫 You abused reports, so reporting is closed for you. If that's a mistake, write to support: @Sowers.", None),
        "tgc_removed": ("🛡 Your comment in the channel's discussion was removed after reports and is now under a moderator's review.", None),
        "tgc_confirmed": ("🛡 Your comment was removed for breaking: {rule}.", None),
        "tgc_back": ("↩️ A moderator checked: your comment was deleted by mistake. You can post it again; here is the text:", None),
        "tgc_queue": ("🛡 Telegram comments waiting for a moderator: {n}. Over a day: {old}.", "Open"),
        "tgc_delete_failed": ("🛡 The bot couldn't remove a comment. If it's still in the thread, remove it manually in Telegram.", "Open"),
        "tgc_raid": ("⚠️ A raid on the channel's comments: over 5 strangers in a minute. The bot deletes their comments and bans them silently, without warnings.", None),
        "tgc_good": ("🏅 {name} often reports comments in Telegram, and the moderators agreed every time. You could offer them moderator status: your call.", "Profile"),
        "fch_gone": ("🗑 The author deleted this post.", None),
        "fch_removed": ("🚫 A moderator removed this post.", None),
        "fch_moved": ("🔁 This post was published in the channel again.", None),
        "fch_reply_answer": ("💬 Someone answered your anonymous reply in the comments.", "Open the post"),
        "fch_comments": ("💬 There are new comments on your post.", "Open forum"),
        "forum_week": ("🗞 The week in the Forum: {posts} new posts.", "Open the forum"),
        "forum_week_polls": ("🗞 The week in the Forum: {posts} new posts.\n📊 Open polls: {polls}.", "Open the forum"),
        "forum_week_only_polls": ("📊 Open polls in the Forum: {polls}.", "Open the forum"),
        "fch_reply_gone": ("🗑 The comment you replied to anonymously was deleted, so the reply wasn't sent.", "Open the post"),
        "fch_posted": ("🙌 A moderator approved your post: it is out in the forum channel.", "Open the post"),
        "fch_declined": ("🚫 A moderator didn't let your post through: it doesn't fit the forum's rules.", "Open the forum"),
        "fch_reply_removed": ("🚫 A moderator removed this reply.", None),
        "fch_reply_deleted": ("🗑 The author deleted this reply.", None),
        "fch_reply_queue": ("🛡 Authors' anonymous replies in the comments wait for a moderator (reports or a check): {n}.", "Open"),
        "fch_appeal": ("🛡 {n} post waits for your decision: its author disagrees with the AI. Open it and decide: publish it or not.", "Open"),
        "fch_appeal_one": ("🛡 {n} posts wait for your decision: their authors disagree with the AI. Open them and decide on each: publish or not.", "Open"),
        "fch_appeal_few": ("🛡 {n} posts wait for your decision: their authors disagree with the AI. Open them and decide on each: publish or not.", "Open"),
        "fch_appeal_many": ("🛡 {n} posts wait for your decision: their authors disagree with the AI. Open them and decide on each: publish or not.", "Open"),
    },
}


# why a receipt looks wrong, as the student reads it (the flags of logic.seats._receipt_flags)
# "Support the app" in Telegram Stars (logic/stars.py): the invoice's title (32 characters at most) and description (255)
STARS_INVOICE = {
    "ru": ("Поддержка KBTU App", "Добровольная поддержка. Сумма и платёж сохраняются в твоём личном итоге для медали SPONSOR. Публикация имени — только с твоего согласия."),
    "kk": ("KBTU App-ті қолдау", "Ерікті қолдау. Сома мен төлем SPONSOR медалі үшін жеке қорытындыңда сақталады. Атың тек келісіміңмен жарияланады."),
    "en": ("Support KBTU App", "Voluntary support. Your payment and amount are saved in your private total for the SPONSOR medal. Your name is published only with your consent."),
}
# shown by Telegram when a pre-checkout is refused (bot._checkouts)
STARS_REFUSED = {"ru": "Не получилось. Попробуй ещё раз.", "kk": "Болмады. Қайта көр.", "en": "That didn't work. Please try again."}


RECEIPT_WHY = {
    "ru": {"ocr_unavailable": "распознавание чеков недоступно, организатору нужно проверить платёж",
           "duplicate": "этот чек уже присылали", "unreadable": "не похоже на чек Kaspi", "amount_short": "сумма меньше цены",
           "amount_over": "сумма не совпадает с ценой", "recipient_mismatch": "другой получатель", "too_early": "чек старше самого события"},
    "kk": {"ocr_unavailable": "чекті автоматты түрде оқу қолжетімсіз, төлемді ұйымдастырушы тексеруі керек",
           "duplicate": "бұл чекті бұрын жіберген", "unreadable": "Kaspi чегіне ұқсамайды", "amount_short": "сома бағадан аз",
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


# why a forum request was hidden, said to its author (forum.hide_ask)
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


def bot_message(lang: str, kind: str, **fields: object) -> tuple[str, str | None]:
    text, button = pick(BOT, lang)[kind]
    return text.format(**{k: html.escape(str(v)) for k, v in fields.items()}), button


def broadcast_message(lang: str, name: str) -> tuple[str, str] | None:
    try:
        text, button = bot_message(lang, name)
    except (KeyError, ValueError, IndexError):  # missing template or a field the CLI cannot supply
        return None
    return (text, button) if button else None


# a club's group moderated for swearing (bot_groups._swear, logic/chatmod.py): warn and mute name nobody and count nothing in
# public (a "2 of 3" under a name shames); on, off: the President's or Vice's language, the rest: the sender's
SWEAR = {
    "ru": {"on": "🧹 Фильтр мата включён. Сообщения с матом удаляются, за каждое — предупреждение. Три за неделю — час без сообщений.",
           "off": "Фильтр мата выключен.",
           "warn": "Сообщение удалено: в нём мат. За повторный мат — час без сообщений.",
           "mute": "Сообщение удалено: в нём мат. Его автор час не сможет писать."},
    "kk": {"on": "🧹 Балағат сүзгісі қосылды. Балағаты бар хабарламалар өшіріледі, әрқайсысына — ескерту. Аптасына үшеу — бір сағат хабарламасыз.",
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
    return text.format(item=chat_item(lang, kind, title, True)), button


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


# The attendee list as a CSV: headers and statuses in the organizer's language.
# "Year of study", not "course", in what DMP reads (their rule for forms: KBTU has years of study, not courses).
CSV_HEAD = {
    "ru": ("Фамилия", "Имя", "Отчество", "Фамилия (латиницей)", "Имя (латиницей)", "Отчество (латиницей)", "Telegram", "ID студента", "Год обучения", "Школа", "Почта", "Телефон", "Статус", "Записался", "Пришёл", "Записан у входа", "Отмечен вручную"),
    "kk": ("Тегі", "Аты", "Әкесінің аты", "Тегі (латынша)", "Аты (латынша)", "Әкесінің аты (латынша)", "Telegram", "Студент ID", "Курс", "Мектеп", "Пошта", "Телефон", "Мәртебе", "Жазылды", "Келді", "Кіреберісте тіркелді", "Қолмен белгіленді"),
    "en": ("Last name", "First name", "Middle name", "Last name (Latin)", "First name (Latin)", "Middle name (Latin)", "Telegram", "Student ID", "Year of study", "School", "Email", "Phone", "Status", "Registered", "Came", "Signed up at the door", "Checked in by hand"),
}
CSV_STATUS = {
    "ru": {"going": "идёт", "hold": "ждёт оплату", "waitlist": "лист ожидания", "yes": "да"},
    "kk": {"going": "барады", "hold": "төлемді күтуде", "waitlist": "күту тізімі", "yes": "иә"},
    "en": {"going": "going", "hold": "awaiting payment", "waitlist": "waitlist", "yes": "yes"},
}
CSV_CAPTION = {"ru": "Участники: {title}", "kk": "Қатысушылар: {title}", "en": "Attendees: {title}"}


def _cell(v) -> str:
    """A cell a spreadsheet would run as a formula (= + - @, or a tab or CR before one) gets a leading quote; a phone
    number shows the same."""
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


REGISTRY_HEAD = {
    "ru": ("Клуб", "Роль", "Фамилия", "Имя", "Отчество", "Фамилия (латиницей)", "Имя (латиницей)", "Отчество (латиницей)", "ID студента", "Год обучения", "Школа", "В клубе с", "Telegram", "Почта", "Телефон"),
    "kk": ("Клуб", "Рөл", "Тегі", "Аты", "Әкесінің аты", "Тегі (латынша)", "Аты (латынша)", "Әкесінің аты (латынша)", "Студент ID", "Курс", "Мектеп", "Клубқа қосылған күні", "Telegram", "Пошта", "Телефон"),
    "en": ("Club", "Role", "Last name", "First name", "Middle name", "Last name (Latin)", "First name (Latin)", "Middle name (Latin)", "Student ID", "Year of study", "School", "Member since", "Telegram", "Email", "Phone"),
}
REGISTRY_CAPTION = {"ru": "Реестр клубов KBTU App", "kk": "KBTU App клубтар тізілімі", "en": "KBTU App club registry"}


def registry_csv(lang: str, people) -> tuple[str, bytes, str]:
    """Every roster (DMP): the same rules as on screen — contacts only of Presidents and Vices."""
    lang = lang if lang in REGISTRY_HEAD else "ru"
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    w.writerow(REGISTRY_HEAD[lang])
    day = lambda ts: time.strftime("%Y-%m-%d", time.gmtime(ts + 5 * 3600)) if ts else ""  # noqa: E731
    roles = {"president": "President", "vice": "Vice", "head": "Head", "member": "Member"}  # English in every language, as in the app
    for p in people:
        lead = p["role"] in ("president", "vice")
        w.writerow([_cell(x) for x in (p["club"], roles[p["role"]], p["last_name"], p["first_name"], p["middle_name"], p["last_lat"],
                                       p["first_lat"], p["middle_lat"], p["student_id"], p["course"], p["school"],
                                       day(p["joined_at"]), p["tg_username"] if lead else "", p["email"] if lead else "", p["phone"] if lead else "")])
    return "kbtu-clubs.csv", ("\ufeff" + out.getvalue()).encode(), REGISTRY_CAPTION[lang]


MEMBERS_HEAD = {
    "ru": ("Фамилия", "Имя", "Фамилия (латиницей)", "Имя (латиницей)", "Telegram", "Год обучения", "Школа", "Роль", "Должность", "Отдел", "В клубе с"),
    "kk": ("Тегі", "Аты", "Тегі (латынша)", "Аты (латынша)", "Telegram", "Курс", "Мектеп", "Рөл", "Лауазым", "Бөлім", "Клубқа қосылған күні"),
    "en": ("Last name", "First name", "Last name (Latin)", "First name (Latin)", "Telegram", "Year of study", "School", "Role", "Position", "Department", "Member since"),
}
MEMBERS_CAPTION = {"ru": "Состав клуба: {org}", "kk": "Клуб құрамы: {org}", "en": "Club members: {org}"}
MEMBERS_GUESS = {"ru": "* латиница подобрана автоматически: человек её не указал, проверь перед официальными документами",
                 "kk": "* латынша автоматты түрде жазылды: адам оны көрсетпеген, ресми құжаттар алдында тексер",
                 "en": "* Latin spelling generated automatically: the person never gave one; check it before using it in official documents"}
# passport-style Latin for a name the person never typed in Latin (Settings fixes it); Kazakh letters too
_LAT = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяәғқңөұүһі",
                ["a", "b", "v", "g", "d", "e", "e", "zh", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t", "u", "f", "kh", "ts", "ch",
                 "sh", "shch", "", "y", "", "e", "yu", "ya", "a", "g", "k", "n", "o", "u", "u", "h", "i"]))


def latin(name: str | None) -> str:
    """Нурматов -> Nurmatov, Даулетұлы -> Dauletuly: each letter, the word's first capitalized; Latin input as is."""
    out = "".join(_LAT.get(ch.lower(), ch) for ch in (name or ""))
    return "-".join(w[:1].upper() + w[1:] for w in out.split("-"))


def _guess(name: str | None) -> str:
    """A made-up Latin spelling, starred (a wrong one would look real on a certificate: Nurasyl vs the person's Nurassyl)."""
    return latin(name) + "*" if name else ""


def members_csv(lang: str, org: str, people) -> tuple[str, bytes, str]:
    """A club's roster for its Vice+ (logic.members_export): as attendees_csv, UTF-8 with a BOM and ';'. The owner
    (Nov 5): no middle name, Latin made up when missing, the school short, a column nobody has left out."""
    from .logic.account import school_slug
    from .logic.clubs import SCHOOLS
    lang = lang if lang in MEMBERS_HEAD else "ru"
    abbr = {x["slug"]: x[lang].get("abbr") or x["short"] for x in SCHOOLS}
    day = lambda ts: time.strftime("%Y-%m-%d", time.gmtime(ts + 5 * 3600)) if ts else ""  # noqa: E731
    roles = {"president": "President", "vice": "Vice", "head": "Head", "member": "Member"}  # English in every language, as in the app
    table = [MEMBERS_HEAD[lang]]
    for p in people:
        title = (p["title_kk"] if lang == "kk" else p["title_en"] if lang == "en" else None) or p["title"]
        table.append([_cell(x) for x in (p["last_name"], p["first_name"], p["last_lat"] or _guess(p["last_name"]), p["first_lat"] or _guess(p["first_name"]),
                                         p["tg_username"], p["course"], abbr.get(school_slug(p["school"]), p["school"]), roles[p["role"]], title, p["dept"],
                                         day(p["joined_at"]))])
    guessed = any(str(c).endswith("*") for r in table[1:] for c in r[2:4])
    keep = [i for i in range(len(table[0])) if any(r[i] for r in table[1:])]  # an empty column says nothing
    out = io.StringIO()
    csv.writer(out, delimiter=";").writerows([r[i] for i in keep] for r in table)
    return "members.csv", ("\ufeff" + out.getvalue()).encode(), (MEMBERS_CAPTION[lang].format(org=org)[:800] + ("\n" + MEMBERS_GUESS[lang] if guessed else ""))


def attendees_csv(lang: str, title: str, people) -> tuple[str, bytes, str]:
    """(file name, the file, caption): UTF-8 with a BOM and ';' so Excel opens it right in Russian and Kazakh."""
    st, out = CSV_STATUS[lang], io.StringIO()
    w = csv.writer(out, delimiter=";")
    # the event's own questions at sign-up, a column each, in the order they were first answered
    answers = [dict((x["q"], x["a"]) for x in json.loads(p["answers"])) if p["answers"] else {} for p in people]
    asked = list(dict.fromkeys(q for a in answers for q in a))
    w.writerow([*CSV_HEAD[lang], *(_cell(q) for q in asked)])
    stamp = lambda ts: time.strftime("%Y-%m-%d %H:%M", time.gmtime(ts + 5 * 3600)) if ts else ""
    for p, a in zip(people, answers):
        w.writerow([_cell(x) for x in (p["last_name"], p["first_name"], p["middle_name"], p["last_lat"], p["first_lat"], p["middle_lat"], p["tg_username"], p["student_id"], p["course"], p["school"], p["email"],
                                       p["phone"], st[p["status"]], stamp(p["created_at"]), stamp(p["checked_in_at"]), st["yes"] if p["walk_in"] else "",
                                       st["yes"] if p["checkin_manual"] else "", *(a.get(q, "") for q in asked))])
    return "attendees.csv", ("\ufeff" + out.getvalue()).encode(), CSV_CAPTION[lang].format(title=title)[:1000]


GUEST_LIST_HEAD = {
    "ru": ("Имя", "Команда", "Пришёл", "Время", "Откуда"),
    "kk": ("Аты", "Команда", "Келді", "Уақыты", "Қайдан"),
    "en": ("Name", "Team", "Came", "Time", "From"),
}
GUEST_LIST_FROM = {
    "ru": {"list": "список", "app": "приложение", "walk": "добавлен на входе", "yes": "да", "no": "нет"},
    "kk": {"list": "тізім", "app": "қосымша", "walk": "кіреберісте қосылды", "yes": "иә", "no": "жоқ"},
    "en": {"list": "list", "app": "app", "walk": "added at the door", "yes": "yes", "no": "no"},
}
GUEST_LIST_CAPTION = {"ru": "Список гостей: {title}", "kk": "Қонақтар тізімі: {title}", "en": "Guest list: {title}"}


def guest_list_csv(lang: str, title: str, people) -> tuple[str, bytes, str]:
    """The door's list after the event (organizing.guest_list_export): as attendees_csv, UTF-8 with a BOM and ';'."""
    lang = lang if lang in GUEST_LIST_HEAD else "ru"
    out, f = io.StringIO(), GUEST_LIST_FROM[lang]
    w = csv.writer(out, delimiter=";")
    w.writerow(GUEST_LIST_HEAD[lang])
    stamp = lambda ts: time.strftime("%Y-%m-%d %H:%M", time.gmtime(ts + 5 * 3600)) if ts else ""  # noqa: E731
    for p in people:
        w.writerow([_cell(x) for x in (p["name"], p["team"], f["yes"] if p["at"] else f["no"], stamp(p["at"]),
                                       f["walk"] if p["walkIn"] else f["app"] if p["app"] else f["list"])])
    return "guests.csv", ("\ufeff" + out.getvalue()).encode(), GUEST_LIST_CAPTION[lang].format(title=title)[:1000]


TEAM_LOG_HEAD = {
    "ru": ("Полное имя", "Событие", "Дата", "Отметка", "Комментарий"),
    "kk": ("Толық аты-жөні", "Іс-шара", "Күні", "Белгі", "Пікір"),
    "en": ("Full name", "Event", "Date", "Mark", "Comment"),
}
TEAM_LOG_MARKS = {
    "ru": {"present": "Присутствовал", "late": "Опоздал", "absent": "Отсутствовал", "excused": "Уважительная причина"},
    "kk": {"present": "Қатысты", "late": "Кешікті", "absent": "Қатыспады", "excused": "Себепті"},
    "en": {"present": "Present", "late": "Late", "absent": "Absent", "excused": "Excused"},
}
TEAM_LOG_CAPTION = {"ru": "Журнал команды: {org}", "kk": "Команда журналы: {org}", "en": "Team log: {org}"}


def team_log_csv(lang: str, org: str, people) -> tuple[str, bytes, str]:
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    w.writerow(TEAM_LOG_HEAD[lang])
    for name, title, ts, status, comment in people:
        day = time.strftime("%Y-%m-%d", time.gmtime(ts + 5 * 3600)) if ts is not None else ""  # Almaty
        w.writerow([_cell(x) for x in (name, title, day, TEAM_LOG_MARKS[lang][status], comment)])
    return "team-log.csv", ("\ufeff" + out.getvalue()).encode(), TEAM_LOG_CAPTION[lang].format(org=org)[:1000]


# DMP takes one Russian memo per week with numbered requests and a three-language signature.
# Send it from the sender's KBTU address on Wednesday between 09:00 and 18:00.
MEMO_TO = "youth_policy@kbtu.kz"
WEEKDAYS_RU = ("понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье")
MEMO_SIDES = {"tole": "Толе би", "kazybek": "Казыбек би", "abylai": "Абылай хана"}

# Group requests by event so DMP can review them in one memo with one signature block per language.
MEMO2_TO = "Департаменту по Молодежной Политике"
MEMO2_TITLE = ("Служебная записка", "Комплексная служебная записка")  # one event / two or more
MEMO2_INTRO = ("Студенческая организация «{org}» планирует проведение мероприятия {events}. В связи с этим просим Вас:",
               "Студенческая организация «{org}» планирует проведение мероприятий: {events}. В связи с этим просим Вас:")
MEMO2_EVENT = "«{title}» {day} г."                       # The day value omits the year suffix because the template supplies it.
MEMO2_FOR = {"event": "В целях проведения мероприятия «{title}» ({when}) просим Вас:",
             "meeting": "В целях проведения собрания «{title}» ({when}) просим Вас:"}  # only with two or more events
MEMO2_SIGN = {"kk": ("Ізгі құрметпен,", "«{org}» студенттік ұйымының {pos}"),
              "ru": ("С уважением,", "{pos} студенческой организации «{org}»"),
              "en": ("Kind regards,", "{pos} of the student organization “{org}”")}  # each block: these, name, phone
MEMO2_SIGN_SPLIT = "-------"
# the sender's position in the three blocks: a level, or a club role whose name has one of the words (any language)
MEMO2_POS = {"president": {"kk": "президенті", "ru": "Президент", "en": "President"},
             "vice": {"kk": "вице-президенті", "ru": "Вице-президент", "en": "Vice President"},
             "secretary": {"kk": "хатшысы", "ru": "Секретарь", "en": "Secretary"},
             "manager": {"kk": "менеджері", "ru": "Менеджер", "en": "Manager"},
             "head": {"kk": "бағыт жетекшісі", "ru": "Руководитель направления", "en": "Head of Department"},
             "member": {"kk": "мүшесі", "ru": "Член", "en": "Member"}}
MEMO2_POS_WORDS = {"secretary": ("secretar", "секретар", "хатшы"), "vice": ("vice", "вице"), "president": ("president", "президент"),
                   "manager": ("manager", "менеджер"), "head": ("head", "руковод", "жетекші", "басшы")}  # checked in this order
MEMO2_ROOM_EXTRA = {"projector": "проектором", "board": "доской"}  # Use the instrumental case after the room's "with" phrase.
MEMO2_DORM = "Разрешить проведение мероприятия в студенческом общежитии KBTU Jastar City"
MEMO2_DORM_SIDES = {"turgut": "Тургут Озала", "karimov": "Ислама Каримова"}  # Use the genitive case after the wording for the dorm entrance.
MEMO2_GUESTS_DORM = "Разрешить вход гостям (по списку) в студенческое общежитие KBTU Jastar City со стороны улицы {side}:"
MEMO2_PROVIDE = {"jbl": "колонку JBL PartyBox", "tables": "столы: {n} шт.", "chairs": "стулья: {n} шт.", "mixer": "микшер",
                 "cooler": "кулер и стаканы: {n} шт."}   # Items share a single request line before the date, time and place.
MEMO2_PROVIDE_HEAD = "Предоставить: {items}."
MEMO2_QUIET = "Студенты проинструктированы, мешать проведению занятий не будут."  # after a request with the speaker
MEMO2_DENSITY = ("70-100", "110-150", "200-250")
MEMO2_FILM = "Разрешить съёмку в студии КБТУ:"
MEMO2_BLANK = "Студенческая организация «{org}» просит Вас:"  # the memo with nothing from the events: the sender writes it
MEMO2_DATES = "Даты: {dates}"
def channel_post(title: str, org: str, starts: int, ends: int | None, place: str, price: int | None, cancelled: bool,
                 link: str = "") -> str:
    """A public event's post in the events channel (HTML), in no language at all (owner, Nov 4: three languages on
    every line was ugly): the title as the club wrote it, the club, then numbers and marks everyone reads, the date
    as 06.11 and the time as 17:00 (an end too: 17:00-19:00; several days: 06.11-08.11), the place as typed (none
    while it's to be confirmed), 🎟 and the price or Free, then a line linking to the app's sign-up: not a button, Telegram
    hides a post's comments under one. A cancelled one is struck through and has no link."""
    t = time.gmtime(starts + 5 * 3600)
    u = time.gmtime(ends + 5 * 3600) if ends else None
    day, at = f"{t.tm_mday:02d}.{t.tm_mon:02d}", f"{t.tm_hour:02d}:{t.tm_min:02d}"
    if u and (u.tm_year, u.tm_yday) != (t.tm_year, t.tm_yday):
        day += f"–{u.tm_mday:02d}.{u.tm_mon:02d}"
    elif u and ends > starts:
        at += f"–{u.tm_hour:02d}:{u.tm_min:02d}"
    name = html.escape(title)
    lines = [f"❌ <b><s>{name}</s></b>" if cancelled else f"<b>{name}</b>", html.escape(org), "", f"🗓 {day} · {at}",
             *([f"📍 {html.escape(re.sub(r'(?i)^(?:room|rm\.?|ауд(?:\.|итория)?|каб(?:\.|инет)?)\s*(?=\d)', '', place))}"] if place else []),  # "Room 222": 222
             "🎟 " + (f"{price:,}".replace(",", "\u00a0") + "\u00a0₸" if price else "Free"),
             # Use a separate line so the sign-up link is easy to spot.
             # Telegram hides comments on posts with buttons, so link from the text.
             *(["", f'<a href="{html.escape(link)}">KBTU App →</a>'] if link and not cancelled else [])]
    return "\n".join(lines)


CHANNEL_BUTTON = "📝 KBTU App"  # Use the app name so the label works in all three languages.
# the bot's first comment under each event's post in the channel's discussion group: the rules, and the sign-up again
CHANNEL_RULES = ("🤝 Балағатсыз, спамсыз, жарнамасыз.\n"
                 "💬 Без хамства, спама и рекламы.\n"
                 "✌️ No insults, spam or ads.")  # Keep each language to one short line for phones.
# Use the same rules in both channel discussion groups so students see one standard.
FORUM_RULES = CHANNEL_RULES
FORUM_BUTTON = "📱 Открыть · Ашу · Open"  # as CHANNEL_BUTTON: ru · kk · en
FCH_REPLY_SIGN = "🎭 Автор поста"  # the anonymous author's replies in the group (tgc._replies); a Telegram name with it is deleted (tgc.posing)
FCH_REPLY_NICK = "🎭 {nick}"  # Reuse the post's nickname so readers can identify its anonymous author in the thread.
# An anonymous post's nick (fchannel.pick_nick) uses an adjective (masculine,
# feminine, neuter) agreeing with the noun's gender (0 m, 1 f, 2 n). Stored as indexes: APPEND-ONLY, never reorder or
# change a meaning (it renames every post). The app's three languages: web/src/lib/i18n/nicks.ts, the same order
NICK_ADJ = [
    ("Тихий", "Тихая", "Тихое"), ("Весёлый", "Весёлая", "Весёлое"), ("Смелый", "Смелая", "Смелое"),
    ("Мудрый", "Мудрая", "Мудрое"), ("Быстрый", "Быстрая", "Быстрое"), ("Ловкий", "Ловкая", "Ловкое"),
    ("Добрый", "Добрая", "Доброе"), ("Яркий", "Яркая", "Яркое"), ("Звёздный", "Звёздная", "Звёздное"),
    ("Лунный", "Лунная", "Лунное"), ("Солнечный", "Солнечная", "Солнечное"), ("Ночной", "Ночная", "Ночное"),
    ("Утренний", "Утренняя", "Утреннее"), ("Вечерний", "Вечерняя", "Вечернее"), ("Летний", "Летняя", "Летнее"),
    ("Зимний", "Зимняя", "Зимнее"), ("Весенний", "Весенняя", "Весеннее"), ("Осенний", "Осенняя", "Осеннее"),
    ("Степной", "Степная", "Степное"), ("Горный", "Горная", "Горное"), ("Лазурный", "Лазурная", "Лазурное"),
    ("Золотой", "Золотая", "Золотое"), ("Серебряный", "Серебряная", "Серебряное"), ("Изумрудный", "Изумрудная", "Изумрудное"),
    ("Спокойный", "Спокойная", "Спокойное"), ("Задумчивый", "Задумчивая", "Задумчивое"), ("Мечтательный", "Мечтательная", "Мечтательное"),
    ("Любознательный", "Любознательная", "Любознательное"), ("Отважный", "Отважная", "Отважное"), ("Нежный", "Нежная", "Нежное"),
    ("Гордый", "Гордая", "Гордое"), ("Свободный", "Свободная", "Свободное"), ("Юный", "Юная", "Юное"),
    ("Северный", "Северная", "Северное"), ("Южный", "Южная", "Южное"), ("Ясный", "Ясная", "Ясное"),
    ("Тёплый", "Тёплая", "Тёплое"), ("Снежный", "Снежная", "Снежное"), ("Светлый", "Светлая", "Светлое"),
    ("Щедрый", "Щедрая", "Щедрое"),
]
NICK_NOUN = [
    ("Лиса", 1), ("Барс", 0), ("Беркут", 0), ("Сокол", 0), ("Сова", 1), ("Ёж", 0), ("Заяц", 0), ("Белка", 1),
    ("Волк", 0), ("Медведь", 0), ("Кит", 0), ("Дельфин", 0), ("Панда", 1), ("Енот", 0), ("Пингвин", 0), ("Лебедь", 0),
    ("Журавль", 0), ("Ласточка", 1), ("Чайка", 1), ("Тигр", 0), ("Лев", 0), ("Рысь", 1), ("Сайгак", 0), ("Тулпар", 0),
    ("Комета", 1), ("Галактика", 1), ("Планета", 1), ("Метеор", 0), ("Сияние", 2), ("Облако", 2), ("Ветер", 0),
    ("Ручей", 0), ("Река", 1), ("Океан", 0), ("Вулкан", 0), ("Кедр", 0), ("Тюльпан", 0), ("Ромашка", 1), ("Клён", 0),
    ("Эхо", 2),
]


def nick(a: int, n: int) -> str:
    """A post's nick in Russian, the channel's language: "Тихая Лиса"."""
    word, g = NICK_NOUN[n]
    return f"{NICK_ADJ[a][g]} {word}"
# an event's Telegram group (bot_groups.py _group): what the bot says there, in Russian (a group has no one language)
CHAT_LINKED = "✅ Чат привязан к событию «{title}». Записавшиеся найдут ссылку в приложении, бот пускает только их."
CHAT_BAD = "Эта ссылка устарела или не твоя. Нажми «Создать чат» в приложении ещё раз."
CHAT_NO_RIGHTS = "Мне нужны права админа «Пригласительные ссылки». Дай их и нажми «Создать чат» в приложении ещё раз."


def memo_day(ts: int) -> str:
    """'20 ноября 2026 (пятница)' in Almaty time."""
    t = time.gmtime(ts + 5 * 3600)
    return f"{t.tm_mday} {MONTHS['ru'][t.tm_mon - 1]} {t.tm_year} ({WEEKDAYS_RU[t.tm_wday]})"


def _hm(ts: int) -> str:
    t = time.gmtime(ts + 5 * 3600)
    return f"{t.tm_hour:02d}:{t.tm_min:02d}"


def _lines(s: object) -> list[str]:
    return [x.strip() for x in str(s or "").splitlines() if x.strip()]


def _day_of(date: object, fallback: int) -> str:
    """A form's 'YYYY-MM-DD' as the memo writes it (its own day), else the event's."""
    try:
        y, m, d = (int(x) for x in str(date).split("-"))
        return memo_day(calendar.timegm((y, m, d, 12, 0, 0)) - 5 * 3600)
    except (ValueError, OverflowError):
        return memo_day(fallback)


def _num(x: object) -> int | None:
    try:
        n = int(x)  # type: ignore[call-overload]
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def _dates(days: list[str]) -> str:
    """'13, 14, 15 октября и 3 ноября 2026' from 'YYYY-MM-DD' days, grouped by month (a promo over several days)."""
    got = sorted({(int(y), int(m), int(d)) for y, m, d in (x.split("-") for x in days if re.fullmatch(r"\d{4}-\d{2}-\d{2}", x))})
    months: list[tuple[int, int, list[int]]] = []
    for y, m, d in got:
        if months and months[-1][:2] == (y, m):
            months[-1][2].append(d)
        else:
            months.append((y, m, [d]))
    parts = [f"{', '.join(map(str, ds))} {MONTHS['ru'][m - 1]}" for _, m, ds in months]
    return (", ".join(parts[:-1]) + " и " + parts[-1] if len(parts) > 1 else parts[0] if parts else "") + (f" {got[-1][0]}" if got else "")


def memo_asks(e: dict, memo: dict) -> list[str]:
    """One event's requests to DMP, each a numbered item's text (the numbers are the caller's: they run through the
    week's memo). e has title, starts_at, ends_at, place ('' while to be confirmed), room (the number in the place, or
    None), off (an off-campus place: no room to book there), seats."""
    start, end = e["starts_at"], e["ends_at"] or e["starts_at"] + 3 * 3600
    when, hours = memo_day(start), f"{_hm(start)}-{_hm(end)}"
    if end - start > 86400:  # Keep the entered hours for multi-day events so the memo shows the club's requested times.
        when = f"{when} – {memo_day(end)}"
    place = e["place"] or "уточняется"
    asks: list[str] = []
    if (r := memo.get("room")) is not None and not e.get("off"):  # off campus: no room of KBTU's to book
        slots = f"Дата: {when}\nВремя: {hours}" + "".join(
            f"\nДата: {_day_of(x.get('date'), start)}\nВремя: {x.get('from') or _hm(start)}-{x.get('to') or _hm(end)}"
            for x in r.get("slots") or [] if isinstance(x, dict) and x.get("date"))
        if r.get("dorm"):
            where = " ".join(str(r.get("dormPlace") or "").split())
            asks.append(MEMO2_DORM + (f"\nЛокация: {where}" if where else "") + "\n" + slots)
        else:
            cap = _num(r.get("capacity")) or e["seats"]
            kit = [MEMO2_ROOM_EXTRA[k] for k in MEMO2_ROOM_EXTRA if r.get(k)]
            extra = (" с " + " и ".join(kit) if kit else "") + (f" вместимостью {cap} человек" if cap else "")
            named = f"аудиторию №{e['room']}" if e["room"] else f"«{e['place']}»" if e["place"] else ""
            what = named + (f" (или любую другую аудиторию{extra})" if r.get("any", True) else extra) if named else f"любую аудиторию{extra}"
            asks.append(f"Забронировать {what}:\n{slots}")
    if (g := memo.get("guests")) is not None:
        names = "\n".join(_lines(g.get("list"))) or "(список гостей)"
        head = MEMO2_GUESTS_DORM.format(side=MEMO2_DORM_SIDES[g["side"]]) if g.get("side") in MEMO2_DORM_SIDES else \
            f"Разрешить вход гостям (по списку) со стороны {MEMO_SIDES.get(str(g.get('side')), MEMO_SIDES['tole'])}:"
        asks.append(f"{head}\nФИО гостей, университет/компания:\n{names}\nДата: {when}\nВремя: {hours}\nАудитория: {place}")
    if (p := memo.get("provide")) is not None:
        items = [MEMO2_PROVIDE[k].format(n=_num(p.get(k)) or 1) for k in MEMO2_PROVIDE if p.get(k)]
        items += [" ".join(str(p.get("other") or "").split())] if str(p.get("other") or "").strip() else []
        asks.append(MEMO2_PROVIDE_HEAD.format(items="; ".join(items).rstrip(".") or "(что предоставить)") + f"\nДата: {when}\nВремя: {hours}\nЛокация: {place}"
                    + ("\n" + MEMO2_QUIET if p.get("jbl") else ""))
    if (p := memo.get("promo")) is not None:
        spot = " ".join(str(p.get("place") or "").split()) or "(место)"
        also = f" Также просим предоставить {' '.join(str(p['extras']).split())}." if str(p.get("extras") or "").strip() else ""
        days = [str(x) for x in p.get("dates") or [] if x] or ([str(p["date"])] if p.get("date") else [])
        day = MEMO2_DATES.format(dates=_dates(days)) if len(days) > 1 else f"Дата: {_day_of(days[0] if days else None, start)}"
        asks.append(f"Разрешить проведение промо-акции: {spot}.{also} Студенты проинструктированы, чистота и порядок будут обеспечены.\n"
                    f"{day}\nВремя: {p.get('from') or _hm(start)}-{p.get('to') or _hm(end)}\nЛокация: {spot}")
    if (q := memo.get("gear")) is not None:
        out, back = bool(q.get("outDate")), bool(q.get("inDate"))
        verb = "вывоз и последующий ввоз" if out and back else "вывоз" if out else "ввоз"
        side = MEMO_SIDES.get(str(q.get("side")), MEMO_SIDES["kazybek"])
        items = "\n".join(f"{i}) {x}" for i, x in enumerate(_lines(q.get("items")), 1)) or "(список оборудования)"
        dates = (f"\nДата вывоза: {_day_of(q['outDate'], start)}\nВремя вывоза: {q.get('outTime') or ''}" if out else "") + \
                (f"\nДата ввоза: {_day_of(q['inDate'], start)}\nВремя ввоза: {q.get('inTime') or ''}" if back else "")
        where = " ".join(str(q.get("location") or "").split())
        asks.append(f"Разрешить {verb} оборудования (по списку) со стороны улицы {side}.\nСписок оборудования:\n{items}{dates}"
                    + (f"\nЛокация: {where}" if where else ""))
    # printing is not DMP's: it goes in its own letter to the Publishing Center (print_letter)
    if (f := memo.get("film")) is not None:
        note = " ".join(str(f.get("note") or "").split())
        asks.append(f"{MEMO2_FILM}\nДата: {_day_of(f.get('date'), start)}\nВремя: {f.get('from') or _hm(start)}-{f.get('to') or _hm(end)}"
                    + (f"\nПримечание: {note}" if note else ""))
    return asks


PRINT_TO = "ic@kbtu.kz"  # the Publishing Center takes print requests straight, files attached


def print_items(pr: dict) -> list[str]:
    """One event's files to print, each 'Наименование: ...' with count, format, colour, paper, note."""
    out = []
    for x in [x for x in pr.get("items") or [] if isinstance(x, dict) and str(x.get("name") or "").strip()]:
        d = x.get("density") if x.get("density") in (0, 1, 2) else 0
        out.append(f"Наименование: {str(x['name']).strip()}\nКоличество: {x.get('count') or 1}\nФормат: {x.get('format') or 'А4'}\n"
                   f"Цветность: {'чёрно-белая' if x.get('bw') else 'цветная'}\nПлотность бумаги: {MEMO2_DENSITY[d]} г/м2"
                   + (f"\nПримечание: {' '.join(str(x['note']).split())}" if str(x.get("note") or "").strip() else ""))
    return out


def print_letter(org: str, events: list[tuple[dict, dict]], pos: str, name: str, phone: str | None) -> tuple[str, str]:
    """(subject, text) of the letter to the Publishing Center: the events' files numbered through, signed in Russian."""
    listed = [(e, print_items(m["print"])) for e, m in events if m.get("print")]
    day = lambda e: memo_day(e["starts_at"]).split(" (")[0] + " г."  # noqa: E731
    out = ["Здравствуйте!", "", f"Студенческая организация «{org}» просит распечатать материалы "
           + (f"к мероприятию «{listed[0][0]['title']}» ({day(listed[0][0])}):" if len(listed) == 1 else "к мероприятиям:")]
    n = 0
    for e, items in listed:
        if len(listed) > 1:
            out += ["", f"«{e['title']}» ({day(e)}):"]
        for x in items or ["(что печатать)"]:
            n += 1
            out.append(f"{n}) {x}")
    out += ["", "Файлы во вложении.", "", MEMO2_SIGN["ru"][0], MEMO2_SIGN["ru"][1].format(org=org, pos=pos), name, phone or "(номер телефона)"]
    return f"Печать для «{org}»: " + ", ".join(f"«{e['title']}»" for e, _ in listed), "\n".join(out)


def memo_text(org: str, events: list[tuple[dict, dict]], sign: str) -> str:
    """The week's one memo: events are (e as memo_asks takes it plus `meeting`, its requests). With one
    event its requests follow the intro; with more each event's line heads its own, numbered through. With none, the
    blank: the header, "asks you:" and the signature, for the sheet's templates."""
    if not events:
        return "\n".join([MEMO2_TO, MEMO2_TITLE[0], "", MEMO2_BLANK.format(org=org)]) + "\n\n" + sign
    many = len(events) > 1
    listed = ", ".join(MEMO2_EVENT.format(title=e["title"], day=memo_day(e["starts_at"]).split(" (")[0]) for e, _ in events)
    out, n = [MEMO2_TO, MEMO2_TITLE[many], "", MEMO2_INTRO[many].format(org=org, events=listed).replace("г..", "г.")], 0
    for e, memo in events:
        if many:
            day = memo_day(e["starts_at"]).split(" (")[0] + " г."
            out += ["", MEMO2_FOR["meeting" if e.get("meeting") else "event"].format(title=e["title"], when=day)]
        for a in memo_asks(e, memo):
            n += 1
            out.append(f"{n}) {a}")
    return "\n".join(out) + "\n\n" + sign


def memo_sign(org: str, pos: dict[str, str], name: str, name_en: str, phone: str | None) -> str:
    """The signature once at the end: kk, ru and en blocks, each the formula, the position line, the name, the phone."""
    tel = phone or "(номер телефона)"
    return f"\n{MEMO2_SIGN_SPLIT}\n".join(f"{MEMO2_SIGN[lang][0]}\n{MEMO2_SIGN[lang][1].format(org=org, pos=pos[lang])}\n"
                                           f"{name_en if lang == 'en' else name}\n{tel}" for lang in ("kk", "ru", "en"))


def memo_pos(level: str, title: str | None, kk: str | None = None, en: str | None = None) -> dict[str, str]:
    """The sender's position in kk, ru, en: a club role whose name has a known word (secretary first), else the role's
    name as typed in all three, else the level's."""
    if title:
        low = title.lower()
        hit = next((k for k, words in MEMO2_POS_WORDS.items() if any(w in low for w in words)), None)
        return dict(MEMO2_POS[hit]) if hit else {"kk": kk or title, "ru": title, "en": en or title}
    return dict(MEMO2_POS.get(level, MEMO2_POS["member"]))


def memo_subject(org: str, monday: int) -> str:
    a, b = time.gmtime(monday + 5 * 3600), time.gmtime(monday + 6 * 86400 + 5 * 3600)
    span = f"{a.tm_mday}-{b.tm_mday} {MONTHS['ru'][b.tm_mon - 1]}" if a.tm_mon == b.tm_mon else \
        f"{a.tm_mday} {MONTHS['ru'][a.tm_mon - 1]} - {b.tm_mday} {MONTHS['ru'][b.tm_mon - 1]}"
    return f"Служебные записки «{org}» на {span}"


def phone_line(phone: str | None) -> str | None:
    """'+7 (701) 234 56 78' from the portal's or the editor's number (as the app's lib/phone.ts)."""
    d = "".join(c for c in str(phone or "") if c.isdigit())[-10:]
    return f"+7 ({d[:3]}) {d[3:6]} {d[6:8]} {d[8:]}" if len(d) == 10 else None


ONLINE = {"ru": "Онлайн", "kk": "Онлайн", "en": "Online"}


def where(place: str, online: bool, lang: str) -> str:
    """An event's place as people read it: an online event has none, the word in their language (never its link)."""
    return place or (ONLINE.get(lang, ONLINE["ru"]) if online else "")


def place_or_tba(place: str, lang: str, online: bool = False) -> str:
    """An event's place in a bot message; empty while it's to be confirmed (a room asked of DMP by memo)."""
    return where(place, online, lang) or {"ru": "место уточняется", "kk": "орны нақтыланады", "en": "place to be confirmed"}.get(lang, "место уточняется")


# /f/<slug>, a public form (logic/forms.py): the page's own words; the form's are its spec's. A browser outside
# Telegram, no account; the spec's "lang" picks the set.
FORM_PAGE = {
    "ru": {"openApp": "Открыть в KBTU App", "research": "Это исследование для подтверждённых студентов. Ответить один раз можно в приложении, в разделе «Исследования» Форума.",
           "anon": "Анонимно", "other": "Другое", "otherHint": "Свой вариант", "many": "Можно выбрать несколько",
           "required": "Ответьте на этот вопрос", "send": "Отправить", "thanks": "Спасибо!", "made": "Сделано в KBTU App",
           "fail": "Не отправилось. Проверьте интернет и попробуйте ещё раз.", "full": "Сегодня ответов слишком много. Попробуйте завтра.",
           "shut": "Форма уже закрыта.", "empty": "Ответьте хотя бы на один вопрос.",
           "closed": ("Форма закрыта", "Ответы больше не принимаются. Спасибо за интерес!"),
           "none": ("Такой формы нет", "Проверьте ссылку: возможно, в ней опечатка.")},
    "kk": {"openApp": "KBTU App-та ашу", "research": "Бұл зерттеу расталған студенттерге арналған. Қосымшадағы Форумның «Зерттеулер» бөлімінде бір рет жауап беруге болады.",
           "anon": "Анонимді", "other": "Басқа", "otherHint": "Өз нұсқаңыз", "many": "Бірнешеуін таңдауға болады",
           "required": "Осы сұраққа жауап беріңіз", "send": "Жіберу", "thanks": "Рақмет!", "made": "KBTU App-та жасалған",
           "fail": "Жіберілмеді. Интернетті тексеріп, қайталап көріңіз.", "full": "Бүгін жауап тым көп. Ертең қайталап көріңіз.",
           "shut": "Форма жабылған.", "empty": "Кемінде бір сұраққа жауап беріңіз.",
           "closed": ("Форма жабық", "Жауаптар енді қабылданбайды. Қызығушылығыңызға рақмет!"),
           "none": ("Мұндай форма жоқ", "Сілтемені тексеріңіз: қате кеткен болуы мүмкін.")},
    "en": {"openApp": "Open in KBTU App", "research": "This research is for verified students. Answer once in the Research section of the Forum in the app.",
           "anon": "Anonymous", "other": "Other", "otherHint": "Your own answer", "many": "Choose any that apply",
           "required": "Please answer this question", "send": "Submit", "thanks": "Thank you!", "made": "Made in KBTU App",
           "fail": "It didn't send. Check your connection and try again.", "full": "Too many answers today. Please try again tomorrow.",
           "shut": "This form is already closed.", "empty": "Please answer at least one question.",
           "closed": ("This form is closed", "It no longer takes answers. Thank you for your interest!"),
           "none": ("No such form", "Check the link: it may have a typo.")},
}

# /ms.html, where Microsoft sends a student back (msauth.py): the browser outside Telegram, its language picks the set.
# Each state: a title and a line. "ask"/"yes"/"here": the way in when the start link opens nothing ("stuck").
MS_PAGE = {
    "ru": {"wait": ("Секунду…", "Проверяем аккаунт КБТУ"),
           "ask": ("Привязать к Telegram {name}?", "Если это не твой Telegram, закрой страницу: кто-то прислал тебе свою ссылку."),
           "yes": "Привязать",
           "ok": ("Готово!", "Возвращаем в Telegram…"),
           "nope": ("Ничего не привязали", "Можешь просто закрыть эту страницу."),
           "fail": ("Не получилось", "Закрой страницу и попробуй ещё раз из приложения."),
           "linked": ("Аккаунт уже занят", "Этот аккаунт КБТУ привязан к другому Telegram. Напиши @Sowers, если это ошибка."),
           "otherMs": ("Уже подтверждено", "Твой профиль подтверждён другим аккаунтом КБТУ."),
           "notKbtu": ("Нужен аккаунт КБТУ", "Войди с логином вида s_familiya@kbtu.kz — личный или чужой аккаунт Microsoft не подойдёт. Вернись в приложение и попробуй снова."),
           "expired": ("Ссылка устарела", "Ссылка для входа живёт 15 минут. Вернись в приложение и нажми кнопку ещё раз."),
           "open": "Вернуться в Telegram",
           "stuck": "Не открывается?", "here": ("Готово!", "Закрой эту страницу и вернись в приложение.")},
    "kk": {"wait": ("Бір сәт…", "ҚБТУ аккаунты тексерілуде"),
           "ask": ("Telegram {name} аккаунтына байлайық па?", "Бұл сенің Telegram-ың болмаса, бетті жап: біреу саған өз сілтемесін жіберген."),
           "yes": "Байлау",
           "ok": ("Дайын!", "Telegram-ға қайтарамыз…"),
           "nope": ("Ештеңе байланбады", "Бұл бетті жаба бер."),
           "fail": ("Болмады", "Бетті жауып, қосымшадан қайта көр."),
           "linked": ("Аккаунт бос емес", "Бұл ҚБТУ аккаунты басқа Telegram-ға байланған. Қате болса, @Sowers-ке жаз."),
           "otherMs": ("Расталған", "Профилің басқа ҚБТУ аккаунтымен расталған."),
           "notKbtu": ("ҚБТУ аккаунты керек", "s_tegi@kbtu.kz түріндегі логинмен кір — жеке не басқа Microsoft аккаунты жарамайды. Қосымшаға оралып, қайта көр."),
           "expired": ("Сілтеменің мерзімі өтті", "Кіру сілтемесі 15 минут жарамды. Қосымшаға оралып, батырманы қайта бас."),
           "open": "Telegram-ға оралу",
           "stuck": "Ашылмай тұр ма?", "here": ("Дайын!", "Бұл бетті жауып, қосымшаға орал.")},
    "en": {"wait": ("One moment…", "Checking your KBTU account"),
           "ask": ("Link to Telegram {name}?", "If this isn't your Telegram, close this page: someone sent you their own link."),
           "yes": "Link",
           "ok": ("Done!", "Taking you back to Telegram…"),
           "nope": ("Nothing linked", "You can just close this page."),
           "fail": ("Didn't work", "Close this page and try again from the app."),
           "linked": ("Account taken", "This KBTU account is linked to another Telegram. Write to @Sowers if that's a mistake."),
           "otherMs": ("Already confirmed", "Your profile is confirmed with another KBTU account."),
           "notKbtu": ("A KBTU account is needed", "Sign in with a login like s_lastname@kbtu.kz — a personal or another organization's Microsoft account won't work. Go back to the app and try again."),
           "expired": ("The link expired", "A sign-in link lasts 15 minutes. Go back to the app and tap the button again."),
           "open": "Back to Telegram",
           "stuck": "Doesn't open?", "here": ("Done!", "Close this page and go back to the app.")},
}

# The Apple Wallet pass (wallet.py): the badge QR every event's door takes
WALLET = {
    "ru": {"description": "Бейдж KBTU App", "name": "Имя", "no": "Номер", "howLabel": "Как пользоваться",
           "how": "Покажи QR на входе любого события KBTU App: по нему тебя отметят. Он только твой: не пересылай его."},
    "kk": {"description": "KBTU App бейджі", "name": "Аты", "no": "Нөмірі", "howLabel": "Қалай қолдану",
           "how": "QR-ды KBTU App-тың кез келген іс-шарасының кіреберісінде көрсет: сол арқылы сені белгілейді. Ол тек сенікі: ешкімге жіберме."},
    "en": {"description": "KBTU App badge", "name": "Name", "no": "Number", "howLabel": "How to use",
           "how": "Show the QR at the door of any KBTU App event: it checks you in. It is yours alone: don't send it to anyone."},
}

# The bot's command menu (Telegram's "/" list), per scope and language (bot._commands): groups get /all, private chats /start
# an applicant's interview as a calendar invite (logic/ako.py ics): its title and the line above the meeting link
AKO_ICS = {
    "ru": {"title": "Собеседование: {program} · {org}", "body": "Онлайн-собеседование в Microsoft Teams. Ссылка для входа:"},
    "kk": {"title": "Сұхбат: {program} · {org}", "body": "Microsoft Teams-тегі онлайн сұхбат. Кіру сілтемесі:"},
    "en": {"title": "Interview: {program} · {org}", "body": "Online interview in Microsoft Teams. Link to join:"},
}

# the same by e-mail (kbtu/akosend.py, only with AKO_MAIL_FROM): a subject per kind and one body; never the applicant's
# name or other typed words. {teams} is a line with the link, or nothing
AKO_MAIL = {
    "ru": {"booked": "Собеседование: {program}", "d1": "Собеседование через сутки: {program}", "h1": "Собеседование через час: {program}",
           "body": "Здравствуйте!\n\nВаше онлайн-собеседование в Microsoft Teams: {program}\n{when} (время Алматы)\n{teams}\n{ics}\n{org}", "ics": "Приглашение для календаря — во вложении.\n"},
    "kk": {"booked": "Сұхбат: {program}", "d1": "Сұхбатқа бір тәулік қалды: {program}", "h1": "Сұхбатқа бір сағат қалды: {program}",
           "body": "Сәлеметсіз бе!\n\nMicrosoft Teams-тегі онлайн сұхбатыңыз: {program}\n{when} (Алматы уақыты)\n{teams}\n{ics}\n{org}", "ics": "Күнтізбеге шақыру тіркемеде.\n"},
    "en": {"booked": "Interview: {program}", "d1": "Your interview is in a day: {program}", "h1": "Your interview is in an hour: {program}",
           "body": "Hello,\n\nYour online interview in Microsoft Teams: {program}\n{when} (Almaty time)\n{teams}\n{ics}\n{org}", "ics": "The calendar invite is attached.\n"},
}

# The issuer confirms this for every holder in the batch; the version, issuer and time stay on cert_runs.
CERT_CONSENT = {
    "ru": "Подтверждаю, что АКО получила согласие каждого владельца в этом списке на обработку данных сертификата и публикацию его статуса, имени владельца, программы, даты, номера и организации, выдавшей сертификат, по ссылке или QR-коду согласно разделу 17 политики конфиденциальности.",
    "kk": "Осы тізімдегі әрбір иесінің сертификат деректерін өңдеуге және құпиялылық саясатының 17-бөліміне сәйкес сілтеме немесе QR-код арқылы сертификаттың мәртебесін, иесінің аты-жөнін, бағдарламаны, күнін, нөмірін және сертификатты берген ұйымды жариялауға келісімін КББА алғанын растаймын.",
    "en": "I confirm that AKO obtained each holder's consent in this list to process their certificate data and publish its status, holder name, program, date, number and issuing organisation through a link or QR code under section 17 of the privacy policy.",
}

# the public page of a certificate an org issued (logic/certs.py page, /c/<code>)
CERT_PAGE = {
    "ru": {"title": "Проверка сертификата", "valid": "Сертификат действителен", "revoked": "Сертификат отозван",
           "none": "Сертификат не найден", "noneLine": "Проверьте ссылку или код на сертификате.",
           "name": "Владелец", "program": "Программа", "date": "Дата", "number": "Номер", "by": "Выдан"},
    "kk": {"title": "Сертификатты тексеру", "valid": "Сертификат жарамды", "revoked": "Сертификат кері қайтарылды",
           "none": "Сертификат табылмады", "noneLine": "Сертификаттағы сілтемені немесе кодты тексеріңіз.",
           "name": "Иесі", "program": "Бағдарлама", "date": "Күні", "number": "Нөмірі", "by": "Берген"},
    "en": {"title": "Certificate check", "valid": "The certificate is valid", "revoked": "The certificate was revoked",
           "none": "No such certificate", "noneLine": "Check the link or the code on the certificate.",
           "name": "Holder", "program": "Program", "date": "Date", "number": "Number", "by": "Issued by"},
}

COMMANDS = {
    "all_group_chats": {"ru": [("all", "Позвать всех участников клуба")], "kk": [("all", "Клубтың барлық мүшелерін шақыру")],
                        "en": [("all", "Call all the club's members")]},
    "all_private_chats": {"ru": [("start", "Открыть KBTU App")], "kk": [("start", "KBTU App ашу")], "en": [("start", "Open KBTU App")]},
}
