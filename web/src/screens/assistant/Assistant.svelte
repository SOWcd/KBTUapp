<script lang="ts">
  // The students' assistant (server logic/assistant.py: "where is my dean's office?" and the app knows
  // the school, the year, the timetable, the campus, what's on). Suggestions to start, the answer with up to
  // three buttons (a room or the whole map, an event, a club, my classes, a Settings page, the Gallery, the news, a tab,
  // my tickets, friends, awards, the subjects, a new forum post, my club's Studio or a new event there), checked by the
  // server against what it told the model; a button only opens a screen. It takes the whole screen (Back alone leaves it);
  // its bar is the one floating glass piece: what it is (the ⓘ, the facts on a tap), the field, the mic (voice into
  // text on our own server after my own yes, server assistant.VOICE_YES; nothing of the recording is kept), send.
  // Under an answer 👍/👎 (a 👎 sends that one question and answer, no name, to the team, on my own yes);
  // when the server sees distress, its fixed help card with the helplines (nothing of
  // it is kept or sent by us; the student calls or writes themselves). When KRI didn't know, "Ask a person" (ASK): the
  // help desk's composer with the question in it, sent only on the student's tap.
  // It reads as a chat: my question is my own message on the right, rising out of the bar as the welcome fades; the
  // answer plain words on the left, written as the server writes it (lib/api/assistantStream.ts): first a small live sphere
  // and what the server is reading right now, then "Thought for N s" and the words, the newest ones still grey; the
  // thumbs and buttons come once it is whole. While it is on its way the send arrow is a stop square.
  // Black and white: its one object is KRI's own sphere of particles (Sphere), large in the middle of the welcome; at
  // my first question it goes to the answer's line and thinks there. The colour stays in the content.
  import { untrack } from 'svelte';
  import Navigation from '@lucide/svelte/icons/navigation';
  import { eventPlace } from '../../lib/map';
  import MapIcon from '@lucide/svelte/icons/map';
  import Info from '@lucide/svelte/icons/info';
  import Mic from '@lucide/svelte/icons/mic';
  import Check from '@lucide/svelte/icons/check';
  import Ticket from '@lucide/svelte/icons/ticket';
  import UserRound from '@lucide/svelte/icons/user-round';
  import Trophy from '@lucide/svelte/icons/trophy';
  import BookOpen from '@lucide/svelte/icons/book-open';
  import SquarePen from '@lucide/svelte/icons/square-pen';
  import LayoutDashboard from '@lucide/svelte/icons/layout-dashboard';
  import CalendarPlus from '@lucide/svelte/icons/calendar-plus';
  import { TAB_ICON } from '../../ui/icons';
  import CalendarDays from '@lucide/svelte/icons/calendar-days';
  import Users from '@lucide/svelte/icons/users';
  import CalendarClock from '@lucide/svelte/icons/calendar-clock';
  import Settings from '@lucide/svelte/icons/settings';
  import Images from '@lucide/svelte/icons/images';
  import Newspaper from '@lucide/svelte/icons/newspaper';
  import MessageCircleQuestion from '@lucide/svelte/icons/message-circle-question-mark';
  import ThumbsUp from '@lucide/svelte/icons/thumbs-up';
  import ThumbsDown from '@lucide/svelte/icons/thumbs-down';
  import Phone from '@lucide/svelte/icons/phone';
  import HeartHandshake from '@lucide/svelte/icons/heart-handshake';
  import { api, ApiErr } from '../../lib/api';
  import { assistantStream } from '../../lib/api/assistantStream';
  import { say, close, goTab, overlays, toTickets, type Overlay, type Tab } from '../../lib/state/ui.svelte';
  import { sheets, takeIris } from '../../lib/state/sheets';
  import { data, eventById } from '../../lib/state/data.svelte';
  import { conversation, endConversation, heard, holdConversation, inSight, keepConversation, rememberConversation, supportOffered, type AskCtx, type Turn } from '../../lib/state/assistant.svelte';
  import { answer, written } from '../../lib/answer';
  import { fade, fly, scale } from 'svelte/transition';
  import { cubicOut } from 'svelte/easing';
  import ArrowDown from '@lucide/svelte/icons/arrow-down';
  import Sphere from './Sphere.svelte';
  import RotateCw from '@lucide/svelte/icons/rotate-cw';
  import { session, asStudent } from '../../lib/state/session.svelte';
  import type { AssistAction, AssistReply, AssistStep } from '../../lib/api/types';
  import { i18n, placeOf, t } from '../../lib/i18n/index.svelte';
  import { doing } from '../../lib/i18n/kri';
  import { haptic, openLink } from '../../lib/tg';
  import { count } from '../../lib/stats';
  import { PSYCHOLOGIST } from '../../lib/academic';
  import Sheet from '../../ui/Sheet.svelte';
  import KriIcon from '../../ui/KriIcon.svelte';
  import Prompt from '../../ds/Button.svelte';
  import { calm } from '../../ui/fold';
  import Button from '../../ui/Button.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import Composer from '../../ui/Composer.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import { nextPose } from './pose';
  import { calmIn } from '../../ui/drop'; // the opening and Back
  import { keyboard as kbd } from '../../lib/state/keyboard.svelte';
  import { resting, rest, setKriGoogle } from '../../lib/kriGoogle';

  // ctx: opened from a card's "Ask AI" (an event, a club); another card, or none, starts a fresh conversation
  let { overlay, ctx, opener }: { overlay: Overlay; ctx?: AskCtx; opener?: HTMLElement | null } = $props();
  const chat = untrack(() => conversation(ctx));
  $effect(() => holdConversation(chat));
  // Closed by my own hand it ends: the next opening is a clean one, while this screen keeps its words till it is gone.
  // Closed by an answer's button (a tab, a sheet under this one) it waits for me to come back.
  $effect(() => {
    if (overlay.closing) (overlay.byUser ? endConversation : keepConversation)(chat);
    else if (!overlays.some((o) => o.id > overlay.id && !o.closing)) rememberConversation(chat);
  });
  let born = $state(untrack(() => chat.turns.length)); // what was said before this opening stands still; only the new comes in
  function retry(i: number) {
    const q = chat.turns[i].q;
    if (!q || busy) return;
    chat.turns.splice(i - 1, 2); born = Math.min(born, i - 1);
    void ask(q);
  }
  const first = $derived((session.me?.student?.firstName || session.me?.tg.firstName || '').trim());
  const hello = $derived(t('as.hello', { name: '\n' }).split('\n')); // the words round the name: it is set in its own weight
  // the keyboard as this screen's layout knows it, held while it closes: the keyboard goes down in the frame Back is
  // pressed (ui/Sheet), and the welcome must not grow back to its tall self under the closing drop
  let kbWas = 0;
  const kb = $derived.by(() => (overlay.closing ? kbWas : (kbWas = kbd.h)));
  const busy = $derived(chat.busy);
  let list = $state<HTMLDivElement>();
  const covered = $derived(overlays.some((o) => o.id > overlay.id && !o.closing)); // pause the artwork under another sheet
  // Three questions to start from. Anywhere: out of what students really ask (the anonymous topics the server counts),
  // the next three at each opening, so it is never the same list twice in a row. From a card: that card's own.
  const POOL = ['as.s2', 'as.s1', 'as.s3', 'as.s5', 'as.s4', 'as.s6', 'as.s7', 'as.s8'] as const;
  const turn = untrack(() => {
    try { const n = Number(localStorage.getItem('kri.sug')) || 0; localStorage.setItem('kri.sug', String(n + 1)); return n; } catch { return 0; }
  });
  const SUGGEST = $derived(chat.ctx?.kind === 'event' ? ['as.e1', 'as.e2', 'as.e3'] as const
    : chat.ctx?.kind === 'club' ? ['as.c1', 'as.c2'] as const : [0, 1, 2].map((i) => POOL[(turn * 3 + i) % POOL.length]));
  const pick = (k: (typeof POOL)[number] | 'as.e1' | 'as.e2' | 'as.e3' | 'as.c1' | 'as.c2') => { haptic.tap(); void ask(t(k)); };
  let info = $state(false); // the ⓘ: what KRI is and what is kept, one line over the bar

  // ---- voice: tap the mic, speak (30 s at most), tap again; the words land in the field to read before sending
  const canHear = typeof MediaRecorder !== 'undefined' && !!navigator.mediaDevices?.getUserMedia;
  let rec = $state<MediaRecorder | null>(null);
  const hearing = $derived(chat.hearing > 0 && !rec); // the conversation's: a sheet opened again still waits for the words
  let starting = false, gone = false; // a second tap while the phone asks; the sheet closed while it asked
  async function mic() {
    if (rec) { rec.stop(); return; }
    const me = session.me;
    if (!me || hearing || starting) return;
    haptic.tap(); starting = true;
    try { await listen(me); } finally { starting = false; }
  }
  async function listen(me: NonNullable<typeof session.me>) {
    // my own yes first, before the phone is asked for its microphone
    const yes = !me.kriVoice;
    if (yes && !(await sheets.ask({ title: t('kri.vT'), text: t('kri.vText'), ok: t('kri.gOn'), cancel: t('common.cancel') })) || gone) return;
    let stream: MediaStream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); }
    catch { haptic.error(); say(t('as.micNo'), 'warning_3d'); return; }
    if (gone) { stream.getTracks().forEach((x) => x.stop()); return; }
    const parts: Blob[] = [], r = new MediaRecorder(stream, { audioBitsPerSecond: 32000 });
    const stop = setTimeout(() => r.stop(), 30_000);
    r.ondataavailable = (e) => { if (e.data.size) parts.push(e.data); };
    r.onstop = async () => {
      clearTimeout(stop); stream.getTracks().forEach((x) => x.stop());
      if (rec !== r || !chat.hearing) { heard(chat); return; } // closed by my hand mid-word (asked first), or the account ended: nothing is sent
      rec = null;
      let words = '';
      try {
        const { text } = await api.kriVoice(new Blob(parts, { type: r.mimeType }), yes);
        me.kriVoice = true;
        words = text;
        if (text) { if (!gone) haptic.soft(); } // closed by an answer's button: the words wait in the kept draft
        else if (!gone) say(t('as.heard0'), 'warning_3d');
      } catch (e) {
        if (e instanceof ApiErr && e.message === 'voice_consent') me.kriVoice = false; // taken back elsewhere: the next tap asks again
        if (gone) return;
        haptic.error();
        say(t(e instanceof ApiErr && e.code === 'bad_input' ? 'as.heard0' : e instanceof ApiErr && e.code === 'unavailable' ? 'as.busy' : 'common.error'), 'warning_3d');
      } finally { heard(chat, words); }
    };
    r.start(); rec = r; chat.hearing++;
  }
  // closed while recording: the microphone goes off; by my hand the recording is dropped, by an answer's button it is read
  $effect(() => () => { const r = untrack(() => rec); gone = true; if (untrack(() => overlay.byUser)) rec = null; r?.stop(); });
  // Gemini's card (lib/kriGoogle.ts): one quiet question on the empty opening of a student who hasn't answered, over
  // the field. "Turn on": the yes at once; "Not now": rests 30 days on this phone
  const offer = untrack(() => session.me?.kriGoogle === false && !resting());
  let later = $state(false);
  const asking = $derived(offer && session.me?.kriGoogle === false && !later);
  function gemini(on: boolean) {
    if (on) void setKriGoogle(true);
    else { haptic.tap(); rest(); later = true; }
  }
  // Sheet supplies the scroll room and moves the composer as the keyboard rises.
  // The end stays in sight while I am at it: a conversation opens there, and the words being written pull it along.
  // Once I scroll up to read, the answer goes on below and a round button brings me back. A fresh welcome opens at its top.
  let away = $state(false), dock = $state<HTMLDivElement>();
  let gliding = 0; // our own glide to the end lasts till then: its scroll events are not me leaving
  function toEnd(behavior: ScrollBehavior = calm() ? 'auto' : 'smooth') {
    gliding = performance.now() + 700; away = false;
    list?.lastElementChild?.scrollIntoView({ block: 'end', behavior });
  }
  $effect(() => {
    const el = list, scroller = el?.parentElement;
    if (!el || !scroller) return;
    let first = true;
    const grown = new ResizeObserver(() => {
      if (chat.turns.length && !away) toEnd(first ? 'auto' : undefined);
      first = false;
    });
    const moved = () => {
      const far = el.getBoundingClientRect().bottom - scroller.getBoundingClientRect().bottom > 40;
      if (far && performance.now() < gliding) return;
      if (far !== away) away = far;
    };
    const mine = () => { gliding = 0; }; // a finger or the wheel: from here the scroll is mine
    grown.observe(el);
    scroller.addEventListener('scroll', moved, { passive: true });
    scroller.addEventListener('touchstart', mine, { passive: true });
    scroller.addEventListener('wheel', mine, { passive: true });
    return () => { grown.disconnect(); scroller.removeEventListener('scroll', moved); scroller.removeEventListener('touchstart', mine); scroller.removeEventListener('wheel', mine); };
  });

  // ---- the first question: the welcome fades where it stood (lifted out of the flow, so my message is at the top at once)
  let welcome = $state<HTMLDivElement>();
  let left: { writing: boolean; top: number; height: number } | null = $state(null); // the welcome as it was when I sent
  function leave(node: HTMLElement) {
    if (calm() || !left) return { duration: 0 };
    Object.assign(node.style, { display: 'flex', position: 'absolute', inset: `${left.top}px 0 auto`, height: `${left.height}px`, pointerEvents: 'none' });
    // a frame on, the answer's line is there: the sphere goes to its small self in that line, which shows as it lands;
    // the words fade where they stood. No line to go to (an answer already whole): it fades with them.
    const ball = node.querySelector<HTMLElement>('.sculpture'), words = [...node.querySelectorAll<HTMLElement>('.greeting, .suggestions')];
    const move = { duration: 460, easing: 'cubic-bezier(0.5, 0, 0.2, 1)', fill: 'forwards' } as const;
    for (const el of words) el.animate({ opacity: [1, 0], transform: ['none', 'scale(0.96)'] }, { duration: 220, easing: 'ease-out', fill: 'forwards' });
    requestAnimationFrame(() => {
      const sign = list?.querySelector<HTMLElement>('.sign');
      if (!ball || !sign || !list) { ball?.animate({ opacity: [1, 0], transform: ['none', 'scale(0.9)'] }, { ...move, duration: 220 }); return; }
      // the sign's place in the list, clear of the line's own arriving move
      let x = 0, y = 0;
      for (let el: HTMLElement | null = sign; el && el !== list; el = el.offsetParent as HTMLElement | null) { x += el.offsetLeft; y += el.offsetTop; }
      const from = ball.getBoundingClientRect(), to = list.getBoundingClientRect(), scale = sign.offsetWidth / from.width;
      const dx = to.left + x + sign.offsetWidth / 2 - (from.left + from.width / 2), dy = to.top + y + sign.offsetHeight / 2 - (from.top + from.height / 2);
      ball.animate([{ transform: 'none', opacity: 1 }, { opacity: 1, offset: 0.6 }, { transform: `translate(${dx}px, ${dy}px) scale(${scale})`, opacity: 0 }], move);
      sign.animate([{ opacity: 0 }, { opacity: 0, offset: 0.6 }, { opacity: 1, offset: 0.92 }, { opacity: 1 }], { duration: move.duration });
    });
    return { duration: move.duration };
  }
  const pose = nextPose(); // one for the whole opening, its Back included
  // it comes out of the button standing still (the drop moves it; nothing is drawn meanwhile) and starts to turn in its place
  let landed = $state(false);
  $effect(() => { const t = setTimeout(() => { landed = true; }, 400); return () => clearTimeout(t); });
  /** my message leaves the bar: it rises from over the field to its place (measured a frame on, the welcome out of the flow) */
  const rise = (el: HTMLElement) => {
    const frame = requestAnimationFrame(() => {
      const from = dock ? dock.getBoundingClientRect().top - el.getBoundingClientRect().bottom : 0;
      el.style.setProperty('--rise', `${Math.round(Math.max(20, Math.min(from, innerHeight / 2)))}px`);
    });
    return () => cancelAnimationFrame(frame);
  };

  // ---- the answer on its way
  const waits = (m: Turn) => !!m.live && m.live !== 'writing';
  const status = (m: Turn) => m.stopped ? t('as.stopped') : waits(m) ? m.doing ?? t('as.thinking')
    : t('as.thought', { n: Math.max(1, Math.round((m.ms ?? 0) / 1000)) });
  const words = (line: string) => line.match(/\S+\s*/g) ?? [];
  // the status changes by cross-fade; "Thought for N s" slides into the sphere's place as the sphere goes
  const swap = (node: HTMLElement) => calm() ? { duration: 0 } : node.classList.contains('wait') ? fade(node, { duration: 220 }) : fly(node, { x: 30, duration: 380, easing: cubicOut });
  const quick = () => (calm() ? 0 : 180);

  /** typed: the field's own words, which leave it; a ready question or a retry leaves there what I was writing */
  async function ask(q: string, typed = false) {
    q = q.trim();
    if (!q || busy) return;
    if (q.length > 300) { haptic.error(); say(t('as.long'), 'warning_3d'); return; } // dictated on, or two drafts in one: mine to shorten
    // what it said at once (hello, a joke): the server never says one of these twice in a conversation
    const said = chat.turns.filter((m) => m.quick).map((m) => m.text).slice(-40);
    const history = chat.turns.filter((m) => m.text).slice(-6).map(({ role, text }) => ({ role, text }));
    if (!chat.turns.length && welcome?.firstElementChild) {
      const a = welcome.firstElementChild as HTMLElement, z = welcome.lastElementChild as HTMLElement;
      left = { writing: kbd.h > 0, top: a.offsetTop, height: z.offsetTop + z.offsetHeight - a.offsetTop };
    }
    // the keyboard goes down and the bar with it: the screen is the answer's (a hardware keyboard keeps the focus)
    if (kbd.h > 0 && document.activeElement instanceof HTMLTextAreaElement) document.activeElement.blur();
    chat.turns.push({ role: 'user', text: q }, { role: 'assistant', text: '', q, live: 'thinking', doing: doing(i18n.lang, 'thinking', undefined, chat.doing) });
    const m = chat.turns[chat.turns.length - 1];
    if (typed) chat.draft = '';
    chat.busy = true; away = false;
    const cut = new AbortController(), began = performance.now();
    let full = '', final: AssistReply | undefined, typing = 0, dwell = 0;
    const steps: { step: AssistStep; about?: string }[] = [];
    const show = (x: { step: AssistStep; about?: string }) => { m.live = x.step; m.doing = doing(i18n.lang, x.step, x.about, chat.doing); };
    // a long think changes its words every 3.5 s; each read is on screen long enough to be read (the server's reads take milliseconds); the words cut the line short
    const next = () => { const step = steps.shift(); dwell = step ? window.setTimeout(next, step.step === 'thinking' ? 3500 : 450) : 0; if (step) { show(step); if (step.step === 'thinking') steps.push({ step: 'thinking' }); } };
    const hush = () => { steps.length = 0; clearTimeout(dwell); dwell = 0; };
    const quiet = () => { clearInterval(typing); typing = 0; hush(); };
    const end = () => { quiet(); chat.busy = false; chat.stop = null; };
    const finish = () => {
      Object.assign(m, final, { live: undefined });
      end(); if (inSight(chat)) haptic.soft(); count('do.kri');
    };
    // The words come out evenly, whole words, whatever the size of the model's pieces: a long backlog faster. An answer
    // that came whole (care, the plain call) is written out the same way; with less motion it is simply there.
    const type = () => {
      typing ||= window.setInterval(() => {
        const more = full.length - m.text.length;
        if (more > 0) {
          let to = calm() ? full.length : m.text.length + Math.max(4, Math.ceil(more / 14));
          while (to < full.length && !/\s/.test(full[to])) to++;
          m.text = full.slice(0, to);
        } else if (final) finish();
        else { clearInterval(typing); typing = 0; }
      }, 40);
    };
    // Stop before the server's first word waits for it (2 s at most): that word may be the help card, which Stop never takes
    let heard = false, held = 0;
    // Nobody left to read it (gone): it ends at once, without a word or a haptic
    chat.stop = (gone) => (gone ? (end(), cut.abort()) : final ? finish() : heard ? cut.abort() : (held ||= window.setTimeout(() => cut.abort(), 2000))); // the whole answer is here already: it only stops being typed
    try {
      await assistantStream({ q, history, said, context: chat.ctx ? { kind: chat.ctx.kind, id: chat.ctx.id } : undefined, supportOffered: supportOffered(chat) }, (e) => {
        heard = true; clearTimeout(held);
        if (held && !(e.type === 'done' && e.answer.care)) cut.abort();
        else if (e.type === 'step') {
          if (m.live === 'thinking') hush();
          steps.push(e);
          if (m.live === 'thinking' && e.step === 'thinking') dwell = window.setTimeout(next, 3500); // the words on screen say it already
          else if (!dwell) next();
        }
        else if (e.type === 'thought') { hush(); Object.assign(m, { ms: e.ms, live: 'writing' }); }
        else if (e.type === 'delta') { full += e.text; type(); }
        else if (e.type === 'reset') { quiet(); full = ''; Object.assign(m, { text: '', ms: undefined, live: 'thinking' }); }
        else {
          hush(); final = e.answer; full = final.text;
          let same = 0; // the finished text may have lost a line: what is on screen stays as far as the two agree
          while (same < m.text.length && m.text[same] === full[same]) same++;
          Object.assign(m, { text: m.text.slice(0, same), live: 'writing', ms: final.care || final.quick ? undefined : m.ms ?? performance.now() - began });
          type();
        }
      }, cut.signal);
    } catch (e) {
      clearTimeout(held);
      if (final) return; // the answer came whole: it is being typed out, and nothing after it may replace it
      end();
      if (cut.signal.aborted) { Object.assign(m, { text: written(m.text).trimEnd(), live: undefined, stopped: true }); return; } // the whole lines written stay, without thumbs
      const why = e instanceof ApiErr ? e.code : '', consent = why === 'forbidden' && e instanceof ApiErr && e.message === 'consent';
      Object.assign(m, { text: t(why === 'rate_limited' ? 'as.limit' : why === 'unavailable' ? 'as.busy' : consent ? 'as.consent' : 'common.error'),
        err: why !== 'rate_limited' && !consent, live: undefined, ms: undefined });
      if (!inSight(chat)) return; // closed meanwhile: it is said where I come back to
      haptic.error();
      if (consent) sheets.consent(); // the new policy first: here it is
    }
  }
  // labels from our own strings and store, never the model's words
  const SET = { school: 'look.school', course: 'pd.course', notify: 'me.notifications' } as const;
  const mine = (id: number) => session.me?.memberships.find((m) => m.org.id === id)?.org.name ?? t('as.club');
  const PLAIN = { timetable: 'list.classes', gallery: 'gallery.title', ask: 'ask.button', news: 'page.news', afisha: 'tab.afisha', forum: 'tab.forum',
    clubs: 'page.clubs', profile: 'tab.profile', tickets: 'as.tickets', friends: 'page.friends', awards: 'page.awards', subjects: 'sj.title', post: 'as.post' } as const;
  const label = (a: AssistAction) => a.type === 'map' ? (!a.room ? t('as.map') : /^\d/.test(a.room) ? t('as.onMap', { room: a.room }) : placeOf(a.room))
    : a.type === 'event' ? eventById(a.id)?.title ?? t('as.event') : a.type === 'route' ? t('event.route')
    : a.type === 'club' ? [...data.orgs, ...data.small].find((o) => o.id === a.id)?.name ?? t('as.club')
    : a.type === 'studio' ? t('as.studio', { name: mine(a.id) }) : a.type === 'new_event' ? t('as.newEvent', { name: mine(a.id) })
    : a.type === 'settings' ? t(SET[a.kind]) : t(PLAIN[a.type]);
  const ICON = { map: MapIcon, event: CalendarDays, club: Users, timetable: CalendarClock, settings: Settings, gallery: Images, news: Newspaper, ask: MessageCircleQuestion,
    afisha: TAB_ICON.afisha, forum: TAB_ICON.forum, clubs: TAB_ICON.club, profile: TAB_ICON.profile, tickets: Ticket, friends: UserRound, awards: Trophy,
    subjects: BookOpen, post: SquarePen, studio: LayoutDashboard, new_event: CalendarPlus, route: Navigation };
  // an off-campus event's way there: its 2GIS link, or 2GIS's search for its typed address (the event page's own rule)
  const gisOf = (id: number) => {
    const e = eventById(id), place = e && !e.online ? eventPlace(e.place, e.placeUrl) : null;
    return place && 'url' in place ? place.url : null;
  };
  const shown = (a: AssistAction) => {
    if (a.type === 'club' && chat.ctx?.kind === 'club' && a.id === chat.ctx.id) return false;
    return a.type !== 'route' || !!gisOf(a.id);
  };
  /** a tab: every sheet over the tabs goes (this one and the card it was asked from), the tab shows (the screens below
   *  are the app's own openers) */
  function tab(k: Tab) { for (const o of overlays) close(o.id, false); goTab(k); }
  function go(a: AssistAction, q?: string) {
    if (a.type === 'route') { const u = gisOf(a.id); if (u) openLink(u); }
    else if (a.type === 'map') sheets.map(a.room);
    else if (a.type === 'event') sheets.event(a.id);
    else if (a.type === 'club') sheets.club(a.id);
    else if (a.type === 'settings') sheets.settings(a.kind);
    else if (a.type === 'timetable') sheets.week();
    else if (a.type === 'gallery') sheets.gallery();
    else if (a.type === 'ask') sheets.askHuman(q);
    else if (a.type === 'news') sheets.news();
    else if (a.type === 'afisha') tab('afisha');
    else if (a.type === 'tickets') { tab('afisha'); toTickets.fn?.(); } // Afisha drops its search, its ticket in view (List.svelte)
    else if (a.type === 'forum' || a.type === 'profile') tab(a.type);
    else if (a.type === 'clubs') tab('club');
    else if (a.type === 'friends') sheets.friends();
    else if (a.type === 'awards') sheets.awards();
    else if (a.type === 'subjects') sheets.subjects();
    else if (a.type === 'studio') { tab('club'); sheets.studio(a.id); } // as App's toClub
    else if (a.type === 'new_event') sheets.editor(a.id);
    else { tab('forum'); void write(); }
  }
  // the forum's + (Feed.svelte write): KBTU-confirmed students write, the rest sign in first
  async function write() {
    const { compose } = await import('../forum/Write.svelte');
    const me = session.me;
    if (!me?.student) asStudent(() => compose());
    else if (me.student.manual) sheets.login();
    else compose();
  }
  if (calm()) takeIris(); // calm: the quiet fade (ui/drop.ts); dropped here before Sheet takes it
  // optimistic: the tap shows at once; a failed call quietly takes it back
  // the first 👎 asks whether its words may be sent; closed without an answer: only counted, asked again next time
  async function vote(m: Turn, v: 'up' | 'down') {
    if (m.vote || !m.mark) return;
    m.vote = v;
    const me = session.me;
    let send: boolean | null = null;
    if (v === 'down' && me && me.kriDislike == null) {
      send = await sheets.choose({ title: t('kri.dT'), text: t('kri.dText'), ok: t('kri.dOk'), cancel: t('kri.dNo') });
    }
    const choice = send === null ? {} : { consent: 'kri-d1' as const, send };
    api.assistantVote(m.mark, v, v === 'down' ? { pair: m.pair, q: m.q, a: m.text, ...choice } : {})
      .then((r) => {
        if (me && send !== null) me.kriDislike = send;
        if (r.sent) say(t('as.sent'), 'raising_hands_3d_default'); // only once it is stored (past the day's cap only the vote counts)
      })
      .catch((e) => { if (!(e instanceof ApiErr && e.code === 'conflict')) m.vote = undefined; }); // conflict: counted already
  }

</script>

<!-- The ground stays opaque and catches taps until Sheet removes this overlay, including its entrance and exit. -->
<div class="ground" aria-hidden="true" use:calmIn></div>
<Sheet {overlay} {opener} icon={KriIcon} full shut glassfoot title={t('as.title')}>
  <div class="list" class:welcome={!chat.turns.length} style:--kb="{kb}px" bind:this={list}>
    {#if !chat.turns.length}
      <div class="empty" bind:this={welcome} out:leave>
      <div class="exhibit ds" class:writing={left ? left.writing : kb > 0}>
        <div class="stage">
          <div class="sculpture" data-iris-to>
            <Sphere size={256} fit {pose} energy={rec || hearing ? 1 : chat.draft.trim() ? 0.5 : 0} hold={!landed || covered || overlay.closing || !!left} />
          </div>
        </div>
        <h2 class="greeting clamp-2">{#if chat.ctx}{t('as.about', { title: chat.ctx.title })}{:else}{hello[0]}{first ? ', ' : ''}<b>{first}</b>{hello[1]}{/if}</h2>
      </div>
      {#if left ? !left.writing : kb === 0}
        <div class="suggestions ds">
          {#each SUGGEST as k (k)}
            <Prompt onclick={() => pick(k)}>{t(k)}</Prompt>
          {/each}
        </div>
      {/if}
      {#if asking}
        <div class="gem">
          <p class="gt">{t('kri.gT')}</p>
          <p class="gx">{t('kri.gText')}</p>
          <div class="btns gb">
            <Button kind="primary" size="s" full onclick={() => gemini(true)}>{t('kri.gOn')}</Button>
            <Button kind="secondary" size="s" full onclick={() => gemini(false)}>{t('kri.gLater')}</Button>
          </div>
        </div>
      {/if}
      </div>
    {:else if chat.ctx}
      <!-- engine: ui/Tag could truncate a long label with "…" (an event's title); till then this label is local -->
      <p class="ctx"><KriIcon size={13} /><span class="ellipsis">{chat.ctx.title}</span></p>
    {/if}
    {#each chat.turns as m, i (i)}
      {#if m.role === 'user'}
        <p class={['q ds selectable', { new: i >= born }]} {@attach i >= born && rise}>{m.text}</p>
      {:else if m.text || m.live || m.stopped}
        {@const p = answer(m.live ? written(m.text) : m.text)}
        <div class={['ans', { new: i >= born, err: m.err != null }]}>
          {#if waits(m) || m.ms != null || m.stopped}
            <!-- what is going on: the sphere and the server's own step, then how long it thought -->
            <div class="status" role="status">
              {#if waits(m)}<span class="sign" out:fade={{ duration: quick() }}><Sphere size={24} energy={1} hold={covered} /></span>{/if}
              {#key m.stopped ? 'stopped' : waits(m) ? m.doing : 'thought'}
                <span class={['st', { wait: waits(m) }]} in:swap out:fade={{ duration: quick() }}>{status(m)}</span>
              {/key}
            </div>
          {/if}
          <!-- the answer in the first line, a fact a line, its emoji hanging beside it; a table row by row -->
          {#if p.lines.length}
            <div class="say ds selectable" aria-live="polite" aria-busy={!!m.live}>
              {#each p.lines as l, k (k)}
                {#if l.rows}
                  <div class="tbl"><table><tbody>
                    {#each l.rows as row, y (y)}<tr>{#each row as cell, x (x)}{#if y}<td>{cell}</td>{:else}<th scope="col">{cell}</th>{/if}{/each}</tr>{/each}
                  </tbody></table></div>
                {:else}
                  <p>{#if l.e}<span class="em">{l.e}</span>{/if}<span>{#each words(l.t) as w, n (n)}<span class="w">{w}</span>{/each}</span></p>
                {/if}
              {/each}
            </div>
          {/if}
          {#if (m.mark && !m.care) || p.source}
            <!-- the source and 👍/👎 on one line, right under the words they are about -->
            <div class="meta">
              <p class="src selectable">{p.source}</p>
              {#if m.mark && !m.care}
                <IconButton kind="plain" size="s" icon={ThumbsUp} label={t('as.good')} on={m.vote === 'up'} disabled={!!m.vote} onclick={() => vote(m, 'up')} />
                <IconButton kind="plain" size="s" icon={ThumbsDown} label={t('as.bad')} on={m.vote === 'down'} disabled={!!m.vote} onclick={() => vote(m, 'down')} />
              {/if}
            </div>
          {/if}
          {#if m.actions?.some(shown) || m.err}
            <!-- the answer's buttons as plain rows: › opens a screen here, ↗ leaves the app (2GIS); a failed call: once more -->
              <div class="acts"><Group>
                {#each (m.actions ?? []).filter(shown) as a, k (k)}
                  <Row dense icon={ICON[a.type]} title={label(a)} accessory={a.type === 'route' ? 'external' : 'chevron'} onclick={() => go(a, m.q)} />
                {/each}
                {#if m.err}<Row dense icon={RotateCw} title={t('common.retry')} tone="action" onclick={() => retry(i)} />{/if}
              </Group></div>
          {/if}
        </div>
      {/if}
      {#if m.care && m.help}
        <div class="help" class:new={i >= born} role="alert">
          <p class="selectable">{m.help}</p>
          <!-- ponytail: a tel: link; Telegram's openLink takes http(s) only. If a client won't dial, the number is in the text above -->
          <!-- engine: Button href (a link drawn as a primary Button); till then this one link is styled here -->
          <a class="first" href="tel:150" onclick={() => haptic.tap()}><Phone size={17} />{t('as.call150')}</a>
          <Group>
            <Row icon={HeartHandshake} title={t('as.psych')} accessory={session.me?.psych ? 'chevron' : 'external'} onclick={() => (session.me?.psych ? sheets.psych() : openLink(PSYCHOLOGIST))} />
          </Group>
        </div>
      {/if}
    {/each}
  </div>

  {#snippet footer()}
    <div class="dock" bind:this={dock} data-unsent={chat.hearing || undefined}>
      {#if away}
        <div class="down" transition:scale={{ start: 0.6, duration: quick() }}>
          <IconButton kind="glass" size="s" icon={ArrowDown} label={t('as.down')} onclick={() => toEnd()} />
        </div>
      {/if}
      <Composer bind:value={chat.draft} placeholder={t(rec ? 'as.listen' : 'as.ph')} maxlength={300} sending={busy} onstop={() => chat.stop?.()} label={t('cm.send')} onsend={() => ask(chat.draft, true)} glass unsent>
        {#snippet lead()}<IconButton kind="plain" size="s" icon={Info} label={t('as.info')} on={info} expanded={info} controls="kri-note" onclick={() => { haptic.tap(); info = !info; }} />{/snippet}
        {#snippet tools()}
          {#if canHear && session.me?.kriVoice != null}<IconButton kind={rec ? 'filled' : 'plain'} size="s" icon={rec ? Check : Mic} label={t(rec ? 'as.stop' : 'as.mic')} loading={hearing} onclick={mic} />{/if}
        {/snippet}
      </Composer>
      <!-- after its button for a screen reader, above the bar to the eye -->
      {#if info}<p class="note" id="kri-note">{t('as.note')}</p>{/if}
    </div>
  {/snippet}
</Sheet>

<style>
  .ground { position: absolute; inset: 0; z-index: var(--z-sheet); background: var(--bg); }
  .list, .dock { width: 100%; max-width: 560px; margin-inline: auto; }
  .list { position: relative; display: flex; flex-direction: column; gap: var(--s-3); min-height: 100%; padding-block: var(--s-2); }
  /* the welcome's parts lie in the list itself; it becomes a box of its own only to fade out (leave) */
  .empty { display: contents; flex-direction: column; gap: var(--s-3); }
  .welcome { height: calc(100% - var(--kb)); min-height: min-content; padding-block: 0; }

  .exhibit { flex: 1 0 0px; display: flex; flex-direction: column; align-items: center; justify-content: center;
    gap: var(--space-2); padding-block: var(--space-3); }
  .stage { position: relative; display: flex; justify-content: center; width: 100%; flex: 1 1 0px; min-height: 72px; max-height: 256px; }
  .sculpture { position: absolute; top: 0; height: 100%; aspect-ratio: 1; max-width: 100%; }
  .writing .stage { max-height: 124px; min-height: 52px; }
  .greeting { flex: none; max-width: 100%; text-align: center; text-wrap: balance; overflow-wrap: anywhere;
    font: var(--type-display); letter-spacing: var(--tracking-display); color: var(--color-text-1); }
  .greeting:has(b) { font-weight: var(--fw-light); }
  .greeting b { font-weight: 600; }

  .suggestions { flex: none; display: flex; overflow-x: auto; gap: var(--space-2); overscroll-behavior-x: contain;
    margin-inline: calc(-1 * var(--gutter)); padding: var(--space-1) var(--gutter); scrollbar-width: none;
    scroll-snap-type: x proximity; scroll-padding-inline: var(--gutter); }
  .suggestions::-webkit-scrollbar { display: none; }
  .suggestions > :global(button) { flex: none; scroll-snap-align: start; }

  .ctx { align-self: center; display: inline-flex; align-items: center; gap: 6px; max-width: 86%; height: 28px; padding: 0 12px; border-radius: var(--r-full);
    background: var(--fill); color: var(--text-2); font: 600 var(--fs-cap)/1 var(--font-text); }
  @keyframes arrive { from { opacity: 0; transform: translateY(5px); } }
  .new, .new .meta, .new .acts, .new tr { animation: arrive var(--t-base) var(--ease) backwards; }
  .new .acts { animation-delay: 90ms; }
  /* my message: a quiet bubble on my side, its corner by the field it left tighter; it comes up from the bar (--rise) */
  @keyframes send { from { opacity: 0; transform: translateY(var(--rise, 20px)) scale(0.94); } 45% { opacity: 1; } }
  .q { align-self: flex-end; max-width: 84%; padding: 9px 14px; border-radius: var(--r-l) var(--r-l) var(--r-xs) var(--r-l);
    background: var(--color-fill-2); font: var(--type-body); color: var(--color-text-1);
    white-space: pre-wrap; overflow-wrap: anywhere; text-wrap: pretty; transform-origin: 100% 100%; }
  .q.new { animation: send 520ms var(--ease-spring) backwards; }
  .ans ~ .q, .help + .q { margin-top: var(--s-4); }
  .ans { display: flex; flex-direction: column; padding-inline: var(--s-1); }
  .err { color: var(--text-2); }
  .say { display: flex; flex-direction: column; gap: var(--space-2); }
  .say p { display: flex; gap: var(--space-2); font: var(--type-body); overflow-wrap: anywhere; }
  .say p > span:last-child { flex: 1; min-width: 0; }
  .say p:first-child:not(:only-child) { font: var(--type-body-strong); }
  .em { flex: none; width: 20px; text-align: center; }
  .meta { display: flex; align-items: center; min-height: 36px; margin: 2px -6px 0 0; --plain-ink: var(--text-3); }
  .meta :global(.btn[aria-pressed='true']) { color: var(--text); opacity: 1; }
  .src { flex: 1; min-width: 0; padding-right: var(--s-2); font: 450 var(--fs-cap)/1.3 var(--font-text); color: var(--text-3); overflow-wrap: anywhere; }
  .acts { margin: var(--s-2) calc(-1 * var(--s-1)) 0; }
  .help { display: flex; flex-direction: column; gap: var(--s-2); }
  .help p { padding: 0 var(--s-1) var(--s-1); font: 450 var(--fs-body)/1.45 var(--font-text); white-space: pre-wrap; overflow-wrap: anywhere; }
  /* the one call: the app's primary, the calm ink capsule */
  .first { display: flex; align-items: center; justify-content: center; gap: var(--s-2); height: var(--ctl-m); padding: 0 var(--s-5); border-radius: var(--r-full);
    background: var(--text); color: var(--bg); font: 600 var(--fs-body)/1 var(--font-text); text-decoration: none; }
  .first:active { opacity: 0.8; }
  /* the status: the sphere and the step in one cell, so a change is a cross-fade in place */
  .status { display: grid; align-items: center; justify-items: start; min-height: var(--ctl-s); }
  .sign, .st { grid-area: 1 / 1; }
  .st { max-width: 100%; font: 450 var(--fs-sub)/1.35 var(--font-text); color: var(--text-3); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  /* waiting: a light runs through the grey words, inside the letters only */
  @keyframes glint { from { background-position: 100% 0; } to { background-position: 0 0; } }
  .st.wait { margin-left: calc(24px + var(--s-2)); -webkit-text-fill-color: transparent;
    background: linear-gradient(100deg, var(--text-3) 38%, var(--text) 50%, var(--text-3) 62%) 0 0 / 250% 100%; -webkit-background-clip: text; background-clip: text;
    animation: glint 1500ms linear infinite; }
  /* the newest words are still grey */
  @keyframes ink { from { opacity: 0.28; } }
  .new .w { animation: ink 560ms var(--ease) backwards; }
  .tbl { max-width: 100%; overflow-x: auto; scrollbar-width: none; }
  .tbl::-webkit-scrollbar { display: none; }
  table { width: 100%; border-collapse: collapse; font: 450 var(--fs-sub)/1.35 var(--font-text); }
  th, td { padding: var(--s-2) var(--s-3) var(--s-2) 0; text-align: start; vertical-align: top; }
  th:last-child, td:last-child { padding-right: 0; }
  th { font: 600 var(--fs-cap)/1.25 var(--font-text); color: var(--text-3); white-space: nowrap; }
  td { border-top: 0.5px solid var(--separator); overflow-wrap: anywhere; }
  td:first-child { font-weight: 600; }
  /* back to the newest words: a glass button over the bar's middle */
  .dock { position: relative; display: flex; flex-direction: column; }
  .down { position: absolute; left: 50%; bottom: calc(100% + var(--s-3)); translate: -50% 0; }

  .gem { flex: none; display: flex; flex-direction: column; gap: var(--s-1); padding: var(--s-4);
    background: var(--bg-raised); border: 1px solid var(--line-2); border-radius: var(--r-m); }
  .gt { font: 600 var(--fs-body)/1.25 var(--font-text); }
  .gx { font: 450 var(--fs-sub)/1.35 var(--font-text); color: var(--text-2); text-wrap: pretty; }
  .gb { display: flex; gap: var(--s-2); margin-top: var(--s-2); }
  .note { order: -1; margin: 0 0 var(--s-2); padding: 10px 14px; border-radius: var(--r-m); background: var(--bg); border: 1px solid var(--line-2); font: 450 var(--fs-cap)/1.3 var(--font-text); color: var(--text-3); }

  :global(.lowfx) .new, :global(.lowfx) .new :is(.meta, .acts, tr, .w) { animation: none; }
  :global(.lowfx) .st.wait { animation: none; background: none; -webkit-text-fill-color: currentColor; }
  @media (prefers-reduced-motion: reduce) {
    .list *, .gem, .note { animation: none !important; transition: none !important; }
    .st.wait { background: none; -webkit-text-fill-color: currentColor; }
  }
</style>
