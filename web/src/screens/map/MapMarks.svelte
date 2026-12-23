<script lang="ts">
  // What stands on the campus map's plan (CampusMap.svelte lays it over MapLibre's canvas and moves it with the
  // camera): the room found and its flag, its numbered neighbours, the "free now" tints, the way and its pins, a
  // route's end being picked, my flaws' marks. Places are fractions of the plan's width and height (u, v).
  import Check from '@lucide/svelte/icons/check';
  import { t } from '../../lib/i18n/index.svelte';
  import type { RouteView } from './RouteUI.svelte';
  import { floorName } from './mapFind';
  import { goesUp, linePath } from '../../lib/routeLine';

  let { rt, cur, ar, routing, spots, near, card, cardTitle, freeHere, flawsHere, okId, seen, draft }: {
    rt: RouteView; cur: number; ar: number /* the plan's height to its width */; routing: boolean; spots: number[][]; near: number[][]; card: boolean; cardTitle: string;
    freeHere: { r: string; u: number; v: number; free: boolean }[]; flawsHere: { id: number; u: number; v: number; body: string }[];
    okId: number; seen: number; draft: { f: number; u: number; v: number } | null;
  } = $props();
  const legsHere = $derived(rt.route ? rt.route.legs.map((l, i) => ({ ...l, i })).filter((l) => l.f === cur) : []);
  // The glow, line and moving dots share one string, retained when only the active step changes.
  const lines = $derived(legsHere.map((l) => ({ i: l.i, d: linePath(l.line, ar) })));
</script>

<!-- a route's end being picked: where the tap (or the typed room) landed, A green, B blue -->
{#if rt.pick?.at && rt.pick.at.f === cur}{#key rt.pick.at}<span class="pin cand {rt.pick.end}" style:left="{rt.pick.at.u * 100}%" style:top="{rt.pick.at.v * 100}%"></span>{/key}{/if}
{#each routing ? [] : spots as [u, v], i (i)}<span class="spot" style:left="{u * 100}%" style:top="{v * 100}%"></span>
  {#if i === 0 && card}<span class="pin flag" style:left="{u * 100}%" style:top="{v * 100}%">{cardTitle}</span>{/if}{/each}
{#each routing ? [] : near as [u, v], i (i)}<span class="spot near" style:left="{u * 100}%" style:top="{v * 100}%"></span>{/each}
{#each freeHere as f (f.r + f.u + f.v)}<span class="room" class:free={f.free} data-room={f.r} style:left="{f.u * 100}%" style:top="{f.v * 100}%"></span>{/each}
{#if legsHere.length}
  <svg class="way" viewBox="0 0 1000 {1000 * ar}" preserveAspectRatio="none" aria-hidden="true">
    <!-- the way: a soft glow, the line, white dots running along the step on screen -->
    {#each lines as l (l.i)}
      {#if l.i === rt.step}<path class="glow" d={l.d} />{/if}
      <path d={l.d} class:now={l.i === rt.step} />
      {#if l.i === rt.step}<path class="run" d={l.d} />{/if}
    {/each}
  </svg>
{/if}
{#each legsHere as l (l.i)}
  {@const a = l.line[0]}
  {@const b = l.line[l.line.length - 1]}
  {@const under = goesUp([...l.line].reverse(), ar)}
  {#if l.i === 0}
    <!-- where you are: a dot and "You are here" above it -->
    <span class="pin me" style:left="{a.u * 100}%" style:top="{a.v * 100}%"></span>
    <span class="pin tag" class:under={goesUp(l.line, ar)} style:left="{a.u * 100}%" style:top="{a.v * 100}%">{t('route.here')}</span>
  {:else}<span class="pin start" class:now={l.i === rt.step} style:left="{a.u * 100}%" style:top="{a.v * 100}%"></span>{/if}
  {#if l.to != null}<span class="pin badge" class:under style:left="{b.u * 100}%" style:top="{b.v * 100}%">{l.to > l.f ? '\u2191' : '\u2193'} {floorName(l.to)}</span>
  {:else}<span class="pin end" style:left="{b.u * 100}%" style:top="{b.v * 100}%"></span>
    {#if rt.ends}<span class="pin flag" class:under style:left="{b.u * 100}%" style:top="{b.v * 100}%">{rt.ends[1]}</span>{/if}{/if}
{/each}
{#each flawsHere as m (m.id)}
  <span class="pin mark" class:ok={m.id === okId} data-flaw={m.id} style:left="{m.u * 100}%" style:top="{m.v * 100}%"><Check size={11} strokeWidth={3.4} /></span>
  {#if m.id === seen}<span class="pin memo" style:left="{m.u * 100}%" style:top="{m.v * 100}%">{m.body}</span>{/if}
{/each}
{#if draft && draft.f === cur}<span class="pin mark draft" style:left="{draft.u * 100}%" style:top="{draft.v * 100}%"></span>{/if}

<style>
  /* the room found: an accent ring that breathes out, its name in an ink capsule above; a dashed one is a neighbour, for bearings */
  .spot, .room { position: absolute; width: 3.4%; aspect-ratio: 1; border-radius: 50%; transform: translate(-50%, -50%); pointer-events: none; }
  .spot { border: 2.5px solid var(--accent); background: var(--accent-soft); }
  .spot::before, .spot::after, .pin.cand::before, .pin.end::before, .pin.mark.draft::after { content: ''; position: absolute; inset: -3px; border-radius: 50%; border: 2.5px solid; border-color: inherit;
    animation: ripple 2s var(--ease-spring) infinite; }
  .spot::after { animation-delay: 1s; }
  @keyframes ripple { from { transform: scale(1); opacity: 0.9; } to { transform: scale(2.2); opacity: 0; } }
  .spot.near { border-style: dashed; border-color: var(--text-3); background: none; }
  .spot.near::before, .spot.near::after { display: none; }
  /* "free now": a green disc over a free room's number, a grey one dims a busy room's; a tap opens its card */
  .room { pointer-events: auto; background: var(--fill-2); }
  .room.free { background: var(--success-soft); box-shadow: inset 0 0 0 2px var(--success); }
  /* the way: a soft band under the step on screen, the line, light dots running along it */
  .way { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; overflow: visible; }
  .way path { fill: none; stroke: var(--accent); stroke-opacity: 0.35; stroke-width: 5; stroke-linecap: round; stroke-linejoin: round; vector-effect: non-scaling-stroke; }
  .way path.now { stroke-opacity: 1; stroke-width: 6; }
  .way path.glow { stroke-opacity: 0.2; stroke-width: 18; }
  .way path.run { stroke: var(--on-accent); stroke-opacity: 1; stroke-width: 2.4; stroke-dasharray: 1 13; animation: run 0.9s linear infinite; }
  @keyframes run { to { stroke-dashoffset: -14; } }
  .pin { position: absolute; transform: translate(-50%, -50%); pointer-events: none; border-radius: 50%; }
  .pin.start { width: 14px; height: 14px; background: var(--surface-solid); border: 3px solid var(--accent); opacity: 0.5; }
  .pin.start.now { opacity: 1; }
  /* A is green, B blue */
  .pin.me { width: 22px; height: 22px; background: var(--on-accent); display: grid; place-items: center; box-shadow: var(--elev-2); }
  .pin.me::after { content: ''; width: 12px; height: 12px; border-radius: 50%; background: var(--success); }
  .pin.end { width: 18px; height: 18px; background: var(--accent); border-color: var(--accent); box-shadow: 0 0 0 3px var(--on-accent), var(--elev-2); }
  /* a route's end being picked: a ring in its point's colour (the room's number shows through), dropped in where the finger was */
  .pin.cand { width: 34px; height: 34px; border: 2.5px solid var(--accent); background: var(--accent-soft); animation: drop var(--t-spring) var(--ease-bounce); }
  .pin.cand.a { border-color: var(--success); background: var(--success-soft); }
  /* the words on the plan: capsules above their point, under it where the way goes up from there; the place looked for in ink, the rest on a solid surface */
  .pin.tag, .pin.badge, .pin.flag, .pin.memo { --off: calc(-100% - 18px); transform: translate(-50%, var(--off)); padding: 6px 10px; border-radius: var(--r-full); white-space: nowrap;
    background: var(--surface-solid); color: var(--text); font: var(--type-label); box-shadow: var(--elev-2); }
  .pin.under { --off: 18px; }
  .pin.flag { background: var(--text); color: var(--bg); animation: flag var(--t-spring) var(--ease-bounce) backwards 0.2s; }
  @keyframes flag { from { opacity: 0; transform: translate(-50%, calc(var(--off) + 12px)) scale(0.7); } }
  .pin.memo { width: max-content; max-width: 220px; padding: var(--s-2) var(--s-3); border-radius: var(--r-s); font: var(--type-sub); text-align: center; white-space: normal; overflow-wrap: anywhere;
    animation: flag var(--t-base) var(--ease-spring); }
  /* "something's wrong here": the spot being marked, a check once it's sent, then a small dot of mine (a 28 px target) */
  .pin.mark { width: 28px; height: 28px; display: grid; place-items: center; pointer-events: auto; color: var(--on-accent); border-color: var(--warning); }
  .pin.mark::before { content: ''; position: absolute; inset: 9px; border-radius: 50%; background: var(--warning); box-shadow: 0 0 0 2px var(--on-accent), var(--elev-2); transition: inset var(--t-spring) var(--ease-spring); }
  .pin.mark :global(svg) { position: relative; opacity: 0; transform: scale(0.4); transition: opacity var(--t-base), transform var(--t-slow) var(--ease-spring); }
  .pin.mark.ok::before, .pin.mark.draft::before { inset: 3px; }
  .pin.mark.ok :global(svg) { opacity: 1; transform: none; }
  .pin.mark.draft { pointer-events: none; animation: drop var(--t-spring) var(--ease-bounce); }
  .pin.mark.draft::after { inset: 3px; }
  @keyframes drop { from { opacity: 0; transform: translate(-50%, -50%) scale(0.3); } }
  :global(html.lowfx) .way path.run, :global(html.lowfx) .spot::before, :global(html.lowfx) .spot::after, :global(html.lowfx) .pin::before, :global(html.lowfx) .pin::after { animation: none; }
  @media (prefers-reduced-motion: reduce) { .way path.run, .spot::before, .spot::after, .pin, .pin::before, .pin::after { animation: none; } }
</style>
