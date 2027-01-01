"""Posts in the events channel and the forum channel: the post, the button, the rules, an anonymous author's nickname."""
from __future__ import annotations

import html
import re
import time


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
             *(["", f'<a href="{html.escape(link)}">{CHANNEL_LINK}</a>'] if link and not cancelled else [])]
    return "\n".join(lines)


CHANNEL_LINK = "KBTU App →"
CHANNEL_BUTTON = "📝 KBTU App"  # Use the app name so the label works in all three languages.
# the bot's first comment under each event's post in the channel's discussion group: the rules, and the sign-up again
CHANNEL_RULES = ("💬 Без хамства, спама и рекламы.\n"
                 "🤝 Дөрекіліксіз, спамсыз, жарнамасыз.\n"
                 "✌️ No insults, spam or ads.")  # Keep each language to one short line for phones.
# Use the same rules in both channel discussion groups so students see one standard.
FORUM_RULES = CHANNEL_RULES
FORUM_BUTTON = "📱 Открыть · Ашу · Open"  # as CHANNEL_BUTTON: ru · kk · en
FORUM_PLUS_FALLBACK = {
    "ru": "Не могу подтвердить точный ответ. Если вопрос об учёбе, начни с описания курса или задания и уточни у преподавателя, какой шаг вызывает затруднение. Если ищешь вещь или людей, укажи место, время и что уже пробовал. Личные данные лучше оставить при себе.",
    "kk": "Нақты жауапты растай алмаймын. Оқу туралы сұрақ болса, курс не тапсырма сипаттамасын қарап, қай қадам қиын екенін оқытушыдан нақтыла. Зат не адамдар іздесең, орнын, уақытын және не істеп көргеніңді жаз. Жеке деректерді жарияламаған дұрыс.",
    "en": "I can’t verify a specific answer. For a study question, check the course or assignment instructions and ask the instructor about the step you’re stuck on. If you’re looking for an item or people, add the place, time and what you’ve already tried. Keep personal details private.",
}
FCH_REPLY_SIGN = "🎭 Автор поста"  # the anonymous author's replies in the group (tgc._replies); a Telegram name with it is deleted (tgc.posing)
FCH_TEAM_SIGN = "KBTU App"  # the team's daily question (fchannel_question): no person's name, no Telegram name or nick may be it
FCH_REPLY_NICK = "🎭 {nick} · автор"  # the post's nick, marked as its author's, so readers can tell its anonymous author in the thread
FCH_COMMENT_NICK = "🎭 {nick}"  # an anonymous commenter from the app: a nick of its own (never the post's), never the author's mark (tgc.posing).
FCH_MARK_TAILS = ("автор", "авторы", "автор поста", "пост авторы", "комментарий", "пікір", "author", "post author", "comment")  # a nick with one of these, mask or not, poses (tgc.posing)
# Comments sent before Jan 2027 signed "🎭 {nick} · комментарий" and "🎭 {nick}" under the words; tgc.posing catches every form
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
    # the student ones, NICK_STUDENT on
    ("Сонный", "Сонная", "Сонное"), ("Голодный", "Голодная", "Голодное"), ("Опоздавший", "Опоздавшая", "Опоздавшее"),
    ("Невыспавшийся", "Невыспавшаяся", "Невыспавшееся"), ("Растерянный", "Растерянная", "Растерянное"), ("Загадочный", "Загадочная", "Загадочное"),
    ("Внезапный", "Внезапная", "Внезапное"), ("Вечный", "Вечная", "Вечное"), ("Легендарный", "Легендарная", "Легендарное"),
    ("Недописанный", "Недописанная", "Недописанное"), ("Потерянный", "Потерянная", "Потерянное"), ("Подозрительный", "Подозрительная", "Подозрительное"),
    ("Бодрый", "Бодрая", "Бодрое"), ("Ленивый", "Ленивая", "Ленивое"), ("Важный", "Важная", "Важное"),
    ("Кофейный", "Кофейная", "Кофейное"), ("Космический", "Космическая", "Космическое"), ("Хрустящий", "Хрустящая", "Хрустящее"),
    ("Драматичный", "Драматичная", "Драматичное"), ("Философский", "Философская", "Философское"), ("Невозмутимый", "Невозмутимая", "Невозмутимое"),
    ("Паникующий", "Паникующая", "Паникующее"), ("Прогулявший", "Прогулявшая", "Прогулявшее"), ("Забывчивый", "Забывчивая", "Забывчивое"),
    ("Мятый", "Мятая", "Мятое"), ("Танцующий", "Танцующая", "Танцующее"), ("Эпичный", "Эпичная", "Эпичное"),
    ("Секретный", "Секретная", "Секретное"), ("Бесплатный", "Бесплатная", "Бесплатное"), ("Турбо", "Турбо", "Турбо"),
]
NICK_NOUN = [
    ("Лиса", 1), ("Барс", 0), ("Беркут", 0), ("Сокол", 0), ("Сова", 1), ("Ёж", 0), ("Заяц", 0), ("Белка", 1),
    ("Волк", 0), ("Медведь", 0), ("Кит", 0), ("Дельфин", 0), ("Панда", 1), ("Енот", 0), ("Пингвин", 0), ("Лебедь", 0),
    ("Журавль", 0), ("Ласточка", 1), ("Чайка", 1), ("Тигр", 0), ("Лев", 0), ("Рысь", 1), ("Сайгак", 0), ("Тулпар", 0),
    ("Комета", 1), ("Галактика", 1), ("Планета", 1), ("Метеор", 0), ("Сияние", 2), ("Облако", 2), ("Ветер", 0),
    ("Ручей", 0), ("Река", 1), ("Океан", 0), ("Вулкан", 0), ("Кедр", 0), ("Тюльпан", 0), ("Ромашка", 1), ("Клён", 0),
    ("Эхо", 2),
    # the student ones, NICK_STUDENT on
    ("Ретейк", 0), ("Дедлайн", 0), ("Дошик", 0), ("Силлабус", 0), ("Баурсак", 0), ("Самса", 1), ("Плов", 0),
    ("Лагман", 0), ("Пельмень", 0), ("Шаурма", 1), ("Сырок", 0), ("Какао", 2), ("Будильник", 0), ("Рюкзак", 0),
    ("Лифт", 0), ("Турникет", 0), ("Вайфай", 0), ("Конспект", 0), ("Флешка", 1), ("Сессия", 1), ("Капибара", 1),
    ("Хомяк", 0), ("Ленивец", 0), ("Голубь", 0), ("Кактус", 0), ("Тапок", 0), ("Зонт", 0), ("Одеяло", 2),
    ("Расписание", 2), ("Термокружка", 1),
]
NICK_STUDENT = 40  # both lists: from here on the funny student words, what new nicks are made of (fchannel_post.draw_nick)


def nick(a: int, n: int) -> str:
    """A post's nick in Russian, the channel's language: "Тихая Лиса"."""
    word, g = NICK_NOUN[n]
    return f"{NICK_ADJ[a][g]} {word}"


# Requests, not stems: Unicode whole words, case-insensitive, with flexible whitespace between words.
FORUM_REQUEST = re.compile(r"\b(?:"
    r"посоветуй(?:те)?|порекомендуй(?:те)?|подскажи(?:те)?|расскажи(?:те)?|кто\s+знает|есть\s+ли\s+кто|"
    r"нужна\s+помощь|нужен\s+совет|сделай(?:те)?\s+тир\s*лист|составь(?:те)?\s+тир\s*лист|"
    r"кеңес\s+беріңдер|кеңес\s+беріңіз|ұсыныңыз|ұсыныңдар|айтыңызшы|айтыңдаршы|кім\s+біледі|"
    r"білетіндер\s+бар\s+ма|көмек\s+керек|"
    r"advise|recommend|tell\s+me|who\s+knows|is\s+there\s+anyone|need\s+help|make\s+a\s+tier\s+list"
    r")\b", re.IGNORECASE)
