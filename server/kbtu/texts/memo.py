"""The DMP memo and the print request: their fixed Russian phrases and the helpers that write them."""
from __future__ import annotations

import calendar
import re
import time

from .share import MONTHS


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
