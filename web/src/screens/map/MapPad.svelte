<script lang="ts" module>
  /** a named place on the "Place" side: a hall, the canteen, an entrance */
  type PadTile = { v: string; label: string; sub?: string; door?: boolean; off?: boolean; evac?: boolean };
  export type PadCheck = { ok: boolean; hint: string; tone?: 'ok' | 'no' };
  import { t as tr } from '../../lib/i18n/index.svelte';
  import { SPOTS, DOOR_KEYS, floorOf, normRoom, adminZone } from '../../lib/map';
  import uniqRooms from '../../assets/map/uniq-rooms.json';
  import { showsOpen, examOnly, hoursOn, type Graph, type MapNode } from '../../lib/route';
  import { nowTs } from '../../lib/time';
  const fl = (n: number) => (n ? tr('route.floor', { n }) : tr('route.basement'));
  /** " · administration area" after a room on floor 4's south side, else nothing */
  export const adminNote = (r: string | null | undefined) => (adminZone(r) ? ' \u00b7 ' + tr('route.admin') : '');
  /** the places people know by name, with where they are */
  function placeTiles(ok: (s: typeof SPOTS[number]) => boolean): PadTile[] {
    return SPOTS.filter(ok).map((s) => { const name = tr(`route.spot.${s.k}` as 'route.spot.canteen'); return { v: name, label: name, sub: s.room ? `${s.room} \u00b7 ${fl(floorOf(s.room) ?? 0)}${adminNote(s.room)}` : fl(s.f ?? 0) }; });
  }
  /** the places, then the toilets and the offices, each under their own title */
  export const placeGroups = () => [{ title: tr('pad.places'), tiles: placeTiles((s) => !s.adm && !s.wc) }, { title: tr('pad.wc'), tiles: placeTiles((s) => !!s.wc) }, { title: tr('pad.admin'), tiles: placeTiles((s) => !!s.adm) }];
  /** an entrance (or Independence Hall's point) of the route graph in the reader's language (lib/map DOOR_KEYS) */
  export const doorLabel = (name: string): string => (DOOR_KEYS[name] ? tr(DOOR_KEYS[name]) : name);
  /** the entrances as tiles (not the night post), each open till when or closed now; on A and B alike ("from one entrance to another, through the building") */
  export function exitTiles(g: Graph | null): PadTile[] {
    const now = nowTs(), seen = new Set<string>();
    const till = (x: MapNode) => hoursOn(x, now).split('-')[1] ?? '';
    return (g?.n ?? []).filter((n) => n.k === 'x' && !n.b && n.name && !seen.has(n.name) && seen.add(n.name))
      .map((n) => n.e ? { v: n.name!, label: doorLabel(n.name!), door: true, evac: true, off: true, sub: tr('pad.evac') }
        : { v: n.name!, label: doorLabel(n.name!), door: true, off: !showsOpen(n, now), sub: showsOpen(n, now) ? tr('pad.till', { time: till(n) }) : examOnly(n, now) ? tr('pad.exam') : tr('pad.closed') });
  }
  /** an entrance's line under the number: its floor and, when it won't open, why; picking it is still fine, A or B
   *  */
  export const doorHint = (n: MapNode, floor: string) =>
    tr('pad.entrance', { floor }) + (n.e ? ' \u00b7 ' + tr('pad.evac') : showsOpen(n, nowTs()) ? '' : ' \u00b7 ' + tr(examOnly(n, nowTs()) ? 'pad.exam' : 'pad.closed').toLowerCase());
  // every number the main map prints, for "rooms that start so"
  const ALL = [...new Set((uniqRooms as unknown as Record<string, unknown>[]).flatMap((f) => Object.keys(f)))]
    .sort((a, b) => parseInt(a) - parseInt(b) || a.localeCompare(b));
  // a real room as the example, a new one each time (not always 305)
  const EX = ALL.filter((r) => /^[1-5]\d\d$/.test(r));
  const suggest = (typed: string) => { const q = normRoom(typed); return q.length < 2 ? [] : ALL.filter((r) => r.startsWith(q) && r !== q); };
</script>

<script lang="ts">
  // The map's own keypad: every input on the map is a room number or a named place, so no system keyboard at all (the
  // iOS keyboard jerked the route card). A big number that pops in digit by digit, the rooms that start so under it
  // (five, one row, no scrolling), round keys that flash under the finger, a letter key cycling a-b-v (251a); the
  // named places on a second side as tiles, not a sideways row (scrolling left and right to find one is bad). The
  // point being set shows by its mark: A green, B blue.
  import { untrack } from 'svelte';
  import Delete from '@lucide/svelte/icons/delete';
  import MapPin from '@lucide/svelte/icons/map-pin';
  import DoorOpen from '@lucide/svelte/icons/door-open';
  import { t } from '../../lib/i18n/index.svelte';
  import { haptic } from '../../lib/tg';
  import Button from '../../ui/Button.svelte';
  import Segmented from '../../ui/Segmented.svelte';
  import MapSheet from './MapSheet.svelte';

  // see: the map button beside the main one (a route's ends): what is typed shown on the map, or the map to tap on.
  // exit: "Find the exit" beside the main one (the map's search): the way out of the building from where I stand
  let { title, go, point, placeTab, groups, check, onsubmit, onclose, start = '', see, exit }: {
    title: string; go: string; point: 'a' | 'b'; placeTab: string; groups: { title?: string; tiles: PadTile[] }[];
    check: (text: string) => PadCheck; onsubmit: (text: string) => void; onclose: () => void; start?: string; see?: (text: string) => void; exit?: () => void;
  } = $props();

  const example = EX[Math.floor(Math.random() * EX.length)] ?? '305';
  // the letters as typed on a door: a, b, v, and the two more only the numbers with them on the plan take (43, 86, 868)
  const ABC = ['\u0430', '\u0431', '\u0432', '\u0433', 'c'];
  let typed = $state(untrack(() => (/^\d/.test(start) ? asTyped(start) : start))), fresh = $state(-1), side = $state<'num' | 'place'>('num'), shook = $state(0);
  const word = $derived(/[^\d\u0430-\u0433c]/.test(typed));
  const LET = $derived(ABC.filter((l, i) => i < 3 || ALL.includes(normRoom(parseInt(typed) + l))));
  const res = $derived(check(typed));
  const sug = $derived(word || !typed ? [] : suggest(typed).slice(0, 5));
  const letter = $derived(LET.includes(typed.slice(-1)) ? (LET[LET.indexOf(typed.slice(-1)) + 1] ?? '–') : LET[0]);
  const letterOn = $derived(!word && /[\d\u0430-\u0433c]$/.test(typed));

  function deny() { haptic.error(); shook++; }
  function key(k: string) {
    if (word) typed = '';
    side = 'num';
    if (k === 'del') { if (!typed) return deny(); typed = typed.slice(0, -1); fresh = -1; }
    else if (k === 'l') { // after a number "a", again "b", "v", then off
      const i = LET.indexOf(typed.slice(-1));
      if (i >= 0) typed = typed.slice(0, -1) + (LET[i + 1] ?? '');
      else if (/\d$/.test(typed)) typed += LET[0];
      else return deny();
      fresh = typed.length - 1;
    } else if (typed.length < 4 && !ABC.includes(typed.slice(-1))) { typed += k; fresh = typed.length - 1; }
    else return deny();
    haptic.tap();
  }
  /** a room as typed on the keypad: the maps' Latin a, b, v back to the Cyrillic the letter key shows (86c stays Latin) */
  function asTyped(r: string) { return r.toLowerCase().replace(/[abv]/g, (c) => '\u0430\u0431\u0432'['abv'.indexOf(c)]); }
  function take(v: string) { haptic.select(); typed = v; fresh = -1; }
  function submit() { if (res.ok) onsubmit(typed); else deny(); }

  // the key under the finger lights and types at once (pointerdown), not on release; a click with no finger before it is
  // a keyboard's or a screen reader's, and types too
  function press(node: HTMLButtonElement, k: string) {
    let touched = false;
    const hit = () => { node.classList.add('hit'); setTimeout(() => node.classList.remove('hit'), 140); key(k); };
    const down = () => { touched = true; hit(); }, click = () => { if (!touched) hit(); touched = false; }, fresh = () => { touched = false; };
    node.addEventListener('pointerdown', down); node.addEventListener('click', click);
    node.addEventListener('keydown', fresh); node.addEventListener('pointercancel', fresh); // a press slid off its key has no click
    return { destroy: () => { node.removeEventListener('pointerdown', down); node.removeEventListener('click', click); node.removeEventListener('keydown', fresh); node.removeEventListener('pointercancel', fresh); } };
  }
</script>

<MapSheet label={title} {onclose}>
  {#snippet head()}<h2><span class="pt {point}" aria-hidden="true">{point === 'a' ? t('pad.a') : t('pad.b')}</span><span class="ellipsis">{title}</span></h2>{/snippet}
  <Segmented items={[{ value: 'num' as const, label: t('pad.number') }, { value: 'place' as const, label: placeTab }]} bind:value={side} onchange={() => haptic.select()} />
  <!-- the place side is only its tiles: the number's part folds away as the tiles take its room, on one clock -->
  <div class="num" class:shut={side !== 'num'} inert={side !== 'num'}><div>
    {#key shook}
      <div class="disp" class:word class:shake={shook > 0} role="status">
        {#if !typed}<span class="ph">{example}</span><i class="caret"></i>
        {:else if word}<span class="ellipsis">{doorLabel(typed)}</span>
        {:else}{#each [...typed] as c, i (i + c)}<span class="d" class:new={i === fresh}>{c}</span>{/each}<i class="caret"></i>{/if}
      </div>
    {/key}
    <p class="hint ellipsis" class:ok={res.tone === 'ok'} class:no={res.tone === 'no'}>{res.hint}</p>
    <div class="sug">{#each sug as r, i (r)}<button class:on={asTyped(r) === typed} aria-pressed={asTyped(r) === typed} style:animation-delay="{i * 25}ms" onclick={() => take(asTyped(r))}>{asTyped(r)}</button>{/each}</div>
  </div></div>
  <div class="body" class:tall={side === 'place'}>
    <div class="pad" class:hide={side !== 'num'} inert={side !== 'num'}>
      {#each ['1', '2', '3', '4', '5', '6', '7', '8', '9'] as k (k)}<button use:press={k}>{k}</button>{/each}
      <button class="x l" class:off={!letterOn} use:press={'l'} aria-label={letter}>{letter}</button>
      <button use:press={'0'}>0</button>
      <button class="x" use:press={'del'} aria-label={t('route.erase')}><Delete size={26} strokeWidth={1.8} /></button>
    </div>
    <div class="tiles scroll" class:hide={side !== 'place'} inert={side !== 'place'}>
      {#each groups as g, gi (gi)}
        {#if g.title}<p class="cap">{g.title}</p>{/if}
        {#each g.tiles as tl (tl.v)}
          <button class="tile" class:off={tl.off} class:evac={tl.evac} class:on={tl.v === typed} aria-pressed={tl.v === typed} onclick={() => take(tl.v)}>
            {#if tl.door}<DoorOpen size={18} />{:else}<MapPin size={18} />{/if}
            <span><b>{tl.label}</b>{#if tl.sub}<small>{tl.sub}</small>{/if}</span>
          </button>
        {/each}
      {/each}
    </div>
  </div>
  <div class="btns">
    {#if see}<Button kind="gray" size="l" onclick={() => see(res.ok ? typed : '')}>{#snippet icon()}<MapPin size={18} />{/snippet}{t('pad.onMap')}</Button>{/if}
    {#if exit}<Button kind="gray" size="l" onclick={exit}>{#snippet icon()}<DoorOpen size={18} />{/snippet}{t('route.out')}</Button>{/if}
    <Button size="l" full disabled={!res.ok} onclick={submit}>{go}</Button>
  </div>
</MapSheet>

<style>
  h2 { flex: 1; min-width: 0; display: flex; align-items: center; gap: var(--s-3); margin: 0 0 0 var(--s-1); font: var(--type-section); letter-spacing: var(--track-section); }
  .disp { height: 56px; margin-top: var(--s-2); display: flex; align-items: center; justify-content: center; font: 700 48px/1 var(--font-display); font-variant-numeric: tabular-nums; }
  .disp.word { font: var(--type-heading); }
  .disp .d { display: inline-block; }
  .disp .d.new { animation: pop var(--t-spring) var(--ease-bounce); }
  @keyframes pop { from { transform: translateY(40%) scale(0.5); opacity: 0; } }
  .ph { color: var(--text-3); opacity: 0.5; }
  .caret { width: 2px; height: 40px; border-radius: var(--r-full); margin-left: var(--s-1); background: var(--accent-text); animation: blink 1s steps(2) infinite; }
  @keyframes blink { 50% { opacity: 0; } }
  .disp.shake { animation: shake 0.4s; }
  @keyframes shake { 20%, 60% { transform: translateX(-8px); } 40%, 80% { transform: translateX(8px); } }
  .hint { min-height: 22px; margin: 0; text-align: center; font: 600 var(--fs-sub)/max(22px, 1.3em) var(--font-text); color: var(--text-3); }
  .hint::first-letter, .tile small::first-letter { text-transform: uppercase; }
  .hint.ok { color: var(--success-text); }
  .hint.no { color: var(--danger-text); }
  .sug { display: grid; grid-template-columns: repeat(5, 1fr); gap: 6px; height: var(--ctl-s); margin-top: var(--s-2); }
  .sug button { border-radius: var(--r-full); background: var(--fill); font: var(--type-label); animation: chip var(--t-slow) var(--ease-spring) backwards; }
  .sug button.on { background: var(--text); color: var(--bg); }
  @keyframes chip { from { opacity: 0; transform: translateY(8px) scale(0.9); } }
  .num { display: grid; grid-template-rows: 1fr; transition: grid-template-rows var(--t-slow) var(--ease-spring), opacity var(--t-base); }
  .num.shut { grid-template-rows: 0fr; opacity: 0; }
  .num > div { min-height: 0; overflow: hidden; }
  .body { --k: clamp(52px, calc((100dvh - 430px) / 4.6), 68px); position: relative; height: calc(var(--k) * 4 + 30px); margin: var(--s-3) 0; transition: height var(--t-slow) var(--ease-spring); }
  .body.tall { height: calc(var(--k) * 4 + 80px); }
  .body > div { position: absolute; inset: 0; transition: opacity var(--t-base), transform var(--t-slow) var(--ease-spring); }
  .body .hide { opacity: 0; pointer-events: none; transform: scale(0.96); }
  /* the keys: quiet fills that flash to ink under the finger */
  .pad { display: grid; grid-template-columns: repeat(3, 1fr); grid-auto-rows: var(--k); align-content: start; gap: 10px; }
  .pad button { border-radius: var(--r-full); display: grid; place-items: center; font: 500 var(--fs-t1)/1 var(--font-display); color: var(--text); background: var(--fill);
    transition: background var(--t-slow) ease, color var(--t-slow) ease, transform var(--t-spring) var(--ease-bounce); touch-action: manipulation; }
  .pad button:global(.hit) { background: var(--text); color: var(--bg); transform: scale(0.96); transition-duration: 40ms; }
  .pad button.x { background: none; color: var(--text-2); }
  .pad button.x:global(.hit) { background: var(--fill-2); color: var(--text); }
  .pad button.l { font: 600 var(--fs-sec)/1 var(--font-text); }
  .pad button.l.off { opacity: 0.25; }
  /* minmax(0): a long name must not widen its column and scroll the sheet sideways */
  .tiles { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); grid-auto-rows: max-content; gap: var(--s-2); align-content: start; }
  .cap { grid-column: 1 / -1; margin: var(--s-1) var(--s-1) 0; font: var(--type-cap); color: var(--text-3); }
  .tile { min-height: 56px; padding: var(--s-2) var(--s-3); border-radius: var(--r-m); background: var(--fill); display: flex; align-items: center; gap: var(--s-2); text-align: left;
    font: 600 var(--fs-sub)/1.2 var(--font-text); color: var(--text); }
  .tile > :global(svg) { flex: none; color: var(--text-2); }
  .tile > span { min-width: 0; }
  /* a long name: two lines at most (names spilled over the next row); a closed door's why in full on two lines too */
  .tile b, .tile.off small { font-weight: inherit; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; overflow: hidden; overflow-wrap: anywhere; hyphens: auto; }
  .tile small { display: block; margin-top: 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font: var(--type-cap); font-weight: 450; color: var(--text-3); }
  /* a door that won't open is grey and struck, an evacuation one with its red mark: it must not invite a tap; no opacity,
     its words are to be read */
  .tile.off { color: var(--text-2); }
  .tile.off small { white-space: normal; }
  .tile.off b { text-decoration: line-through; }
  .tile.evac small, .tile.evac > :global(svg) { color: var(--danger-text); }
  .tile.on { background: var(--fill-2); box-shadow: inset 0 0 0 1.5px var(--text); }
  :global(html.lowfx) .caret { animation: none; }
  @media (prefers-reduced-motion: reduce) { .disp .d.new, .sug button, .disp.shake { animation: none; } }
</style>
