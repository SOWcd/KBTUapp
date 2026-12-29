<script lang="ts" module>
  export { warm } from './mapFloors.svelte';
</script>
<script lang="ts">
  // The campus map (CONTEXT): a floor of the main building full screen, pinch to zoom, drag, a double tap zooms in or
  // out. The screen: the floors at the top, one "more" button at the top right (the map's look, "free
  // now", the map's versions), a small search under the thumb (the way out is in it), and nothing else; Back is the app's one.
  // Three maps, one choice of three in the menu, any to any (switchTo): ours (KBTU App's, the default), Uni-Q's plans
  // (credited under the map) and our redraw of the 2023
  // plans (floors 1-5, which nobody updates, so it says so); the one picked is kept on this device for the next visit
  // (owner, Dec 17). A route opens on ours unless the person picked another for routes in the menu while on one: that
  // choice is kept apart (owner, Dec 1: the person chooses which map draws the way). Opens on a room's floor ("Aud. 305" → 3),
  // rings its number and glides in; a room the plan doesn't number frames its nearest numbers ("somewhere here"), or
  // it says it couldn't find it. MapLibre GL moves and draws it: each floor a pyramid of tiles (lib/mapgl.ts), the room
  // numbers its labels, as many as fit, halls and bigger rooms first. Uni-Q's and the 2023 plans are black on white: the
  // dark look inverts them (hue kept), and a tint over them (.tint) turns their paper into our map's ground.
  // The whole screen is the map's (overlay.bare; Telegram's Back and menu stay). The search
  // finds a room by number or a hall by name (roomOf) and glides to it. The menu's first tile turns the map only light or dark
  // for this visit; the app keeps its theme. The panel carries the theme as a class (tokens.css), and the overlay names
  // it (overlay.theme), so the web app's pills over the map and the menu turn in the same frame as the map.
  import { onMount, tick, untrack } from 'svelte';
  import { theme, reveal, paintFor, type Theme } from '../../lib/state/theme.svelte';
  import { say, ui, type Overlay } from '../../lib/state/ui.svelte';
  import type { MapOrigin } from '../../lib/state/sheets';
  import { menuAction } from '../../ui/menu';
  import Sun from '@lucide/svelte/icons/sun';
  import Moon from '@lucide/svelte/icons/moon';
  import Armchair from '@lucide/svelte/icons/armchair';
  import MapIcon from '@lucide/svelte/icons/map';
  import Layers from '@lucide/svelte/icons/layers';
  import History from '@lucide/svelte/icons/history';
  import { t, i18n, placeOf } from '../../lib/i18n/index.svelte';
  import { haptic } from '../../lib/tg';
  import { campusPoint, roomOf, floorOf, nearRooms, spotOf, placeSpot, wordKey } from '../../lib/map';
  import { campusPlace } from '../../lib/campusPlace';
  import { FRAMES, HAS, VERS, NUM_TIER, widthAt, overview, labelsOf, labelData, shutOf, areasOf, inArea, type Ver } from '../../lib/mapgl';
  import type { Map as GLMap, MapMouseEvent, GeoJSONSource } from 'maplibre-gl';
  import { pinData as pinDataOf, foundData, foundInk, styleSync, makeMap, wireMap, mapErrorOnce } from './mapLayers';
  import { count } from '../../lib/stats';
  import EmptyState from '../../ui/EmptyState.svelte';
  import 'maplibre-gl/dist/maplibre-gl.css';
  import uniqRooms from '../../assets/map/uniq-rooms.json';
  import { SHEET_AR, SHEET_UNITS, fromMainOn, toMainOn, across, ringsOf } from './planUnits';
  import { mapFloors, quarters } from './mapFloors.svelte';
  import { camera, spring } from './mapCamera';
  import { motion } from '../../ui/motion';
  import { stageGestures } from './mapGestures';
  import MapPad, { placeGroups, exitTiles, doorLabel } from './MapPad.svelte';
  import RouteUI, { type RouteView } from './RouteUI.svelte';
  import MapMarks from './MapMarks.svelte';
  import RoomCard from './RoomCard.svelte';
  import MapTopRow from './MapTopRow.svelte';
  import MapDock from './MapDock.svelte';
  import { floorName, doorNamed, checkFind as checkFindIn, roomTitle } from './mapFind';
  import { mapFlaws } from './myFlaws.svelte';
  import { api } from '../../lib/api';
  import { mapDoor } from './mapDoor';
  import { mapRooms } from './mapRooms.svelte';
  import { shut } from './mapRise';

  let { overlay, place, exit = false, freeNow = false, origin }: { overlay: Overlay; place?: string; exit?: boolean; freeNow?: boolean; origin?: MapOrigin } = $props(); // freeNow: opened on "free rooms now"
  const ROOMS = uniqRooms as unknown as Record<string, number[][]>[]; // by floor: room → where its number is, on the routes' sheet (planUnits.ts)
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
  // which map (the menu): the one picked last time on this device, unless the map opens on the way out (a route opens
  // on its own pick) on a floor that one hasn't (the 2023 plan's basement) or on the free rooms (it shows none). A route's pick: KEEP_WAY, ours by default
  const KEEP = 'kb-map', KEEP_WAY = 'kb-route-map';
  const kept = (key = KEEP): Ver => { try { const v = localStorage.getItem(key); return v === 'main' || v === 'old' ? v : 'kbtu'; } catch { return 'kbtu'; } };
  let ver = $state<Ver>(untrack(() => { const v = kept(); return exit || !HAS[v].includes(cur) || freeNow && v === 'old' ? 'kbtu' : v; }));
  // the other versions' words (versions.ts): their own chunk, fetched once the map is up, or at once to show one of them
  let vers = $state.raw<typeof import('./versions') | null>(null), versAsk: Promise<unknown> | null = null;
  const loadVers = () => (versAsk ??= import('./versions').then((m) => (vers = m), () => { versAsk = null; }));
  $effect(() => { if (ready || ver !== 'kbtu') void loadVers(); });
  const fr = $derived(FRAMES[ver]);
  let routing = $state(false), openingRoute = $state(false);
  let rt = $state<RouteView>({ graph: null, route: null, step: 0 });
  /** a point of the routes' sheet as it stands on the map */
  const onMap = <T extends { u: number; v: number }>(p: T): T => { const [u, v] = fromMainOn(ver, p.u, p.v); return { ...p, u, v }; };
  // the way and a route's picked end, drawn on the map (the route itself is on its own sheet); each brought over
  // only when it changes (the picked end's ring drops in again whenever its point is a new one)
  const pickAt = $derived(rt.pick?.at ? onMap(rt.pick.at) : null);
  const legs = $derived(rt.route?.legs.map((l) => ({ ...l, pts: l.pts.map(onMap), line: l.line.map(onMap) })));
  const mappedRoute = $derived(rt.route && { ...rt.route, legs: legs! });
  const shown = $derived<RouteView>({ ...rt, pick: rt.pick && { ...rt.pick, at: pickAt }, route: mappedRoute });
  let routeUI = $state<ReturnType<typeof RouteUI>>();
  let leaving = $state(untrack(() => exit)); // opened by the "help me get out" link: everyone gets that one
  async function openRoute() {
    if (openingRoute || routing) return;
    haptic.tap();
    setVer(kept(KEEP_WAY), null); // the map picked for routes (ours unless the person chose another)
    if (!rt.graph) { openingRoute = true; await loadGraph(); openingRoute = false; }
    if (overlay.closing) return;
    if (!rt.graph) { say(t('route.noGraph'), 'pleading_face_3d'); return; }
    routing = true;
  }
  async function loadGraph() { rt.graph ??= await api.mapGraph().catch(() => null); }
  /** show a step: its floor, framed */
  async function go(f: number, pts: { u: number; v: number }[]) {
    if (!HAS[ver].includes(f)) setVer('kbtu', null); // the 2023 plan has no basement: that step on ours
    toFloor(f);
    framed = pts.map((p) => [p.u, p.v]);
    await tick(); // the step's card, not the tall one it replaces (the first step was framed far off)
    reframe();
  }
  // the step on screen: framed again whenever the stage changes size (the keyboard going away after "Lead me out" grows
  // it: else the way sits small at the top) until a finger moves the map
  let framed: number[][] | null = null, reframeT = 0; // on the routes' sheet
  function reframe() { if (!framed || !(rt.route || rt.pick)) return; unglide(); frame(framed.map(([u, v]) => fromMainOn(ver, u, v))); }
  const routeFloors = $derived(new Set(rt.route?.legs.map((l) => l.f) ?? []));
  let panel: HTMLDivElement, stage: HTMLDivElement, gl: HTMLDivElement, first: HTMLDivElement, plan: HTMLDivElement, tint: HTMLDivElement, was: HTMLDivElement, shot: HTMLCanvasElement;
  let gone = false;
  let zoomed = $state(false); // in closer than the whole floor: the plan runs under the dock

  // the camera (mapCamera.ts): MapLibre's, the plan's scale 1 when it is as wide as the stage
  let map: GLMap /* none until start() */, ready = $state(false);
  const AR = $derived(fr.ar); // the plan's height to its width
  let side: HTMLElement | null = null; // the top row (MapTopRow's .side): the plan rests below where it starts
  const { W, H, scale, cam, uvAt, within, follow, followHome, head, middle, out, halt, easeFit, grab, rest, free, fitOf } = camera({
    map: () => map, fr: () => fr, ver: () => ver, panel: () => panel, stage: () => stage, side: () => (side ??= panel.querySelector<HTMLElement>('.side')!), plan: () => plan, first: () => first, fingers: () => fingers(),
  });

  // ---- what MapLibre draws: the floor's tiles, the labels (the builders are mapLayers.ts) ----
  // the room looked for is the first to get its place among the labels: its ring is never round nothing. While its
  // flag names it (the card is up), the plan's own smaller words under the ring (hush) step aside: one name, not two (owner, Dec 5)
  const word = (k: string) => t(wordKey(k));
  const labelsNow = () => (ver === 'kbtu' ? labelsOf(cur, look === 'dark', word, room ?? '') : vers?.labelsOn(ver, cur, look === 'dark', word, room ?? '') ?? []);
  const words = () => labelData(fr, labelsNow()
    .filter((l) => !hush || Math.hypot(l.u - hush[0], (l.v - hush[1]) * AR) > 0.035)
    // a lit room's own number or name is its flag: bright on the light, a name's weight, first to its place
    .map((l) => (shine.some((a) => inArea(a, l.u, l.v)) ? { ...l, color: foundInk(look === 'dark'), rank: -1, tier: l.tier >= NUM_TIER ? 0 : l.tier } : l)), ver === 'kbtu' ? shutOf(cur, look === 'dark') : []);
  const wordsNow = () => `${ver}|${ver !== 'kbtu' && !!vers}|${cur}|${look}|${i18n.lang}|${room}|${hush}|${shine.length}`;
  // the found room's floor, lit (mapLayers.ts foundData); the accent is the brand's
  const litData = () => foundData(fr, shine, look === 'dark', getComputedStyle(panel).getPropertyValue('--accent').trim());
  $effect(() => { const d = litData(); if (ready) untrack(() => (map.getSource('found') as GeoJSONSource).setData(d)); });
  // my flaws are marked on ours (their spots are its units)
  const pinData = () => pinDataOf(fr, ver !== 'kbtu' ? [] : [...flaws.here, ...(flaws.draft && flaws.draft.f === cur ? [flaws.draft] : [])]);
  $effect(() => { const d = pinData(); if (ready) untrack(() => (map.getSource('pins') as GeoJSONSource).setData(d)); });
  // the map is given what changed since it was last given it (mapLayers.ts styleSync)
  const layers = styleSync(() => map);
  $effect(() => {
    if (!ready) return;
    const want = { ver, cur, dark: look === 'dark', fr, wk: wordsNow(), words };
    untrack(() => { layers.sync(want); follow(); });
  });
  // ---- fingers: MapLibre's, and ours on top (mapGestures.ts): a hold, the floor swipe zoomed out; taps: tap below ----
  const { listen: gestures, fingers, takeHeld, cancel: cancelHold } = stageGestures({
    stage: () => stage, map: () => map, swipe: () => floors.swipe, out,
    touch: (primary) => { landed(); clearTimeout(glideT); touched++; framed = null; grab(primary); }, // a finger first: the glide gives way, a turn lands
    busy: () => !!(rt.route || rt.pick), hold: (at) => ver === 'kbtu' && flaws.hold(at), swiped: () => (lastTap = 0),
  });
  let lastTap = 0, tapAt = { x: 0, y: 0 };
  const onPlan = (u: number, v: number) => u >= 0 && u <= 1 && v >= 0 && v <= 1;
  // a long press in place: "something's wrong here", a line of text, the spot to the admin's list (myFlaws.svelte.ts)
  const flaws = mapFlaws({ cur: () => cur, uvAt, gone: () => gone, held: () => (lastTap = 0),
    lift: (at) => { if (!out() && at.y > H() * 0.4) map.panBy([0, at.y - H() * 0.3], { duration: 420 }); } });
  const rooms = mapRooms({ rooms: ROOMS, room: () => room, cur: () => cur, ver: () => ver, versions: () => vers }, untrack(() => freeNow));
  /** a tap (MapLibre's click: a finger that didn't move): my own pin shows what I wrote there, a tinted room opens its
   *  card, a second tap within 300 ms of the first and near it zooms in, or back out to the whole floor */
  function tap(e: MapMouseEvent) {
    if (takeHeld()) return; // the let-go of a hold
    const el = e.originalEvent.target as Element, p = e.point, now = performance.now();
    if (rt.pick) { // a route's end being picked on the map: what is under the finger (a finger's reach, 24 px at this zoom); a second tap still zooms
      const [u, v] = uvAt(p.x, p.y);
      if (onPlan(u, v)) routeUI?.mapTap(cur, ...toMainOn(ver, u, v), (24 / widthAt(fr, map.getZoom())) * 1000 / SHEET_UNITS);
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
    reveal(() => { own = next; overlay.theme = next; }, () => { if (!gone) paintFor(next); }, from);
  }

  // the one button at the top right: the map's other look (named, with its sun or moon), "free now", then the three
  // maps, the one shown lit. The five stand in one place whatever is shown (a tile that left moved the next one under
  // the finger); what can't be had now is dimmed: "free now" on the 2023 plan, on the way or with no timetable, a map
  // without this floor or a floor of the way (the way is drawn on the one picked, kept for the next route). Tiles: the app's own
  // menu at that corner (ui/StandaloneBar's shelf; inside Telegram ui/Menu in its glass)
  const canFree = $derived(rooms.available && !rt.route && ver !== 'old');
  const more = $derived(menuAction([
    { label: t(look === 'dark' ? 'theme.light' : 'theme.dark'), icon: look === 'dark' ? Sun : Moon, instant: true, onselect: flip },
    { label: t('map.freeNow'), icon: Armchair, checked: canFree && rooms.enabled, disabled: !canFree, onselect: rooms.toggle },
    ...VERS.map((v) => ({ label: t(`map.ver.${v}`), icon: { kbtu: MapIcon, main: Layers, old: History }[v], checked: ver === v, disabled: ![cur, ...routeFloors].every((f) => HAS[v].includes(f)), onselect: () => void switchTo(v) })),
  ], { align: 'end', look: 'tiles' }));
  // the web app's top-right pill is that button (ui/StandaloneBar); inside Telegram on a phone the map draws its own (MapTopRow)
  $effect(() => { overlay.action = ui.pills ? more : undefined; });

  const floors = mapFloors({
    ver: () => ver, cur: () => cur, dark: () => look === 'dark', onWay: () => !!rt.route, ready: () => ready, halt,
    pick: (n) => { cur = n; touched++; }, first: () => first, canvas: () => map.getCanvas(), plan: () => plan, W, H,
    still: () => (ready && !gone ? still() : null), turn: (runs) => turn(runs),
  });
  const { goTo } = floors;
  /** another map: the same part of the building stays on screen at the same size, on the same floor (ours if that one
   *  lacks it), and it is kept for the next visit under `keep` (KEEP, a route's KEEP_WAY; null: not kept) */
  function setVer(v: Ver, keep: string | null = KEEP) {
    switching++; // a pick still on its way gives way to this one
    if (keep) try { localStorage.setItem(keep, v); } catch { /* blocked: this visit only */ }
    if (!HAS[v].includes(cur)) v = 'kbtu';
    if (v === ver) return;
    if (!map) { ver = v; return; } // before MapLibre has started: it starts on this one
    halt(); clearTimeout(glideT);
    const at = across(ver, v, ...uvAt(W() / 2, H() / 2)), k = scale();
    ver = v; touched++;
    map.jumpTo(cam(k, ...at));
  }
  /** the menu's pick: the map shown stays until the new one's picture and words are here (ahead of time, as a rule),
   *  then melts into it: never an empty frame, never one map's words over another */
  let switching = 0;
  async function switchTo(v: Ver) {
    const mine = ++switching, next = new Image();
    if (v === ver) return;
    next.src = overview(look === 'dark', cur, v);
    await Promise.all([next.decode().catch(() => {}), v !== 'kbtu' && loadVers()]);
    if (gone || mine !== switching) return;
    const old = ready ? still() : null;
    setVer(v, routing ? KEEP_WAY : KEEP);
    if (!old) return;
    const melt = { duration: motion().slow, easing: 'ease-in-out', fill: 'both' } as const;
    turn([old.animate({ opacity: [1, 0] }, melt), plan.animate({ opacity: [0, 1] }, melt)]);
  }
  // ---- a turn: the one way the plan changes under the eye (another floor, another map). What is on screen is laid
  // still over the plan, the new one is given to MapLibre under it, and once its picture and words are here the still
  // one leaves as the new one comes, every part on one clock (a floor: floorSwipe.ts liftFloor; a map: the melt above).
  // Till then MapLibre draws the old words, in the wrong places: nobody sees them. A finger lands it at once ----
  /** what is on screen now, laid still over the plan: its picture, MapLibre's tiles and words, and the marks */
  function still() {
    landed();
    const canvas = map.getCanvas(), g = shot.getContext('2d')!, w = shot.width = canvas.width, h = shot.height = canvas.height, px = w / W();
    const fill = (c: string) => { g.fillStyle = c; g.fillRect(0, 0, w, h); }, colour = (el: Element) => getComputedStyle(el).backgroundColor;
    const im = first.querySelector<HTMLImageElement>('img:not(.q)')!, r = im.getBoundingClientRect(), s = stage.getBoundingClientRect();
    const paper = ver !== 'kbtu', invert = paper && look === 'dark';
    fill(invert ? 'white' : colour(panel));
    if (im.complete && im.naturalWidth) g.drawImage(im, (r.left - s.left) * px, (r.top - s.top) * px, r.width * px, r.height * px);
    if (invert) { g.globalCompositeOperation = 'difference'; fill('white'); g.globalCompositeOperation = 'source-over'; } // Safari's canvas has no filter
    map.redraw(); // WebGL keeps its picture only within the task that drew it
    g.drawImage(canvas, 0, 0);
    if (paper) fill(colour(tint));
    was.append(plan.cloneNode(true)); // the marks as they stand (their own coming-in is not played again: .was .pin)
    was.hidden = false;
    return was;
  }
  let turning: Animation[] = [], turnT = 0, turnGo = () => {};
  /** the turn's moves (the still one's first), held until the new plan's picture and words are here, then let go together */
  function turn(runs: Animation[]) {
    turning = runs;
    for (const a of runs) a.pause();
    const fresh = first.querySelector<HTMLImageElement>('img:not(.q)');
    const start = () => { map.off('render', turnGo); clearTimeout(turnT); for (const a of runs) if (a.playState === 'paused') a.play(); };
    turnGo = () => { if (map.isSourceLoaded('words') && fresh?.complete !== false) start(); };
    requestAnimationFrame(() => { if (!gone && turning === runs) { map.on('render', turnGo); map.triggerRepaint(); } }); // a frame on: the new words are given by then
    turnT = window.setTimeout(start, 400); // a picture still on its way: the turn goes without it
    void runs[0].finished.then(() => { if (turning === runs) landed(); }, () => {});
  }
  /** the turn is over (or a finger, or the next turn, ends it): the still picture goes, the new plan stands as it is */
  function landed() {
    clearTimeout(turnT); map?.off('render', turnGo);
    for (const a of turning) a.cancel();
    turning = [];
    if (!was || was.hidden) return;
    was.hidden = true; shot.width = shot.height = 0;
    while (was.lastElementChild !== shot) was.lastElementChild!.remove();
  }

  // the room: its number ringed wherever the plan has it, and once, a beat after the floor shows, a glide in to it
  let glided = false, glideT = 0, touched = 0, told = ''; // told: the map and the room it was last said to lack
  function unglide() { glided = false; told = ''; clearTimeout(glideT); }
  /** to floor `f` (a step, a find): the same lift as by the rail, without its tick */
  const toFloor = (f: number) => void goTo(f, false);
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
      if (!HAS[ver].includes(sp.f)) setVer('kbtu'); // the 2023 plan has no basement
      toFloor(sp.f);
      glideTo(...fromMainOn(ver, sp.u!, sp.v!), 3.2, true);
      return;
    }
    const r = roomOf(text) ?? spotOf(text)?.room ?? null; // a named room: the library is 158
    if (!r) return;
    at = null; glided = r === room; // the same room again: stay
    room = r;
    if (!HAS[ver].includes(floorOf(r)!)) setVer('kbtu');
    toFloor(floorOf(r)!);
  }
  const dest = $derived(room ?? (at ? placeOf(at.label) : null));
  const cardTitle = $derived(at ? doorLabel(dest ?? '') : room ? roomTitle(room) : '');
  const card = $derived(!routing && !!dest); // the keypad opens over it: it is still there when the keypad goes
  function clearFound() { haptic.tap(); room = null; at = null; unglide(); fit(); }
  /** the whole floor again, gliding */
  function fit() { halt(); framed = null; easeFit(middle(), 420); }
  /** the glide, to a point of the plan as fractions of its width and height, at least at `zoom` */
  function glideTo(u: number, v: number, zoom = 3.2, fit = false) {
    if (glided) return; glided = true;
    glideT = window.setTimeout(async () => { // after onMount: the stage has its size
      if (gone || !map) return;
      const ns = fit ? zoom : Math.max(scale(), zoom), { top, bottom } = fit ? free() : { top: head(), bottom: 0 };
      const to = cam(ns, u, v, W() / 2, (top + H() - bottom) / 2);
      // just opened: the whole floor for a blink (so one sees where it came from; less than a tenth of
      // a second, no waiting for tiles); the landing's tiles come while it moves, over the coarser ones
      const t0 = ++touched;
      await new Promise((done) => setTimeout(done, Math.max(0, door.shownAt() + 90 - performance.now())));
      await new Promise((done) => requestAnimationFrame(done));
      if (gone || touched !== t0) return; // a finger or a floor came first
      map.easeTo({ ...to, duration: 800, easing: spring }); // the spring: an easy ease felt too slow at 0.95 s and 0.62 s, too fast at 0.52 s
    });
  }
  // where the room's number stands on the map shown (ours: ringsOf; the others: where their plan numbers it, versions.ts);
  // 251a is another room than 251. A named place is a point of the routes' sheet
  const spots = $derived(onRoomFloor ? (ver === 'kbtu' ? ringsOf(ROOMS, cur, room!) : vers?.roomOn(ver, cur, room!) ?? []) : at && at.f === cur ? [fromMainOn(ver, at.u, at.v)] : []);
  // the room's whole floor is lit instead (every hall of a place with several), and its own number
  // or name on the plan is its flag: no ring, nothing in the DOM. Not while a way is being picked or shown
  const lit = $derived(onRoomFloor && ver === 'kbtu' ? areasOf(cur, room!) : []);
  const shine = $derived(routing ? [] : lit);
  // the found place's ring while its flag names it: the plan's words step aside there (words above)
  const hush = $derived(card && spots.length && !lit.length ? spots[0] : null);
  // not numbered on the plan: its nearest numbers show roughly where it is (nearRooms)
  // (the 2023 plan: none, it may not have the room at all)
  const near = $derived(!onRoomFloor || spots.length || lit.length || ver === 'old' || (ver === 'main' && !vers) ? []
    : nearRooms((ver === 'main' ? vers!.uniqRooms : ROOMS)[cur], room!, SHEET_AR).map(([, [u, v]]) => fromMainOn(ver, u, v)));
  /** glide to show all of `pts` above the card (mapCamera.ts fitOf) */
  function frame(pts: number[][]) { const f = fitOf(pts); glideTo(f.u, f.v, f.zoom, true); }
  $effect(() => {
    if (!onRoomFloor || (ver !== 'kbtu' && !vers)) return; // the version's words still coming: its rings with them
    if (lit.length) frame(lit.flatMap((l) => l.flatMap((u, i) => (i % 2 ? [] : [[u, l[i + 1]]])))); // the lit floor whole, every hall of it
    else if (spots.length) glideTo(spots[0][0], spots[0][1], 3.2, true); // framed above the room's card
    else if (told === `${ver} ${room}`) return;
    else if ((told = `${ver} ${room}`) && near.length) { say(t('map.lookHere', { room: room! }), 'pleading_face_3d'); frame(near); }
    else { glided = true; say(t(ver === 'old' ? 'map.noRoom' : 'map.notFound', { room: room! }), 'pleading_face_3d'); } // the 2023 plan may not have it
  });
  // the panel's coming and going: out of the button it opened from (mapDoor.ts)
  const door = untrack(() => mapDoor({ panel: () => panel, overlay, gone: () => gone, origin }));

  // MapLibre starts once the map has come in: its start (a WebGL context, shaders, glyphs, tiles) inside the opening
  // dropped its frames on a slow phone. Till then the floor's overview stands in the same place. A finger or a key starts it
  // sooner, before any handler here asks for `map`; opened on a place or the way out, which move the camera, at once
  const plain = untrack(() => !place && !exit);
  let sharp = $state(plain); // ...and over it the same floor sharper (quarters), until MapLibre has drawn its own
  let failed = $state(false);
  const mapError = mapErrorOnce(() => {
    count('err.sheet.map');
    if (!failed) say(t('common.offline'), 'warning_3d');
  });
  function retry() { failed = false; gl.replaceChildren(); start(); }
  function start(event?: Event) {
    if (map || failed || gone) return;
    const dark = look === 'dark';
    layers.seed({ ver, cur, dark, wk: wordsNow() });
    try {
      map = makeMap({ container: gl, view: middle(), constrain: within, fr, ver, dark, cur, words: words(), pins: pinData(), found: litData() });
    } catch { failed = true; event?.stopPropagation(); mapError(); return; }
    map.getCanvasContainer().append(tint, was, plan); // over the canvas, inside what MapLibre listens on
    wireMap(map, { first, follow: () => { follow(); zoomed = !out(); }, rest, tap, ready: () => (ready = true), error: mapError });
    map.once('idle', () => (sharp = false));
    follow();
  }

  onMount(() => {
    shut(false);
    if (plain) followHome(); else start();
    for (const k of ['pointerdown', 'pointerup', 'pointercancel', 'click', 'keydown']) panel.addEventListener(k, start, { capture: true, passive: true });
    if (at) glideTo(...fromMainOn(ver, at.u, at.v), 3.2, true);
    door.appear(() => { if (!gone) start(); });
    panel.focus({ preventScroll: true }); // keyboard and screen readers: into the map (the menu it was picked in is going)
    const ro = new ResizeObserver(() => { clearTimeout(reframeT); reframeT = window.setTimeout(reframe, 200); });
    ro.observe(stage);
    const d = document.documentElement.dataset; d.map = ''; // the toast drops under the floor row there (Toast.svelte)
    if (leaving) void openRoute(); else void loadGraph();
    const clockT = setInterval(rooms.tick, 60_000); // "free now" moves on with the hour
    return () => {
      gone = true; cancelHold(); clearTimeout(reframeT); flaws.stop(); door.stop();
      clearInterval(clockT); delete d.map; ro.disconnect(); clearTimeout(glideT); landed(); floors.stop(); map?.remove(); if (own) paintFor(theme.current); };
  });

  function leave() {
    if (gone) return; gone = true;
    shut(true); // its bottom pieces go with it (mapRise.ts)
    cancelHold(); // a finger still down: no note's sheet opens over the closing map
    door.leave();
  }
  $effect(() => { if (overlay.closing) leave(); });
</script>

<div class="map-shell">
  <div class="panel theme-{look}" class:paper={ver !== 'kbtu'} class:failed bind:this={panel} tabindex="-1">
    <div class="stage" bind:this={stage} role="img" aria-label={title} inert={failed} use:gestures>
      <div class="first" bind:this={first}>{#key `${ver}${cur}`}<img src={overview(look === 'dark', cur, ver)} alt="" draggable="false" />{/key}{#if sharp && cur === 1 && ver === 'kbtu'}{#each quarters(look === 'dark') as q (q.src)}<img class="q" style:left="{q.x * 50}%" style:top="{q.y * 50}%" src={q.src} alt="" draggable="false" />{/each}{/if}</div>
      <div class="gl" bind:this={gl}></div>
      <div class="tint" bind:this={tint}></div>
      <div class="was" bind:this={was} hidden><canvas bind:this={shot}></canvas></div>
      <div class="plan" bind:this={plan} style:aspect-ratio="1 / {AR}">
        <!-- what stands on the plan: the room found, the way, the tints, my flaws' marks -->
        <MapMarks rt={shown} {cur} ar={AR} {routing} spots={lit.length ? [] : spots} {near} {card} {cardTitle} freeHere={rooms.here} flawsHere={ver === 'kbtu' ? flaws.here : []} okId={flaws.okId} seen={flaws.seen} draft={ver === 'kbtu' ? flaws.draft : null} />
      </div>
    </div>
    <!-- the top: the floors, and the "more" button where the web app's pill doesn't carry it -->
    <MapTopRow bind:knob={floors.knob} onWay={!!rt.route} floors={floors.floors} {routeFloors} {cur} kp={floors.kp} dragging={floors.dragging} swipeable={floors.swipeable} swiped={floors.swiped} onpick={goTo} more={ui.pills ? null : more} />
    <!-- the credit under the map, and the search -->
    <MapDock away={!!(rt.route || rt.pick) || card} covered={pad || card || routing} quiet={zoomed && ver === 'kbtu'} note={t(ver === 'main' ? 'map.noteMain' : ver === 'old' ? 'map.note' : cur === 0 ? 'map.note0' : 'map.noteKbtu')} onfind={openPad} />
    {#if card}
      <RoomCard title={cardTitle} floor={floorName(at ? at.f : (roomFloor ?? 0))} line={rooms.line} busy={openingRoute} under={pad}
        onfind={openPad} onclose={clearFound} onroute={() => { leaving = false; void openRoute(); }} />
    {/if}
    {#if pad}<MapPad title={t('pad.findTitle')} go={t('pad.find')} point="b" placeTab={t('pad.entranceOrPlace')} groups={[{ title: t('pad.entrances'), tiles: exitTiles(rt.graph) }, ...placeGroups()]} check={checkFind} onsubmit={found} onclose={() => (pad = false)}
      exit={() => { pad = false; leaving = true; void openRoute(); }} />{/if}
    {#if routing}
      <RouteUI bind:this={routeUI} {rt} floors={floors.floors} {cur} pick={goTo} ar={SHEET_AR} rooms={ROOMS} to={dest} {go} out={leaving} onclose={() => { routing = false; leaving = false; rt.route = null; }} />
    {/if}
    {#if failed}<div class="map-error"><EmptyState title={t('common.offline')} onretry={retry} /></div>{/if}
  </div>
</div>

<style>
  .map-error { position: absolute; inset: 0; display: grid; place-content: center; background: var(--map-ground); }
  .panel.failed > :global(:not(.map-error)) { visibility: hidden; }
  .map-shell { position: absolute; inset: 0; z-index: var(--z-sheet); }
  .panel { --map-ground: #DCE0EA; position: absolute; inset: 0; background: var(--map-ground); overflow: hidden; } /* the plan's own ground all round */
  .panel:focus { outline: none; }
  .panel.theme-dark { --map-ground: #0A0B10; }
  /* Uni-Q's and the 2023 plans: their paper all round, white, or inverted with the plan in the dark look, and over it all
     (under the marks) the tint that makes it exactly the ground above: one ground on the three maps */
  .panel.paper { background: var(--map-paper); }
  .tint, .was { position: absolute; inset: 0; pointer-events: none; }
  .paper .tint { background: var(--map-tint); }
  .was canvas { display: block; width: 100%; height: 100%; }
  .was :global(.pin) { animation: none !important; } /* a still picture: a flag does not pop in again */
  /* on the picture itself: iOS stopped drawing a filter on its parent once the panel was animated over it (a white
     plan in the dark look). The tiles are inverted the same in MapLibre (mapLayers.ts) */
  .theme-dark.paper .first img { filter: invert(1) brightness(0.95) hue-rotate(180deg); }
  /* the opening's circle (mapDoor.ts): the panel and the rim's flat layers under it, clipped on one curve */
  :global(.map-iris-moving) .panel, :global(.map-rim) { will-change: clip-path; }
  :global(.map-rim) { position: absolute; inset: 0; pointer-events: none; }
  /* The iris itself covers the capsule, along with the page. */
  :global(.app:has(> .map-iris-moving) > .cap-theme .cap) { z-index: var(--z-capsule); }
  /* the ring landing on its button as the map closes: a ripple off the rim, a glow inside */
  :global(.map-ripple), :global(.map-glow) { position: absolute; z-index: calc(var(--z-sheet) + 8); pointer-events: none; border-radius: 50%; }
  :global(.map-ripple) { box-sizing: border-box; border: 1px solid var(--map-ring); outline: 4px solid var(--map-ring-far); }
  :global(.map-glow) { background: var(--map-ring-near); }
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
  /* what stands on the plan (rings, pins, the way): laid over the canvas inside MapLibre's own container, so a finger
     on a pin still moves the map; as wide as the plan is on screen, moved with the camera */
  .plan { position: absolute; left: 0; top: 0; width: 100%; transform-origin: 0 0; pointer-events: none;
    user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; }
</style>
