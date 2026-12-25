// Main-building sides: a street's name or its two letters. Only after the letters may a room follow ("TB 305"): after a
// street's whole name a long number is a house. In sync with the server's campus_place parser (logic/evfields.py).
export const CAMPUS_SIDES = {
  tole: { min: 0, max: 5, aliases: /^(?:[t\u0442][b\u0431]|(?:t[oö]le|\u0442[\u043e\u04e9]\u043b\u0435)(?:[- ]?(?:b[iy]|\u0431\u0438))?)$/i },
  abylai: { min: 0, max: 4, aliases: /^(?:[a\u0430][b\u0431]|(?:ab[yi]?la[yi]|\u0430\u0431[\u044b\u0438]?\u043b\u0430\u0439)(?:[- ]?(?:k?han|\u0445\u0430\u043d\u0430?))?)$/i },
  panfilov: { min: 0, max: 4, aliases: /^(?:[p\u043f][f\u0444]|panfilova?|\u043f\u0430\u043d\u0444\u0438\u043b\u043e\u0432\u0430?)$/i },
  kazybek: { min: 1, max: 4, aliases: /^(?:[kq\u043a\u049b][b\u0431]|(?:[kq]az[yi]bek|[\u043a\u049b]\u0430\u0437[\u044b\u0438]\u0431\u0435\u043a)(?:[- ]?(?:b[iy]|\u0431\u0438))?)$/i },
} as const;

/** The editor's two fixed places, stored by these names (i18n's placeOf shows them in the reader's language). */
export const EVENT_BUILDINGS = { bldg2: 'Building 2', dorm: 'Dormitory' } as const;

export type CampusSide = keyof typeof CAMPUS_SIDES;
export const campusSides = Object.keys(CAMPUS_SIDES) as CampusSide[];
export type CampusPlace = { side: CampusSide; floor: number; room: string };

// "3", "3rd" (Russian and Kazakh endings too) and the word floor round it; what may stand between a wing and its floor ("TB3", "TB-3", "TB · 3")
const NTH = String.raw`([0-9])(?:-?(?:st|nd|rd|th|\u044b\u0439|\u043e\u0439|\u0439|\u043e\u043c|\u043c|\u0456\u043d\u0448\u0456|\u043d\u0448\u0456|\u0448\u0456|\u044b\u043d\u0448\u044b|\u043d\u0448\u044b|\u0448\u044b))?`;
const LEVEL = String.raw`(?:floor|fl\.?|\u044d\u0442\u0430\u0436[\u0430-\u044f]{0,2}|\u044d\u0442\.?|[\u043a\u049b]\u0430\u0431\u0430\u0442[\u0430-\u044f\u04d9\u0456]{0,3})`;
const GAP = String.raw`(?:\s*[·,/:.]\s*|-|\s+[-–]\s+|\s+)?`;
const ROOM = String.raw`(?:(?:room|aud|kab|cab|\u0430\u0443\u0434|\u043a\u0430\u0431)\.?\s*)?([1-57]\d\d[a-z\u0430-\u044f]?)`;
const SIDE_FLOOR = new RegExp(String.raw`^([^0-9·,]+?)${GAP}(?:${LEVEL}\s*)?${NTH}(?:\s*-?\s*${LEVEL})?(?:\s*·\s*(.+)|(?:\s*[,/]\s*|\s+)${ROOM})?$`, 'i');
const FLOOR_SIDE = new RegExp(String.raw`^${NTH}\s*-?\s*${LEVEL}\s*[·,]?\s*([^0-9·,]+)$`, 'i'); // "3rd floor, TB"
const SIDE_ROOM = new RegExp(String.raw`^([^0-9·,]+?)${GAP}${ROOM}$`, 'i'); // "TB 305"
const floorOfRoom = (room: string) => (room[0] === '7' ? 2 : Number(room[0])); // 7xx: Independence Hall's wing

/** A wing and a floor as people write them, in any of the three alphabets' ways, with a room or a hall after them */
export function campusPlace(place: string | null | undefined): CampusPlace | null {
  const text = place?.trim().replace(/\s+/g, ' ') ?? '';
  const find = (name: string, floor: number, room = '', code = false): CampusPlace | null => {
    const side = campusSides.find((k) => { const s = CAMPUS_SIDES[k]; return floor >= s.min && floor <= s.max && (!code || name.length === 2) && s.aliases.test(name); });
    return side ? { side, floor, room } : null;
  };
  let m = text.match(SIDE_FLOOR);
  if (m) return m[4] ? (floorOfRoom(m[4]) === Number(m[2]) ? find(m[1], Number(m[2]), m[4], true) : null) : find(m[1], Number(m[2]), m[3]);
  m = text.match(FLOOR_SIDE);
  if (m) return find(m[2], Number(m[1]));
  m = text.match(SIDE_ROOM);
  return m && find(m[1], floorOfRoom(m[2]), m[2], true);
}
