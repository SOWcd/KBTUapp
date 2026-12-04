<script lang="ts" module>
  import { setWorkerUrl, prewarm } from 'maplibre-gl';
  // MapLibre's worker as a file of ours (it looks for one next to itself, which a bundle doesn't have); through the
  // build, so its syntax is lowered for old iOS like the rest
  import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url';
  import { overview as sheet, tilesOf as tilesAt, Z0 as SHEET_Z } from '../../lib/mapgl';
  setWorkerUrl(workerUrl);
  const warmed: HTMLImageElement[] = [];
  /** Ahead of the first tap (lib/map.ts warmMap, in an idle moment after the app starts, so the first tap
   *  opens the map at once): MapLibre's workers started, the floor the map opens on by default decoded as its overview,
   *  its first tiles in the browser's cache. This chunk itself is loaded by whoever calls this */
  export function warm(): void {
    if (warmed.length) return;
    prewarm();
    const at = 2 ** SHEET_Z;
    for (const dark of [false, true]) { // ours opens by default, light or dark by the look (not known here)
      const im = new Image(); im.src = sheet('kbtu', dark, 1); void im.decode().catch(() => {}); warmed.push(im);
      for (const x of [at, at + 1]) for (const y of [at, at + 1]) fetch(tilesAt('kbtu', dark, 1).replace('{z}', String(SHEET_Z + 1)).replace('{x}_{y}', `${x}_${y}`)).catch(() => {});
    }
  }
</script>

<script lang="ts">
  // The campus map (CONTEXT): a floor of the main building full screen, pinch to zoom, drag, a double tap zooms in or
  // out, the floors 0–5 under the thumb. Three versions from a list at the top left: ours (KBTU App's), the main one
  // (Uni-Q's plans, credited under the map) and the old one, our redraw of the 2023 plans (floors 1-5, which nobody
  // updates, so it says so; a switch lays the plan as it was given over it). Opens on a room's floor ("Aud. 305" → 3),
  // rings its number and glides in; a room the plan doesn't number frames its nearest numbers ("somewhere here"), or
  // it says it couldn't find it. MapLibre GL moves and draws it: each plan a pyramid of tiles (lib/mapgl.ts), the room
  // numbers its labels, as many as fit, halls and bigger rooms first. The main plans are black on white: the dark look
  // inverts them (hue kept). The whole screen is the map's (overlay.bare; Telegram's Back and menu stay). The search
  // finds a room by number or a hall by name (roomOf) and glides to it. The sun/moon turns the map only light or dark
  // for this visit; the app keeps its theme. The panel carries the theme as a class (tokens.css).
  import { onMount, tick, untrack } from 'svelte';
  import X from '@lucide/svelte/icons/x';
  import IconButton from '../../ui/IconButton.svelte';
  import { theme, reveal, paintFor, type Theme } from '../../lib/state/theme.svelte';
  import { close, removeOverlay, hideChrome, say, type Overlay } from '../../lib/state/ui.svelte';
  import { count } from '../../lib/stats';
  import { t, i18n, placeOf } from '../../lib/i18n/index.svelte';
  import { haptic, inTelegram } from '../../lib/tg';
  import { campusPoint, roomOf, floorOf, nearRooms, spotOf, placeSpot } from '../../lib/map';
  import { campusPlace } from '../../lib/campusPlace';
  import { FRAMES, HAS, widthAt, overview, labelsOf, labelData, type Ver } from '../../lib/mapgl';
  import type { Map as GLMap, MapMouseEvent, GeoJSONSource } from 'maplibre-gl';
  import { pinData as pinDataOf, styleSync, makeMap } from './mapLayers';
  import 'maplibre-gl/dist/maplibre-gl.css';
  import uniqRooms from '../../assets/map/uniq-rooms.json';
  import { UNITS, toPlan, fromPlan, fromMain, toMain, openVer, ringsOf } from './planUnits';
  import { jelly } from '../../ui/glass';
  import { floorSwipe, railGestures, liftFloor } from './floorSwipe';
  import { camera, MAX, spring } from './mapCamera';
  import { stageGestures } from './mapGestures';
  import MapPad, { placeGroups, exitTiles } from './MapPad.svelte';
  import RouteUI, { type RouteView } from './RouteUI.svelte';
  import MapMarks from './MapMarks.svelte';
  import RoomCard from './RoomCard.svelte';
  import MapTopRow from './MapTopRow.svelte';
  import MapDock from './MapDock.svelte';
  import { floorName, doorNamed, checkFind as checkFindIn, roomTitle } from './mapFind';
  import { flawsOn, sendFlaw, type Flaw } from './myFlaws';
  import { api } from '../../lib/api';
  import { session } from '../../lib/state/session.svelte';
  import { takeMapIris, fadeIn, irisIn, fadeOut, irisOut } from './mapIris';
  import type { RoomWeek } from '../../lib/rooms';
  import { freeTints, roomLine as roomLineOf } from './freeRooms';
  import { nowTs } from '../../lib/time';

  let { overlay, place, exit = false }: { overlay: Overlay; place?: string; exit?: boolean } = $props();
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
  // which map (a list at the top left): ours, the newest and the default (owner, Nov 20), Uni-Q's, the 2023 plan.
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
    if (!rt.graph) { openingRoute = true; await loadGraph(); openingRoute = false; }
    if (overlay.closing) return;
    if (!rt.graph) { say(t('route.noGraph'), 'pleading_face_3d'); return; }
    routing = true;
  }
  async function loadGraph() { if (!rt.graph) rt.graph = await api.mapGraph().catch(() => null); }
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
  let map: GLMap, ready = $state(false);
  const fr = $derived(FRAMES[ver]);
  const AR = $derived(fr.ar); // the plan's height to its width
  let side: HTMLElement | null = null; // the top row (MapTopRow's .side): the plan rests below where it starts
  const { W, H, scale, cam, uvAt, within, follow, head, homeK, middle, out, halt, reset, easeFit, grab, rest, free, fitOf } = camera({
    map: () => map, fr: () => fr, ver: () => ver, panel: () => panel, stage: () => stage, side: () => (side ??= panel.querySelector<HTMLElement>('.side')!), plan: () => plan, first: () => first, fingers: () => fingers(),
  });

  // ---- what MapLibre draws: the floor's tiles, the 2023 plan's original over its redraw when asked, the labels ----
  // (the builders are mapLayers.ts; these read the map's version, frame and look now)
  let orig = $state(false); // the 2023 plan as it was given, over our redraw
  // the room looked for is the first to get its place among the labels: its ring is never round nothing
  const words = () => labelData(fr, orig && ver === 'old' ? [] : labelsOf(ver, cur, look === 'dark', (k) => t(`kmap.${k}` as 'kmap.canteen'), room ?? ''));
  const wordsNow = () => `${ver}|${cur}|${look}|${i18n.lang}|${orig}|${room}`;
  const pinData = () => pinDataOf(fr, [...flawsHere, ...(draft && draft.f === cur && draft.ver === ver ? [draft] : [])]);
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
    busy: () => !!(rt.route || rt.pick), hold: flaw, swiped: () => (lastTap = 0),
  });
  let lastTap = 0, tapAt = { x: 0, y: 0 };
  const onPlan = (u: number, v: number) => u >= 0 && u <= 1 && v >= 0 && v <= 1;
  // a long press in place: "something's wrong here", a line of text, the spot to the admin's list with its floor and
  // the plan's units; a pin at the pressed point while the note is written, a check on it once saved, and my own open
  // ones on the floor as small pins (myFlaws.ts); a tap on one shows its words
  let mine = $state<Flaw[]>([]);
  let draft = $state<{ ver: Ver; f: number; u: number; v: number } | null>(null);
  let okId = $state(0), seen = $state(0), okT = 0;
  const canFlaw = () => !!session.me?.student && session.board; // where the policy's section 12 is in force (BOARD), for everyone it covers
  $effect(() => { if (canFlaw()) api.mapFlawsMine().then((l) => (mine = l), () => {}); });
  // "free now" by the timetable (lib/rooms): fetched as the map opens, nothing of it shows until it comes or if the
  // server has no timetable (404); the rooms the main map numbers, tinted where their number is printed
  let week = $state<Record<string, RoomWeek> | null>(null), freeOn = $state(false), clock = $state(nowTs());
  api.mapRooms().then((r) => (week = r.rooms), () => {});
  const freeHere = $derived(!week || !freeOn || ver !== 'main' ? [] : freeTints(ROOMS[cur], week, clock));
  const roomLine = $derived(roomLineOf(room, week, clock));
  function toggleFree() { haptic.select(); freeOn = !freeOn; clock = nowTs(); if (freeOn) { count('do.rooms'); say(t('map.freeHint'), 'sparkles_3d'); } }
  const flawsHere = $derived(flawsOn(mine, cur, ver));
  function flaw(at: { x: number; y: number }): boolean {
    const [u, v] = uvAt(at.x, at.y);
    if (gone || !onPlan(u, v) || !canFlaw()) return false; // a hold that fired as the map closed
    haptic.soft(); lastTap = 0; seen = 0;
    const [px, py] = toPlan(ver, u, v), f = cur, vr = ver;
    draft = { ver: vr, f, u, v };
    // zoomed in, a spot low on the screen comes up above the sheet the note is written in
    if (!out() && at.y > H() * 0.4) map.panBy([0, at.y - H() * 0.3], { duration: 420 });
    void sendFlaw({ ver: vr, floor: f, u, v, px, py }).then((m) => {
      if (!m || gone) return; // cancelled, failed, or sent as the map closed: nothing of it to mark
      mine = [...mine, m];
      okId = m.id; clearTimeout(okT); okT = window.setTimeout(() => (okId = 0), 1400);
    }).finally(() => (draft = null));
    return true;
  }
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
      if (pin || seen) { if (pin) haptic.tap(); seen = pin && pin !== seen ? pin : 0; }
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
  /** the circle grows from the switch, as the app's does; Telegram's bars follow once it has covered the screen */
  function flip(from: Element) {
    haptic.select();
    const next = look === 'dark' ? 'light' : 'dark';
    reveal(() => (own = next), () => { if (!gone) paintFor(next); }, from);
  }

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
  // the floors next to this one decoded ahead (each one's overview: its coarsest tile), so the new one is there the
  // moment the floor changes. Reuse overlapping neighbours instead of creating and decoding all three again;
  // retain only this floor and its neighbours (at most three 512px sheets).
  const previews = new Map<string, HTMLImageElement>();
  $effect(() => {
    const i = railFloors.indexOf(cur), dark = ver === 'kbtu' && look === 'dark';
    const urls = railFloors.slice(Math.max(0, i - 1), i + 2).map((f) => overview(ver, dark, f));
    for (const url of previews.keys()) if (!urls.includes(url)) previews.delete(url);
    for (const url of urls) if (!previews.has(url)) {
      const im = new Image(); im.src = url; void im.decode().catch(() => {}); previews.set(url, im);
    }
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
      await new Promise((done) => setTimeout(done, Math.max(0, shownAt + 90 - performance.now())));
      await new Promise((done) => requestAnimationFrame(done));
      if (gone || touched !== t0) return; // a finger, a floor or the other version came first
      map.easeTo({ ...to, duration: 800, easing: spring }); // the spring: an easy ease felt too slow at 0.95 s and 0.62 s, too fast at 0.52 s
    });
  }
  // where the room's number stands on this map (Uni-Q's: read off the plan; the drawn ones: their own labels); 251a is
  // another room than 251; ours rings Uni-Q's number where it draws none (ringsOf). A named place is a point of Uni-Q's plan
  const spots = $derived(onRoomFloor ? ringsOf(ver, cur, room!) : ver !== 'old' && at && at.f === cur ? [fromMain(ver, at.u, at.v)] : []);
  // not numbered on the plan: its nearest numbers show roughly where it is (nearRooms)
  const near = $derived(ver === 'old' || !onRoomFloor || spots.length ? [] : nearRooms(ROOMS[cur], room!, FRAMES.main.ar).map(([, [u, v]]) => fromMain(ver, u, v)));
  /** glide to show all of `pts` above the card (mapCamera.ts fitOf) */
  function frame(pts: number[][]) { const f = fitOf(pts); glideTo(f.u, f.v, f.zoom, true); }
  $effect(() => {
    if (!onRoomFloor) return;
    if (spots.length) glideTo(spots[0][0], spots[0][1], 3.2, true); // framed above the room's card
    else if (glided) return;
    else if (near.length) { say(t('map.lookHere', { room: room! }), 'pleading_face_3d'); frame(near); }
    else { glided = true; say(t(ver !== 'old' ? 'map.notFound' : 'map.noRoom', { room: room! }), 'pleading_face_3d'); } // the old plan won't have it either
  });
  // the panel shows at once, or with its glide when it opens on a room (glideTo; a nearly transparent panel still gets painted)
  let appeared = false, shownAt = 0, undoChrome = () => {};
  function appear() {
    if (appeared || gone) return;
    appeared = true; shownAt = performance.now(); undoChrome = hideChrome();
    if (!iris) fadeIn(panel, overlay);
    else ({ under, underEl } = irisIn(iris, panel, stage, overlay, () => gone));
    const run = panel.getAnimations?.();
    if (run) Promise.all(run.map((a) => a.finished)).then(cover, () => {});
  }
  // once the map covers the screen nothing under it is drawn: the tab, and a sheet it was opened from (a room in the
  // timetable or an event's place faded the map in over them, and their pictures, glass and an event's header video
  // stayed composited under it the whole visit). Only what lies under the panel (z-index, then order): the home-screen
  // app's bar above it stays. They show again the moment the map starts closing
  let covered: HTMLElement[] = [];
  function cover() {
    if (gone) return;
    const z = Number(getComputedStyle(panel).zIndex) || 0;
    for (let el = panel.previousElementSibling; el; el = el.previousElementSibling)
      if (el instanceof HTMLElement && !el.style.visibility && (Number(getComputedStyle(el).zIndex) || 0) <= z) { el.style.visibility = 'hidden'; covered.push(el); }
  }
  function uncover() { for (const el of covered) el.style.removeProperty('visibility'); covered = []; }
  let under: Animation | null = null, underEl: HTMLElement | null = null;
  const iris = takeMapIris(); // the button it opened from (mapIris.ts), null: it fades
  untrack(() => { if (iris) overlay.holdBack = true; }); // until a moment into the circle (appear); set before the first frame

  onMount(() => {
    const dark = look === 'dark';
    layers.seed({ ver, cur, dark, wk: wordsNow() });
    map = makeMap({ container: gl, view: middle(), constrain: within, fr, ver, dark, cur, words: words(), pins: pinData() });
    map.getCanvasContainer().append(plan); // over the canvas, inside what MapLibre listens on
    // MapLibre can emit several camera events before a paint. Follow its final camera in that same render frame.
    let followQueued = false;
    const queueFollow = () => { followQueued = true; };
    map.on('move', queueFollow); map.on('resize', queueFollow);
    map.on('render', () => { if (followQueued) { followQueued = false; follow(); } });
    map.on('movestart', () => { first.style.willChange = 'transform'; });
    map.on('moveend', () => { first.style.removeProperty('will-change'); });
    map.on('moveend', (e) => { if ((e as { originalEvent?: Event }).originalEvent) rest(); });
    map.on('click', tap);
    map.once('load', () => { ready = true; });
    // the first frame with the floor's tiles in it, for the QA scripts' "tap to plan" time (the overview is there from frame one)
    const drawn = () => { if (map.areTilesLoaded()) { map.off('render', drawn); performance.mark('map-drawn'); } };
    map.on('render', drawn);
    follow();
    if (at) glideTo(...fromMain(ver, at.u, at.v), 3.2, true);
    appear();
    const ro = new ResizeObserver(() => { clearTimeout(reframeT); reframeT = window.setTimeout(reframe, 200); });
    ro.observe(stage);
    const d = document.documentElement.dataset; d.map = ''; // the toast drops under the floor row there (Toast.svelte)
    if (leaving) void openRoute(); else void loadGraph();
    const clockT = setInterval(() => (clock = nowTs()), 60_000); // "free now" moves on with the hour
    return () => {
      gone = true; cancelHold(); clearTimeout(reframeT); clearTimeout(okT); under?.cancel(); // closed without leave(): the page under unscaled
      clearInterval(clockT); delete d.map; underEl?.style.removeProperty('visibility'); uncover(); ro.disconnect(); clearTimeout(glideT); previews.clear(); layers.stop(); undoChrome(); map.remove(); if (own) paintFor(theme.current); };
  });

  function leave() {
    if (gone) return; gone = true;
    cancelHold(); // a finger still down: no note's sheet opens over the closing map
    uncover();
    if (!appeared) { removeOverlay(overlay.id); return; } // closed before it showed
    const a = iris ? irisOut(iris, panel, stage, under, underEl, () => { undoChrome(); undoChrome = () => {}; }) : fadeOut(panel);
    a.onfinish = () => removeOverlay(overlay.id);
  }
  $effect(() => { if (overlay.closing) leave(); });
</script>

<div class="panel theme-{look}" class:main={ver !== 'kbtu'} class:kbtu={ver === 'kbtu'} bind:this={panel}>
  {#if !inTelegram}<span class="x"><IconButton icon={X} kind="glass" label={t('common.close')} onclick={() => close(overlay.id)} /></span>{/if}
  <div class="stage" bind:this={stage} role="img" aria-label={title} use:gestures>
    <div class="first" bind:this={first}>{#if ghost}{#key ghost}<img class="ghost" bind:this={ghostEl} src={ghost} alt="" draggable="false" />{/key}{/if}{#key `${ver}${cur}`}<img src={overview(ver, look === 'dark', cur)} alt="" draggable="false" />{/key}</div>
    <div class="gl" bind:this={gl}></div>
    <div class="plan" bind:this={plan} style:aspect-ratio="1 / {AR}">
      <!-- what stands on the plan: the room found, the way, the tints, my flaws' marks -->
      <MapMarks rt={shown} {cur} {ver} ar={AR} {routing} {spots} {near} {card} {cardTitle} {freeHere} {flawsHere} {okId} {seen} {draft} />
    </div>
  </div>
  <!-- the top: the maps, the floors, the look; "free now" and the original plan under them -->
  <MapTopRow bind:knob bind:orig free={!!week && ver === 'main'} {freeOn} ontogglefree={toggleFree} onWay={!!rt.route} {ver} vers={VERS} onver={setVer}
    floors={railFloors} {routeFloors} {cur} {kp} {dragging} {swipeable} swiped={railSwiped} onpick={goTo} {look} onflip={flip} />
  <!-- the credit under the map; the bottom row: the way out, the search, the map's own button -->
  <MapDock away={pad || card || routing} busy={openingRoute} note={ver === 'main' ? t('map.noteMain') : ver === 'kbtu' ? t('map.noteKbtu') : t('map.note')}
    onexit={() => { leaving = true; void openRoute(); }} onfind={openPad} onclose={() => close(overlay.id)} />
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
  :global(.map-halo) {
    position: fixed; z-index: 9999; translate: -50% -50%; border-radius: 50%; pointer-events: none;
    /* clear, not heavy (thinner gets lost, 3.5 px is too much); the glow is stepped rings with no blur,
       a blurred shadow repainted the whole growing circle every frame and the opening stuttered */
    box-shadow: 0 0 0 2.5px rgba(255, 255, 255, 0.95), 0 0 0 5px rgba(150, 180, 255, 0.5), 0 0 0 9px rgba(130, 165, 255, 0.24),
      0 0 0 14px rgba(120, 160, 255, 0.1), inset 0 0 0 4px rgba(150, 180, 255, 0.3), inset 0 0 0 9px rgba(130, 165, 255, 0.12);
  }
  /* the glow the map button takes as it catches the closing circle: a soft light, faded in and out (opacity only) */
  :global(.map-glow) { position: fixed; z-index: 9998; translate: -50% -50%; border-radius: 50%; pointer-events: none;
    background: radial-gradient(circle, rgba(170, 195, 255, 0.55), rgba(120, 160, 255, 0.22) 45%, transparent 70%); }
  .panel { position: absolute; inset: 0; z-index: var(--z-sheet); background: var(--bg); overflow: hidden; }
  /* the paper all round: white, or inverted with the plan in the dark look (Uni-Q's and the 2023 plan); ours has its ground */
  .panel.main { background: #fff; }
  .panel.main.theme-dark { background: #0d0d0d; }
  .panel.kbtu { background: #DCE0EA; }
  .panel.kbtu.theme-dark { background: #0A0B10; }
  .x { position: absolute; z-index: 2; left: 12px; top: max(4px, calc(var(--safe-top) + (var(--tg-head) - var(--ctl-m)) / 2)); }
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
  /* on the picture itself: iOS stopped drawing a filter on its parent once the iris animated the panel and the stage
     over it (owner's screenshot, Oct 26: a white plan in the dark look). The tiles are inverted the same in MapLibre */
  .theme-dark.main .first img { filter: invert(0.95) hue-rotate(180deg); }
  /* what stands on the plan (rings, pins, the way): laid over the canvas inside MapLibre's own container, so a finger
     on a pin still moves the map; as wide as the plan is on screen, moved with the camera */
  .plan { position: absolute; left: 0; top: 0; width: 100%; transform-origin: 0 0; pointer-events: none;
    user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; }
</style>
