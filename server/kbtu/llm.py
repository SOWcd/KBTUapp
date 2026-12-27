"""The AI provider chain: one OpenAI-shaped client over every free account the owner has, an ordered chain
of (provider, model) links from the strongest to the weakest. A link that is rate-limited, busy, slow or answers
nonsense hands over to the next and rests for its reset time; a missing key drops that provider's links; Munito runs
on every configured key. Which link answered is logged and counted per day (never
the prompt). The chain's model names are measured from the providers' lists on prod; AI_CHAIN overrides them
("provider:model,provider:model"), so a renamed model is fixed without a deploy of code."""
from __future__ import annotations

import asyncio
import contextlib
import itertools
import json
import logging
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from json import loads

import anyio
import httpx

log = logging.getLogger("kbtu.llm")

URLS = {
    "cf": "https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1/chat/completions",
    "munito": "https://api.munito.ai/inference/v1/chat/completions",
    # Munito's EU host: the global one "can run in any region" (docs.munito.ai/gdpr-data-residency); the forum's look
    # must stay in the EU (privacy policy, section 11).
    "munitoeu": "https://api.eu.munito.ai/inference/v1/chat/completions",
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
    "groq": "https://api.groq.com/openai/v1/chat/completions",
    # APInex (apinex.bond/llms.txt): an OpenAI-compatible reseller; free/* models spend a daily allowance
    # (20M weighted tokens, V4.1 Flash weighs 3) at 15 req/min per account (api/public/subscriptions, /rate-limits)
    "apinex": "https://api.apinex.bond/v1/chat/completions",
    # Google's OpenAI-compatible endpoint (aistudio.google.com/docs/openai): the key as a Bearer header, never in the URL
    "google": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
}
# the biggest free limits first: APInex, Munito (rate limits only, no daily cap), Groq (~1K
# req/day per model), Cloudflare (10k neurons/day for all its models; these three
# answer on the free plan in 1.2-1.5 s), OpenRouter (50 free req/day)
CHAIN = ("apinex:free/deepseek-v4.1-flash,munito:deepseek-ai/deepseek-v4.1-flash-1017,munito:zai-org/glm-5.3-flash,"
         "groq:openai/gpt-oss-120b,groq:qwen/qwen3.8-27b,groq:openai/gpt-oss-20b,cf:@cf/qwen/qwen3-30b-a3b-fp8,"
         "cf:@cf/meta/llama-3.3-70b-instruct-fp8-fast,cf:@cf/mistralai/mistral-small-3.1-24b-instruct,openrouter:nvidia/nemotron-3-ultra-550b-a55b:free")
RETRY_WAIT = 1.0     # before the one retry of a lone link
REST = 60             # a limited or busy link without a Retry-After rests this long
REST_BROKEN = 86400  # 401/402/403/404 (a dead key, no credit, a model gone): parked a day, then a fresh try
# Link health, from the last two days' counts every worker shares (meta ai_use/ai_why), not this process's memory: the
# server runs several workers and restarts on each deploy, and each used to spend its own tries on a dead link.
# A fault is the link's own (an HTTP error, a timeout); an unusable answer is the text's, never the link's.
SICK = 5            # faults with no answer at all: "dead", skipped (re-asked once its faults age out of the two days)
SLOW_MS = 8000      # average answer slower than this: "slow"; a waiting student's race asks it after the others
HEALTH_TTL = 60     # seconds a worker keeps the health it read
BAD_MOST = 3        # unusable answers in one call: the text is the problem, the rest of the chain would answer it no better
TIMEOUT = 60
HEDGE = 1.5     # race: how long the first link has alone before another company's is asked too
EFFORT_OK = ("munito", "munitoeu")  # the providers known to take reasoning_effort (chat's effort)
# Google, the assistant's first try (chat's lead=; app.py: ASSIST_LEAD not off and the student's own yes,
# assistant.GOOGLE_YES): series 4 only, the one on the free tier. Free tier: often 503 "high demand"
# (2 of 3 calls answered), so one quick retry, then the usual chain; both tries share LEAD_WAIT of wall clock, the most a student waits longer when Google fails.
# ponytail: whole answers took 3.1 to 6.5 s (effort low, 700 tokens); so 9 s lets them through. An answer
# shown as it is written (live) gets TALK more from its first words: LEAD_FIRST is for those alone (at 9 a failing Google
# made one line take 11 s).
# Lower it once the admin's AI page shows Google's average (ms / ok)
GOOGLE = "google:gemini-4-hydrogen"
LEAD_WAIT = 9.0
LEAD_FIRST = 5.0
LEAD_BACKOFF = 0.4
# Gemini 4 can't stop thinking and its thinking counts in max_tokens (aistudio.google.com/docs/thinking): any
# effort asked becomes its lowest level, "low" ("none" and "minimal" are refused there)
GOOGLE_EFFORT = "low"
TALK = 20.0     # live=: the wall clock a link has to finish once its first words are on the screen (its silence is still cut at timeout)
RACE_MOST = 3   # race: links asked at once, at most (each a request on someone's rate limit)


async def _streamed(http: httpx.AsyncClient, url: str, feed: Callable[[str], None], *, json: dict, **kw) -> httpx.Response:
    """The same call with the answer read as it is written: feed gets the whole text so far after each piece. Comes back
    as the plain answer's shape, so chat() judges both alike; a host that doesn't stream answers whole."""
    async with http.stream("POST", url, json={**json, "stream": True}, **kw) as r:
        if r.status_code != 200 or not r.headers.get("content-type", "").startswith("text/event-stream"):
            await r.aread()
            return r
        text, finish = "", None
        lines = r.aiter_lines()
        async for line in lines:
            if not line.startswith("data:"):
                continue
            if (data := line[5:].strip()) == "[DONE]":
                # the body read to its end keeps the connection for the next answer; a host slow to end it loses only that
                with contextlib.suppress(TimeoutError, httpx.HTTPError):
                    async with asyncio.timeout(0.2):
                        async for _ in lines:
                            pass
                break
            try:
                chunk = loads(data)
                if chunk.get("error"):
                    raise httpx.RemoteProtocolError("the provider broke off")
                choice = (chunk.get("choices") or [{}])[0]
                piece, finish = (choice.get("delta") or {}).get("content"), choice.get("finish_reason") or finish
            except (ValueError, AttributeError, TypeError, KeyError, IndexError, RecursionError):
                raise httpx.DecodingError("not a chat chunk") from None
            if isinstance(piece, str) and piece:
                text += piece
                feed(text)
    return httpx.Response(200, json={"choices": [{"message": {"content": text}, "finish_reason": finish}]})


class ChatFailure(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class Busy(ChatFailure):
    """No link answered (all resting, limited or down): try again later."""

    def __init__(self, reason: str = "provider_error"):
        super().__init__(reason)


class BadAnswers(ChatFailure):
    """Links answered, but nothing the caller could use."""

    def __init__(self, reason: str = "bad_answer"):
        super().__init__(reason)


@dataclass(frozen=True)
class Link:
    provider: str
    model: str
    key: str                     # which key (munito, munito2): its own rest
    url: str
    token: str

    @property
    def name(self) -> str:
        return f"{self.key}:{self.model}"


_rest: dict[str, float] = {}     # link name -> resting until (this process)
_health: dict = {"at": 0.0, "path": None, "links": {}}  # this worker's copy of health(), refreshed every HEALTH_TTL
_turn = itertools.count()        # which key of a provider goes first this time: the keys share the load


def links(cfg, chain: str | None = None) -> list[Link]:
    """The chain for this config: every (provider, model) whose key is set, Munito once per key."""
    keys = {"cf": [("cf", cfg.cf_ai_token)] if cfg.cf_account_id and cfg.cf_ai_token else [],
            "munito": [(f"munito{i + 1 if i else ''}", k) for i, k in enumerate(cfg.munito_keys) if k],
            "munitoeu": [(f"munitoeu{i + 1 if i else ''}", k) for i, k in enumerate(cfg.munito_keys) if k],
            "openrouter": [("openrouter", cfg.openrouter_key)] if cfg.openrouter_key else [],
            "groq": [("groq", cfg.groq_key)] if cfg.groq_key else [],
            "apinex": [("apinex", cfg.apinex_key)] if cfg.apinex_key else [],
            "google": [("google", cfg.gemini_key)] if cfg.gemini_key else []}
    out = []
    for item in (chain or cfg.ai_chain or CHAIN).split(","):
        provider, _, model = item.strip().partition(":")
        for name, token in keys.get(provider, []):
            out.append(Link(provider, model, name, URLS[provider].format(account=cfg.cf_account_id), token))
    return out


def available(cfg) -> bool:
    return bool(links(cfg))


def _count(path: str | None, link: str, ok: bool, ms: int = 0, why: str | None = None) -> None:
    """Today's answers and failures per link, for the admin's AI page (meta ai_use:<day>): [ok, fail, ms, timed], ms the
    sum of the timed answers' milliseconds (average = ms / timed; older rows are [ok, fail]). Its own short
    connection: a request cut at the 30 s cap abandons this thread, which must never touch the request's pooled one.
    why: a failure's reason ("http 401", "ReadTimeout", "bad check": "bad " for an unusable answer), counted per link in
    meta ai_why:<day> ({link: {reason: n}}): which links are broken and how, never the text or the key."""
    if not path:
        return
    from . import db  # here: llm is imported by db's users
    from .logic.core import TZ
    c = None
    try:
        c = db.connect(path)
        c.execute("PRAGMA busy_timeout = 200")  # telemetry must not hold up an answer behind another writer
        with db.tx(c):
            key = f"ai_use:{time.strftime('%Y-%m-%d', time.gmtime(time.time() + TZ))}"  # Almaty's day, as the app's today
            row = c.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
            use = json.loads(row[0]) if row else {}
            n = use.setdefault(link, [0, 0])
            n += [0] * (4 - len(n))  # Supply zero timing totals for counters stored without latency samples.
            n[0 if ok else 1] += 1
            if ok:
                n[2] += ms
                n[3] += 1
            c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, json.dumps(use)))
            if why:
                key = "ai_why:" + key.split(":", 1)[1]
                row = c.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
                whys = json.loads(row[0]) if row else {}
                whys.setdefault(link, {})[why] = whys.get(link, {}).get(why, 0) + 1
                c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, json.dumps(whys)))
    except (sqlite3.Error, ValueError, TypeError, AttributeError) as exc:
        log.warning("ai usage not saved (%s)", type(exc).__name__)
    finally:
        if c is not None:
            c.close()


def health(con, days: int = 2) -> dict[str, dict]:
    """Each link over the last `days` days that counted anything: {link: {ok, fail, bad, ms (average), why, state}}.
    fail counts every failure, bad the unusable answers among them (only days with reasons tell them apart); state:
    "dead" (SICK faults or more, no answer), "sick" (more faults than answers), "slow" (SLOW_MS on average) or "ok"."""
    out: dict[str, dict] = {}
    for key, value in con.execute("SELECT key, value FROM meta WHERE key LIKE 'ai_use:%' ORDER BY key DESC LIMIT ?", (days,)).fetchall():
        row = con.execute("SELECT value FROM meta WHERE key = ?", ("ai_why:" + key.split(":", 1)[1],)).fetchone()
        whys = json.loads(row[0]) if row else {}
        for link, n in json.loads(value).items():
            n = n + [0] * (4 - len(n))
            h = out.setdefault(link, {"ok": 0, "fail": 0, "bad": 0, "ms": 0, "timed": 0, "why": {}, "fault": 0})
            for i, f in enumerate(("ok", "fail", "ms", "timed")):
                h[f] += n[i]
            for why, k in whys.get(link, {}).items():
                h["why"][why] = h["why"].get(why, 0) + k
                h["bad" if why.startswith("bad ") else "fault"] += k
    for h in out.values():
        h["ms"] = h["ms"] // h.pop("timed") if h["timed"] else 0
        fault = h.pop("fault")
        h["state"] = ("dead" if fault >= SICK and not h["ok"] else "sick" if fault >= SICK and fault > h["ok"]
                      else "slow" if h["ms"] > SLOW_MS and h["ok"] >= 3 else "ok")
    return out


def _states(path: str | None) -> dict[str, str]:
    """{link: state} from health(), read at most once per HEALTH_TTL by this worker; nothing known: {}."""
    if not path:
        return {}
    if _health["path"] == path and _health["at"] > time.time() - HEALTH_TTL:
        return _health["links"]
    from . import db
    got, c = {}, None
    try:
        c = db.connect(path)
        got = {k: h["state"] for k, h in health(c).items()}
    except (sqlite3.Error, ValueError, TypeError, AttributeError) as exc:
        log.warning("ai health not read (%s)", type(exc).__name__)
    finally:
        if c is not None:
            c.close()
    _health.update(at=time.time(), path=path, links=got)
    return got


def _rest_until(name: str, until: float) -> None:
    """A rest only ever grows: a later failure (a lead's retry) never shortens one a Retry-After set."""
    _rest[name] = max(_rest.get(name, 0), until)


def _rest_for(r: httpx.Response) -> float:
    try:
        return max(1.0, min(float(r.headers.get("retry-after") or REST), 86400.0))
    except ValueError:
        return REST


async def chat(cfg, http: httpx.AsyncClient, messages: list[dict], *, max_tokens: int = 800, temperature: float = 0.2,
               check: Callable[[str], bool] | None = None, con=None, only: tuple[str, ...] | None = None,
               timeout: float = TIMEOUT, chain: str | None = None, race: bool = False, effort: str | None = None,
               lead: str | None = None, lead_ok: Callable[[], bool] | None = None,
               log_response: bool = True, exhaustive: bool = False, single_attempt: bool = False,
               before_send: Callable[[], None] | None = None,
               live: Callable[[str | None], bool] | None = None) -> tuple[str, str]:
    """(the answer's text, the link that gave it). check: is this answer usable (JSON that parses, ...)? If not, the next
    link is asked; the one that answered doesn't rest for it. only: these providers and no other, whatever AI_CHAIN says
    (what the privacy policy names for a text), asked in that order; chain: a caller's own links instead of the shared
    chain. race: a student waits: the first link, and if it hasn't answered in HEDGE seconds (or failed),
    another company's at once; the first usable answer wins, then the rest one by one. Busy: none answered; BadAnswers: none usable.
    effort: Munito's `reasoning_effort` ("none": no thinking first). Measured on prod: an event's announcement sent
    both DeepSeek flash models reasoning through all 3500 tokens with no answer (21-37 s each, then the next link); with
    "none" the same form came in 1-2 s. Only Munito's hosts get the field: another provider may refuse an unknown one.
    lead: links ("provider:model,...", outside only= and chain=) asked first, each
    within LEAD_WAIT and once more after a busy failure; then everything above as without it. No key: nothing asked.
    lead_ok: asked (in a thread) right before each send to a lead; False: that lead is skipped, the chain runs (the
    student's yes withdrawn while the question was on its way). Disable log_response for errors that may echo private text.
    exhaustive: try every eligible link outside cooldown, even after a sibling key timed out or returned bad text.
    Its timeout bounds each request's wall clock.
    single_attempt: one HTTP request only, with no retry, lead, race or spare key.
    before_send: checked in a thread immediately before each HTTP request; a refusal propagates to the caller.
    live: the answer as it is written: called on the loop with a link's whole text so far, True once any of it is shown.
    The first link shown speaks alone: the others asked beside it are dropped and it gets TALK to finish. live(None): that
    link failed midway, what was shown is void, and the chain goes on."""
    answered = busy = False
    failures: set[str] = set()
    had_cooldown = False
    after = None  # the last busy answer's Retry-After, in seconds (inf: one we can't read)
    try:
        path = con.execute("PRAGMA database_list").fetchone()[2] if con is not None else None  # _count's own connection
    except sqlite3.Error:
        path = None  # unavailable telemetry must not block requests
    pool = [x for x in links(cfg, chain) if only is None or x.provider in only]
    if only:  # stable: each provider's links keep the chain's order
        pool.sort(key=lambda x: only.index(x.provider))
    turn = next(_turn)  # one model on several keys: each call starts from the next key, the others stay its spares
    pool = [x for _, g in itertools.groupby(pool, key=lambda x: (x.provider, x.model)) for g in [list(g)]
            for x in g[turn % len(g):] + g[:turn % len(g)]]
    states = await asyncio.to_thread(_states, path)
    if not exhaustive:
        pool = [x for x in pool if states.get(x.name) != "dead"] or pool  # all dead: asked anyway
    if race:  # a student waits: the healthy and quick first (publication gates keep the strongest first, see ai.py)
        pool.sort(key=lambda x: states.get(x.name) in ("dead", "sick", "slow"))
    hung: set = set()  # (provider, model) that timed out: its other keys share the host, they'd hang as long
    bad: list = []     # (company, model) that answered unusably: the same model on another key answers the same
    company = lambda x: (x.provider.removesuffix("eu"), x.model)  # noqa: E731
    voice = lead_clock = None  # live: the link on the screen; the wall clock of the lead being asked
    racing: dict = {}  # the race's requests in flight: task -> link

    def feed(link, clock, text: str) -> None:
        nonlocal voice
        if voice not in (None, link) or not live(text) or voice:
            return
        voice = link
        for t, x in racing.items():
            if x is not link:
                t.cancel()
        for c in (clock, lead_clock):
            if c:
                c.reschedule(asyncio.get_running_loop().time() + TALK)

    def cooling(x) -> bool:
        return _rest.get(x.name, 0) > time.time()

    def skip(x) -> bool:
        nonlocal had_cooldown
        if exhaustive:
            if cooling(x):
                had_cooldown = True
                return True
            return False
        return len(bad) >= BAD_MOST or (x.provider, x.model) in hung or company(x) in bad

    async def ask(link, wait: float = timeout) -> str | None:
        nonlocal voice
        text = None
        try:
            text = await attempt(link, wait)
            return text
        finally:
            if text is None and voice is link:
                voice = None
                live(None)

    async def attempt(link, wait: float) -> str | None:
        nonlocal answered, busy, after
        t0 = time.time()
        busy, after = False, None
        thought = effort if link.provider in EFFORT_OK else GOOGLE_EFFORT if link.provider == "google" else None
        if before_send is not None:
            await asyncio.to_thread(before_send)
        try:
            async with asyncio.timeout(wait if exhaustive else None) as clock:
                call = {"headers": {"Authorization": f"Bearer {link.token}"}, "timeout": wait,
                        "json": {"model": link.model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature,
                                 **({"reasoning_effort": thought} if effort and thought else {})}}
                r = await (_streamed(http, link.url, lambda text: feed(link, clock, text), **call) if live else http.post(link.url, **call))
        except (httpx.HTTPError, TimeoutError) as exc:
            busy = True
            log.warning("ai %s: %s", link.name, type(exc).__name__)
            _rest_until(link.name, time.time() + REST)
            if isinstance(exc, (httpx.TimeoutException, TimeoutError)):
                failures.add("timeout")
                hung.add((link.provider, link.model))
            else:
                failures.add("provider_error")
            await asyncio.to_thread(_count, path, link.name, False, why=type(exc).__name__)
            return None
        if r.status_code == 429 or r.status_code >= 500:
            busy = True
            failures.add("provider_limit" if r.status_code == 429 else "provider_error")
            if (hint := r.headers.get("retry-after")) is not None:
                try:
                    after = float(hint)
                except ValueError:
                    after = float("inf")
            _rest_until(link.name, time.time() + _rest_for(r))
            log.warning("ai %s: http %d, resting", link.name, r.status_code)
            await asyncio.to_thread(_count, path, link.name, False, why=f"http {r.status_code}")
            return None
        if r.status_code != 200:
            failures.add("provider_limit" if r.status_code == 402 else "provider_error")
            # A bad key or missing model affects every request to this link. A request error skips one attempt.
            if r.status_code in (401, 402, 403, 404):
                _rest_until(link.name, time.time() + REST_BROKEN)
            if log_response:
                said = "(withheld: it repeats the key)" if link.token in r.text else r.text[:160].replace("\n", " ")
                log.warning("ai %s: http %d: %s", link.name, r.status_code, said)
            else:
                log.warning("ai %s: http %d", link.name, r.status_code)
            await asyncio.to_thread(_count, path, link.name, False, why=f"http {r.status_code}")
            return None
        try:
            body = r.json()
            choice = (body.get("choices") or body.get("result", {}).get("choices") or [{}])[0]
            text = (choice.get("message") or {}).get("content")
            cut = choice.get("finish_reason") == "length"
        except (ValueError, AttributeError, TypeError, KeyError, IndexError, RecursionError):
            text, cut = None, False
        answered = True
        if not isinstance(text, str) or not text.strip() or cut or (check and not check(text)):
            why = "cut" if cut else "empty" if not isinstance(text, str) or not text.strip() else "check"
            log.warning("ai %s: unusable answer (%s)", link.name, why)
            failures.add("bad_answer")
            bad.append(company(link))
            await asyncio.to_thread(_count, path, link.name, False, why=f"bad {why}")
            return None
        log.warning("ai %s answered in %.1f s", link.name, time.time() - t0)  # a warning: the server's log keeps warnings, the timing shows there
        await asyncio.to_thread(_count, path, link.name, True, round((time.time() - t0) * 1000))  # a write: never on the event loop
        return text

    if single_attempt:
        if not pool:
            raise Busy("no_links")
        link = next((x for x in pool if not cooling(x)), pool[0])
        text = await ask(link)
        if text is not None:
            return text, link.name
        reason = next(iter(failures), "provider_error")
        raise BadAnswers(reason) if answered else Busy(reason)

    async def lead_try(link) -> str | None:
        for again in (False, True):
            if lead_ok is not None and not await asyncio.to_thread(lead_ok):
                return None
            text = await ask(link, lead_wait)
            # a retry only after a busy answer that didn't ask for a longer wait than ours
            if text is not None or again or not busy or (after or 0) > LEAD_BACKOFF:
                return text
            await asyncio.sleep(LEAD_BACKOFF)

    lead_wait = min(LEAD_WAIT, LEAD_FIRST) if live else LEAD_WAIT
    leads = links(cfg, lead) if lead else []
    for link in leads:
        # failed both tries lately, or mostly fails (each try costs a student up to LEAD_WAIT): the chain at once
        if cooling(link):
            had_cooldown = True
            continue
        if not exhaustive and states.get(link.name) in ("dead", "sick"):
            continue
        try:  # the wall clock for both tries and their counting: the chain starts within LEAD_WAIT whatever happens
            async with asyncio.timeout(lead_wait) as lead_clock:
                text = await lead_try(link)
        except Exception as exc:  # noqa: BLE001 - out of time, or anything its answer raised: a failed lead, the chain runs
            from .logic.core import ApiError
            if isinstance(exc, ApiError):  # live's refusal (the account moved to another Telegram): no link's fault
                raise
            log.warning("ai %s: lead given up (%s)", link.name, type(exc).__name__)
            _rest_until(link.name, time.time() + REST)
            failures.add("timeout" if isinstance(exc, TimeoutError) else "provider_error")
            if isinstance(exc, TimeoutError):  # cut mid-request: ask() never counted that try
                await asyncio.to_thread(_count, path, link.name, False, why="lead timeout")
            continue
        finally:
            lead_clock = None
        if text is not None:
            _rest.pop(link.name, None)  # the retry answered: not resting for the first try's 503
            return text, link.name

    # every link resting: a rest is a guess (one timeout or 429 a minute ago), so the soonest to wake is asked anyway
    # rather than "busy" for everyone (else the assistant says busy too often)
    order = [x for x in pool if not cooling(x)]
    had_cooldown |= len(order) < len(pool)
    if not exhaustive and not order:
        order = sorted(pool, key=lambda x: _rest.get(x.name, 0))[:1]
    if race and len(order) > 1:
        firm = lambda x: x.provider.removesuffix("eu")  # noqa: E731  munitoeu and munito: one company's two hosts
        other = next((x for x in order[1:] if firm(x) != firm(order[0])), order[1])  # another company: its own outage
        # staggered (asked one by one, a 30 s ReadTimeout on the EU host and a resting second can hold the fill a
        # minute): each HEDGE s without an answer, or at once on a failure, the next link joins, at most
        # RACE_MOST in flight; the usual day is still one call
        waiting = [order[0], other] + [x for x in order if x not in (order[0], other)]
        order, tasks = [], racing
        try:
            while waiting or tasks:
                waiting = [x for x in waiting if not skip(x)]
                if not waiting and not tasks:
                    break
                if waiting and len(tasks) < RACE_MOST and not voice:
                    link = waiting.pop(0)
                    tasks[asyncio.ensure_future(ask(link))] = link
                done, _ = await asyncio.wait(tasks, timeout=HEDGE if waiting and len(tasks) < RACE_MOST else None,
                                             return_when=asyncio.FIRST_COMPLETED)
                for t in done:
                    link = tasks.pop(t)
                    if t.cancelled():  # dropped for the link that speaks: asked again only if that one fails
                        waiting.append(link)
                        continue
                    if t.result() is not None:
                        return t.result(), link.name
        finally:
            for t in tasks:
                t.cancel()
            # shielded: a stopped request's scope cancels again on every tick, which would cut httpcore's own cleanup short
            # and leave the provider's connection open and counted for good
            with anyio.CancelScope(shield=True):
                await asyncio.gather(*tasks, return_exceptions=True)
    for link in order:
        if skip(link):
            continue
        text = await ask(link)
        if text is not None:
            return text, link.name
    if not exhaustive and not answered and len(pool) == 1:
        # one provider alone may take this text (only=EU_ONLY): its single 502 or timeout would be "busy" for the student.
        # One more try after a breath; a real outage still says busy
        await asyncio.sleep(RETRY_WAIT)
        text = await ask(pool[0])
        if text is not None:
            return text, pool[0].name
    reason = (next(iter(failures)) if len(failures) == 1 else "mixed" if failures
              else "cooldown" if had_cooldown else "no_links")
    raise BadAnswers(reason) if answered else Busy(reason)


MUNITO_ADMIN = "https://api.munito.ai/admin/v1"


async def munito_account(cfg, http: httpx.AsyncClient) -> dict:
    """Munito's own view of each key (the keys can read their account): today's usage and the limits, as Munito
    gives them; a key that won't say is left out. Never the key itself."""
    out = {}
    for i, key in enumerate(cfg.munito_keys):
        got = {}
        for part in ("usage", "limits"):
            try:
                r = await http.get(f"{MUNITO_ADMIN}/{part}", headers={"Authorization": f"Bearer {key}"}, timeout=10)
                if r.status_code == 200:
                    got[part] = r.json()
            except (httpx.HTTPError, ValueError):
                pass
        if got:
            out[f"munito{i + 1 if i else ''}"] = got
    return out


def usage(con) -> dict[str, dict[str, list[int]]]:
    """{day: {link: [answers, failures, ms, timed]}} for the last 7 days (old [ok, fail] rows padded with zeros)."""
    out = {}
    for k, v in con.execute("SELECT key, value FROM meta WHERE key LIKE 'ai_use:%' ORDER BY key DESC LIMIT 7").fetchall():
        out[k.split(":", 1)[1]] = {link: n + [0] * (4 - len(n)) for link, n in json.loads(v).items()}
    return out
