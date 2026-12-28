import type { Post } from '../../lib/api';
import { data } from '../../lib/state/data.svelte';
import { classKey } from '../../lib/state/skips';
import { session } from '../../lib/state/session.svelte';
import { afishaFilter, filterEvents, active, classesVisible, saveClassesVisible } from '../../lib/state/afisha.svelte';
import { dayNo, nowTs } from '../../lib/time';
import { byStart, classDays, classesOn } from '../../lib/classes';
import { endOf } from '../../lib/eventTime';
import { castingOn } from '../../lib/posts';
import { haptic } from '../../lib/tg';
import type { Item } from './ListRows.svelte';

// Keep filtering, casting placement and idle expansion alive while the list is hidden by search.
export function createListDays(clock: () => number, placed: () => ReadonlySet<number>) {
  const now = $derived(clock()), today = $derived(dayNo(now));
  let classChoices = $state<Record<number, boolean>>({});
  const showClasses = $derived(classChoices[session.me?.id ?? 0] ?? classesVisible(session.me?.id));
  function toggleClasses(shown: boolean) {
    classChoices[session.me?.id ?? 0] = shown;
    saveClassesVisible(session.me?.id, shown);
    haptic.select();
  }

  // the switch is there only while classes are: none in the coming week (past week 15, between terms), no switch
  const classWeek = $derived(classDays(data.schedule, today));
  const filtering = $derived(active(afishaFilter)); // a school or a type chosen (lib/state/afisha): castings step aside

  const classesOf = (d: number): Item[] => classesOn(data.schedule, d).map((x) => ({ key: classKey(d, x.c), at: x.b, end: x.e, c: x.c }));
  // an event of several days that began earlier and still runs sits on today (a casting, 2-12 Nov). Its ids as one string:
  // the days below follow the date and this, not the 30 s clock (every tick rebuilt all the days and re-rendered every row)
  const running = $derived(data.events.filter((e) => dayNo(e.startsAt) < today && endOf(e) > now).map((e) => e.id).join());
  // the castings on now, their ids as one string for the same reason: one that ends with the app open leaves the list
  const castOn = $derived(data.castings.filter((p) => p.casting && castingOn(p.casting, now)).map((p) => p.id).join());
  const castings = $derived.by(() => { const on = new Set(castOn.split(',').map(Number)); return data.castings.filter((p) => on.has(p.id)); });
  // a club's offline casting while its own event is on is one thing (owner, Nov 26): a line inside that event's row
  // (the soonest one it meets), no card of its own. A casting no event of its club meets keeps its card
  const castIn = $derived.by(() => {
    const by = new Map<number, Post>(), at = nowTs(), above = placed();
    for (const p of castings) {
      const c = p.casting;
      if (!c) continue;
      const e = data.events.filter((x) => x.status !== 'cancelled' && !above.has(x.id) && !by.has(x.id) && (x.org.id === p.org.id || x.coHost?.id === p.org.id)
        && x.startsAt < c.to && endOf(x) > Math.max(c.from, at)).sort((a, b) => a.startsAt - b.startsAt)[0];
      if (e) by.set(e.id, p);
    }
    return by;
  });
  const days = $derived.by(() => {
    const by = new Map<number, Item[]>(), on = new Set(running.split(',').map(Number)), inside = new Set([...castIn.values()].map((p) => p.id));
    const above = placed(); // Today and the ticket rows already carry these events, including their one-tap ticket.
    for (const e of filterEvents(data.events, afishaFilter)) { if (above.has(e.id)) continue; const d = Math.max(dayNo(e.startsAt), on.has(e.id) ? today : -1); if (d < today) continue; if (!by.has(d)) by.set(d, []); by.get(d)!.push({ key: 'e' + e.id, at: e.startsAt, e }); }
    // an offline casting isn't an event (no sign-up) but it has its hour: on its day, or on today while it runs
    for (const p of castings) { if (filtering || inside.has(p.id) || !p.casting) continue; const d = Math.max(dayNo(p.casting.from), today); if (!by.has(d)) by.set(d, []); by.get(d)!.push({ key: 'p' + p.id, at: p.casting.from, p }); }
    // the coming week's class days too (so a class day isn't missed), later only event days; today's classes stay
    // here too: their rows are where "I won't go" is tapped (and taken back)
    const week = !showClasses || !classWeek.length ? [] : [...new Set([today, ...classWeek])];
    const wanted = [...new Set([...week, ...by.keys()])].sort((a, b) => a - b);
    // one card, one timeline: classes and events by start time; an event still running from an earlier
    // day starts before today, so it leads
    return wanted.map((d) => ({ d, items: [...(by.get(d) ?? []), ...(showClasses ? classesOf(d) : [])].sort(byStart) }));
  });
  // the first screenfuls come with the tab, the rest a few days per idle moment: a term's worth of events (200 rows,
  // 5k nodes) was one 2 s task at 4x CPU before the Afisha showed. Off-screen days skip layout and paint (.day)
  // the Gallery's card: under the day of the nearest event, at the latest under the second day (never a hunt)
  const galleryAt = $derived(days[Math.min(Math.max(days.findIndex((x) => x.items.some((i) => 'e' in i)), 0), 1)]?.d);
  const STEP = 8;
  let upto = $state(2 * STEP);
  const shownDays = $derived.by(() => {
    let i = 0;
    for (let n = 0; i < days.length && n < upto; i++) n += days[i].items.length;
    return i >= days.length ? days : days.slice(0, Math.max(1, i));
  });
  $effect(() => {
    if (shownDays.length >= days.length) return;
    if (!('requestIdleCallback' in window)) { const id = setTimeout(() => (upto += STEP), 50); return () => clearTimeout(id); }
    const id = requestIdleCallback(() => (upto += STEP), { timeout: 1000 });
    return () => cancelIdleCallback(id);
  });
  return {
    get showClasses() { return showClasses; }, get classWeek() { return classWeek; }, toggleClasses,
    get filtering() { return filtering; }, get castIn() { return castIn; }, get days() { return days; },
    get shownDays() { return shownDays; }, get galleryAt() { return galleryAt; },
  };
}
