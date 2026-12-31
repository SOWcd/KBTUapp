import { untrack } from 'svelte';
import type { ChannelFeedPost, ClassItem, EventCard, Media, Post } from '../../lib/api';
import { channel, pages as channelPages } from '../../lib/state/channel.svelte';
import { count } from '../../lib/stats';
import { lead as leadHero, load as loadHero, rank as rankHero, save as saveHero, shown as heroShown, stale as heroStale, tapped as heroTapped, type Pick as HeroPick } from '../../lib/hero';
import { data } from '../../lib/state/data.svelte';
import { classKey } from '../../lib/state/skips';
import { areaOn, session } from '../../lib/state/session.svelte';
import { sheets } from '../../lib/state/sheets';
import { ui, goTab } from '../../lib/state/ui.svelte';
import { t, subjectOf } from '../../lib/i18n/index.svelte';
import { dayNo, dayMonth, soon, time } from '../../lib/time';
import { classesLeft } from '../../lib/classes';
import { floorOf } from '../../lib/map';
import { shortOf } from '../../lib/short';
import { inner, onTeam } from '../../lib/perms';
import { coverFor } from '../../lib/photo';

export type Card = HeroPick & ({ e: EventCard } | { p: Post } | { f: ChannelFeedPost } | { cl: ClassItem; b: number; end: number });
export type Look = { item: { cover: Media | null; emoji: string; color: null }; color: string; title: string; lead: string; line: string; by: string; room: string | null; open: () => void };

type Source = {
  now: number; today: number; going: EventCard[]; coming: EventCard[]; shown: EventCard[];
  left: ReturnType<typeof classesLeft>; searching: boolean;
};

// Getters retain List's reactive clock and collections without snapshots or extra scans.
export function createListHero(source: Source) {
  const now = $derived(source.now), today = $derived(source.today);
  const going = $derived(source.going), coming = $derived(source.coming), shown = $derived(source.shown);
  const left = $derived(source.left), searching = $derived(source.searching);
  // the hero, personal (owner, Nov 25; lib/hero.ts ranks): from what the app already holds, each kind in its own order:
  // my ticket, where friends go, my clubs' and follows' events, their newest news, the forum's hottest post of the day,
  // my next class, else the nearest event. Keep those first three picks, then upcoming covers, up to eight cards.
  // ranked by what was learned before this visit: a show or a tap now never reshuffles the cards in view
  const mem = loadHero(), was: typeof mem = JSON.parse(JSON.stringify(mem));
  const myOrgs = $derived(new Set([...(session.me?.memberships ?? []).map((m) => m.org.id), ...data.orgs.filter((o) => o.subscribed).map((o) => o.id)]));
  const heat = (f: ChannelFeedPost) => f.hearts + f.reactions.reduce((n, r) => n + r.n, 0);
  const cands = $derived.by(() => {
    const out: Card[] = [], ev = (kind: Card['kind'], e: EventCard, pin = false) => out.push({ key: 'e' + e.id, kind, e, today: pin });
    for (const e of going) ev('ticket', e, dayNo(e.startsAt) <= today);
    const open = coming.filter((e) => e.status === 'published' && e.my?.status !== 'going');
    for (const e of open.filter((x) => x.friends.length).sort((a, b) => b.friends.length - a.friends.length || a.startsAt - b.startsAt)) ev('friends', e);
    for (const e of open) if (myOrgs.has(e.org.id) || (e.coHost && myOrgs.has(e.coHost.id))) ev('club', e);
    for (const p of (data.news?.posts ?? []).filter((x) => x.createdAt > now - 3 * 86400).sort((a, b) => +a.read - +b.read || b.createdAt - a.createdAt)) out.push({ key: 'p' + p.id, kind: 'news', p });
    if (session.channel) for (const f of (channelPages.new.posts ?? []).filter((x) => x.status === 'live' && x.at > now - 86400 && heat(x) > 0).sort((a, b) => heat(b) - heat(a))) out.push({ key: 'f' + f.id, kind: 'forum', f });
    if (left[0]) out.push({ key: classKey(today, left[0].c), kind: 'class', cl: left[0].c, b: left[0].b, end: left[0].e });
    const nx = coming.find((e) => e.cover || e.video?.poster) ?? coming[0];
    if (nx) ev('next', nx);
    return out;
  });
  // the first card is the moment's (lib/hero.ts lead): my ticket starting soon, else today's biggest, else the week's most
  // popular. It follows the 30 s clock and the store, so it changes through the day on its own (crossfaded in the markup)
  const top = $derived.by((): Card | null => { const x = leadHero(shown, now, heroStale(was, today)); return x && { key: 'e' + x.e.id, kind: x.kind, e: x.e }; });
  // every card that could be shown now, the lead first: the moment's pick, three more by rank, then the upcoming covers
  const fresh = $derived.by(() => {
    const no = heroStale(was, today);
    const extra: Card[] = coming.filter((e) => e.startsAt > now && e.status === 'published' && (e.cover || e.video?.poster)
      && 'e' + e.id !== no).map((e) => ({ key: 'e' + e.id, kind: 'next', e }));
    const lead = top ? [top] : [], rest = cands.filter((x) => x.key !== top?.key);
    const picks = [...lead, ...rankHero(rest, was, today)].slice(0, 3);
    const used = new Set(picks.map((x) => x.key));
    return { set: [...picks, ...extra.filter((x) => !used.has(x.key))].slice(0, 8), all: [...lead, ...rest, ...extra] };
  });
  // The set in view is the one the first shown frame drew (ui.up). What lands later (the forum's feed 2 s into the launch, news, a new lead by
  // the clock) joins only where it cannot be seen: another tab, a search, the app in the background; in view a late card
  // resized the first one and pushed the page down (owner, Dec 27). A card that is no longer true (its event called off
  // or over, its post gone) leaves at once; what a card says stays live.
  let away = $state(typeof document !== 'undefined' && document.hidden), drawn: string[] | null = null;
  $effect(() => {
    const see = () => { away = document.hidden; };
    document.addEventListener('visibilitychange', see);
    return () => document.removeEventListener('visibilitychange', see);
  });
  const cards = $derived.by(() => {
    const { set, all } = fresh;
    if (!drawn || !ui.up || away || searching || ui.tab !== 'afisha') {
      if (ui.up && data.eventsReady) drawn = set.map((x) => x.key);
      return set;
    }
    const left = drawn.map((k) => all.find((x) => x.key === k)).filter((x): x is Card => !!x);
    // the only card called off: the next pick takes its place, never an empty screen
    if (!left.length && drawn.length) { drawn = set.map((x) => x.key); return set; }
    return left;
  });
  // with no picture the lead is a field of one colour: the row is lower then (a tall empty card read as a blank screen)
  // the card in view; -1 = GPA Quest's card, which stands before the picks for its testers and counts as none of them
  const start = () => (session.me?.gpaquest ? -1 : 0);
  let at = $state(start());
  const atCard = $derived(Math.min(at, cards.length - 1));
  // the row comes back at its start after a search: its dot and the shown card with it
  $effect(() => { if (searching) at = start(); });
  $effect(() => {
    const i = atCard, c = cards[i];
    if (!c || !data.eventsReady || searching || ui.tab !== 'afisha') return;
    untrack(() => {
      if (heroShown(mem, c, today, i === 0)) { count(`hero.show.${c.kind}`); saveHero(mem); }
    });
  });
  function tap(c: Card) {
    if (heroTapped(mem, c, today)) count(`hero.tap.${c.kind}`);
    saveHero(mem);
  }
  // my soonest ticket as the hero: "Your events" below holds the rest; another card leads: all of them
  const leadEv = $derived(cards[0] && 'e' in cards[0] && cards[0].e.my?.status === 'going' ? cards[0].e.id : null);
  const rest = $derived(going.filter((e) => e.id !== leadEv));
  // a card that isn't an event, in the hero's own markup: its picture or a 3D mark on the accent, a title, one line
  function look(c: Exclude<Card, { e: EventCard }>): Look {
    const when = (ts: number) => (dayNo(ts) === today ? time(ts) : dayMonth(ts));
    if ('p' in c) {
      const p = c.p;
      return { item: { cover: p.photo, emoji: p.org.emoji, color: null }, color: p.photo?.color ?? 'var(--accent)', title: p.title || p.body, lead: '',
        line: t('page.news') + ' · ' + when(p.createdAt), by: shortOf(p.org), room: null, open: () => sheets.news() };
    }
    if ('f' in c) {
      const f = c.f;
      return { item: { cover: f.photos[0] ?? null, emoji: 'speech_balloon_3d', color: null }, color: f.photos[0]?.color ?? 'var(--accent)', title: f.body, lead: '',
        line: t('tab.forum') + ' · ' + when(f.at), by: '', room: null, open: () => { channel.focus = f.id; goTab('forum'); } };
    }
    const x = c, live = x.b <= now;
    return { item: { cover: null, emoji: 'books_3d', color: null }, color: 'var(--accent)', title: subjectOf(x.cl), lead: x.cl.begins + '–' + x.cl.ends,
      line: [live ? t('list.nowLeft', { n: Math.max(1, Math.ceil((x.end - now) / 60)) }) : soon(x.b, now), x.cl.room].filter(Boolean).join(' · '), by: '',
      room: areaOn('map') && floorOf(x.cl.room) != null ? x.cl.room : null, open: () => sheets.week() };
  }
  // what a card shows from behind the first one (the deck): its picture small, else its colour
  const backOf = (c: Card) => {
    if ('e' in c) return { pic: coverFor(c.e.cover, 'feed') ?? c.e.video?.poster ?? null, color: c.e.color ?? c.e.tint };
    const v = look(c);
    return { pic: v.item.cover, color: v.color };
  };
  // one tap signs up from the hero when there is nothing to ask first that this card can't say: a plain open event
  // (the sheet's own rule is longer: a partner's link, a guest list, a club's own event keep the whole-card tap)
  const canGo = (e: EventCard) => e.status === 'published' && (!e.my || e.my.status === 'cancelled') && e.startsAt > now && !(e.regUntil && e.regUntil <= now)
    && !e.externalUrl && !e.guestHost && !e.guestList && !inner(e) && !e.santa && !(e.seats != null && e.taken >= e.seats) && !onTeam(e, session.me?.memberships);
  return {
    get cards() { return cards; }, get atCard() { return atCard; },
    get leadEv() { return leadEv; }, get rest() { return rest; },
    seen: (i: number) => { at = i; }, look, backOf, canGo, tap,
  };
}
