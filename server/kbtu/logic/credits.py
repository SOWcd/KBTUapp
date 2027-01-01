"""The people of the app: the creator, the idea's author, the Team, and everyone whose idea, find (a bug) or code is in it.

A contribution (`credits`, written by the team with `kbtu.admin credit ...`) is a Telegram id (an account or not yet),
a GitHub login (`gh`: a pull request's author), or both (the team knows them as one person), a kind and one line in
ru, kk, en: OUR words about what shipped, never the person's message, gender-neutral and with
no name, handle, link or identifying detail (it is shown under "Student"). It is listed once shipped, newest first by
the day it shipped: no order by amount, nothing to argue about.

Ask first (the owner, Nov 29): a name and a face stand next to the lines ONLY after that person's yes to the text in
force (`_said`), while they are a signed-in student, not banned (`_CAN`). Otherwise (no answer yet, a no, a withdrawal,
a ban, no account, a deleted or unlinked account) every line stays, each as its own "Student" row: no name, face, id or
link, and nothing that says two nameless lines are one person's. The bot asks (`ask`); until they answer, "Student".
A login-only line (no Telegram id: a pull request's author, or a deleted account's) stands under that login (any case),
its lines together (the login is public on GitHub); a login beside a Telegram id shows only with that person's yes,
until then the line is a plain "Student" row. A shown person's card shows the login any of
their lines has (the newest spelling) and takes in that login's lines that have no Telegram id: one card. Every answer
is a row of `credit_consents` (who, when, show or hide, to which text), never replaced: the latest one counts. A yes names the latest row the app saw (`rev`) and is
refused if a newer answer exists: a late or repeated yes never undoes a withdrawal. Asked by the bot's template once
per person and text version (`ask`), answered in the app, changed in Settings.

The Team (`credit_team`, `kbtu.admin team add|del`, audited): the core developers the creator picked, first added first,
each a card with their lines under it (not again below). Without a yes, a member is not in the block at all, their
lines stay below as anyone's.

The creator alone is named without a yes: he is public as the creator everywhere already (`person.founder`, /api/me's
support), and nothing else of his is shown here. The idea's author follows the rule.

Deleting an account: its consents go (`_DEL_GONE`) and its lines lose the Telegram id (`gone`): what the app got stays
in the list as nameless "Student" rows (the login beside the Telegram id goes too: a login-only line stays under its
login), and nothing left behind points at the account. An account moved to another
Telegram (`kbtu.admin move`) takes its lines along and is hidden (`moved` writes a no): the new profile shows only after
their own yes, from the list's row or Settings (a no: the bot doesn't ask again).
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import uuid

from . import core
from ..db import tx
from .core import PERSON_COLS, ApiError, Viewer, one, person_ref, rows

KINDS = ("idea", "find", "code")
THANKS = False  # ENABLE_CREDIT_THANKS: owner-approved bot texts only
NOTICES = ("credit_recorded", "credit_shipped")
GROUP = 15 * 60
LINE_MAX = 90     # a line is a few words; the CLI refuses more
CONSENT = "cr3"   # the sheet's text (web: cr.ask*); a reworded sheet is a new version, the app shows it once again.
# Nov 29 only its title became a question (ask first): what a yes shows is unchanged, so cr3's yeses stand
REMIND = "lines are OUR words: gender-neutral, no name, handle, link or identifying detail (shown under \"Student\")"

# the one rule of who may be named, answer and be asked: a signed-in student (not a typed-in row), not banned.
# Over `users u LEFT JOIN students s`
_CAN = "(u.tg_id > 0 AND u.banned_at IS NULL AND s.user_id IS NOT NULL AND s.manual = 0)"
# the latest answer, joined as k
_LAST = "LEFT JOIN credit_consents k ON k.id = (SELECT x.id FROM credit_consents x WHERE x.user_id = u.id ORDER BY x.id DESC LIMIT 1)"
_TEAM = "EXISTS (SELECT 1 FROM credit_team t WHERE t.user_id = u.id)"
_HAS = f"((u.is_founder = 0 AND {_TEAM}) OR u.mark = 'idea' OR EXISTS (SELECT 1 FROM credits c WHERE c.tg_id = u.tg_id AND c.shipped_on IS NOT NULL))"
_COLS = f"{PERSON_COLS}, u.tg_id, u.banned_at, {_CAN} AS can, k.id AS rev, k.show, k.version"


def _said(r) -> bool | None:
    """Their answer as it stands: a yes to this text, a no (to any text: never asked again), or none (an old yes too).
    Only a yes names them."""
    return None if r["rev"] is None or (r["show"] and r["version"] != CONSENT) else bool(r["show"])


def named(con, uid: int) -> bool:
    """Their latest answer is a yes to this text: only then may their contributions be tied to them (the Ideas and Vibe
    coder medals on someone else's view of their profile, the medal ranking)."""
    r = one(con, f"SELECT k.id AS rev, k.show, k.version FROM users u {_LAST} WHERE u.id = ?", uid)
    return bool(r) and _said(r) is True


NAMED_SQL = f"EXISTS (SELECT 1 FROM users u {_LAST} WHERE u.id = {{uid}} AND k.show = 1 AND k.version = '{CONSENT}')"


def _state(con, uid: int):
    return one(con, f"SELECT {_COLS}, {_TEAM} AS team, {_HAS} AS has FROM users u LEFT JOIN students s ON s.user_id = u.id {_LAST} WHERE u.id = ?", uid)


# ------------------------------------------------------------ the list

def _item(r) -> dict:
    return {"kind": r["kind"], "text": {"ru": r["ru"], "kk": r["kk"], "en": r["en"]}, "on": r["shipped_on"]}


def _named(r) -> bool:
    return bool(r) and r["id"] is not None and bool(r["can"]) and _said(r) is True


def _tie(cid: int) -> str:
    """Same-day lines in an order that says nothing of when they were entered or whose they are."""
    return hashlib.sha256(f"credit:{cid}".encode()).hexdigest()


def listing(con, v: Viewer) -> dict:
    """GET /api/credits: the whole screen in four reads. Nobody's Telegram id, row id or answer leaves here; a line
    without its person's yes is a row of its own with `person: null`."""
    if not con.in_transaction:  # one snapshot for all the reads: an answer landing between them can't pair an old
        con.execute("BEGIN")    # yes with a newer line
        try:
            return listing(con, v)
        finally:
            con.execute("COMMIT")
    top = rows(con, f"""SELECT {_COLS} FROM users u LEFT JOIN students s ON s.user_id = u.id {_LAST}
        WHERE (u.is_founder = 1 OR u.mark = 'idea') AND u.tg_id > 0""")
    founder = next((p for p in top if p["is_founder"]), None)
    idea = next((p for p in top if p["mark"] == "idea" and not p["is_founder"]), None)
    # the Team: who said yes; the creator and the idea's author have their own cards
    team = [r for r in rows(con, f"""SELECT {_COLS} FROM credit_team t JOIN users u ON u.id = t.user_id
        LEFT JOIN students s ON s.user_id = u.id {_LAST}
        WHERE u.is_founder = 0 AND u.mark IS NOT 'idea' ORDER BY t.added_at, t.user_id""") if _named(r)]
    team_items: dict[int, list] = {r["tg_id"]: [] for r in team}
    me = _state(con, v.id)
    got = rows(con, f"""SELECT c.id AS cid, c.tg_id AS whose, c.gh, c.kind, c.ru, c.kk, c.en, c.shipped_on, {_COLS}
        FROM credits c LEFT JOIN users u ON u.tg_id = c.tg_id AND u.tg_id > 0 LEFT JOIN students s ON s.user_id = u.id {_LAST}
        WHERE c.shipped_on IS NOT NULL ORDER BY c.shipped_on DESC, c.id DESC""")
    people: dict[object, dict] = {}
    idea_items, my_items = [], []
    aside = {founder and founder["tg_id"], _named(idea) and idea["tg_id"], *team_items}  # the creator's, the idea's author's and the Team's lines
    # who is named here, and a named person's GitHub login (from any line of theirs; only their yes ties the two)
    refs = {r["whose"]: person_ref(r) for r in got if r["whose"] not in aside and _named(r)}
    own = {r["gh"].lower(): r["whose"] for r in reversed(got) if r["gh"] and r["whose"] in refs}
    my_gh = None  # the login my named card would show: the consent sheet shows it too, so a yes sees it
    for r in got:
        if r["whose"] is not None and r["whose"] == me["tg_id"]:
            my_items.append(_item(r))
            my_gh = my_gh or r["gh"]
        if founder and r["whose"] == founder["tg_id"]:
            continue  # the creator's own work is the app itself
        if _named(idea) and r["whose"] == idea["tg_id"]:
            idea_items.append(_item(r))
            continue
        if r["whose"] in team_items:
            team_items[r["whose"]].append(_item(r))
            continue
        # a named person's lines together (with a login-only line of their login), where their newest stands; a GitHub
        # login's too; a nameless line alone. A line without its person's yes never joins a named card
        # the login the team put beside a Telegram id is theirs too: shown only with their yes; a login-only line (a
        # pull request's author, or a deleted account's) stands under its public login
        gh = r["gh"] if r["whose"] is None or r["whose"] in refs else None
        whose = r["whose"] if r["whose"] in refs else own.get(gh.lower()) if gh and r["whose"] is None else None
        row = people.setdefault(whose if whose is not None else ("gh", gh.lower()) if gh else ("line", r["cid"]),
                                {"person": refs.get(whose), "gh": None, "items": [], "at": (r["shipped_on"], _tie(r["cid"]))})
        row["gh"] = row["gh"] or gh  # newest first: the card shows its newest line's spelling
        row["items"].append(_item(r))
    is_idea = bool(idea and idea["id"] == v.id)
    is_team = bool(me["team"]) and not is_idea and not me["is_founder"]
    said = _said(me)
    return {
        "founder": person_ref(founder) if founder and founder["banned_at"] is None else None,
        "idea": {"person": person_ref(idea) if _named(idea) else None, "items": idea_items} if idea else None,
        "team": [{"person": person_ref(r), "items": team_items[r["tg_id"]]} for r in team],
        "people": [{"person": p["person"], "items": p["items"]} | ({"gh": p["gh"]} if p["gh"] else {}) for p in sorted(people.values(), key=lambda p: p["at"], reverse=True)],
        # what is mine here, for the sheet and Settings' switch (kept while a yes stands, to take it back);
        # rev: my latest answer, which a yes must name. Nothing of mine: null, and nothing is offered
        "mine": {"consent": said, "rev": me["rev"], "idea": is_idea, "items": my_items,
                 **({"gh": my_gh} if my_gh else {}), **({"team": True} if is_team else {})}
        if me["can"] and (my_items or is_idea or is_team or said) else None,
        "version": CONSENT,
    }


# ------------------------------------------------------------ the consent

def answer(con, v: Viewer, body: dict) -> dict:
    """PUT /api/credits/consent {show, consent, rev}: my yes or my no, said again any time; each a new row.
    A yes: to the text in force (`consent`), with something of mine to name me for, by one who may be named, and on
    top of the latest answer the app saw (`rev`, null: none): a yes from an older sheet, or sent twice, is `conflict`
    and changes nothing. A no is never refused for being late: it only ever hides."""
    if not isinstance(body, dict) or type(body.get("show")) is not bool:
        raise ApiError("bad_input")
    show, version, rev = body["show"], body.get("consent"), body.get("rev")
    if show and (version != CONSENT or not (rev is None or type(rev) is int)):
        raise ApiError("bad_input")
    if not show and not (isinstance(version, str) and re.fullmatch(r"cr\d{1,4}", version)):
        raise ApiError("bad_input")  # a no names the text it answers, an older one too
    with tx(con):
        me = _state(con, v.id)  # read again under the write lock: banned, unlinked or moved since the request began
        if not me["can"]:
            raise ApiError("need_student")
        if show and not me["has"]:
            raise ApiError("conflict", "nothing")  # a yes is to lines the sheet showed
        if show and me["rev"] != rev:
            raise ApiError("conflict", "stale")
        con.execute("INSERT INTO credit_consents (user_id, show, version, at) VALUES (?, ?, ?, ?)", (v.id, int(show), version, core.now()))
    return listing(con, v)


_ASKABLE = f"""{_CAN} AND u.is_founder = 0 AND {_HAS} AND (k.id IS NULL OR (k.show = 1 AND k.version != '{CONSENT}'))"""


def ask(con, dry: bool = False) -> int:
    """`kbtu.admin credit ask`: the bot's "shall we name you?" once per person and text version: those with a shipped
    line (or the idea's author, or on the Team) who can answer (`_CAN`, and the bot can write to them) and have not: never answered,
    or said yes to an older text. An explicit no is never asked again. The number of messages actually queued."""
    ref = f"cra:{CONSENT}"
    to = rows(con, f"""SELECT u.id FROM users u LEFT JOIN students s ON s.user_id = u.id {_LAST}
        WHERE {_ASKABLE} AND u.can_dm = 1
          AND NOT EXISTS (SELECT 1 FROM bot_outbox b WHERE b.user_id = u.id AND b.kind = 'credit_ask' AND b.ref = ?)
        ORDER BY u.id""", ref)
    if dry:
        return len(to)
    with tx(con):
        return sum(con.execute("INSERT OR IGNORE INTO bot_outbox (user_id, kind, ref, payload, send_after) VALUES (?, 'credit_ask', ?, '{}', ?)",
                               (r["id"], ref, core.now())).rowcount for r in to)


def asking(con, uid: int) -> int | None:
    """The bot, as it takes the message to send: the Telegram id to write to, read now (the account may have moved),
    while it is still theirs to answer (not banned, unlinked or answered meanwhile); else None."""
    r = one(con, f"SELECT u.tg_id FROM users u LEFT JOIN students s ON s.user_id = u.id {_LAST} WHERE u.id = ? AND {_ASKABLE}", uid)
    return r[0] if r else None


def gone(con, tg_id: int) -> None:
    """A deleted account: its lines stay, nameless for good (no Telegram id left on them). The login the team put
    beside the Telegram id goes too: it was shown only with their yes, and a line left with a login alone would stand
    under it, tying their lines to it without one."""
    # ponytail: credits.name (migration 246, the team's name before an account) is empty since migration 272 and never
    # written; a migration may drop the column
    con.execute("UPDATE credits SET tg_id = NULL, gh = NULL WHERE tg_id = ?", (tg_id,))


def moved(con, uid: int, old_tg: int, new_tg: int, merge: bool = False) -> None:
    """`kbtu.admin move`, inside its transaction: the account's lines follow it to its new Telegram, and its yes ends
    (another name and face may stand there now: their own yes again, the bot doesn't ask after this no; a merged move is not undone by moving back). Lines already written for the new Telegram id would
    come under this account too: refused unless the team says they are the same person's (`--merge-credits`)."""
    if not merge and one(con, "SELECT 1 FROM credits WHERE tg_id = ?", new_tg):
        raise ValueError("the target Telegram has its own lines in People of the app: --merge-credits if they are this person's too")
    con.execute("UPDATE credits SET tg_id = ? WHERE tg_id = ?", (new_tg, old_tg))
    # always a new "no" row where there is anything to answer about: a yes still on its way from the old Telegram names
    # an older answer (or none) and is refused, whatever the last answer was
    if (one(con, "SELECT 1 FROM credit_team WHERE user_id = ?", uid) or one(con, "SELECT 1 FROM credits WHERE tg_id = ?", new_tg)
            or one(con, "SELECT 1 FROM credit_consents WHERE user_id = ?", uid)):
        con.execute("INSERT INTO credit_consents (user_id, show, version, at) VALUES (?, 0, ?, ?)", (uid, CONSENT, core.now()))


# ------------------------------------------------------------ the team's CLI (kbtu.admin credit ...)

GH = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}")  # GitHub's own login rule, near enough


def _login(gh: str) -> str:
    if not GH.fullmatch(gh):
        raise ValueError("gh:<a GitHub login>")
    return gh


def add(con, who: int | str, kind: str, ru: str, kk: str, en: str, gh: str | None = None, quiet: bool = False) -> int:
    """who: a Telegram id, "uid:<app user id>", or "gh:<login>" alone; gh: the same person's login beside their account, on their
    named card (after their yes)."""
    lines = [" ".join(x.split()) for x in (ru, kk, en)]
    alone = isinstance(who, str) and who.startswith("gh:")
    internal = isinstance(who, str) and who.startswith("uid:")
    if alone and gh is not None:
        raise ValueError("gh:<login> or a Telegram id with --gh <login>, not both")
    gh = _login(who[3:] if alone else gh) if alone or gh is not None else None
    tg_id = None if alone or internal else int(who)
    if (tg_id is not None and tg_id <= 0) or kind not in KINDS or not all(0 < len(x) <= LINE_MAX for x in lines):
        raise ValueError(f"a Telegram id, one of {KINDS}, three lines of 1..{LINE_MAX} characters")
    if any(re.search(r"@\w|https?://|t\.me/|www\.|\d{5,}", x, re.I) for x in lines):
        raise ValueError(f"no handle, link or id in a line: {REMIND}")
    with tx(con):
        if internal:
            user = one(con, "SELECT tg_id FROM users WHERE id = ? AND tg_id > 0 AND delete_at IS NULL", int(who[4:]))
            if not user:
                raise ValueError("no active Telegram account for that app user id")
            tg_id = user["tg_id"]
        cid = con.execute("INSERT INTO credits (tg_id, gh, kind, ru, kk, en, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                          (tg_id, gh, kind, *lines, core.now())).lastrowid
        if quiet:
            # A line can predate its account and the switch. Keep its silent choice beside its id, not a user.
            con.execute("INSERT INTO meta (key, value) VALUES (?, '1')", (f"credit_quiet:{cid}",))
        _thank(con, cid, "credit_recorded")
        return cid


def set_gh(con, cid: int, gh: str) -> None:
    """`credit gh <id> <login>`: the line's author's GitHub login, on a line already written (a Telegram id's too)."""
    gh = _login(gh)
    with tx(con):
        r = one(con, "SELECT tg_id FROM credits WHERE id = ?", cid)
        if not r:
            raise ValueError(f"no credit {cid}")
        con.execute("UPDATE credits SET gh = ? WHERE id = ?", (gh, cid))


def ship(con, cid: int, day: str | None = None) -> str:
    day = day or time.strftime("%Y-%m-%d", time.gmtime(core.now() + core.TZ))  # today in Almaty
    try:
        time.strptime(day, "%Y-%m-%d")
    except ValueError:
        raise ValueError("the day as YYYY-MM-DD") from None
    if len(day) != 10:
        raise ValueError("the day as YYYY-MM-DD")
    from .profiles import _celebrate, _levels
    with tx(con):
        before_ship = one(con, "SELECT shipped_on FROM credits WHERE id = ?", cid)
        # its author's Idea generator / Vibe coder level, recorded now for the app's unlock moment (no bot message)
        who = one(con, """SELECT u.id FROM credits c JOIN users u ON u.tg_id = c.tg_id AND u.tg_id > 0
            JOIN students s ON s.user_id = u.id WHERE c.id = ?""", cid)
        before = _levels(con, who[0]) if who else None
        if not con.execute("UPDATE credits SET shipped_on = ? WHERE id = ?", (day, cid)).rowcount:
            raise ValueError(f"no credit {cid}")
        if who:
            _celebrate(con, who[0], before)
        if before_ship and before_ship[0] is None:
            _thank(con, cid, "credit_shipped")
    return day


def team(con, uid: int, on: bool) -> bool:
    """`kbtu.admin team add|del`: the creator puts a person on the Team or takes them off, in the audit log. Whether
    anything changed."""
    with tx(con):
        n = (con.execute("INSERT OR IGNORE INTO credit_team (user_id, added_at) VALUES (?, ?)", (uid, core.now())) if on
             else con.execute("DELETE FROM credit_team WHERE user_id = ?", (uid,))).rowcount
        if n:
            core.log_action(con, None, "team_add" if on else "team_del", f"user:{uid}")
    return bool(n)


def delete(con, cid: int) -> None:
    with tx(con):
        if not con.execute("DELETE FROM credits WHERE id = ?", (cid,)).rowcount:
            raise ValueError(f"no credit {cid}")
        con.execute("DELETE FROM meta WHERE key = ?", (f"credit_quiet:{cid}",))
        # credits.id may be reused. Remove this reference before a new line can inherit it.
        for b in rows(con, f"""SELECT id, payload FROM bot_outbox WHERE kind IN {NOTICES}
                AND sent_at IS NULL AND error IS NULL
                AND EXISTS (SELECT 1 FROM json_each(payload, '$.ids') WHERE value = ?)""", cid):
            p = json.loads(b["payload"])
            p["ids"].remove(cid)
            con.execute("UPDATE bot_outbox SET payload = ? WHERE id = ?", (json.dumps(p), b["id"]))


def _thank(con, cid: int, kind: str) -> None:
    """Inside add/ship's transaction: only a new source transition queues a notice; no history is swept."""
    if not THANKS or one(con, "SELECT 1 FROM meta WHERE key = ?", f"credit_quiet:{cid}"):
        return
    u = one(con, """SELECT u.id FROM credits c JOIN users u ON u.tg_id = c.tg_id
        WHERE c.id = ? AND u.tg_id > 0 AND u.can_dm = 1 AND u.banned_at IS NULL
        AND u.delete_at IS NULL AND u.is_founder = 0 AND u.n_broadcasts = 1""", cid)
    if not u:
        return
    t = core.now()
    # A fixed window from its first line; never append to a leased, attempted or already sent batch.
    b = one(con, """SELECT id, payload FROM bot_outbox WHERE user_id = ? AND kind = ?
        AND sent_at IS NULL AND error IS NULL AND json_extract(payload, '$.at') > ?
        AND send_after = json_extract(payload, '$.at') + ? ORDER BY id DESC LIMIT 1""", u[0], kind, t - GROUP, GROUP)
    if b:
        p = json.loads(b["payload"])
        p["ids"].append(cid)
        con.execute("UPDATE bot_outbox SET payload = ? WHERE id = ?", (json.dumps(p), b["id"]))
    else:
        con.execute("INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after) VALUES (?, ?, ?, ?, ?)",
                    (u[0], kind, f"cr:{uuid.uuid4().hex}", json.dumps({"ids": [cid], "at": t}), t + GROUP))


def thanks_notice(con, m):
    """Read the live queue and source rows, including language and eligibility, again at the send slot."""
    if not THANKS:
        return None
    from .. import texts
    b = one(con, """SELECT b.payload, u.lang, u.tg_id FROM bot_outbox b JOIN users u ON u.id = b.user_id
        WHERE b.id = ? AND b.user_id = ? AND b.kind = ? AND b.ref = ? AND b.sent_at IS NULL AND b.error IS NULL
        AND u.tg_id > 0 AND u.can_dm = 1 AND u.banned_at IS NULL AND u.delete_at IS NULL
        AND u.is_founder = 0 AND u.n_broadcasts = 1""", m["id"], m["user_id"], m["kind"], m["ref"])
    if not b or b["tg_id"] != m["tg_id"]:
        return None
    shipped = m["kind"] == "credit_shipped"
    found = rows(con, """SELECT c.* FROM json_each(?, '$.ids') j JOIN credits c ON c.id = j.value
        WHERE c.tg_id = ? AND (c.shipped_on IS NOT NULL) = ?
        AND NOT EXISTS (SELECT 1 FROM meta WHERE key = 'credit_quiet:' || c.id) ORDER BY j.key""",
                 b["payload"], b["tg_id"], int(shipped))
    if not found:
        return None
    lang = b["lang"] if b["lang"] in ("ru", "kk", "en") else "ru"
    line = found[0][lang] if len(found) == 1 else "\n".join(f"• {r[lang]}" for r in found[:3])
    if len(found) > 3:
        line += "\n" + texts.bot_message(lang, "credit_more", n=len(found) - 3)[0]
    template = "credit_shipped" if shipped else f"credit_recorded_{found[0]['kind']}" if len(found) == 1 else "credit_recorded_many"
    if shipped and len(found) > 1:
        template = "credit_shipped_many"
    return (*texts.bot_message(lang, template, line=line), "people")


def ask_after(con, uid: int) -> int:
    """The existing name question waits behind a queued thank-you and a day after a sent/uncertain one."""
    r = one(con, """SELECT MAX(CASE WHEN sent_at IS NOT NULL THEN sent_at + 86400
            WHEN error = 'attempted' THEN COALESCE(json_extract(payload, '$.notice_at'), send_after) + 86400
            WHEN error IS NULL THEN send_after + 86400 END)
        FROM bot_outbox WHERE user_id = ? AND kind = 'credit_shipped'""", uid)
    return r[0] or 0
