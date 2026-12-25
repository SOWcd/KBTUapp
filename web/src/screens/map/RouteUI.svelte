<script lang="ts" module>
  import type { Graph, Leg, MapNode, Pt, Route } from '../../lib/route';
  /** What the map draws for routes (CampusMap owns it): the graph, the chosen route and its step */
  export type RouteView = { graph: Graph | null; route: Route | null; step: number; ends?: [string, string]; pick?: Pick };
  /** an end being picked on the map: A or B, and what the last tap (or the typed room) found there */
  export type Pick = { end: 'a' | 'b'; at: Pt | null };
</script>

<script lang="ts">
  // Indoor routes on the main map: "How to get there" (from a room or an entrance to a
  // room: fastest by stairs, by lift, another staircase), "How do I get out?" (the exits open now, nearest first), the
  // way step by step, floor by floor. (The graph's editor went with its save route: the graph is edited in the repo.)
  import { untrack } from 'svelte';
  import X from '@lucide/svelte/icons/x';
  import ChevronLeft from '@lucide/svelte/icons/chevron-left';
  import ChevronRight from '@lucide/svelte/icons/chevron-right';
  import Zap from '@lucide/svelte/icons/zap';
  import ArrowUpDown from '@lucide/svelte/icons/arrow-up-down';
  import Shuffle from '@lucide/svelte/icons/shuffle';
  import Pencil from '@lucide/svelte/icons/pencil';
  import { t } from '../../lib/i18n/index.svelte';
  import { haptic } from '../../lib/tg';
  import { say } from '../../lib/state/ui.svelte';
  import MapPin from '@lucide/svelte/icons/map-pin';
  import { roomOf, spotOf, adminZone, locate, tapAt } from '../../lib/map';
  import { attach, routes, openAt, showsOpen, examOnly, hoursOn, liftRush, RUSH_WAIT, type Mode } from '../../lib/route';
  import { goesUp } from '../../lib/routeLine';
  import { roomAt } from '../../lib/mapgl';
  import { nowTs } from '../../lib/time';
  import { glass, jelly } from '../../ui/glass';
  import Button from '../../ui/Button.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import MapSheet from './MapSheet.svelte';
  import FloorRail from './FloorRail.svelte';
  import MapPad, { placeGroups, exitTiles, doorHint, doorLabel, adminNote, type PadCheck } from './MapPad.svelte';
  import { floorName, doorNamed } from './mapFind';
  import { rises, sinks } from './mapRise';

  let { rt, floors, cur, ar, rooms, to = null, out = false, go, pick, onclose }: {
    rt: RouteView; floors: number[] /* what the map shown has */; cur: number; ar: number; rooms: Record<string, number[][]>[]; to?: string | null; out?: boolean;
    go: (f: number, pts: { u: number; v: number }[]) => void; pick: (f: number) => void; onclose: () => void;
  } = $props();

  // ---- finding the way: where to comes from the room card, where from from the keypad (MapPad), then the ways; either
  // end can be typed again (its row in the ways) or tapped on the map (the keypad's map button: a room, an entrance, a
  // named place, or just a point) ----
  type End = 'a' | 'b';
  type P = Pt & { room: string; spot?: string; near?: string };
  let from = $state(''), dest = $state(untrack(() => to ?? '')), leaving = $state(untrack(() => out)); // leaving: "Help me get out"
  /** a point tapped on the map with nothing named there: that end is the point itself */
  let pins = $state<Record<End, Pt | null>>({ a: null, b: null });
  /** what is being set now: an end on the keypad or on the map; null: both are, the ways show */
  let edit = $state<{ end: End; by: 'pad' | 'map' } | null>({ end: 'a', by: 'pad' });
  /** on the map: what the last tap found (a name, or the point alone) */
  let cand = $state<{ text: string; pin: Pt | null } | null>(null);
  const spotName = (k: string) => t(`route.spot.${k}` as 'route.spot.canteen');
  /** an entrance by its name on the graph: a start too (A16: people come in from Tole bi, Kazybek bi, Panfilov) */
  const exitNamed = (text: string) => doorNamed(rt.graph, text);
  const exits = $derived(edit ? exitTiles(rt.graph) : []); // read as the keypad opens: a door may have closed since
  /** a picked entrance that won't open now: said by its name, the way still goes */
  const shut = (text: string) => { const n = exitNamed(text); return !n ? (adminZone(roomOf(text) ?? spotOf(text)?.room) ? t('route.admin') : '') : n.e ? t('pad.evac') : showsOpen(n, nowTs()) ? '' : t(examOnly(n, nowTs()) ? 'pad.exam' : 'pad.closed'); };
  /** a text as a point on its floor (lib/map locate): where its number is printed, else its door, else its nearest
   *  numbered neighbour, "somewhere here" (435 isn't on the plan, lead to where it most likely is) */
  function place(text: string): P | null {
    const p = locate(text, rooms, rt.graph?.n ?? [], ar);
    return p?.spot ? { ...p, room: spotName(p.spot) } : p;
  }
  const textOf = (e: End) => (e === 'a' ? from : dest);
  /** an end as a point: the one tapped, or where its text is */
  const endAt = (e: End): P | null => { const pin = pins[e]; return pin ? { ...pin, room: '' } : place(textOf(e)); };
  /** an end as the ways and the header name it */
  const label = (e: End) => { const pin = pins[e]; return pin ? t('route.pin', { floor: floorName(pin.f) }) : roomOf(textOf(e)) ?? doorLabel(textOf(e)); };
  function optionsFor(p: P | null, out: boolean): { route: Route; exit?: MapNode }[] {
    const g = rt.graph;
    if (!g || !p) return [];
    const a = { at: attach(g, p, ar, p.room || undefined), pt: p as Pt };
    if (out) { // the nearest exit open now, one answer; the backup (the night post) whenever none other is open,
      // its own hours or not (Saturday 20-22 had no door at all and the button went dead)
      const now = nowTs(), main = g.n.filter((x) => x.k === 'x' && !x.b && !x.e && openAt(x, now));
      const best = (main.length ? main : g.n.filter((x) => x.k === 'x' && x.b)).map((x) => ({ route: routes(g, ar, a, { at: [[x.id, 0]] })[0], exit: x }))
        .filter((o) => o.route).sort((p, q) => p.route.secs - q.route.secs)[0];
      return best ? [best] : [];
    }
    const b = endAt('b');
    return b ? routes(g, ar, a, { at: attach(g, b, ar, b.room || undefined), pt: b }).map((route) => ({ route })).sort((p, q) => secs(p.route) - secs(q.route)) : [];
  }
  const options = $derived(edit ? [] : optionsFor(endAt('a'), false));
  const rush = $derived(!edit && liftRush(nowTs())); // the break between classes: the lifts are packed; read when the ways show
  const secs = (r: Route) => r.secs + (r.mode === 'lift' && rush ? RUSH_WAIT : 0);
  /** the keypad's line under the number: where that is, or the exit it leads to */
  function check(text: string): PadCheck {
    const p = text.trim() ? place(text) : null;
    if (!p) return text.length >= 3 || /[^\d\u0430-\u0433]/.test(text) ? { ok: false, tone: 'no', hint: leaving ? t('route.helpUnknown') : t('pad.noRoom') }
      : { ok: false, hint: leaving ? t('pad.outHint') : t('pad.roomHint') };
    if (leaving) {
      const o = optionsFor(place(text), true)[0];
      return o?.exit ? { ok: true, tone: 'ok', hint: `${doorLabel(o.exit.name!)} \u00b7 ${(openAt(o.exit, nowTs()) ? t('route.openTill', { time: hours(o.exit) }) : t('route.openFrom', { time: hoursOn(o.exit, nowTs()).split('-')[0] })).replace(/^./, (c) => c.toLowerCase())} \u00b7 ${t('route.min', { n: mins(o.route.secs) })}` }
        : { ok: false, tone: 'no', hint: t('route.noExit') };
    }
    return { ok: true, tone: 'ok', hint: exitNamed(text) ? doorHint(exitNamed(text)!, floorName(p.f)) : p.near ? t('pad.near', { room: p.near }) : floorName(p.f) + adminNote(p.room) };
  }
  const mins = (s: number) => Math.max(1, Math.round(s / 60));
  const ICON: Record<Mode, typeof Zap> = { fast: Zap, lift: ArrowUpDown, alt: Shuffle };
  let chosen = $state<{ route: Route; exit?: MapNode } | null>(null);
  function start(o: { route: Route; exit?: MapNode }) {
    haptic.tap();
    chosen = o; rt.route = o.route; rt.ends = [label('a'), o.exit ? doorLabel(o.exit.name!) : label('b')]; show(0);
  }
  let lens = $state<HTMLSpanElement>();
  $effect(() => { void cur; jelly(lens); }); // the floors' lens squashes as it slides, as the tab bar's does
  const wayFloors = $derived(new Set(rt.route?.legs.map((l) => l.f) ?? []));
  function show(i: number) {
    rt.step = i;
    const { f, line } = rt.route!.legs[i], ends = [line, [...line].reverse()].filter((l) => goesUp(l, ar)).map(([p]) => ({ u: p.u, v: p.v + 0.03 / ar }));
    go(f, [...line, ...ends]); // with room for the words under an end (MapMarks)
  }
  function stop() { haptic.tap(); chosen = null; rt.route = null; rt.ends = undefined; onclose(); }
  /** the step card's X: back to the ways, A kept (looked at the fast one, wants the lift); the exit has one way */
  function toWays() { if (leaving) return stop(); haptic.tap(); chosen = null; rt.route = null; rt.ends = undefined; }
  const hours = (x: MapNode): string => hoursOn(x, nowTs()).split('-')[1] ?? '';
  /** a step in words: walk past the named points to the stairs or lift and go up or down, or arrive */
  function words(i: number): string {
    const route = rt.route!, leg = route.legs[i], last = i === route.legs.length - 1;
    const past = leg.pts.slice(1, -1).map((p) => p.node?.name === '\u0434\u0432\u043e\u0440' ? t('route.yard') : p.node?.name).filter((x, j, all): x is string => !!x && all.indexOf(x) === j && !p_isEnd(x) && x !== from).map(doorLabel); // not "via Tole bi" to someone coming in there
    const via = past.length ? ' ' + t('route.past', { names: past.join(', ') }) : '';
    if (!last) {
      const lift = leg.up?.k === 'l', up = leg.to! > leg.f;
      if (leg.up?.s === 0) return t('route.toYard') + via; // a level door, no stairs
      if (route.legs[i + 1].pts[0].node?.s === 0) return t('route.fromYard') + via; // in through it
      return t(lift ? (up ? 'route.liftUp' : 'route.liftDown') : up ? 'route.stairsUp' : 'route.stairsDown', { floor: floorName(leg.to!), near: nearRoom(leg) }).replace(/^./, (c) => c.toUpperCase()) + via; // kk: no room, a small letter first
    }
    const p = chosen?.exit ? null : endAt('b');
    return (chosen?.exit ? t('route.toExit', { name: doorLabel(chosen.exit.name!) }) : pins.b ? t('route.toPin') : p?.near ? t('route.toNear', { room: p.near, near: p.room })
      : roomOf(dest) ? t('route.toRoom', { room: roomOf(dest)! }) : t('route.toPlace', { name: doorLabel(spotOf(dest) ? dest : p?.room || dest) })) + (!chosen?.exit && !pins.b && exitNamed(dest) && shut(dest) ? ` \u00b7 ${shut(dest)}` : '') + via;
  }
  /** which stairs: " by" the room whose door is nearest to them, or nothing, "the stairs by 384" (a friend's note; a floor has several) */
  function nearRoom(leg: Leg): string {
    const s = leg.up ?? leg.pts[leg.pts.length - 1], by = (n: MapNode) => Math.hypot(n.u - s.u, (n.v - s.v) * ar);
    const ok = (r: string) => /^\d/.test(r) && r !== roomOf(from) && roomAt(leg.f, r).length > 0; // printed on our map; not "the stairs by 351" to someone standing at 351
    // only a door right by them: a far one names the stairs on the other side ("the stairs by 728" sent left)
    // (15 m), and none of the staff wing's, whose numbers aren't shown (b: route.ts)
    const doors = rt.graph!.n.filter((n) => n.f === leg.f && !n.b && n.r?.some(ok) && by(n) < 0.06).sort((x, y) => by(x) - by(y));
    const r = doors[0]?.r!.find(ok);
    return r ? t('route.by', { room: r }) : '';
  }
  const p_isEnd = (name: string) => name === chosen?.exit?.name;
  // every step's words, side by side like pages; the card is as tall as the one shown, and goes to the next one's
  // height on the pages' own clock
  const steps = $derived(rt.route && chosen ? rt.route.legs.map((_, i) => words(i)) : []);
  let pageH = $state<number[]>([]);

  // ---- an end on the map ----
  /** the keypad's map button: the typed place shown on the map (the timetable's "Aud. 305" typed in), or, nothing
   *  found, the map to tap on */
  function see(text: string) {
    haptic.tap();
    const e = edit!.end, p = text.trim() ? place(text) : null;
    edit = { end: e, by: 'map' };
    choose(p ? { text, pin: null } : null, p);
    if (p) go(p.f, [p]);
  }
  function choose(c: typeof cand, p: Pt | null) { cand = c; rt.pick = { end: edit!.end, at: p && { f: p.f, u: p.u, v: p.v } }; }
  /** a tap on the map while an end is picked there (CampusMap's tap): what is under the finger, within reach (a
   *  fraction of the plan's width), or the point itself. false: not picking, the map's own tap goes on */
  export function mapTap(f: number, u: number, v: number, reach: number): boolean {
    if (edit?.by !== 'map') return false;
    haptic.select();
    const hit = tapAt({ f, u, v }, rooms, rt.graph?.n ?? [], ar, reach), text = hit?.exit ?? (hit?.spot ? spotName(hit.spot) : hit?.room);
    const p = text ? place(text) : null;
    choose(text && p ? { text, pin: null } : { text: '', pin: { f, u, v } }, p ?? { f, u, v });
    return true;
  }
  /** the end set: the ways (both ends known) */
  function set(e: End, text: string, pin: Pt | null = null) {
    if (e === 'a') from = text; else dest = text;
    pins[e] = pin; cand = null; rt.pick = undefined; edit = null;
  }
  /** back from the keypad: to the ways when there are any to go back to, else out of the routes */
  function back() { cand = null; rt.pick = undefined; if (edit?.by === 'map') edit = { end: edit.end, by: 'pad' }; else if (from || pins.a) edit = null; else onclose(); }
  const candName = $derived(cand ? (cand.pin ? t('route.pin', { floor: floorName(cand.pin.f) }) : roomOf(cand.text) ?? doorLabel(cand.text)) : '');
  const candHint = $derived.by(() => {
    if (!cand) return t('route.tapHint');
    if (cand.pin) return t('route.pinHint');
    const p = place(cand.text);
    return p ? (exitNamed(cand.text) ? doorHint(exitNamed(cand.text)!, floorName(p.f)) : p.near ? t('pad.near', { room: p.near }) : floorName(p.f) + adminNote(p.room)) : '';
  });

</script>

{#if chosen && rt.route}
  {@const n = rt.route.legs.length}
  <!-- the step on the way: a glass island over the plan, kept low: what to do and how long the way is, a bar per step,
       then the floors with the steps' buttons beside them (the rail at the top hid the way). A way of one step has no
       count and no bars: "step 1 of 1" over a full bar said nothing. Each step is a page (its words and its line): the
       next slides in from the right as this one leaves to the left, the card growing or shrinking to it meanwhile -->
  <div class="card glass" data-cover use:glass use:rises out:sinks|global>
    <div class="top say"><div class="steps" style:height={pageH[rt.step] ? `${pageH[rt.step]}px` : undefined}>{#each steps as text, i (i)}
        <div class="grow page" class:now={i === rt.step} bind:clientHeight={pageH[i]} style:--at={i - rt.step} aria-hidden={i !== rt.step}><p class="txt">{text}</p>
          <small class="ellipsis"><span class="eta">{t('route.min', { n: mins(secs(rt.route)) })}</span>{n > 1 ? ` · ${t('route.step', { i: i + 1, n }).replace(/^./, (c) => c.toLowerCase())}` : ''} · {floorName(rt.route.legs[i].f)}</small></div>
      {/each}</div>
      <IconButton icon={X} label={t('common.close')} size="s" onclick={toWays} /></div>
    {#if n > 1}<div class="bars" aria-hidden="true">{#each rt.route.legs as _, i (i)}<i class:on={i <= rt.step}></i>{/each}</div>{/if}
    <div class="top ctl"><div class="fl"><FloorRail wide bind:knob={lens} {floors} routeFloors={wayFloors} {cur} kp={cur} onpick={pick} /></div>
      {#if n > 1}<IconButton icon={ChevronLeft} label={t('route.back')} disabled={rt.step === 0} onclick={() => show(rt.step - 1)} />{/if}
      {#if rt.step < n - 1}<IconButton icon={ChevronRight} kind="primary" label={t('route.next')} onclick={() => show(rt.step + 1)} />
      {:else}<Button round done label={t('pad.arrived')} onclick={() => { haptic.ok(); say(t('pad.arrived'), 'partying_face_3d'); stop(); }} />{/if}
    </div>
  </div>
{:else if leaving}
  <MapPad title={t('pad.whereTitle')} go={t('route.lead')} point="a" placeTab={t('pad.place')} groups={placeGroups()} {check}
          onsubmit={(v) => { from = v; const o = optionsFor(place(v), true)[0]; if (o) start(o); }} {onclose} />
{:else if edit?.by === 'map'}
  {@const e = edit.end}
  <!-- an end on the map: tap a room, an entrance, a place or any point; the map stays free to move above the card -->
  <div class="card glass" data-cover use:glass use:rises out:sinks|global>
    <div class="top"><span class="pt {e}">{e === 'a' ? t('pad.a') : t('pad.b')}</span>
      <span class="grow"><b class="ellipsis">{cand ? candName : t(e === 'a' ? 'route.tapFrom' : 'route.tapTo')}</b><small class="ellipsis">{candHint}</small></span>
      <IconButton icon={X} label={t('common.close')} size="s" onclick={back} /></div>
    <Button size="l" full disabled={!cand} onclick={() => set(e, cand!.text, cand!.pin)}>{t(e === 'a' ? 'route.setFrom' : 'route.setTo')}</Button>
  </div>
{:else if edit}
  {@const e = edit.end}
  {#key e}
  <MapPad title={t(e === 'a' ? 'pad.fromTitle' : 'pad.findTitle')} go={t('pad.showWays')} point={e} placeTab={t('pad.entranceOrPlace')} start={pins[e] ? '' : textOf(e)}
          groups={[{ title: t('pad.entrances'), tiles: exits }, ...placeGroups()]} {check} {see}
          onsubmit={(v) => { haptic.tap(); set(e, v); }} onclose={back} />
  {/key}
{:else}
  <MapSheet label={t('route.title')} {onclose}>
    {#snippet head()}<h2 class="ellipsis">{t('route.title')}</h2>{/snippet}
    <!-- either end: tap to change it (the keypad, and the map from there) -->
    <div class="group">
      {#each ['a', 'b'] as const as e (e)}
        <button class="row" onclick={() => { haptic.tap(); edit = { end: e, by: 'pad' }; }}><span class="pt {e}">{e === 'a' ? t('pad.a') : t('pad.b')}</span><b class="grow ellipsis">{label(e)}</b>{#if !pins[e] && shut(textOf(e))}<small class="shut">{shut(textOf(e))}</small>{/if}{#if pins[e]}<MapPin size={16} />{:else}<Pencil size={16} />{/if}</button>
      {/each}
    </div>
    <!-- the ways, the quickest first (its mark tinted) -->
    <div class="group">
      {#each options as o, i (i)}
        {@const Icon = ICON[o.route.mode]}
        <button class="row" class:best={i === 0} onclick={() => start(o)}>
          <Icon size={20} />
          <span class="grow"><b>{o.route.mode === 'fast' && options.some((x) => secs(x.route) < secs(o.route)) ? t('route.m.stairs') : t(`route.m.${o.route.mode}`)}</b>
            {#if o.route.mode === 'lift' && rush}<small class="rush">{t('route.rush')}</small>
            {:else}<small>{o.route.legs.length > 1 ? o.route.legs.map((l) => floorName(l.f)).join(' → ') : t('route.sameFloor')}</small>{/if}</span>
          <span class="min">{mins(secs(o.route))} <small>{t('route.minShort')}</small></span>
        </button>
      {:else}
        <p class="row">{t('route.noWay')}</p>
      {/each}
    </div>
  </MapSheet>
{/if}

<style>
  /* the cards over the plan (a step, an end being picked): glass islands, low, so the map stays free above them;
     they come and go with the map's other bottom pieces (mapRise.ts) */
  .card { position: absolute; z-index: 4; left: 10px; right: 10px; bottom: var(--float-bottom); padding: var(--s-3); border-radius: var(--r-xl); color: var(--text);
    display: flex; flex-direction: column; gap: var(--s-3); }
  .top { display: flex; align-items: center; gap: var(--s-3); padding-left: var(--s-1); }
  .say { align-items: flex-start; }
  .ctl { padding-left: 0; gap: var(--s-2); }
  .fl { flex: 1; min-width: 0; }
  .bars { display: flex; gap: var(--s-1); margin: 0 var(--s-1); }
  .bars i { flex: 1; height: 3px; border-radius: var(--r-full); background: var(--fill-2); transition: background var(--t-base); }
  .bars i.on { background: var(--text); }
  .steps { flex: 1; min-width: 0; position: relative; overflow: hidden; transition: height var(--t-slow) var(--ease-spring); }
  .page { position: absolute; inset: 0 0 auto; transform: translate3d(calc(var(--at) * (100% + var(--s-3))), 0, 0); transition: transform var(--t-slow) var(--ease-spring); }
  .page.now { position: relative; }
  .txt { margin: 0; font: 600 var(--fs-card)/1.3 var(--font-text); text-wrap: balance; }
  .say small { font-variant-numeric: tabular-nums; }
  .eta { font-weight: 600; color: var(--text); }
  .grow { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; text-align: left; }
  .grow b, b.grow { display: block; font: 600 var(--fs-card)/1.2 var(--font-text); color: var(--text); }
  small { font: var(--type-sub); color: var(--text-2); }
  small.rush { color: var(--warning-text); }
  small.shut { flex: none; color: var(--danger-text); }
  /* the ways' sheet: the two ends, then the ways, as grouped rows with hairlines */
  h2 { flex: 1; min-width: 0; margin: 0 0 0 var(--s-1); font: var(--type-section); letter-spacing: var(--track-section); }
  .group { border-radius: var(--in); background: var(--surface); box-shadow: var(--card-rim); overflow: hidden; }
  .group + .group { margin-top: var(--s-3); }
  .row { display: flex; align-items: center; gap: var(--s-3); width: 100%; min-height: var(--row-h); margin: 0; padding: var(--s-2) var(--s-4) var(--s-2) var(--s-3);
    font: var(--type-body); color: var(--text-2); }
  .row + .row { box-shadow: inset 0 0.5px 0 var(--separator); }
  button.row:active { background: var(--fill); }
  .row > :global(svg) { flex: none; color: var(--text-3); }
  .row.best > :global(svg) { color: var(--accent-text); }
  .min { flex: none; font: 700 var(--fs-sec)/1 var(--font-display); color: var(--text); white-space: nowrap; }
</style>
