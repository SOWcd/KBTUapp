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
import { ux } from '../../lib/ux';

export type Card = HeroPick & ({ e: EventCard } | { p: Post } | { f: ChannelFeedPost } | { cl: ClassItem; b: number; end: number });
export type Look = { item: { cover: Media | null; emoji: string; color: null }; color: string; title: string; lead: string; line: string; by: string; room: string | null; open: () => void };

type Source = {
  now: number; today: number; going: EventCard[]; coming: EventCard[]; shown: EventCard[];
  left: ReturnType<typeof classesLeft>; searching: boolean;
};

// Getters retain List's reactive clock and collections without snapshots or extra scans.
export function createListHero(source: Source) {
  const now = $derived(source.now), today = $derived(source.today);
  // Today is for today and tomorrow (Almaty calendar days), including events still running. Later events keep
  // their full dated row. The optional older looks retain their own selection.
  const near = (e: EventCard) => dayNo(e.startsAt) <= today + 1;
  const going = $derived(ux === '26' ? source.going.filter(near) : source.going);
  const coming = $derived(ux === '26' ? source.coming.filter(near) : source.coming);
  const shown = $derived(ux === '26' ? coming : source.shown);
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
  // Today keeps every selected card once events are held, including the cache: a late news/feed response must not trade an event's
  // place in the carousel for a new row in Events. Older looks keep only the cards seen this visit.
  // Their kinds are spent too: a kept forum post never gets a second one beside it.
  let held = $state({ d: 0, keys: [] as string[] });
  const cards = $derived.by(() => {
    const no = heroStale(was, today);
    const extra: Card[] = coming.filter((e) => e.startsAt > now && e.status === 'published' && (e.cover || e.video?.poster)
      && 'e' + e.id !== no).map((e) => ({ key: 'e' + e.id, kind: 'next', e }));
    const lead = top ? [top] : [], taken = (x: Card) => lead.some((y) => y.key === x.key);
    const keep = held.d === today ? held.keys.map((k) => cands.find((x) => x.key === k) ?? extra.find((x) => x.key === k)).filter((x): x is Card => !!x && !taken(x)) : [];
    // Even one extra card narrows a singleton and adds dots, moving everything below it. Keep membership;
    // the clock may still replace the lead with the ticket needed now.
    if (ux === '26' && held.d === today) return [...lead, ...keep].slice(0, 8);
    const picks = [...lead, ...keep, ...rankHero(cands.filter((x) => !taken(x) && !keep.some((y) => y.key === x.key || y.kind === x.kind)), was, today)]
      .slice(0, Math.max(3, lead.length + keep.length));
    const used = new Set(picks.map((x) => x.key));
    return [...picks, ...extra.filter((x) => !used.has(x.key))].slice(0, 8);
  });
  // with no picture the lead is a field of one colour: the row is lower then (a tall empty card read as a blank screen)
  let at = $state(0); // the card in view
  const atCard = $derived(Math.min(at, cards.length - 1));
  // the row comes back at its start after a search: its dot and the shown card with it
  $effect(() => { if (searching) at = 0; });
  $effect(() => {
    const i = atCard, c = cards[i];
    if (!(data.eventsReady || ux === '26' && data.events.length) || searching || ui.tab !== 'afisha') return;
    untrack(() => {
      // the lead isn't held (the clock moves it): a new one never shifts the swiped-to cards under the finger
      const from = top ? 1 : 0;
      const until = ux === '26' ? cards.length : i + 1;
      const keys = cards.slice(from, until).map((x) => x.key);
      if (held.d !== today || (ux === '26' ? held.keys.join() !== keys.join() : held.keys.length < keys.length)) held = { d: today, keys };
      if (c && heroShown(mem, c, today, i === 0)) { count(`hero.show.${c.kind}`); saveHero(mem); }
    });
  });
  function tap(c: Card) {
    if (heroTapped(mem, c, today)) count(`hero.tap.${c.kind}`);
    saveHero(mem);
  }
  // A ticket in any Today card already has its button, even when swiped to: no extra ticket row for it.
  const leadEv = $derived(cards[0] && 'e' in cards[0] && cards[0].e.my?.status === 'going' ? cards[0].e.id : null);
  const cardIds = $derived(new Set(cards.flatMap((c) => 'e' in c ? [c.e.id] : [])));
  const rest = $derived(going.filter((e) => ux === '26' ? !cardIds.has(e.id) : e.id !== leadEv));
  // The dated list follows membership alone: a clock tick or news refresh must not rebuild every day's rows.
  const placedIds = $derived(ux === '26' ? [...cardIds, ...rest.map((e) => e.id)].sort((a, b) => a - b).join() : '');
  const placed = $derived(new Set(placedIds ? placedIds.split(',').map(Number) : []));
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
    get leadEv() { return leadEv; }, get rest() { return rest; }, get placed() { return placed; },
    seen: (i: number) => { at = i; }, look, backOf, canGo, tap,
  };
}
