"""Files the bot sends a person on request: CSVs of attendees, members, guest lists, the team log and the clubs
registry."""
from __future__ import annotations

import csv
import io
import json
import time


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
RESEARCH_CAPTION = {"ru": "📊 Ответы на опрос: {title}", "kk": "📊 Сауалнама жауаптары: {title}", "en": "📊 Survey answers: {title}"}
CSV_CAPTION = {"ru": "Участники: {title}", "kk": "Қатысушылар: {title}", "en": "Attendees: {title}"}
SMP_APPLICATIONS = {"ru": "Заявки на сервер ({n}) →", "kk": "Серверге өтінімдер ({n}) →", "en": "Server applications ({n}) →"}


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
    from ..logic.account import school_slug
    from ..logic.clubs import SCHOOLS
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


def attendees_csv(lang: str, title: str, people, *, smp: tuple[int, str] | None = None) -> tuple[str, bytes, str]:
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
    if smp is not None:
        w.writerow([SMP_APPLICATIONS[lang].format(n=smp[0]), smp[1]])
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


# a roll call (roll.py): a pasted list's header line, and its board as a file
ROLL_HEADER = {"name", "full name", "фио", "имя", "фамилия", "фамилия имя", "имя фамилия", "аты-жөні", "аты", "тегі"}
ROLL_HEAD = {"ru": ("Статус", "Имя", "ID или Telegram", "Время", "Как"), "kk": ("Күйі", "Аты", "ID немесе Telegram", "Уақыты", "Қалай"),
             "en": ("Status", "Name", "ID or Telegram", "Time", "How")}
ROLL_STATUS = {"ru": ("пришёл", "не пришёл", "не в списке"), "kk": ("келді", "келмеді", "тізімде жоқ"), "en": ("came", "absent", "not on the list")}
ROLL_HOW = {"ru": {"scan": "QR", "hand": "вручную"}, "kk": {"scan": "QR", "hand": "қолмен"}, "en": {"scan": "QR", "hand": "by hand"}}
ROLL_CAPTION = {"ru": "📋 Отметка: {title}\nПришли {came} из {of} · не в списке {other}", "kk": "📋 Белгілеу: {title}\nКелді {came} / {of} · тізімде жоқ {other}",
                "en": "📋 Roll call: {title}\nCame {came} of {of} · not on the list {other}"}


def roll_csv(lang: str, title: str, board: dict) -> tuple[str, bytes, str]:
    """(file name, the file, caption), as attendees_csv: who of the list came, who didn't, then who came on no row."""
    lang = lang if lang in ROLL_HEAD else "ru"
    came, absent, other = ROLL_STATUS[lang]
    hm = lambda ts: time.strftime("%H:%M", time.gmtime(ts + 5 * 3600)) if ts else ""  # noqa: E731
    table = [(came if r["how"] else absent, r["name"], r["note"], hm(r["at"]), ROLL_HOW[lang].get(r["how"], "")) for r in board["rows"]]
    table.sort(key=lambda r: r[0] != came)  # stable: by name within each
    table += [(other, r["name"], r["note"], hm(r["at"]), "QR") for r in board["other"]]
    out = io.StringIO()
    csv.writer(out, delimiter=";").writerows([ROLL_HEAD[lang], *([_cell(c) for c in r] for r in table)])
    n = sum(1 for r in board["rows"] if r["how"])
    return "roll.csv", ("\ufeff" + out.getvalue()).encode(), ROLL_CAPTION[lang].format(title=title[:200], came=n, of=len(board["rows"]), other=len(board["other"]))
