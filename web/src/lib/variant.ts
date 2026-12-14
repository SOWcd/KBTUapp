// A design shipped in several looks until the owner picks one from the screenshots: the first name is the default.
// Switch with `?v=kri:lift,friends:rows` in the address, in Telegram with the start link `?startapp=v_kri-lift_friends-rows`
// (kept on this phone; `?v=` or `startapp=v_` alone forgets them all).
// shortcut: a link switch, not a setting (as lib/ux.ts); the losing looks and their entry here go once the pick is made
const KEY = 'kbtu.variants';
const LOOKS = {
  kri: ['spark', 'lift', 'veil'],      // the assistant's opening and Back: screens/assistant/orb.ts
  friends: ['faces', 'rows'],          // screens/profile/Friends.svelte
  filter: ['sheet', 'menu', 'words'],  // ui/Filter.svelte: the Afisha's and the Clubs' one filter
  soon: ['poster', 'clean'],           // screens/afisha/Today26.svelte: the "Soon" rail's cards
  orgs: ['groups', 'shelves', 'list'], // screens/afisha/Clubs.svelte: the directory
  set: ['tidy', 'hub'],                // screens/profile/SettingsList.svelte
  checkin: ['dock', 'top'],            // screens/club/CheckIn.svelte: QR | Scanner at the thumb, or under Guests | Team
  // the Gallery, an album's page and the photo viewer (screens/afisha/Gallery.svelte, sheets/AlbumGrid, sheets/PhotoViewer):
  // classic as it shipped; library one wall of squares under the albums' covers, the places as chips; mosaic the photos
  // in their own shapes in rows, the albums as wide cards; days every event and place its own rounded block
  gallery: ['classic', 'library', 'mosaic', 'days'],
} as const;
type Name = keyof typeof LOOKS;

/** "kri:lift,friends:rows" (a start link's "kri-lift_friends-rows") -> the known picks alone */
export function parse(s: string): Partial<Record<Name, string>> {
  const out: Partial<Record<Name, string>> = {};
  for (const pair of s.split(/[,_]/)) {
    const [k, v] = pair.split(/[:-]/) as [Name, string];
    if ((LOOKS[k] as readonly string[] | undefined)?.includes(v)) out[k] = v;
  }
  return out;
}

let picked: Partial<Record<Name, string>> | null = null;
function read(): Partial<Record<Name, string>> {
  if (picked) return picked;
  try {
    const u = new URLSearchParams(location.search), q = u.get('v') ?? /^v_(.*)$/.exec(u.get('tgWebAppStartParam') ?? '')?.[1];
    if (q != null) localStorage.setItem(KEY, q);
    picked = parse(localStorage.getItem(KEY) ?? '');
  } catch { picked = {}; }
  return picked;
}
export const variant = <N extends Name>(name: N): (typeof LOOKS)[N][number] => (read()[name] ?? LOOKS[name][0]) as (typeof LOOKS)[N][number];
