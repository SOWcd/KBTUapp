"""Settings from the environment: Coolify in production, ../.env in development. Secrets are never logged."""
import base64
import contextlib
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from .auth import BOT_TOKEN

ROOT = Path(__file__).resolve().parents[2]  # the repository: server/kbtu/config.py → KBTUapp/


@dataclass(frozen=True)
class Config:
    bot_token: str = field(repr=False)
    token_key: bytes = field(repr=False)  # the app's secret (32 bytes): signs the "To calendar" links
    db_path: str
    web_dist: str               # the built frontend
    domain: str = "kbtu.sow.kz"  # DOMAIN: public HTTPS host; web build's publicBaseUrl must name the same origin
    bot_username: str = "KBTUappBot"  # BOT_USERNAME: without @; match the web build's botUsername
    events_channel: str = ""    # where public events are posted (@KBTUevents on prod); empty: nowhere
    admins: frozenset[int] = frozenset()  # Telegram IDs that get the platform admin role
    old_dir: str | None = None  # Serve /old/ for the pitch when its files are configured.
    background: bool = True     # the bot and its background jobs (bot.py); tests turn them off
    cf_account_id: str = ""     # Cloudflare Workers AI translates event and club texts (ai.py); either empty: off
    cf_ai_token: str = field(default="", repr=False)
    cf_zone_id: str = ""        # the domain's Cloudflare zone: removed photos are purged from its cache (media.drop)
    cf_purge_token: str = field(default="", repr=False)  # a token with Cache Purge only; either empty: no purge
    forum: bool = False         # F1 find people: on for the app's staff only while it's tried out
    forum_founder: bool = False  # FORUM=founder: the Creator alone, before the staff
    # the policy's section 12 (the assistant, sign-up questions, the map's flaws): BOARD=1 every student, staff: staff only
    board: str = ""
    # the forum channel's discussion group (its chat id, -100...): only verified students may comment there (tgc.py,
    # logic/tgcomments.py); 0: all of it off. Never the events channel's group: the bot would take its post copies as
    # this group's and never comment under them
    tgc_chat: int = 0
    # the forum channel itself (@KBTUappForum's chat id, -100...): students post from the app, the bot publishes after
    # the AI's or a moderator's yes (logic/fchannel.py); 0: off
    forum_plus: bool = False    # FORUM_PLUS=1: private answers and the answer guarantee; off until text approval
    forum_tags: bool = False    # FORUM_TAGS=1: a topic asked of the AI (ai.TAG_PROMPT), a filter row in the feed; off: the owner picked a feed with no filters
    forum_mc: bool = False      # FORUM_MC=1: the students' Minecraft server's place in the Forum (builds with their coordinates); off until the owner's yes
    enable_translate: bool = False  # ENABLE_TRANSLATE=1: translate live Forum posts and public comments
    forum_channel: int = 0
    # MS_AGE_CUTOFF=MM-DD (e.g. 06-01): free 1st-year seats only for a Microsoft account made on or after that day of
    # the academic year's first calendar year (logic/core_people.py first_year_free); empty: the date is only recorded
    ms_age_cutoff: str = ""
    # The userbot (userbot.py) mirrors an org's main channel into its news: a StringSession and the api pair it was made
    # with (tools/userbot_login.py); any of the three empty: off, nothing else changes
    tg_api_id: str = ""
    tg_api_hash: str = field(default="", repr=False)
    tg_session: str = field(default="", repr=False)  # whoever has it is signed in as that account
    # the AI chain's other accounts (llm.py); any empty: its links are skipped
    munito_keys: tuple[str, ...] = field(default=(), repr=False)
    openrouter_key: str = field(default="", repr=False)
    groq_key: str = field(default="", repr=False)
    apinex_key: str = field(default="", repr=False)  # APINEX_API_KEY: the chain's first link
    gemini_key: str = field(default="", repr=False)  # GEMINI_API_KEY: Google (llm.GOOGLE)
    assist_lead: str = ""       # ASSIST_LEAD: unset or google, Google answers first for who said yes (assistant.GOOGLE_YES); off: never
    ai_chain: str = ""          # "provider:model,..." over llm.CHAIN
    # DONATE_PHONE: the creator's Kaspi number for "Support the app" (Settings); empty: Stars only. Never in the repo,
    # the bundle or the logs (repr=False). DONATE_RECIPIENT: the name + initial Kaspi prints for that phone's owner;
    # empty: every donation needs the creator's review
    donate_phone: str = field(default="", repr=False)
    stt_url: str = ""           # STT_URL: our own speech-to-text service (the assistant's mic); unset: no voice input
    donate_recipient: str = field(default="", repr=False)
    # VOLUNTEERS=<club slug>: that club's volunteers ledger (logic/vol.py); empty: off
    volunteers: str = ""
    # ASK=1: KRI's "Ask a person", the help desk for everyone (logic/appeals.py); staff: admins, moderators and its people
    ask: str = ""
    # GALLERY=1: everyone posts to the Gallery (logic/gallery.py: KBTU's own photos beside the albums); staff: admins and moderators
    gallery: str = ""
    # CHAT_SYNC=1: clubs' members mirrored from their linked Telegram chats (logic/chatsync.py); off: none of it runs
    chat_sync: bool = False
    # DOCS=1: the assistant answers from the university's documents too (kbtu/docs.py, a separate file at DOCS_DB, next
    # to the database by default); empty: off
    docs: str = ""
    docs_db: str = ""
    # TIKTOK=1: answer supported group links with the video (tiktok.py). INSTAGRAM_COOKIES (Instagram stories) is
    # deliberately not here: tiktok.py reads it from the environment at each call, so its path is in no Config, no repr
    tiktok: bool = False
    # IG_USER_ID + IG_TOKEN: the app's own Instagram professional account and its long-lived token; the clubs' Instagram
    # posts come into their news through Business Discovery (instagram.py, README "Clubs' Instagram posts"); either empty: off
    ig_user_id: str = ""
    ig_token: str = field(default="", repr=False)
    # REPORTS=1: clubs' event reports and personal attendance logs (logic/evreports.py, privacy policy section 3)
    reports: bool = False
    # LIBRARY=1: library seats for everyone (logic/library.py, privacy policy section 16); staff: admins and moderators only
    library: str = ""
    # PSYCH=1: booking KBTU's psychologist in the app (bookings.py) for every student; unset: the creator alone; 0: off
    psych: str = ""
    # ROOMS_FILE: the map's "free now", the timetable's busy rooms (tools/rooms.py), next to the database by default; no file: off
    rooms_file: str = ""
    # SUBJECTS_FILE: the subjects' cards (tools/subjects.py: names, codes, credits, school only), next to the database by default; no file: off
    subjects_file: str = ""
    # IOS_BUNDLE_ID: the iPhone app's bundle ID (kz.sow.kbtu, ios/README.md), the audience its Apple identity tokens
    # must name; empty: Sign in with Apple and iPhone push are off. APNS_KEY_ID, APNS_TEAM_ID, APNS_KEY (the .p8's text, \n allowed): push
    # through Apple (apns.py); any empty: no push, the bot alone
    ios_bundle: str = ""
    apns_key_id: str = ""
    apns_team_id: str = ""
    apns_key: str = field(default="", repr=False)
    # VAPID_KEY: the Android app's Web Push key (webpush.py), a P-256 private key's PEM text (\n allowed; made by
    # `openssl ecparam -name prime256v1 -genkey -noout | openssl pkcs8 -topk8 -nocrypt`); empty: no web push, the bot
    # alone. A new key ends every subscription made with the old one (each phone subscribes again at its next launch)
    vapid_key: str = field(default="", repr=False)
    seed: bool = True         # KBTU's schools at start (logic.seed_schools); tests seed only where they look at them
    # PLAY_DEMO: Google Play's reviewer signs in at /play-demo?k=<this> (logic/web_auth.py, android/README.md), 32+
    # random characters; empty: off, and every demo session with it
    play_demo: str = field(default="", repr=False)
    # ANDROID_CERT_SHA256: the Android app's signing certificates (AA:BB:..., comma-separated) for
    # /.well-known/assetlinks.json; empty: no file, the app shows a browser bar
    android_certs: tuple[str, ...] = ()
    # Apple Wallet (wallet.py): the Pass Type ID certificate followed by Apple's WWDR intermediate (PEM), its key, the
    # pass type ID and the team ID; any empty: off (no button, the route is a 404)
    wallet_cert: str = field(default="", repr=False)
    wallet_key: str = field(default="", repr=False)
    wallet_type_id: str = ""
    apple_team_id: str = ""
    # AKO_REMIND=1: an applicant's interview reminders (logic/ako.py, akosend.py): the bot's link on their page and the
    # sends; off: neither, by any channel. AKO_MAIL_FROM + SMTP_HOST (SMTP_PORT, 587 by default; SMTP_USER,
    # SMTP_PASSWORD): the same by e-mail, with the invite attached; either empty: no e-mail
    ako_remind: bool = False
    # EVENT_END=1: at an event's ends_at the bot asks a few checked-in guests whether it ended (logic/evend.py)
    event_end: bool = False
    ako_mail_from: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = field(default="", repr=False)
    # Deployment switches. An enabled area still uses its own settings for access and integrations.
    enable_timetable: bool = True
    enable_campus_map: bool = True
    enable_kri: bool = True
    enable_forum: bool = True
    enable_kbtu_signin: bool = True
    enable_spring_builder: bool = False  # ENABLE_SPRING_BUILDER=1
    enable_credit_thanks: bool = False  # ENABLE_CREDIT_THANKS=1: owner-approved contribution notices
    # ENABLE_PENPAL=1: the anonymous New Year pen pal (logic/penpal.py), its routes and its row; off by default
    enable_penpal: bool = False
    # ENABLE_CHESS_TOURNAMENTS=1: Chess Larpers tournaments (logic/chess_tournament.py), their routes, links and lobby row; off by default
    enable_chess_tournaments: bool = False
    # ENABLE_MUTUAL_NAMES=1: a suggestion's mutual friends who said yes are named (logic/pymk.py NAMES); off by default
    enable_mutual_names: bool = False
    # IMPORTANT_NEWS=1: a club's Head marks a post important till a day, its followers hear it (logic/newsfeed.py IMPORTANT); off by default
    important_news: bool = False
    # TIMETABLE_PHOTO=1 (with a Munito key): a student's timetable read from pictures of the portal (logic/timetable_photo.py); off by default
    timetable_photo: bool = False
    timetable_photo_model: str = ""  # TIMETABLE_PHOTO_MODEL: deployment's image reader on the EU host; no default
    enable_mc_smp: bool = False  # ENABLE_MC_SMP=1: the seasonal Minecraft applications
    # ENABLE_GPAQUEST=1: GPA Quest, an outside study game, opens inside the app (web screens/afisha/GpaQuest.svelte), only
    # for the Telegram ids in GPAQUEST_TESTERS (space or comma separated); off or not listed: no entry, nothing loaded
    enable_gpaquest: bool = False
    gpaquest_testers: frozenset[int] = frozenset()
    # ENABLE_GPAQUEST_SIGNIN=1, on top of the two above: "Sign in with KBTU App" for those testers (logic/gpaquest.py); off:
    # its routes are 404 and the frame opens exactly as without it
    enable_gpaquest_signin: bool = False
    # ENABLE_GPAQUEST_NOTICES=1, on top of the sign-in: the game's server may send us an event and we notify the person
    # (logic/gpaquest_notices.py); GPAQUEST_EVENT_KEY is the game's PUBLIC JWK (it signs, we check). Either missing: the route is 404
    enable_gpaquest_notices: bool = False
    gpaquest_event_key: str = ""
    # ENABLE_SIGNIN=1 with SIGNIN_KEY (an RSA private PEM, \n for newlines): "Sign in with KBTU App" for outside sites
    # (logic/oidc.py), for the Telegram ids in SIGNIN_TESTERS unless an app is for everyone; SIGNIN_KEY_OLD stays in the
    # published keys during a change; SIGNIN_SECRET_<APP> is a confidential app's secret's SHA-256 in hex. Off: all 404
    enable_signin: bool = False
    signin_testers: frozenset[int] = frozenset()
    signin_key: str = field(default="", repr=False)
    signin_key_old: str = field(default="", repr=False)
    signin_secrets: frozenset[tuple[str, str]] = field(default=frozenset(), repr=False)
    mc_smp_org: str = ""  # MC_SMP_ORG: the existing organizer org slug; empty refuses applications
    # MEMBERS_MAIL_FROM + SMTP_HOST, only with ENABLE_KBTU_SIGNIN=0: people confirm themselves against the organiser's
    # member list by a one-time code sent to their listed e-mail (logic/memberlist.py); either empty: off
    members_mail_from: str = ""

    def __post_init__(self) -> None:
        if not self.enable_forum:
            for name, off in (("forum", False), ("forum_founder", False), ("forum_plus", False), ("forum_tags", False), ("forum_mc", False), ("forum_channel", 0),
                              ("tgc_chat", 0)):
                object.__setattr__(self, name, off)


def _dotenv() -> dict[str, str]:
    path = ROOT / ".env"
    lines = path.read_text().splitlines() if path.exists() else []
    pairs = (line.strip().split("=", 1) for line in lines if "=" in line and not line.lstrip().startswith("#"))
    return {k.strip(): v.strip() for k, v in pairs}


# The deploy's brand: BRAND_NAME, the app's name in what the server writes (bot texts, share cards, page titles, the
# calendar, the wallet pass), and BRAND_SHORT, the bare word where a text names the place ("the KBTU forum", "Sign in
# with KBTU"). Read once at import, as the text tables are built then (texts/__init__.py rebrands them)
_brand_env = {**_dotenv(), **os.environ}
BRAND_NAME = _brand_env.get("BRAND_NAME", "").strip() or "KBTU App"
BRAND_SHORT = _brand_env.get("BRAND_SHORT", "").strip() or "KBTU"


def _month_day(s: str) -> str:
    """MS_AGE_CUTOFF: empty, or a real MM-DD (a typo would silently refuse or let in everyone's free seat)"""
    with contextlib.suppress(ValueError):
        if not s or len(s) == 5 and time.strptime("2024-" + s, "%Y-%m-%d"):  # a leap year: 02-29 is a day
            return s
    raise SystemExit("MS_AGE_CUTOFF must be MM-DD, e.g. 06-01")


def _kz_phone(s: str) -> str:
    """DONATE_PHONE: empty, or a Kazakh number as +7XXXXXXXXXX (a typo would send students' money to a stranger)"""
    d = "".join(c for c in s if c.isdigit())
    d = "7" + d[1:] if len(d) == 11 and d[0] == "8" else d
    if s and not (len(d) == 11 and d[0] == "7"):  # off, not a crash: a typo in the env mustn't take the app down
        print("DONATE_PHONE is not a Kazakh number (+7 700 000 00 00): the Support page is off", flush=True)
        return ""
    return "+" + d if s else ""


def _play_demo(s: str) -> str:
    """PLAY_DEMO: the reviewer's link is the only key to the demo account; a short one could be guessed"""
    if s and len(s) < 32:
        print("PLAY_DEMO is shorter than 32 characters: the Play review demo is off", flush=True)
        return ""
    return s


def _certs(s: str) -> tuple[str, ...]:
    """ANDROID_CERT_SHA256: SHA-256 fingerprints as AA:BB:... (Play Console's app signing page, keytool -list)"""
    certs = tuple(x.strip().upper() for x in s.split(",") if x.strip())
    if bad := [x for x in certs if not re.fullmatch(r"(?:[0-9A-F]{2}:){31}[0-9A-F]{2}", x)]:
        print(f"ANDROID_CERT_SHA256: {len(bad)} entries aren't SHA-256 fingerprints (AA:BB:...): left out", flush=True)
    return tuple(x for x in certs if x not in bad)


def load() -> Config:
    env = {**_dotenv(), **os.environ}

    def s(name: str) -> str:
        return env.get(name, "").strip()

    key = base64.b64decode(env["TOKEN_KEY"]) if env.get("TOKEN_KEY") else b""
    if len(key) != 32:
        raise SystemExit("TOKEN_KEY must be 32 random bytes in base64 (python -c 'import os,base64;print(base64.b64encode(os.urandom(32)).decode())')")
    token = env.get("BOT_TOKEN", "")
    if not BOT_TOKEN.fullmatch(token):
        raise SystemExit("BOT_TOKEN must be a Telegram bot token from BotFather")
    db_path = env.get("DB_PATH", str(ROOT / "server" / "kbtu.db"))
    # the image sets DB_MUST_EXIST=1: production data lives in an encrypted vault (DEPLOY.md), and a vault that didn't
    # open leaves an empty folder; a fresh database there would look like a working app with nobody in it
    if env.get("DB_MUST_EXIST") == "1" and not Path(db_path).is_file():
        raise SystemExit(f"{db_path} is missing (vault locked?). A brand-new install sets DB_MUST_EXIST=0 once")
    forum_group = int((env.get("FORUM_GROUP") or env.get("TG_COMMENTS_CHAT") or "").strip() or 0)
    return Config(
        bot_token=token,
        token_key=key,
        db_path=db_path,
        web_dist=env.get("WEB_DIST", str(ROOT / "web" / "dist")),
        domain=env.get("DOMAIN", Config.domain),
        bot_username=env.get("BOT_USERNAME", Config.bot_username),
        events_channel=env.get("NEWS_CHANNEL") or env.get("EVENTS_CHANNEL") or "@KBTUevents",  # Accept EVENTS_CHANNEL so existing deployments can keep their configuration.
        admins=frozenset(int(x) for x in env.get("ADMIN_TG_IDS", "").replace(",", " ").split()),
        gpaquest_testers=frozenset(int(x) for x in s("GPAQUEST_TESTERS").replace(",", " ").split() if x.isdigit()),  # a typo is left out, never a crash
        signin_testers=frozenset(int(x) for x in s("SIGNIN_TESTERS").replace(",", " ").split() if x.isdigit()),
        signin_secrets=frozenset((k.removeprefix("SIGNIN_SECRET_").lower(), v.strip()) for k, v in env.items() if k.startswith("SIGNIN_SECRET_") and v.strip()),
        old_dir=env.get("OLD_DIR") or None,
        background=env.get("BACKGROUND", "1") != "0",  # 0: no postman (tools/loadtest.py)
        **{f: s(f.upper()) != "0" for f in ("enable_timetable", "enable_campus_map", "enable_kri", "enable_forum",
                                            "enable_kbtu_signin")},
        # these fields read the variable of their own name in capitals: CF_ACCOUNT_ID, TIKTOK=1, ASK=staff, ...
        **{f: s(f.upper()) for f in ("cf_account_id", "cf_ai_token", "cf_zone_id", "cf_purge_token", "tg_api_id", "tg_api_hash",
                                      "tg_session", "ai_chain", "ig_token", "apns_key_id", "apns_team_id", "apple_team_id",
                                      "ako_mail_from", "members_mail_from", "smtp_host", "smtp_user", "psych", "mc_smp_org", "timetable_photo_model", "gpaquest_event_key")},
        **{f: s(f.upper()) == "1" for f in ("chat_sync", "reports", "tiktok", "ako_remind", "event_end", "enable_spring_builder", "enable_credit_thanks", "enable_penpal", "enable_chess_tournaments", "enable_mc_smp", "enable_mutual_names", "important_news", "timetable_photo", "enable_gpaquest", "enable_gpaquest_signin", "enable_gpaquest_notices", "enable_signin")},
        **{f: {"1": "all", "staff": "staff"}.get(s(f.upper()), "") for f in ("board", "ask", "gallery", "library")},
        **{f: s(f.upper()).replace("\\n", "\n") for f in ("apns_key", "vapid_key", "signin_key", "signin_key_old")},  # a PEM's newlines written as \n
        **{f"{p}_key": s(f"{p.upper()}_API_KEY") for p in ("openrouter", "groq", "apinex", "gemini")},
        **{f"wallet_{k}": s(f"WALLET_PASS_{k.upper()}") for k in ("cert", "key", "type_id")},
        forum=env.get("FORUM", "0") == "1",
        forum_founder=env.get("FORUM", "0") == "founder",
        tgc_chat=forum_group,  # Accept TG_COMMENTS_CHAT so existing deployments can keep their configuration.
        forum_channel=int(s("FORUM_CHANNEL") or 0),
        forum_plus=s("FORUM_PLUS") == "1",
        enable_translate=s("ENABLE_TRANSLATE") == "1",
        forum_tags=s("FORUM_TAGS") == "1",
        forum_mc=s("FORUM_MC") == "1",
        ms_age_cutoff=_month_day(s("MS_AGE_CUTOFF")),
        munito_keys=tuple(k for k in (s(f"MUNITO_API_KEY{n}") for n in ("", *map(str, range(2, 10)))) if k),  # KEY, KEY2..KEY9
        assist_lead=s("ASSIST_LEAD").lower(),
        donate_phone=_kz_phone(s("DONATE_PHONE")),
        stt_url=s("STT_URL"),
        donate_recipient=s("DONATE_RECIPIENT")[:120],
        volunteers=s("VOLUNTEERS").lower(),
        docs="fts" if s("DOCS") == "1" else "",
        ig_user_id=uid if (uid := s("IG_USER_ID")).isdigit() else "",  # a typo: off, never a call with it
        **{f: env.get(f.upper()) or str(Path(db_path).parent / n) for f, n in (("docs_db", "docs.db"), ("rooms_file", "rooms.json"), ("subjects_file", "subjects.json"))},
        ios_bundle=s("IOS_BUNDLE_ID"),
        play_demo=_play_demo(s("PLAY_DEMO")),
        android_certs=_certs(env.get("ANDROID_CERT_SHA256", "")),
        smtp_port=int(p) if (p := s("SMTP_PORT")).isdigit() else 587,
        smtp_password=env.get("SMTP_PASSWORD", ""),
    )
