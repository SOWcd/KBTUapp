"""Texts the server writes itself: share cards now, bot messages next. Like the app's i18n, ru is
the source and kk/en follow it; a user's language comes from users.lang. Only server templates reach
Telegram: from the client we take ids, never text.
One module per area; every name is re-exported here, so callers keep writing texts.<name>."""
# ruff: noqa: F401
from .bot import (ASK_WHY, BOT, bot_message, broadcast_message, NOTICES, chat_approved, CHAT_BAD, chat_item, CHAT_KIND,
                  CHAT_LINKED, CHAT_NO_RIGHTS, chat_reply, pick, RECEIPT_WHY, receipt_why, REJECT_WHY, STARS_INVOICE,
                  STARS_REFUSED, SWEAR, swear, TEAM_NAME, TGC_RULES)
from .channels import (CHANNEL_BUTTON, CHANNEL_LINK, channel_post, CHANNEL_RULES, FCH_COMMENT_NICK, FCH_REPLY_NICK, FCH_REPLY_SIGN, FORUM_BUTTON, FORUM_PLUS_FALLBACK,
                       FORUM_RULES, nick, NICK_ADJ, NICK_NOUN)
from .exports import (attendees_csv, _cell, CSV_CAPTION, RESEARCH_CAPTION, CSV_HEAD, CSV_STATUS, _guess, GUEST_LIST_CAPTION,
                      guest_list_csv, GUEST_LIST_FROM, GUEST_LIST_HEAD, _LAT, latin, MEMBERS_CAPTION, members_csv,
                      MEMBERS_GUESS, MEMBERS_HEAD, REGISTRY_CAPTION, ROLL_HEADER, roll_csv, registry_csv, REGISTRY_HEAD, TEAM_LOG_CAPTION,
                      team_log_csv, TEAM_LOG_HEAD, TEAM_LOG_MARKS)
from .memo import (_dates, _day_of, _hm, _lines, MEMO2_BLANK, MEMO2_DATES, MEMO2_DENSITY, MEMO2_DORM, MEMO2_DORM_SIDES,
                   MEMO2_EVENT, MEMO2_FILM, MEMO2_FOR, MEMO2_GUESTS_DORM, MEMO2_INTRO, MEMO2_POS, MEMO2_POS_WORDS,
                   MEMO2_PROVIDE, MEMO2_PROVIDE_HEAD, MEMO2_QUIET, MEMO2_ROOM_EXTRA, MEMO2_SIGN, MEMO2_SIGN_SPLIT,
                   MEMO2_TITLE, MEMO2_TO, memo_asks, memo_day, memo_pos, MEMO_SIDES, memo_sign, memo_subject, memo_text,
                   MEMO_TO, _num, ONLINE, phone_line, place_or_tba, print_items, print_letter, PRINT_TO, WEEKDAYS_RU,
                   where)
from .pages import (AKO_ICS, AKO_MAIL, CERT_CONSENT, CERT_PAGE, COMMANDS, FORM_PAGE, MEMBER_MAIL, MS_PAGE, WALLET)
from .share import (ACH_NAMES, BADGE_TITLES, BAN, CAL_PAGE, HELP_CARD, LEGEND, MONTHS, plain, ROMAN, SANTA_TERMS,
                    santa_terms, SCHED_LANG, SHARE_AWARD, share_award, SHARE_BADGE, SHARE_BADGE_MANY, SHARE_EVENT,
                    share_event, event_org, SHARE_GRANT, share_invite, SHARE_JOIN, SHARE_JOIN_MANY, SHARE_POST, share_post,
                    SHARE_POST_WORDS, SHARE_PRES, SHARE_REFER, SHARE_ROUND, SHARE_SEND, tier_name, when, when_span)

import re as _re
import sys as _sys

from ..config import BRAND_NAME, BRAND_SHORT

# The tables are written for KBTU App; another deploy's brand replaces "KBTU App" and the bare "KBTU" once, here, in
# every table of the package (the dicts in place, so a module holding one sees it). memo.py is left out: its letters
# go to KBTU's own offices and name its buildings. ponytail: a plain swap, so Kazakh suffixes after the name
# ("KBTU App-та") keep KBTU's vowel harmony; per-language brand forms are the upgrade if a client needs them
_BRAND = _re.compile(r"\bKBTU(?: App)?\b")


def rebrand(x, name: str, short: str, seen: set[int] | None = None):
    """x with the brand swapped: strings and tuples as new values, dicts and lists changed in place (each once: the
    same dict is reached from its module and from here)"""
    if isinstance(x, str):
        return _BRAND.sub(lambda m: name if m[0] != "KBTU" else short, x)
    if isinstance(x, tuple):
        return tuple(rebrand(v, name, short, seen) for v in x)
    seen = set() if seen is None else seen
    if isinstance(x, (dict, list)) and id(x) not in seen:
        seen.add(id(x))
        for k, v in (x.items() if isinstance(x, dict) else enumerate(x)):
            x[k] = rebrand(v, name, short, seen)
    return x


if (BRAND_NAME, BRAND_SHORT) != ("KBTU App", "KBTU"):  # KBTU's deploy: nothing runs, every byte as written
    _seen: set[int] = set()
    _memo = vars(_sys.modules[f"{__name__}.memo"])  # re-exported here too: keep the letters' names as they are
    for _m in [_sys.modules[__name__], *(_sys.modules[f"{__name__}.{n}"] for n in
                                       ("bot", "bot_ru", "bot_kk", "bot_en", "channels", "exports", "pages", "share"))]:
        for _k, _v in list(vars(_m).items()):
            if not _k.startswith("__") and isinstance(_v, (str, tuple, dict, list)) and _v is not _memo.get(_k):
                setattr(_m, _k, rebrand(_v, BRAND_NAME, BRAND_SHORT, _seen))

# A Telegram attachment whose picture is unavailable in the app.
WORDLESS = {
    "ru": "\U0001f4ce \u0424\u043e\u0442\u043e \u0438\u043b\u0438 \u0444\u0430\u0439\u043b, \u043e\u0442\u043a\u0440\u043e\u0439 \u0432 Telegram",
    "kk": "\U0001f4ce \u0424\u043e\u0442\u043e \u043d\u0435 \u0444\u0430\u0439\u043b, Telegram-\u043d\u0430\u043d \u0430\u0448",
    "en": "\U0001f4ce Photo or file, open it in Telegram",
}
