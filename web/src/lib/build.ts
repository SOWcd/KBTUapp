// A build on the students' Minecraft server: a forum post (topic 'mc') whose first line is its place. The server
// writes that line (logic/fchannel_post.py mc_head) and the app reads it back for its own chip: the two agree on it.
export const BUILD = 'mc';
export const WORLDS = ['overworld', 'nether', 'end'] as const;
export type World = (typeof WORLDS)[number];
export type Spot = { x: number; y: number; z: number; world: World };

const REACH = 30_000_000; // the game's own world border, the server's limit too
const NAMES = { nether: '\u041d\u0435\u0437\u0435\u0440', end: '\u042d\u043d\u0434' }; // as the channel says them (it speaks Russian)
const HEAD = /^⛏ KBTU SMP · X (-?\d+) Y (-?\d+) Z (-?\d+)(?: · ([^\n]+))?(?:\n\n|$)/;

/** The post's first line for this place, as the server will write it (my post's stand-in wears it meanwhile). */
export const headOf = (s: Spot): string => `⛏ KBTU SMP · X ${s.x} Y ${s.y} Z ${s.z}${s.world === 'overworld' ? '' : ` · ${NAMES[s.world]}`}`;

/** A build's place and its author's own words; null: the post has no such line. */
export function spotOf(body: string): { spot: Spot; words: string } | null {
  const m = HEAD.exec(body);
  if (!m) return null;
  const world = m[4] === NAMES.nether ? 'nether' : m[4] === NAMES.end ? 'end' : 'overworld';
  return { spot: { x: +m[1], y: +m[2], z: +m[3], world }, words: body.slice(m[0].length) };
}

/** What a player types or pastes: "120 64 -340", "120, 64, -340", "x 120 y 64 z -340", or the game's own copy of
 *  where I stand (F3+C: "/execute in minecraft:the_nether run tp @s 120.50 64.00 -340.25 90.00 0.00"), which names
 *  the world too. Whole blocks, as the game counts them (floor). null: not three numbers inside the world. */
export function readSpot(text: string): (Omit<Spot, 'world'> & { world?: World }) | null {
  const dim = /minecraft:(overworld|the_nether|the_end)/.exec(text)?.[1];
  const pasted = text.indexOf('@s');
  const n = (pasted < 0 ? text : text.slice(pasted + 2)).replace(/−/g, '-').match(/-?\d+(?:\.\d+)?/g)?.map((v) => Math.floor(+v)) ?? [];
  if (n.length < 3 || (pasted < 0 && n.length > 3) || n.slice(0, 3).some((v) => Math.abs(v) > REACH)) return null;
  return { x: n[0], y: n[1], z: n[2], ...(dim ? { world: dim === 'overworld' ? 'overworld' : dim === 'the_nether' ? 'nether' : 'end' } : {}) };
}

/** As it is pasted into the game ("/tp 120 64 -340"). */
export const spotText = (s: Spot): string => `${s.x} ${s.y} ${s.z}`;
