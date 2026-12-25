// Campus rooms, named places and route endpoints. MapLibre draws the plans (lib/mapgl.ts); tools/map cuts their tiles.
// Coordinates use Uni-Q's plans of floors 0-5, shared by the map and its route graph.
import { RU_SPOTS, KK_SPOTS, EN_SPOTS, ALSO } from './i18n/spots';
import type { Key } from './i18n/ru';
import { CAMPUS_SIDES, campusPlace, type CampusPlace, type CampusSide } from './campusPlace';

/** The route graph's named points (map_graph_kbtu.json) by their stored name, which the keypad, the routes and the
 *  graph's lookups keep: the entrances are named in Russian, Independence Hall in English; shown by these keys */
export const DOOR_KEYS: Record<string, Key> = {
  '\u0422\u043e\u043b\u0435 \u0431\u0438': 'route.door.tole',
  '\u041f\u0430\u043d\u0444\u0438\u043b\u043e\u0432\u0430': 'route.door.panfilov',
  '\u041a\u0430\u0437\u044b\u0431\u0435\u043a \u0431\u0438': 'route.door.kazybek',
  '\u0410\u0431\u044b\u043b\u0430\u0439 \u0445\u0430\u043d\u0430': 'route.door.abylai',
  '\u041f\u043e\u0441\u0442 \u043e\u0445\u0440\u0430\u043d\u044b': 'route.door.post',
  'Independence Hall': 'route.spot.indep',
};

/** Only a room at the start counts: "Room 412", "aud 251a", "Main building, 305", never an address like "Abaya 150".
 *  A letter right after the number, or apart from it at the end ("251 a"), is part of the room, Cyrillic or Latin.
 *  The words are aud(itoriya), kab(inet), room and main building in the three languages, whole: Kabanbai is a street. */
const WORD = String.raw`(?:\u0430\u0443\u0434(?:\u0438\u0442\u043e\u0440\u0438[\u044f\u0438])?|\u043a\u0430\u0431(?:\u0438\u043d\u0435\u0442[\u0430\u0435]?)?|aud(?:itori(?:um|ya))?|[kc]ab(?:inet)?|room|rm|\u043a\u043e\u043c\u043d\u0430\u0442\u0430|\u0431\u04e9\u043b\u043c\u0435(?:\u0441\u0456)?)[.:]?\s*`;
const LETTER = String.raw`[a-cv\u0430-\u0432\u0441]`;
const ROOM = new RegExp(String.raw`^(?:(?:main building|kbtu|[\u043a\u049b]\u0431\u0442\u0443|\u0433\u043b\u0430\u0432\u043d\u044b\u0439 \u043a\u043e\u0440\u043f\u0443\u0441|\u0431\u0430\u0441 \u0493\u0438\u043c\u0430\u0440\u0430\u0442)[\s,.·:-]+)?(?:${WORD})?[№#]?\s*([1-57]\d{2})(?:(${LETTER})(?!\p{L})|[\s-](${LETTER})(?=\s*(?:$|[,(·])))?(?!\d)`, 'iu');
/** A room as the maps name it: "251A", Cyrillic "251a" → "251a" (the Cyrillic a, b, v, s become Latin); the basement's
 *  43 with the fourth letter keeps the Cyrillic one the plan prints */
export const normRoom = (s: string): string =>
  s.trim().toLowerCase().replace(/[\u0430\u0431\u0432\u0441]/g, (c) => 'abvc'['\u0430\u0431\u0432\u0441'.indexOf(c)]).replace(/^(\d+)g$/, '$1\u0433');
/** Named places for "Help me get out" and "from/to": a room number or a point on the plan.
 *  The escapes match their Russian and Kazakh names. Independence Hall is a point on floor 2, not room 726. */
type Spot = { k: string; re?: RegExp; room?: string; f?: number; u?: number; v?: number; adm?: boolean; wc?: boolean }; // adm: offices, wc: toilets, each a group of their own
export const SPOTS: Spot[] = [
  { k: 'canteen', re: /\u0441\u0442\u043e\u043b\u043e\u0432|\u0430\u0441\u0445\u0430\u043d|canteen|cafeteria/i, f: 0, u: 0.552, v: 0.602 },
  { k: 'cowork', re: /\u043a\u043e\u0432\u043e\u0440\u043a|\u0445\u0430\u043b\u044b\u043a|co-?work|halyk/i, f: 1, u: 0.496, v: 0.457 },
  { k: 'kunaev', re: /\u043a\u0443\u043d\u0430\u0435\u0432|\u049b\u043e\u043d\u0430\u0435\u0432|kunay?e?v/i, room: '400a' },
  { k: 'farabi', re: /\u0444\u0430\u0440\u0430\u0431\u0438|farabi/i, room: '470' },
  { k: 'indep', re: /\u043d\u0435\u0437\u0430\u0432\u0438\u0441\u0438\u043c|\u0442\u04d9\u0443\u0435\u043b\u0441\u0456\u0437|independence/i, f: 2, u: 0.498, v: 0.613 },
  // Uni-Q's named rooms (all of them in Places, to route to and from; short names), known by name in any language
  // three libraries; the bare word "library" (spots.ts ALSO) is the scientific one, which prints documents too
  { k: 'library', room: '158' },
  { k: 'libCulture', room: '164' },
  { k: 'libSocial', room: '161' },
  { k: 'career', room: '152' },
  { k: 'students', room: '729' },
  { k: 'psychologist', room: '155' },
  { k: 'site', room: '264' }, // the deans' offices as their poster has them (campus_places); 180 is in the shut DIT wing
  { k: 'energy', room: '353' },
  { k: 'marine', room: '255' },
  { k: 'gamedev', room: '47' },
  { k: 'honeywell', room: '140' },
  { k: 'security', room: '250a', adm: true },
  { k: 'dispatch', room: '1', adm: true },
  { k: 'rector', room: '466', adm: true },
  { k: 'vrScience', room: '415', adm: true },
  { k: 'vrSocial', room: '472', adm: true },
  { k: 'legal', room: '503', adm: true },
  { k: 'accounting', room: '523', adm: true },
  { k: 'print', room: '158' },
  { k: 'foodTb1', f: 1, u: 0.455, v: 0.762 },
  // the toilets our plan draws
  { k: 'wcMAb1', wc: true, f: 1, u: 0.239, v: 0.482 },
  { k: 'wcFAb1', wc: true, f: 1, u: 0.239, v: 0.513 },
  { k: 'wcMTb1', wc: true, f: 1, u: 0.617, v: 0.789 },
  { k: 'wcFTb1', wc: true, f: 1, u: 0.599, v: 0.789 },
  { k: 'wcMHalyk', wc: true, f: 1, u: 0.412, v: 0.454 },
  { k: 'wcFHalyk', wc: true, f: 1, u: 0.588, v: 0.454 },
  { k: 'wcMAb2', wc: true, f: 2, u: 0.241, v: 0.479 },
  { k: 'wcFAb2', wc: true, f: 2, u: 0.240, v: 0.515 },
  { k: 'wcMPf2', wc: true, f: 2, u: 0.750, v: 0.206 },
  { k: 'wcFTb2', wc: true, f: 2, u: 0.617, v: 0.786 },
  { k: 'wcMAb3', wc: true, f: 3, u: 0.240, v: 0.480 },
  { k: 'wcFAb3', wc: true, f: 3, u: 0.243, v: 0.512 },
  { k: 'wcMPf3', wc: true, f: 3, u: 0.761, v: 0.476 },
  { k: 'wcFPf3', wc: true, f: 3, u: 0.767, v: 0.505 },
  { k: 'wcMAb4', wc: true, f: 4, u: 0.240, v: 0.480 },
  { k: 'wcFAb4', wc: true, f: 4, u: 0.243, v: 0.514 },
  { k: 'wcMPf4', wc: true, f: 4, u: 0.761, v: 0.476 },
  { k: 'wcFPf4', wc: true, f: 4, u: 0.767, v: 0.505 },
];
const HALLS = SPOTS.filter((s) => s.room && s.re);
/** The named place a text means: "Canteen", "halyk co-working"; a number in it is a room or an address, never a spot, but
 *  in a spot's own name ("Toilet AB2") */
export const spotNames = (s: Spot) => [...[RU_SPOTS, KK_SPOTS, EN_SPOTS].map((d) => d[`route.spot.${s.k}` as 'route.spot.canteen'] as string), ...(ALSO[s.k] ?? (s.wc ? ALSO.wc : []))];
/** a word printed on the plan (data-t): a named place's own name, else its kmap.* word */
export const wordKey = (k: string) => (`route.spot.${k}` in RU_SPOTS ? `route.spot.${k}` : `kmap.${k}`) as Key;
export const spotOf = (text: string): Spot | null => {
  const q = text.trim().toLowerCase();
  return SPOTS.find((s) => spotNames(s).some((n) => n.toLowerCase() === q)) ?? (/\d/.test(text) ? null : SPOTS.find((s) => s.re?.test(text)) ?? null);
};
/** Shut to students: floor 4's south side (Tole bi), the administration, though not Al-Farabi Hall (470); floor 1's DIT
 *  wing (zones.json) */
export const adminZone = (room: string | null | undefined): boolean => !!room && /^(?:46[2-8]|47[1-6]|41[6-8]|16[689]|17\d|18[0-4])$/.test(room);
/** A basement room: 1-99, maybe with a letter, as the whole place (a word for a room or brackets may follow), so a
 *  short number in an address ("12 mkr") never counts; a leading zero is dropped ("045" → "45"). 868c is the plan's one
 *  number of three digits down there. Both patterns take normRoom's own Latin v too. */
const BASEMENT = new RegExp(String.raw`^(?:${WORD}№?\s*)?0?([1-9]\d?(?:[\s-]?[a-gv\u0430-\u0433\u0441])?|868[c\u0441])(?:\s*(?:\u043a\u0430\u0431|\u0430\u0443\u0434|kab|cab|aud|room)\.?)?\s*(?:$|\()`, 'iu');
export function roomOf(place: string | null | undefined): string | null {
  if (atBldg2(place) || awayOf(place)) return null; // "312" there is not the main building's 312
  const p = place?.trim() ?? '', m = p.match(ROOM) ?? p.match(BASEMENT);
  if (m) return normRoom(m[1].replace(/[\s-]/g, '') + (m[2] ?? m[3] ?? ''));
  // A number in a hall's name means an address: Kunaev is also a street.
  return /\d/.test(p) ? null : HALLS.find((s) => s.re!.test(p))?.room ?? null;
}
/** Its floor: the room's first digit (or a named place's floor) ("305" → 3), 0 for the basement's 1-99; 7xx is
 *  Independence Hall's wing on floor 2. Compare with null: 0 is a floor. */
export function floorOf(place: string | null | undefined): number | null {
  const campus = campusPlace(place);
  if (campus) return campus.floor;
  const r = roomOf(place);
  if (r == null) return place && spotOf(place)?.k === 'indep' ? 2 : null; // the schedule's Independence Hall; not any "Halyk" or "canteen" (an arena, a home)
  return /^7\d\d/.test(r) ? 2 : /^[1-5]\d\d/.test(r) ? Number(r[0]) : 0;
}

/** The dormitory: the portal names classes held there "DMiS ..." (PE: "DMiS OFP (Rugby)..."); the schedule shows a
 *  small "Dorm" that opens it in 2GIS instead (the official card of KBTU's Dorm No. 3). The escapes are the Russian letters of DMiS. */
export const DORM_2GIS = 'https://2gis.kz/almaty/geo/9429940001182035';
// the portal's "DMiS", and what organizers type: dorm, obshchaga, zhatakhana (kk), Jastar City, Islam Karimov 70 (its street)
export const atDorm = (place: string | null | undefined): boolean =>
  !!place && /\u0434\u043c\u0438\u0441|dorm|\u043e\u0431\u0449\u0430\u0433|\u0436\u0430\u0442\u0430\u049b\u0445\u0430\u043d|jastar|\u0436\u0430\u0441\u0442\u0430\u0440|(islam|\u0438\u0441\u043b\u0430\u043c)\s+(karimov|\u043a\u0430\u0440\u0438\u043c\u043e\u0432)/i.test(place);

/** KBTU's second building, away from the main one: the portal writes "312 (Korpus No. 2 ...)". It has no
 *  map here, so its rooms never open the main one; the schedule shows "312 · B2" that opens it in 2GIS (the link he sent).
 *  The escape is "korpus", in Russian and Kazakh alike. */
export const BLDG2_2GIS = 'https://2gis.kz/almaty/geo/70000001117579717/76.909355,43.253443';
const BLDG2 = /(?:\u043a\u043e\u0440\u043f\u0443\u0441|building)\s*(?:\u2116|no\.?)?\s*2(?!\d)|(?:^|\D)2\s*-?\s*\u043a\u043e\u0440\u043f\u0443\u0441/i;
export const atBldg2 = (place: string | null | undefined): boolean => !!place && BLDG2.test(place);
/** Its room as the schedule shows it: the number before the building or right after it ("312 (Korpus No. 2)",
 *  "Korpus No. 2, 312", "2 korpus, 312" → "312"), never the building's own 2 or a street's number */
const BLDG2_LEAD = new RegExp(`^(?:${BLDG2.source})[\\s,.:-]*`, 'i');
export const bldg2Room = (place: string): string | null => place.trim().replace(BLDG2_LEAD, '').match(/^\d+[^\s(,]*/)?.[0] ?? null;

// Keep the URL hosts in sync with server/kbtu/logic/core.py (TWO_GIS).
export const GIS_LINK = /https:\/\/(?:[a-z]+\.)?2gis\.(?:kz|ru|com)\/\S*/i;
export const isGisLink = (url: string): boolean => url.match(GIS_LINK)?.[0] === url;

// kbtu (ru, kk), room, a secret location, campus, hall, atrium, coworking, foyer, auditorium, room, library, canteen, yard,
// online, to be confirmed (ru, kk, en): the campus's own words, never searched in 2GIS ("Atrium" is not a venue in Almaty)
const CAMPUS_WORDS = /kbtu|[\u043a\u049b]\u0431\u0442\u0443|room|secret|campus|\u043a\u0430\u043c\u043f\u0443\u0441|hall|\u0437\u0430\u043b|\u0445\u043e\u043b\u043b|atri|\u0430\u0442\u0440\u0438\u0443\u043c|cowork|\u043a\u043e\u0432\u043e\u0440\u043a|foyer|\u0444\u043e\u0439\u0435|\u0430\u0443\u0434\u0438\u0442|\u043a\u0430\u0431\u0438\u043d\u0435\u0442|library|\u0431\u0438\u0431\u043b\u0438\u043e\u0442|\u043a\u0456\u0442\u0430\u043f\u0445\u0430\u043d|canteen|\u0441\u0442\u043e\u043b\u043e\u0432|\u0430\u0441\u0445\u0430\u043d|yard|\u0434\u0432\u043e\u0440|\u0430\u0443\u043b\u0430|online|\u043e\u043d\u043b\u0430\u0439\u043d|\u0443\u0442\u043e\u0447\u043d|tba|\u0442\u0435\u0440\u0440\u0430\u0441/i;

/** Match a place's translated names, allowing KBTU, hall and auditorium as filler; cache once per text.
 *  Extra words ("Independence Square", "the foyer of the hall", Kunaev street) keep the original text.
 *  The escapes: KBTU (ru, kk), zal, zaly, holl, holy, auditoriya, auditoriyasy. */
const FILLER = new Set(['kbtu', 'hall', 'auditorium', '\u043a\u0431\u0442\u0443', '\u049b\u0431\u0442\u0443', '\u0437\u0430\u043b', '\u0437\u0430\u043b\u044b',
  '\u0445\u043e\u043b\u043b', '\u0445\u043e\u043b\u044b', '\u0430\u0443\u0434\u0438\u0442\u043e\u0440\u0438\u044f', '\u0430\u0443\u0434\u0438\u0442\u043e\u0440\u0438\u044f\u0441\u044b']);
const words = (s: string) => s.toLowerCase().split(/[^\p{L}\p{N}]+/u).filter(Boolean);
const core = (w: string[]) => w.filter((x) => !FILLER.has(x)).join(' ');
const named = new Map<string, Spot | null>();
export function namedSpot(place: string): Spot | null {
  const cached = named.get(place);
  if (cached !== undefined) return cached;
  const w = words(place), c = core(w), whole = w.join(' '), filler = c !== whole;
  // its own names only: "cafe" and "food" (spots.ts ALSO) find a place in the search, an event there may be in town
  const s = !c ? null : SPOTS.find((sp) => (sp.k === 'library' ? spotNames(sp) : spotNames(sp).slice(0, 3)).some((n) => core(words(n)) === c && (filler || words(n).join(' ') === whole))) ?? null;
  named.set(place, s);
  return s;
}
/** The spot our map opens on for a place: its exact name or pattern, else its name typed loosely ("library", "Biblioteka
 *  KBTU"), so a place the list calls by its name never opens the map with nothing marked */
export const placeSpot = (place: string): Spot | null => spotOf(place) ?? namedSpot(place);

const OFF_CAMPUS = /^(?:platforma|halyk arena|dostyk plaza)$/i;
// Street and house number, including forms such as "Abaya 157/3 #2".
const STREET_ADDRESS = /\p{L}[.,]?\s+\d+[\p{L}]?(?:[/-]\d+[\p{L}]?)?(?:\s*#\d+)?(?:$|,)/u;

/** An event's route uses the campus map, a known off-campus venue, a street address or the organizer's 2GIS link. */
export function eventPlace(place: string, url?: string | null) {
  const text = place.trim();
  if (atBldg2(text)) return { kind: 'bldg2', url: BLDG2_2GIS } as const;
  if (atDorm(text)) return { kind: 'dorm', url: DORM_2GIS } as const;
  const floor = floorOf(text);
  if (floor != null) return { kind: 'room', floor } as const;
  if (url && isGisLink(url)) return { kind: 'elsewhere', url } as const; // the organizer's own link beats a name
  const away = awayOf(text);
  if (away) return { kind: 'elsewhere', url: away.url } as const;
  if (OFF_CAMPUS.test(text) || STREET_ADDRESS.test(text)) return { kind: 'elsewhere', url: `https://2gis.kz/almaty/search/${encodeURIComponent(text)}` } as const;
  const spot = namedSpot(text);
  if (spot) return { kind: 'room', floor: spot.f ?? floorOf(spot.room) } as const; // a named place: on our map too
  if (spotOf(text) || CAMPUS_WORDS.test(text)) return { kind: 'campus' } as const;
  return null;
}

/** Two institutes off campus where labs are held (else they stand as plain text): the portal
 *  writes "ITKiE kab No1 (Kunaeva 142)" and "IHN No25". No map here: the schedule shows "IHN 25" that opens the
 *  institute in 2GIS (his links, without the invite marks). The escapes are the two abbreviations in Russian. */
const AWAY = [
  { k: 'itkie', re: /\u0438\u0442\u043a\u0438\u044d/i, url: 'https://2gis.kz/almaty/geo/9429940000795839' },
  { k: 'ihn', re: /\u0438\u0445\u043d/i, url: 'https://2gis.kz/almaty/geo/9429940000795852/76.953742,43.247277' },
] as const;
export function awayOf(place: string | null | undefined): { k: 'itkie' | 'ihn'; url: string; room: string | null } | null {
  const a = place && AWAY.find((x) => x.re.test(place));
  return a ? { k: a.k, url: a.url, room: place.match(/\u2116\s*(\d+[a-z\u0430-\u044f]?)/i)?.[1] ?? null } : null;
}

/** Preload the map chunk, workers and first-floor tiles once: at idle after startup (a lean phone: once the menu with
 *  the map in it has opened, ui/places.ts) or on the first tap.
 *  CampusMap.svelte's warm() prepares them so the map opens at once. */
let warmed = false;
export function warmMap(): void {
  if (warmed) return;
  warmed = true;
  import('../screens/map/CampusMap.svelte').then((m) => m.warm(), () => { warmed = false; });
}

/** A room the plan doesn't number: the nearest numbers below and above it on its floor (within 10), both when they sit
 *  close together, else the nearer one ("376 isn't there but 377 is: zoom there"; routes lead
 *  there too). rooms: the floor's room -> where its number is printed; ar: the plan's height to its width. [room, [u, v]] */
export function nearRooms(rooms: Record<string, number[][]>, room: string, ar: number): [string, number[]][] {
  const n = parseInt(room, 10), by = Object.entries(rooms)
    .map(([k, at]) => ({ k, d: parseInt(k, 10) - n, at: at[0] })).filter((x) => x.d && Math.abs(x.d) <= 10);
  const lo = by.filter((x) => x.d < 0).sort((a, b) => b.d - a.d)[0], hi = by.filter((x) => x.d > 0).sort((a, b) => a.d - b.d)[0];
  const one = (x: { k: string; at: number[] }): [string, number[]] => [x.k, x.at];
  if (!lo || !hi) return lo || hi ? [one((lo ?? hi)!)] : [];
  return Math.hypot(lo.at[0] - hi.at[0], (lo.at[1] - hi.at[1]) * ar) < 0.25 ? [one(lo), one(hi)] : [one(-lo.d <= hi.d ? lo : hi)];
}

/** A point on the main map's plan (Uni-Q's: the routes' graph is drawn on it): a floor and fractions of its width and height */
type At = { f: number; u: number; v: number };
type Door = At & { k?: string; name?: string; r?: string[] };

// Side anchors on Uni-Q's floors, at the nearest stairs in map_graph.json (groups 1/10, 5, 4 and 2).
const SIDE_POINTS: Record<CampusSide, [number, number][]> = {
  tole: [[0.515, 0.737], [0.502, 0.756], [0.505, 0.749], [0.498, 0.745], [0.496, 0.772], [0.570, 0.777]],
  abylai: [[0.250, 0.617], [0.231, 0.619], [0.226, 0.615], [0.243, 0.620], [0.256, 0.598]],
  panfilov: [[0.773, 0.622], [0.764, 0.621], [0.773, 0.617], [0.758, 0.609], [0.748, 0.618]],
  kazybek: [[0.234, 0.269], [0.226, 0.251], [0.247, 0.251], [0.256, 0.235]],
};

export function campusPoint(place: CampusPlace, rooms: Record<string, number[][]>[]): At & { room: string; spot?: string } {
  const { side, floor: f } = place, s = spotOf(place.room);
  if (s?.f === f) return { f, u: s.u!, v: s.v!, room: s.k, spot: s.k }; // "TB · 2 · Independence Hall"
  const room = roomOf(place.room);
  const exact = room ? rooms[f]?.[room]?.[0] : undefined;
  const [u, v] = exact ?? SIDE_POINTS[side][f - CAMPUS_SIDES[side].min];
  return { f, u, v, room: exact && room ? room : '' };
}

/** What a typed text means on the main map, for a route's start or end and "Show on map": an entrance by its name,
 *  a named place with a point (the canteen), a room where its number is printed, else its door on the graph, else its
 *  nearest numbered neighbour ("435 isn't on the plan: somewhere here", near: the room asked for). rooms: by floor, the
 *  room → where its number is printed; doors: the graph's points; ar: the plan's height to its width */
export function locate(text: string, rooms: Record<string, number[][]>[], doors: Door[], ar: number): (At & { room: string; spot?: string; near?: string }) | null {
  const campus = campusPlace(text);
  if (campus) return campusPoint(campus, rooms);
  const x = doors.find((n) => n.k === 'x' && n.name === text.trim());
  if (x) return { f: x.f, u: x.u, v: x.v, room: x.name! };
  const s = spotOf(text);
  if (s?.f != null) return { f: s.f, u: s.u!, v: s.v!, room: s.k, spot: s.k };
  const r = roomOf(text) ?? s?.room ?? null, f = floorOf(r);
  if (!r || f == null) return null;
  const at = rooms[f]?.[r]?.[0], door = doors.find((n) => n.r?.includes(r));
  if (at) return { f, u: at[0], v: at[1], room: r };
  if (door) return { f: door.f, u: door.u, v: door.v, room: r };
  const nb = nearRooms(rooms[f] ?? {}, r, ar)[0];
  return nb ? { f, u: nb[1][0], v: nb[1][1], room: nb[0], near: r } : null;
}

/** What a tap on the main map means for a route's end: the entrance, the named place or the room whose number is
 *  nearest the finger, within reach (a fraction of the plan's width: a finger's size at the zoom on screen); else
 *  nothing, and the point itself is the end. An entrance or a named place wins over a room's number at the same reach */
export function tapAt(p: At, rooms: Record<string, number[][]>[], doors: Door[], ar: number, reach: number): { exit?: string; spot?: string; room?: string } | null {
  const d = (q: { u: number; v: number }) => Math.hypot(q.u - p.u, (q.v - p.v) * ar);
  const x = doors.filter((n) => n.k === 'x' && n.name && n.f === p.f && d(n) < reach).sort((a, b) => d(a) - d(b))[0];
  if (x) return { exit: x.name };
  const s = SPOTS.filter((s) => s.f === p.f && d({ u: s.u!, v: s.v! }) < reach).sort((a, b) => d({ u: a.u!, v: a.v! }) - d({ u: b.u!, v: b.v! }))[0];
  if (s) return { spot: s.k };
  let best = '', bd = reach;
  for (const [r, at] of Object.entries(rooms[p.f] ?? {})) for (const [u, v] of at) if (d({ u, v }) < bd) { bd = d({ u, v }); best = r; }
  return best ? { room: best } : null;
}
