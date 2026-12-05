"""Texts the server writes itself: share cards now, bot messages next. Like the app's i18n, ru is
the source and kk/en follow it; a user's language comes from users.lang. Only server templates reach
Telegram: from the client we take ids, never text.
One module per area; every name is re-exported here, so callers keep writing texts.<name>."""
# ruff: noqa: F401
from .bot import (ASK_WHY, BOT, bot_message, broadcast_message, chat_approved, CHAT_BAD, chat_item, CHAT_KIND,
                  CHAT_LINKED, CHAT_NO_RIGHTS, chat_reply, pick, RECEIPT_WHY, receipt_why, REJECT_WHY, STARS_INVOICE,
                  STARS_REFUSED, SWEAR, swear, TEAM_NAME, TGC_RULES)
from .channels import (CHANNEL_BUTTON, channel_post, CHANNEL_RULES, FCH_REPLY_NICK, FCH_REPLY_SIGN, FORUM_BUTTON,
                       FORUM_RULES, nick, NICK_ADJ, NICK_NOUN)
from .exports import (attendees_csv, _cell, CSV_CAPTION, CSV_HEAD, CSV_STATUS, _guess, GUEST_LIST_CAPTION,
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
                    share_event, SHARE_GRANT, share_invite, SHARE_JOIN, SHARE_JOIN_MANY, SHARE_POST, share_post,
                    SHARE_POST_WORDS, SHARE_PRES, SHARE_REFER, SHARE_ROUND, SHARE_SEND, tier_name, when, when_span)
