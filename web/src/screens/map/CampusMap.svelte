<script lang="ts" module>
  import { setWorkerUrl, prewarm } from 'maplibre-gl';
  // MapLibre's worker as a file of ours (it looks for one next to itself, which a bundle doesn't have); through the
  // build, so its syntax is lowered for old iOS like the rest
  import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url';
  import { overview as sheet, tilesOf as tilesAt, Z0 as SHEET_Z } from '../../lib/mapgl';
  setWorkerUrl(workerUrl);
  const warmed: HTMLImageElement[] = [];
  /** the first floor of our map in four tiles, twice as sharp as its overview: each one's place [x, y] and picture */
  const quarters = (dark: boolean) => [[0, 0], [1, 0], [0, 1], [1, 1]].map(([x, y]) =>
    ({ x, y, src: tilesAt('kbtu', dark, 1).replace('{z}', String(SHEET_Z + 1)).replace('{x}_{y}', `${2 ** SHEET_Z + x}_${2 ** SHEET_Z + y}`) }));
  /** Ahead of the first tap (lib/map.ts warmMap, in an idle moment after the app starts, so the first tap
   *  opens the map at once): MapLibre's workers started, the floor the map opens on by default decoded as its overview,
   *  its first tiles in the browser's cache. This chunk itself is loaded by whoever calls this */
  export function warm(): void {
    if (warmed.length) return;
    prewarm();
    for (const dark of [false, true]) { // ours opens by default, light or dark by the look (not known here)
      const im = new Image(); im.src = sheet('kbtu', dark, 1); void im.decode().catch(() => {}); warmed.push(im);
      for (const q of quarters(dark)) fetch(q.src).catch(() => {});
    }
  }
</script>

<script lang="ts">
  // The campus map (CONTEXT): a floor of the main building full screen, pinch to zoom, drag, a double tap zooms in or
  // out. The screen: the floors at the top, one "more" button at the top right (the map's look, its versions, "free
  // now", the 2023 plan as given), the search under the thumb, and nothing else; Back is the app's one. Three versions: ours (KBTU App's), the main one
  // (Uni-Q's plans, credited under the map) and the old one, our redraw of the 2023 plans (floors 1-5, which nobody
  // updates, so it says so; a switch lays the plan as it was given over it). Opens on a room's floor ("Aud. 305" → 3),
  // rings its number and glides in; a room the plan doesn't number frames its nearest numbers ("somewhere here"), or
  // it says it couldn't find it. MapLibre GL moves and draws it: each plan a pyramid of tiles (lib/mapgl.ts), the room
  // numbers its labels, as many as fit, halls and bigger rooms first. The main plans are black on white: the dark look
  // inverts them (hue kept). The whole screen is the map's (overlay.bare; Telegram's Back and menu stay). The search
  // finds a room by number or a hall by name (roomOf) and glides to it. The menu's first row turns the map only light or dark
  // for this visit; the app keeps its theme. The panel carries the theme as a class (tokens.css).
  import { onMount, tick, untrack } from 'svelte';
  import { theme, reveal, paintFor, type Theme } from '../../lib/state/theme.svelte';
  import { say, ui, type Overlay } from '../../lib/state/ui.svelte';
  import { menu } from '../../ui/menu';
  import Ellipsis from '@lucide/svelte/icons/ellipsis';
  import Sun from '@lucide/svelte/icons/sun';
  import Moon from '@lucide/svelte/icons/moon';
  import { count } from '../../lib/stats';
  import { t, i18n, placeOf } from '../../lib/i18n/index.svelte';
  import { haptic } from '../../lib/tg';
  import { campusPoint, roomOf, floorOf, nearRooms, spotOf, placeSpot } from '../../lib/map';
  import { campusPlace } from '../../lib/campusPlace';
  import { FRAMES, HAS, NUM_TIER, widthAt, overview, labelsOf, labelData, shutOf, areasOf, inArea, type Ver } from '../../lib/mapgl';
  import type { Map as GLMap, MapMouseEvent, GeoJSONSource } from 'maplibre-gl';
  import { pinData as pinDataOf, foundData, foundInk, styleSync, makeMap, wireMap } from './mapLayers';
  import 'maplibre-gl/dist/maplibre-gl.css';
  import uniqRooms from '../../assets/map/uniq-rooms.json';
  import { UNITS, toPlan, fromPlan, fromMain, toMain, openVer, ringsOf } from './planUnits';
  import { jelly } from '../../ui/glass';
  import { floorSwipe, railGestures, liftFloor, decodeAhead } from './floorSwipe';
  import { camera, MAX, spring } from './mapCamera';
  import { stageGestures } from './mapGestures';
  import MapPad, { placeGroups, exitTiles } from './MapPad.svelte';
  import RouteUI, { type RouteView } from './RouteUI.svelte';
  import MapMarks from './MapMarks.svelte';
  import RoomCard from './RoomCard.svelte';
  import MapTopRow from './MapTopRow.svelte';
  import MapDock from './MapDock.svelte';
  import { floorName, doorNamed, checkFind as checkFindIn, roomTitle } from './mapFind';
  import { mapFlaws } from './myFlaws.svelte';
  import { api } from '../../lib/api';
  import { mapDoor } from './mapDoor';
  import type { RoomWeek } from '../../lib/rooms';
  import { freeTints, roomLine as roomLineOf } from './freeRooms';
  import { nowTs } from '../../lib/time';

  let { overlay, place, exit = false, freeNow = false }: { overlay: Overlay; place?: string; exit?: boolean; freeNow?: boolean } = $props(); // freeNow: opened on "free rooms now"
  const ROOMS = uniqRooms as unknown as Record<string, number[][]>[]; // by floor: room → where its number is printed
  const campus = untrack(() => campusPlace(place));
  const opening = campus && campusPoint(campus, ROOMS);
  const named = untrack(() => (place ? placeSpot(place) : null)); // a place by its name: the library is 158, the canteen a point
  let room = $state(untrack(() => opening ? opening.room || null : roomOf(place) ?? named?.room ?? null));
  let cur = $state(untrack(() => opening?.f ?? floorOf(place) ?? floorOf(room) ?? named?.f ?? 1)); // the floor it opens on; the switcher takes over from there
  const roomFloor = $derived(floorOf(room)); // 0: the basement's 1-99
  const onRoomFloor = $derived(!!room && cur === roomFloor);
  const title = $derived(cur === 0 ? t('map.basement') : t('map.title', { n: cur }));
  let own = $state<Theme | null>(null); // the map's theme while it is open; null: the app's
  const look = $derived(own ?? theme.current);
  // which map (the menu): ours, the newest and the default (owner, Nov 20), Uni-Q's, the 2023 plan.
  // Opened on a room or a place too (owner, Nov 28): Uni-Q's points (rooms, places, the way) are brought over to it
  // (planUnits.ts); only the basement, which ours doesn't draw, opens Uni-Q's
  const VERS: Ver[] = ['kbtu', 'main', 'old'];
  let ver = $state<Ver>(untrack(() => openVer(cur)));
  let routing = $state(false), openingRoute = $state(false);
  let rt = $state<RouteView>({ graph: null, route: null, step: 0 });
  /** a point of Uni-Q's plan as it stands on the map on screen */
  const onMap = <T extends { u: number; v: number }>(p: T): T => { const [u, v] = fromMain(ver, p.u, p.v); return { ...p, u, v }; };
  // the way and a route's picked end, drawn on the map on screen (the route itself is Uni-Q's graph); each brought over
  // only when it changes (the picked end's ring drops in again whenever its point is a new one)
  const pickAt = $derived(rt.pick?.at ? onMap(rt.pick.at) : null);
  const legs = $derived(rt.route?.legs.map((l) => ({ ...l, pts: l.pts.map(onMap) })));
  const mappedRoute = $derived(rt.route && { ...rt.route, legs: legs! });
  const shown = $derived<RouteView>(ver === 'main' ? rt : {
    ...rt, pick: rt.pick && { ...rt.pick, at: pickAt }, route: mappedRoute,
  });
  let routeUI = $state<ReturnType<typeof RouteUI>>();
  let leaving = $state(untrack(() => exit)); // opened by the "help me get out" link: everyone gets that one
  async function openRoute() {
    if (openingRoute || routing) return;
    haptic.tap();
    if (ver === 'old') setVer('kbtu');
    if (graphOf !== graphFor()) { openingRoute = true; await loadGraph(); openingRoute = false; }
    if (overlay.closing) return;
    if (!rt.graph) { say(t('route.noGraph'), 'pleading_face_3d'); return; }
    routing = true;
  }
  // the graph of the map on screen: Uni-Q's on Uni-Q's, ours on ours and the 2023 plan's; kept while a route is shown
  let graphOf: 'main' | 'kbtu' | null = null;
  const graphFor = () => (ver === 'main' ? 'main' : 'kbtu');
  async function loadGraph() {
    const m = graphFor();
    if (graphOf === m || rt.route) return;
    rt.graph = await api.mapGraph(m).catch(() => null);
    graphOf = rt.graph ? m : null;
  }
  /** show a step: its floor, framed */
  async function go(f: number, pts: { u: number; v: number }[]) {
    if (!HAS[ver].includes(f)) setVer('main'); // a step in the basement
    toFloor(f);
    framed = pts.map((p) => [p.u, p.v]);
    await tick(); // the step's card, not the tall one it replaces (the first step was framed far off)
    reframe();
  }
  // the step on screen: framed again whenever the stage changes size (the keyboard going away after "Lead me out" grows
  // it: else the way sits small at the top) until a finger moves the map
  let framed: number[][] | null = null, reframeT = 0; // Uni-Q's points
  function reframe() { if (!framed || !(rt.route || rt.pick)) return; unglide(); frame(framed.map(([u, v]) => fromMain(ver, u, v))); }
  const routeFloors = $derived(new Set(rt.route?.legs.map((l) => l.f) ?? []));
  let panel: HTMLDivElement, stage: HTMLDivElement, gl: HTMLDivElement, first: HTMLDivElement, plan: HTMLDivElement;
  let gone = false;

  // the camera (mapCamera.ts): MapLibre's, the plan's scale 1 when it is as wide as the stage
  let map: GLMap /* none until start() */, ready = $state(false);
  const fr = $derived(FRAMES[ver]);
  const AR = $derived(fr.ar); // the plan's height to its width
  let side: HTMLElement | null = null; // the top row (MapTopRow's .side): the plan rests below where it starts
  const { W, H, scale, cam, uvAt, within, follow, followHome, head, homeK, middle, out, halt, reset, easeFit, grab, rest, free, fitOf } = camera({
    map: () => map, fr: () => fr, ver: () => ver, panel: () => panel, stage: () => stage, side: () => (side ??= panel.querySelector<HTMLElement>('.side')!), plan: () => plan, first: () => first, fingers: () => fingers(),
  });

  // ---- what MapLibre draws: the floor's tiles, the 2023 plan's original over its redraw when asked, the labels ----
  // (the builders are mapLayers.ts; these read the map's version, frame and look now)
  let orig = $state(false); // the 2023 plan as it was given, over our redraw
  // the room looked for is the first to get its place among the labels: its ring is never round nothing. While its
  // flag names it (the card is up), the plan's own smaller words under the ring (hush) step aside: one name, not two (owner, Dec 5)
  const words = () => labelData(fr, (orig && ver === 'old' ? [] : labelsOf(ver, cur, look === 'dark', (k) => t(`kmap.${k}` as 'kmap.canteen'), room ?? ''))
    .filter((l) => !hush || Math.hypot(l.u - hush[0], (l.v - hush[1]) * AR) > 0.035)
    // a lit room's own number or name is its flag: bright on the light, a name's weight, first to its place
    .map((l) => (shine.some((a) => inArea(a, l.u, l.v)) ? { ...l, color: foundInk(look === 'dark'), rank: -1, tier: l.tier >= NUM_TIER ? 0 : l.tier } : l)), orig ? [] : shutOf(ver, cur, look === 'dark'));
  const wordsNow = () => `${ver}|${cur}|${look}|${i18n.lang}|${orig}|${room}|${hush}|${shine.length}`;
  // the found room's floor, lit (mapLayers.ts foundData); the accent is the brand's
  const litData = () => foundData(fr, shine, look === 'dark', getComputedStyle(panel).getPropertyValue('--accent').trim() || '#3B6BFF');
  $effect(() => { const d = litData(); if (ready) untrack(() => (map.getSource('found') as GeoJSONSource).setData(d)); });
  const pinData = () => pinDataOf(fr, [...flaws.here, ...(flaws.draft && flaws.draft.f === cur && flaws.draft.ver === ver ? [flaws.draft] : [])]);
  $effect(() => { const d = pinData(); if (ready) untrack(() => (map.getSource('pins') as GeoJSONSource).setData(d)); });
  // the map is given what changed since it was last given it (mapLayers.ts styleSync)
  const layers = styleSync(() => map, () => gone);
  $effect(() => {
    if (!ready) return;
    const want = { ver, cur, dark: look === 'dark', fr, wk: wordsNow(), sc: ver === 'old' && orig ? cur : 0, words };
    untrack(() => { layers.sync(want); follow(); });
  });
  // ---- fingers: MapLibre's, and ours on top (mapGestures.ts): a hold, the floor swipe zoomed out; taps: tap below ----
  const { listen: gestures, fingers, takeHeld, cancel: cancelHold } = stageGestures({
    stage: () => stage, map: () => map, swipe: () => swipe, out,
    touch: (primary) => { clearTimeout(glideT); touched++; framed = null; grab(primary); }, // a finger first: the glide gives way
    busy: () => !!(rt.route || rt.pick), hold: (at) => flaws.hold(at), swiped: () => (lastTap = 0),
  });
  let lastTap = 0, tapAt = { x: 0, y: 0 };
  const onPlan = (u: number, v: number) => u >= 0 && u <= 1 && v >= 0 && v <= 1;
  // a long press in place: "something's wrong here", a line of text, the spot to the admin's list (myFlaws.svelte.ts)
  const flaws = mapFlaws({ ver: () => ver, cur: () => cur, uvAt, gone: () => gone, held: () => (lastTap = 0),
    lift: (at) => { if (!out() && at.y > H() * 0.4) map.panBy([0, at.y - H() * 0.3], { duration: 420 }); } });
  // "free now" by the timetable (lib/rooms): fetched as the map opens, nothing of it shows until it comes or if the
  // server has no timetable (404); the rooms the main map numbers, tinted where their number is printed
  let week = $state<Record<string, RoomWeek> | null>(null), freeOn = $state(untrack(() => freeNow)), clock = $state(nowTs());
  api.mapRooms().then((r) => (week = r.rooms), () => {});
  const freeHere = $derived(!week || !freeOn || ver !== 'main' ? [] : freeTints(ROOMS[cur], week, clock));
  const roomLine = $derived(roomLineOf(room, week, clock));
  function toggleFree() { freeOn = !freeOn; clock = nowTs(); if (freeOn) { count('do.rooms'); say(t('map.freeHint'), 'sparkles_3d'); } }
  /** a tap (MapLibre's click: a finger that didn't move): my own pin shows what I wrote there, a tinted room opens its
   *  card, a second tap within 300 ms of the first and near it zooms in, or back out to the whole floor */
  function tap(e: MapMouseEvent) {
    if (takeHeld()) return; // the let-go of a hold
    const el = e.originalEvent.target as Element, p = e.point, now = performance.now();
    if (rt.pick) { // a route's end being picked on the map: what is under the finger (a finger's reach, 24 px at this zoom); a second tap still zooms
      const [u, v] = uvAt(p.x, p.y);
      if (onPlan(u, v)) routeUI?.mapTap(cur, ...toMain(ver, u, v), (24 / widthAt(fr, map.getZoom())) * UNITS[ver] / UNITS.main);
    } else {
      const pin = Number(el.closest<HTMLElement>('[data-flaw]')?.dataset.flaw ?? 0), tinted = el.closest<HTMLElement>('[data-room]')?.dataset.room ?? '';
      if (pin || flaws.seen) { if (pin) haptic.tap(); flaws.seen = pin && pin !== flaws.seen ? pin : 0; }
      if (pin) return;
      // a tap on a tinted room: its card, with when it is free (no glide: it is on screen already)
      if (tinted) { haptic.tap(); at = null; room = tinted; glided = true; lastTap = 0; return; }
    }
    if (lastTap && now - lastTap < 300 && Math.hypot(p.x - tapAt.x, p.y - tapAt.y) < 40) {
      haptic.tap(); lastTap = 0;
      if (scale() > 1.5) fit();
      else map.easeTo({ zoom: map.getZoom() + Math.log2(2.5), around: map.unproject(p), duration: 380, easing: spring });
    } else { lastTap = now; tapAt = p; }
  }
  /** the circle grows from the button, as the app's does; Telegram's bars follow once it has covered the screen */
  function flip(from: Element) {
    const next = look === 'dark' ? 'light' : 'dark';
    reveal(() => (own = next), () => { if (!gone) paintFor(next); }, from);
  }

  // the one button at the top right: the map's look, then which map, then what that map can lay over itself ("free
  // now" on Uni-Q's, whose room numbers take the tint; the 2023 plan as it was given, over our redraw). On the way
  // only the look: the route keeps its map
  function more(e: MouseEvent) {
    const from = e.currentTarget as Element, onWay = !!rt.route;
    menu(from, [
      { label: t('map.theme'), icon: look === 'dark' ? Moon : Sun, instant: true, onselect: () => flip(from) },
      ...(onWay ? [] : VERS.map((v, i) => ({ label: t(`map.ver.${v}` as 'map.ver.main'), checked: ver === v, line: !i, onselect: () => setVer(v) }))),
      ...(week && ver === 'main' && !onWay ? [{ label: t('map.freeNow'), checked: freeOn, line: true, onselect: toggleFree }] : []),
      ...(ver === 'old' ? [{ label: t('map.orig'), checked: orig, line: true, onselect: () => { orig = !orig; } }] : []),
    ], 'end');
  }
  // the web app's top-right pill is that button (ui/StandaloneBar); inside Telegram on a phone the map draws its own (MapTopRow)
  $effect(() => { overlay.action = ui.pills ? { icon: Ellipsis, label: t('common.more'), run: more } : undefined; });

  // ---- floors: a tap on the rail, a drag along it, or a sideways swipe on the map while it's zoomed out. The floors
  // share one frame, so another floor keeps the view and only the tiles change; the knob springs over with the jelly
  // squash, follows the finger while it drags (on the map: a page turn, to the left goes a floor up), and the floor
  // changes on the let-go.
  let knob = $state<HTMLSpanElement>();
  let kp = $state(0), dragging = $state(false);
  const idxOf = (n: number) => railFloors.indexOf(n);
  // the knob goes wherever the floor comes from (a tap, a search, a route step, the old plan's narrower rail)
  $effect(() => { const i = idxOf(cur); if (!untrack(() => dragging)) { kp = i; jelly(untrack(() => knob)); } });
  // the change itself: a lift's depth, the floor left sinking away or rising (floorSwipe.ts liftFloor)
  let ghost = $state<string | null>(null), ghostEl = $state<HTMLImageElement>();
  async function goTo(n: number) {
    if (n === cur) return;
    haptic.select(); halt();
    const up = Math.sign(idxOf(n) - idxOf(cur));
    ghost = overview(ver, look === 'dark', cur); // the floor being left, as its overview
    if (!HAS[ver].includes(n)) setVer('main'); // the route card's basement
    cur = n; touched++;
    await tick();
    if (!ghostEl) return;
    const src = ghost;
    liftFloor(first, ghostEl, map.getCanvas(), up, W() / 2, H() / 2, () => { if (ghost === src) ghost = null; });
  }
  // the floors next to this one decoded ahead, so the new one is there the moment the floor changes (floorSwipe.ts)
  const previews = new Map<string, HTMLImageElement>();
  $effect(() => {
    const i = railFloors.indexOf(cur), dark = ver === 'kbtu' && look === 'dark';
    decodeAhead(previews, railFloors.slice(Math.max(0, i - 1), i + 2).map((f) => overview(ver, dark, f)));
  });
  // the gestures themselves: floorSwipe.ts (the rail's listeners too: railGestures)
  const swipe = floorSwipe({
    floors: () => railFloors, cur: () => cur, knobWidth: () => knob?.offsetWidth || 42, stageWidth: W,
    setKp: (p) => (kp = p), setDragging: (on) => (dragging = on), goTo: (n) => void goTo(n), settle: () => jelly(knob),
  });
  const { swipeable, swiped: railSwiped } = railGestures(swipe, () => !!rt.route);
  /** another map: the same part of the building stays on screen at the same size (it zoomed out) */
  function setVer(v: Ver) {
    if (v === ver) return;
    haptic.select(); halt();
    const zoomed = !out(), P = toPlan(ver, ...uvAt(W() / 2, H() / 2)), k = scale() * UNITS[v] / UNITS[ver];
    ver = v; orig = false; if (!HAS[v].includes(cur)) cur = 1; unglide(); touched++;
    if (!zoomed) { reset(); return; }
    const [u, w] = fromPlan(v, ...P);
    map.jumpTo(cam(Math.min(MAX, Math.max(homeK(), k)), u, w));
  }

  // the room: its number ringed wherever the plan has it, and once, a beat after the floor shows, a glide in to it
  let glided = false, glideT = 0, touched = 0;
  function unglide() { glided = false; clearTimeout(glideT); }
  /** straight to floor `f` (a step, a find): no lift */
  function toFloor(f: number) { if (f !== cur) { halt(); cur = f; touched++; } }
  // the search: every input is our keypad (MapPad), no system keyboard
  let pad = $state(false);
  // a found place without a number (canteen, Independence Hall); the schedule can open the map on one
  let at = $state<{ f: number; u: number; v: number; label: string } | null>(untrack(() => {
    if (opening && !room && place) return { f: opening.f, u: opening.u, v: opening.v, label: place };
    const sp = room ? null : named;
    return sp?.f != null ? { f: sp.f, u: sp.u!, v: sp.v!, label: t(`route.spot.${sp.k}` as 'route.spot.canteen') } : null;
  }));
  function openPad() { haptic.tap(); pad = true; void loadGraph(); }
  const checkFind = (text: string) => checkFindIn(text, rt.graph, ROOMS);
  /** the keypad's answer: to its floor, ringed, glided to (the room's own effect below), the card under it */
  function found(text: string) {
    haptic.tap(); pad = false; clearTimeout(glideT);
    const dn = doorNamed(rt.graph, text), sp = dn ? { f: dn.f, u: dn.u, v: dn.v } : spotOf(text);
    if (sp && sp.f != null) {
      room = null; at = { f: sp.f, u: sp.u!, v: sp.v!, label: text }; glided = false;
      if (ver === 'old' || !HAS[ver].includes(sp.f)) { ver = openVer(sp.f); reset(); }
      toFloor(sp.f);
      glideTo(...fromMain(ver, sp.u!, sp.v!), 3.2, true);
      return;
    }
    const r = roomOf(text) ?? spotOf(text)?.room ?? null; // a named room: Uni-Q's library is 158
    if (!r) return;
    at = null; glided = r === room; // the same room again: stay
    room = r;
    const f = floorOf(r)!;
    if (!HAS[ver].includes(f)) { ver = 'main'; reset(); } // the basement is on Uni-Q's only
    toFloor(f);
  }
  const dest = $derived(room ?? (at ? placeOf(at.label) : null));
  const cardTitle = $derived(at ? dest ?? '' : room ? roomTitle(room) : '');
  const card = $derived(!pad && !routing && !!dest);
  function clearFound() { haptic.tap(); room = null; at = null; unglide(); fit(); }
  /** the whole floor again, gliding */
  function fit() { halt(); framed = null; easeFit(middle(), 420); }
  const railFloors = $derived(HAS[ver]);
  /** the glide, to a point of the plan as fractions of its width and height, at least at `zoom` */
  function glideTo(u: number, v: number, zoom = 3.2, fit = false) {
    if (glided) return; glided = true;
    glideT = window.setTimeout(async () => { // after onMount: the stage has its size
      if (gone) return;
      const ns = fit ? zoom : Math.max(scale(), zoom), { top, bottom } = fit ? free() : { top: head(), bottom: 0 };
      const to = cam(ns, u, v, W() / 2, (top + H() - bottom) / 2);
      // just opened: the whole floor for a blink (so one sees where it came from; less than a tenth of
      // a second, no waiting for tiles); the landing's tiles come while it moves, over the coarser ones
      const t0 = ++touched;
      await new Promise((done) => setTimeout(done, Math.max(0, door.shownAt() + 90 - performance.now())));
      await new Promise((done) => requestAnimationFrame(done));
      if (gone || touched !== t0) return; // a finger, a floor or the other version came first
      map.easeTo({ ...to, duration: 800, easing: spring }); // the spring: an easy ease felt too slow at 0.95 s and 0.62 s, too fast at 0.52 s
    });
  }
  // where the room's number stands on this map (Uni-Q's: read off the plan; the drawn ones: their own labels); 251a is
  // another room than 251; ours rings Uni-Q's number where it draws none (ringsOf). A named place is a point of Uni-Q's plan
  const spots = $derived(onRoomFloor ? ringsOf(ver, cur, room!) : ver !== 'old' && at && at.f === cur ? [fromMain(ver, at.u, at.v)] : []);
  // on our map the room's whole floor is lit instead (every hall of a place with several: the three libraries), and
  // its own number or name on the plan is its flag: no ring, nothing in the DOM. Not while a way is being picked or shown
  const lit = $derived(onRoomFloor ? areasOf(ver, cur, room!) : []);
  const shine = $derived(routing ? [] : lit);
  // the found place's ring while its flag names it: the plan's words step aside there (words above)
  const hush = $derived(card && spots.length && !lit.length ? spots[0] : null);
  // not numbered on the plan: its nearest numbers show roughly where it is (nearRooms)
  const near = $derived(ver === 'old' || !onRoomFloor || spots.length || lit.length ? [] : nearRooms(ROOMS[cur], room!, FRAMES.main.ar).map(([, [u, v]]) => fromMain(ver, u, v)));
  /** glide to show all of `pts` above the card (mapCamera.ts fitOf) */
  function frame(pts: number[][]) { const f = fitOf(pts); glideTo(f.u, f.v, f.zoom, true); }
  $effect(() => {
    if (!onRoomFloor) return;
    if (lit.length) frame(lit.flatMap((l) => l.flatMap((u, i) => (i % 2 ? [] : [[u, l[i + 1]]])))); // the lit floor whole, every hall of it
    else if (spots.length) glideTo(spots[0][0], spots[0][1], 3.2, true); // framed above the room's card
    else if (glided) return;
    else if (near.length) { say(t('map.lookHere', { room: room! }), 'pleading_face_3d'); frame(near); }
    else { glided = true; say(t(ver !== 'old' ? 'map.notFound' : 'map.noRoom', { room: room! }), 'pleading_face_3d'); } // the old plan won't have it either
  });
  // the panel's coming and going: out of the button it opened from (mapDoor.ts)
  const door = untrack(() => mapDoor({ panel: () => panel, overlay, gone: () => gone }));

  // MapLibre starts once the map has come in: its start (a WebGL context, shaders, glyphs, tiles) inside the opening
  // dropped its frames on a slow phone. Till then the floor's overview stands in the same place. A finger or a key starts it
  // sooner, before any handler here asks for `map`; opened on a place or the way out, which move the camera, at once
  const plain = untrack(() => !place && !exit);
  let sharp = $state(plain); // ...and over it the same floor sharper (quarters), until MapLibre has drawn its own
  function start() {
    if (map) return;
    const dark = look === 'dark';
    layers.seed({ ver, cur, dark, wk: wordsNow() });
    map = makeMap({ container: gl, view: middle(), constrain: within, fr, ver, dark, cur, words: words(), pins: pinData(), found: litData() });
    map.getCanvasContainer().append(plan); // over the canvas, inside what MapLibre listens on
    wireMap(map, { first, follow, rest, tap, ready: () => (ready = true) });
    map.once('idle', () => (sharp = false));
    follow();
  }

  onMount(() => {
    if (plain) followHome(); else start();
    for (const k of ['pointerdown', 'pointerup', 'pointercancel', 'click', 'keydown']) panel.addEventListener(k, start, { capture: true, passive: true });
    if (at) glideTo(...fromMain(ver, at.u, at.v), 3.2, true);
    door.appear(() => { if (!gone) start(); });
    const ro = new ResizeObserver(() => { clearTimeout(reframeT); reframeT = window.setTimeout(reframe, 200); });
    ro.observe(stage);
    const d = document.documentElement.dataset; d.map = ''; // the toast drops under the floor row there (Toast.svelte)
    if (leaving) void openRoute(); else void loadGraph();
    const clockT = setInterval(() => (clock = nowTs()), 60_000); // "free now" moves on with the hour
    return () => {
      gone = true; cancelHold(); clearTimeout(reframeT); flaws.stop(); door.stop(); // closed without leave(): the page under unscaled
      clearInterval(clockT); delete d.map; ro.disconnect(); clearTimeout(glideT); previews.clear(); layers.stop(); map?.remove(); if (own) paintFor(theme.current); };
  });

  function leave() {
    if (gone) return; gone = true;
    cancelHold(); // a finger still down: no note's sheet opens over the closing map
    door.leave();
  }
  $effect(() => { if (overlay.closing) leave(); });
</script>

<div class="panel theme-{look}" class:main={ver !== 'kbtu'} class:kbtu={ver === 'kbtu'} bind:this={panel}>
  <div class="stage" bind:this={stage} role="img" aria-label={title} use:gestures>
    <div class="first" bind:this={first}>{#if ghost}{#key ghost}<img class="ghost" bind:this={ghostEl} src={ghost} alt="" draggable="false" />{/key}{/if}{#key `${ver}${cur}`}<img src={overview(ver, look === 'dark', cur)} alt="" draggable="false" />{/key}{#if sharp && cur === 1 && ver === 'kbtu'}{#each quarters(look === 'dark') as q (q.src)}<img class="q" style:left="{q.x * 50}%" style:top="{q.y * 50}%" src={q.src} alt="" draggable="false" />{/each}{/if}</div>
    <div class="gl" bind:this={gl}></div>
    <div class="plan" bind:this={plan} style:aspect-ratio="1 / {AR}">
      <!-- what stands on the plan: the room found, the way, the tints, my flaws' marks -->
      <MapMarks rt={shown} {cur} {ver} ar={AR} {routing} spots={lit.length ? [] : spots} {near} {card} {cardTitle} {freeHere} flawsHere={flaws.here} okId={flaws.okId} seen={flaws.seen} draft={flaws.draft} />
    </div>
  </div>
  <!-- the top: the floors, and the "more" button where the web app's pill doesn't carry it -->
  <MapTopRow bind:knob onWay={!!rt.route} floors={railFloors} {routeFloors} {cur} {kp} {dragging} {swipeable} swiped={railSwiped} onpick={goTo} onmore={ui.pills ? undefined : more} />
  <!-- the credit under the map, and the search with the way out at its end -->
  <MapDock away={pad || card || routing} busy={openingRoute} note={ver === 'main' ? t('map.noteMain') : ver === 'kbtu' ? t('map.noteKbtu') : t('map.note')}
    onexit={() => { leaving = true; void openRoute(); }} onfind={openPad} />
  {#if card}
    <RoomCard title={cardTitle} floor={floorName(at ? at.f : (roomFloor ?? 0))} line={roomLine} busy={openingRoute}
      onfind={openPad} onclose={clearFound} onroute={() => { leaving = false; void openRoute(); }} />
  {/if}
  {#if pad}<MapPad title={t('pad.findTitle')} go={t('pad.find')} point="b" placeTab={t('pad.entranceOrPlace')} groups={[{ title: t('pad.entrances'), tiles: exitTiles(rt.graph) }, ...placeGroups()]} check={checkFind} onsubmit={found} onclose={() => (pad = false)} />{/if}
  {#if routing}
    <RouteUI bind:this={routeUI} {rt} {cur} pick={goTo} ar={FRAMES.main.ar} rooms={ROOMS} to={dest} {go} out={leaving} onclose={() => { routing = false; leaving = false; rt.route = null; }} />
  {/if}
</div>

<style>
  .panel { position: absolute; inset: 0; z-index: var(--z-sheet); background: var(--bg); overflow: hidden; }
  /* the paper all round: white, or inverted with the plan in the dark look (Uni-Q's and the 2023 plan); ours has its ground */
  .panel.main { background: #fff; }
  .panel.main.theme-dark { background: #0d0d0d; }
  .panel.kbtu { background: #DCE0EA; }
  .panel.kbtu.theme-dark { background: #0A0B10; }
  /* a route's or a search's point, wherever it is named (the cards, the keypad, the ways): A green, B blue */
  .panel :global(.pt) { flex: none; width: 26px; height: 26px; border-radius: 50%; display: grid; place-items: center; background: var(--accent); color: var(--on-accent);
    font: 700 var(--fs-sub)/1 var(--font-display); }
  .panel :global(.pt.a) { background: var(--success); }
  .stage { position: absolute; inset: 0; overflow: hidden; touch-action: none; }
  /* MapLibre's canvas, clear where it has drawn nothing yet: the floor's overview shows through from under it */
  .gl { position: absolute; inset: 0; }
  .gl :global(canvas) { touch-action: none; outline: none; }
  /* the floor's whole sheet in one small picture, there from the first frame and under the tiles ever after; it
     follows the camera by a transform alone */
  .first { position: absolute; left: 0; top: 0; width: 512px; height: 512px; transform-origin: 0 0; pointer-events: none; }
  .first img { position: absolute; inset: 0; width: 100%; height: 100%; display: block; -webkit-user-drag: none; }
  .first .q { width: 50%; height: 50%; }
  /* on the picture itself: iOS stopped drawing a filter on its parent once the panel was animated over it
     (a white plan in the dark look). The tiles are inverted the same in MapLibre */
  .theme-dark.main .first img { filter: invert(0.95) hue-rotate(180deg); }
  /* what stands on the plan (rings, pins, the way): laid over the canvas inside MapLibre's own container, so a finger
     on a pin still moves the map; as wide as the plan is on screen, moved with the camera */
  .plan { position: absolute; left: 0; top: 0; width: 100%; transform-origin: 0 0; pointer-events: none;
    user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; }
</style>
