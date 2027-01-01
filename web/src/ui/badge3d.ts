// The medals as enamel badges (ui/Medal), each with its own outline, cloisonné cells of
// glossy enamel between wires of the level's metal, a true edge and a struck back. One small WebGL program of our own
// (no three.js): the drawing below is rasterised once into a colour map and a relief (wires round as a tube, enamel
// swelling between them), then lit per pixel by a drawn studio, so the light travels as the badge turns. The same code
// paints the still pictures a row shows (public/medals/, made off-line from here). This lazy chunk loads only on a
// badge's own screen.

// A drawing, in a -100..100 box, y down. `out` the outline (closed; several paths join). Cells in painter's order:
// [fill, path, place?]: fill a colour (the path's edge is a wire), '~colour~width' a band of enamel along the path
// between two wires, 'M' solid metal, '' a wire alone. place: [sx, sy, tx, ty].
type Cell = [string, string, number[]?];
type Art = { out: string; base: string; cells: Cell[] };

const FLAME = 'M2-96C14-66 62-42 62 18C62 62 34 94 0 94C-34 94-62 62-62 18C-62-8-48-26-36-46C-32-30-24-20-14-18C-24-50-12-78 2-96Z';
const STAR5 = 'M0-40 11.8-16.2 38-12.4 19 6.2 23.5 32.4 0 20-23.5 32.4-19 6.2-38-12.4-11.8-16.2Z';
const BIG = 'M0-96C16-44 44-16 96 0C44 16 16 44 0 96C-16 44-44 16-96 0C-44-16-16-44 0-96Z';
const DOT = (x: number, y: number, r: number) => `M${x - r} ${y}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0Z`;
const band = (c: string, w: number) => `~${c}~${w}`;
// a round badge's scalloped rim: n lobes on a circle
const ROSETTE = (n: number, r: number, lobe: number) => {
  let d = '';
  for (let i = 0; i < n; i++) {
    const a = (i / n) * 2 * Math.PI - Math.PI / 2, b = ((i + 1) / n) * 2 * Math.PI - Math.PI / 2;
    d += `${i ? '' : `M${(r * Math.cos(a)).toFixed(1)} ${(r * Math.sin(a)).toFixed(1)}`}A${lobe} ${lobe} 0 0 1 ${(r * Math.cos(b)).toFixed(1)} ${(r * Math.sin(b)).toFixed(1)}`;
  }
  return d + 'Z';
};
const WINDOW = 'M-66-74H30C36-74 40-70 42-64C46-50 52-44 66-40C72-38 76-34 76-28V56a22 22 0 0 1-22 22H-66a22 22 0 0 1-22-22V-52a22 22 0 0 1 22-22Z';
const HEART = 'M0 88C-88 30-98-18-82-54C-64-90-16-86 0-46C16-86 64-90 82-54C98-18 88 30 0 88Z';
const GLINT = 'M70-98C73-79 79-73 98-70C79-67 73-61 70-42C67-61 61-67 42-70C61-73 67-79 70-98Z';

const PINK = '#f2357f', LIME = '#b4e41a', CYAN = '#1fd3d6', ORANGE = '#ff7a1a', YELLOW = '#ffcf1f', RED = '#ee3340', VIOLET = '#7a48f5',
  BLUE = '#2b66ea', NAVY = '#1a2254', WHITE = '#eef1f4', COAL = '#262d36';

export const ART: Record<string, Art> = {
  // Meeting of the century: an order's star of two halves, yours and the app's maker's, joined at one bright point
  creator_found: { out: BIG + 'M-56-56L0-40L56-56L40 0L56 56L0 40L-56 56L-40 0Z', base: YELLOW, cells: [
    [BLUE, 'M0-96V96C-16 44-44 16-96 0C-44-16-16-44 0-96Z'],
    [PINK, 'M0-96C16-44 44-16 96 0C44 16 16 44 0 96Z'],
    [WHITE, DOT(0, 0, 17)],
  ] },
  // Streak: a fire kept alight week after week: a flame inside a flame inside a flame
  streak: { out: FLAME, base: RED, cells: [
    [ORANGE, FLAME, [-0.72, 0.72, 0, 19.5]],
    [YELLOW, FLAME, [0.44, 0.44, 0, 45.5]],
  ] },
  // Season ticket: the ticket scanned at the door, event after event
  regular: { out: 'M-70-78H17a13 13 0 0 0 26 0H70a18 18 0 0 1 18 18V60a18 18 0 0 1-18 18H43a13 13 0 0 0-26 0H-70a18 18 0 0 1-18-18V-60a18 18 0 0 1 18-18Z', base: VIOLET, cells: [
    [band(PINK, 24), 'M-112 32L22-89'], [band(ORANGE, 24), 'M-80 67L54-54'], [band(YELLOW, 24), 'M-48 102L86-19'],
    [NAVY, 'M30-100H110V100H30Z'],
    ['M', DOT(30, -44, 4.5)], ['M', DOT(30, -22, 4.5)], ['M', DOT(30, 0, 4.5)], ['M', DOT(30, 22, 4.5)], ['M', DOT(30, 44, 4.5)],
    [band(WHITE, 5), 'M50-34V34'], [band(WHITE, 5), 'M68-34V34'],
  ] },
  // Vibe coder: the prompt you typed and the spark that wrote the rest
  coder: { out: WINDOW + GLINT, base: COAL, cells: [
    [CYAN, 'M-100-100H60V-50H-100Z'],
    [band(LIME, 22), 'M-54-22L-14 10L-54 42'],
    [band(PINK, 20), 'M12 42H46'],
    [YELLOW, GLINT],
  ] },
  // Early bird: the bird itself, at the door before the sun is up, dawn on its wing
  first_in: { out: 'M94-22C70-52 40-74 4-74C-44-74-78-40-78 4L-98 60L-50 52C-30 76 0 84 24 80C58 74 76 44 76 10C76 2 75-4 73-10Z', base: CYAN, cells: [
    [WHITE, 'M-50 52C-30 76 0 84 24 80C58 74 76 44 76 10C40 44 0 56-50 52Z'],
    [ORANGE, 'M40-10C34 36-10 56-98 60L-78 4C-52 16-26 4-6-14C8-26 40-30 40-10Z'],
    [YELLOW, 'M24-4C18 24-10 40-70 44C-44 36-22 22-4 0C6-12 24-14 24-4Z'],
    [YELLOW, 'M73-10L94-22L64-38Z'],
    ['M', DOT(42, -38, 5)],
  ] },
  // Forum streak: your own words, day after day: the flame inside what you say
  forum: { out: 'M-54-84H54a34 34 0 0 1 34 34V10a34 34 0 0 1-34 34H-4L-50 88V44H-54a34 34 0 0 1-34-34V-50a34 34 0 0 1 34-34Z', base: BLUE, cells: [
    [CYAN, 'M-50-68H50a22 22 0 0 1 22 22V6a22 22 0 0 1-22 22H-50a22 22 0 0 1-22-22V-46a22 22 0 0 1 22-22Z'],
    [ORANGE, FLAME, [0.47, 0.47, 0, -19]],
    [YELLOW, FLAME, [-0.25, 0.25, 0, 1.5]],
  ] },
  // First 500: one of the five hundred who were here first
  first50: { out: ROSETTE(12, 86, 24), base: VIOLET, cells: [
    [NAVY, DOT(0, 0, 67)],
    [band(YELLOW, 10), 'M-31-24H-51L-53.5-3C-49-7-31-8-31 9C-31 18-38 24-45 24C-50 24-54 21-55.5 17', [1, 1, 2, 10]],
    [band(YELLOW, 10), 'M-13-11a13 13 0 0 1 26 0V11a13 13 0 0 1-26 0Z', [1, 1, 1, 10]], [band(YELLOW, 10), 'M29-11a13 13 0 0 1 26 0V11a13 13 0 0 1-26 0Z', [1, 1, 0, 10]],
    ['M', STAR5, [0.4, 0.4, 0, -40]],
  ] },
  // Bright idea: the bulb that lit when your idea shipped
  ideas: { out: 'M-24 40C-28 20-60 6-60-30C-60-66-33-92 0-92C33-92 60-66 60-30C60 6 28 20 24 40ZM-30 36H30V72a8 8 0 0 1-8 8H-22a8 8 0 0 1-8-8ZM-15 76H15L8 94H-8Z', base: YELLOW, cells: [
    [WHITE, 'M-44-30C-46-58-28-76-6-78C-26-66-34-50-34-30Z'],
    [band(ORANGE, 11), 'M-16 40V2C-16-18 16-18 16 2V40'],
    [NAVY, 'M-40 36H40V100H-40Z'], ['', 'M-40 50H40'], ['', 'M-40 64H40'],
    ['M', 'M-15 76H15L8 94H-8Z'],
  ] },
  // Recruiter: the call that brought your friends in
  referral: { out: 'M-86-24H-54L22-70C32-76 44-70 44-60V60C44 70 32 76 22 70L-54 24H-86a8 8 0 0 1-8-8V-16a8 8 0 0 1 8-8ZM-52 18H-28L-20 58a10 10 0 0 1-10 12H-40a10 10 0 0 1-10-9ZM54-30C66-18 66 18 54 30L62 38C80 20 80-20 62-38ZM70-52C90-30 90 30 70 52L78 60C100 34 100-34 78-60Z', base: RED, cells: [
    [band(YELLOW, 16), 'M-16-60V60'],
    [WHITE, 'M22-80H48V80H22Z'],
    [NAVY, 'M-100-30H-54V30H-100Z'], [NAVY, 'M-52 24H-28L-20 58a10 10 0 0 1-10 12H-40a10 10 0 0 1-10-9Z'],
    [CYAN, 'M54-30C66-18 66 18 54 30L62 38C80 20 80-20 62-38Z'], [CYAN, 'M70-52C90-30 90 30 70 52L78 60C100 34 100-34 78-60Z'],
  ] },
  // Bug hunter: the bug itself, caught
  bugs: { out: 'M0-50C44-50 78-20 78 18C78 62 42 92 0 92C-42 92-78 62-78 18C-78-20-44-50 0-50ZM-34-42C-34-72-18-84 0-84C18-84 34-72 34-42Z', base: RED, cells: [
    [COAL, 'M-34-40C-34-72-18-84 0-84C18-84 34-72 34-40C22-48 12-50 0-50C-12-50-22-48-34-40Z'], [WHITE, DOT(-14, -66, 6.5)], [WHITE, DOT(14, -66, 6.5)],
    ['', 'M0-50V96'],
    [COAL, DOT(-40, -2, 13)], [COAL, DOT(40, -2, 13)], [COAL, DOT(-32, 50, 11)], [COAL, DOT(32, 50, 11)], [COAL, DOT(-14, -34, 7)], [COAL, DOT(14, -34, 7)],
  ] },
  // Couch critic: the couch you judge from
  critic: { out: 'M-70-40a16 16 0 0 1 16-16H54a16 16 0 0 1 16 16V4H-70ZM-96-6a18 18 0 0 1 36 0V60H-96ZM60-6a18 18 0 0 1 36 0V60H60ZM-96 8H96V56a10 10 0 0 1-10 10H-86a10 10 0 0 1-10-10ZM-84 60H-66L-70 84H-80ZM66 60H84L80 84H70Z', base: VIOLET, cells: [
    [PINK, 'M-70-40a16 16 0 0 1 16-16H54a16 16 0 0 1 16 16V4H-70Z'], ['', 'M0-56V40'],
    [PINK, 'M-60 4H60V36a6 6 0 0 1-6 6H-54a6 6 0 0 1-6-6Z'],
    ['M', 'M-84 66H-66L-70 84H-80Z'], ['M', 'M66 66H84L80 84H70Z'],
  ] },
  // Attendance required: the meeting's day, ticked
  dmp: { out: 'M-74-70H74a14 14 0 0 1 14 14V76a14 14 0 0 1-14 14H-74a14 14 0 0 1-14-14V-56a14 14 0 0 1 14-14ZM-48-94a9 9 0 0 1 18 0V-56H-48ZM30-94a9 9 0 0 1 18 0V-56H30Z', base: WHITE, cells: [
    [RED, 'M-100-100H100V-30H-100Z'],
    ['M', 'M-48-94a9 9 0 0 1 18 0V-50H-48Z'], ['M', 'M30-94a9 9 0 0 1 18 0V-50H30Z'],
    [band(BLUE, 18), 'M-40 28L-12 54L42 0'],
  ] },
  // Seasons: all four of them, with you at each
  season: { out: DOT(0, -44, 48) + DOT(44, 0, 48) + DOT(0, 44, 48) + DOT(-44, 0, 48), base: LIME, cells: [
    [YELLOW, 'M0 0L100-100V100Z'], [ORANGE, 'M0 0L100 100H-100Z'], [CYAN, 'M0 0L-100 100V-100Z'],
    [WHITE, 'M0-34C3-9 9-3 34 0C9 3 3 9 0 34C-3 9-9 3-34 0C-9-3-3-9 0-34Z'],
  ] },
  // Soul of the party: a heart given to every event, and one inside it
  soul: { out: HEART, base: RED, cells: [
    [PINK, HEART, [0.6, 0.6, 0, 10]],
    [WHITE, HEART, [0.24, 0.24, 0, 20]],
  ] },
  // Patron: a cut stone, what your gift is worth to the app
  sponsor: { out: 'M-40-70H40L92-22L0 88L-92-22Z', base: BLUE, cells: [
    [WHITE, 'M-40-70L-92-22H-20Z'], [CYAN, 'M-40-70L-20-22H20L40-70Z'],
    [CYAN, 'M0 88L-20-22H20Z'], [NAVY, 'M0 88L20-22H92Z'],
  ] },
  // Teambuilding thunder: the storm a club's own people make together
  team: { out: 'M-58 20C-84 20-96 2-96-16C-96-38-78-52-58-50C-54-76-30-90-6-88C18-86 34-72 40-54C64-62 92-46 92-18C92 6 74 20 54 20ZM-4 8H36L16 42H38L-20 98L-6 56H-28Z', base: WHITE, cells: [
    [CYAN, 'M-100-4H100V40H-100Z'],
    [YELLOW, 'M-4 8H36L16 42H38L-20 98L-6 56H-28Z'],
  ] },
  // Anthem: KBTU's anthem, heard to its last note
  anthem: { out: 'M-76 20C-76-40-42-82 0-82S76-40 76 20H60C60-30 32-64 0-64S-60-30-60 20ZM-94 14a14 14 0 0 1 14-14H-52a10 10 0 0 1 10 10V76a10 10 0 0 1-10 10H-80a14 14 0 0 1-14-14ZM94 14a14 14 0 0 0-14-14H52a10 10 0 0 0-10 10V76a10 10 0 0 0 10 10H80a14 14 0 0 0 14-14ZM-24 38a16 13 0 1 0 32 0V-16C16-10 24-4 26 8C30-8 24-22 8-36H-4V28a16 13 0 0 0-20 10Z', base: VIOLET, cells: [
    ['M', 'M-76 20C-76-40-42-82 0-82S76-40 76 20H60C60-30 32-64 0-64S-60-30-60 20Z'],
    [COAL, 'M-58 0H-40V100H-58Z'], [COAL, 'M40 0H58V100H40Z'],
    [YELLOW, 'M-24 38a16 13 0 1 0 32 0V-16C16-10 24-4 26 8C30-8 24-22 8-36H-4V28a16 13 0 0 0-20 10Z'],
  ] },
  // Sunday: inside when KBTU is locked
  sunday: { out: 'M-44-20V-44C-44-72-24-92 0-92S44-72 44-44V-20H26V-44C26-60 14-74 0-74S-26-60-26-44V-20ZM-62-26H62a14 14 0 0 1 14 14V76a14 14 0 0 1-14 14H-62a14 14 0 0 1-14-14V-12a14 14 0 0 1 14-14Z', base: BLUE, cells: [
    ['M', 'M-44-18V-44C-44-72-24-92 0-92S44-72 44-44V-18H26V-44C26-60 14-74 0-74S-26-60-26-44V-18Z'],
    [NAVY, 'M-100 56H100V100H-100Z'],
    [COAL, DOT(0, 14, 14) + 'M-7 20H7L11 50H-11Z'],
  ] },
  // Fuel: a star gifted to keep the app running
  supporter: { out: 'M0-83L27.1-28.3L87.4-19.5L43.7 23.3L54.1 83.5L0 55L-54.1 83.5L-43.7 23.3L-87.4-19.5L-27.1-28.3Z', base: YELLOW, cells: [
    [ORANGE, 'M0 9L0-83L27.1-28.3ZM0 9L87.4-19.5L43.7 23.3ZM0 9L54.1 83.5L0 55ZM0 9L-54.1 83.5L-43.7 23.3ZM0 9L-87.4-19.5L-27.1-28.3Z'],
  ] },
  // Club founder: the club you launched
  club_founder: { out: 'M0-96C30-70 40-36 40 10V50H-40V10C-40-36-30-70 0-96ZM-40 6L-74 42V74L-40 56ZM40 6L74 42V74L40 56ZM-24 48H24L18 66H-18ZM-16 66H16C16 80 8 90 0 98C-8 90-16 80-16 66Z', base: WHITE, cells: [
    [RED, 'M-100-100H100V-52H-100Z'],
    [CYAN, DOT(0, -12, 17)],
    [RED, 'M-40 6L-74 42V74L-40 56Z'], [RED, 'M40 6L74 42V74L40 56Z'],
    ['M', 'M-24 50H24L18 66H-18Z'],
    [ORANGE, 'M-16 66H16C16 80 8 90 0 98C-8 90-16 80-16 66Z'],
  ] },
  // A laugh with the maker: the face that laughed with you
  creator_laugh: { out: 'M-82-66C-40-86 40-86 82-66C90-8 66 60 0 90C-66 60-90-8-82-66Z', base: YELLOW, cells: [
    [band(COAL, 10), 'M-54-28C-46-44-28-44-20-28'], [band(COAL, 10), 'M20-28C28-44 46-44 54-28'],
    [COAL, 'M-44 2H44C44 34 24 56 0 56C-24 56-44 34-44 2Z'], [PINK, 'M-24 48C-16 38 16 38 24 48C16 54 8 56 0 56C-8 56-16 54-24 48Z'],
    [CYAN, 'M-66-10C-58 4-54 12-60 18C-66 24-76 18-74 10C-72 4-68-2-66-10Z'], [CYAN, 'M66-10C58 4 54 12 60 18C66 24 76 18 74 10C72 4 68-2 66-10Z'],
  ] },
  // Activist: the microphone you spoke into
  activist: { out: 'M-34-58a34 34 0 0 1 68 0V-6a34 34 0 0 1-68 0ZM-56-20H-42V-6a42 42 0 0 0 84 0V-20H56V-6a56 56 0 0 1-49 55.6V74H30V90H-30V74H-7V49.6A56 56 0 0 1-56-6Z', base: PINK, cells: [
    ['', 'M-40-64H40'], ['', 'M-40-44H40'], ['', 'M-40-24H40'], ['', 'M0-96V-10'],
    [NAVY, 'M-40-10H40V40H-40Z'],
    ['M', 'M-56-20H-42V-6a42 42 0 0 0 84 0V-20H56V-6a56 56 0 0 1-49 55.6V74H30V90H-30V74H-7V49.6A56 56 0 0 1-56-6Z'],
  ] },
};

// metal as [bright, deep] reflections (linear-ish): bronze, silver, gold, legend's anodised titanium
const METAL: Record<string, number[][]> = {
  b: [[0.95, 0.56, 0.36], [0.42, 0.17, 0.08]], s: [[0.95, 0.96, 1.0], [0.36, 0.4, 0.5]],
  g: [[1.0, 0.8, 0.36], [0.62, 0.3, 0.04]], l: [[0.78, 0.86, 1.0], [0.42, 0.2, 0.78]],
};
const WIRE = 6.4, RIM = 8, THICK = 0.075; // wire and rim width in box units; half the badge's thickness in half-widths
const DIST = 6.5; // the eye, in half-widths

const VS = `attribute vec3 p; attribute vec3 nm; uniform mat3 R; uniform float S; varying vec3 vP; varying vec3 vN; varying vec2 vUv;
void main() { vec3 q = R * p; vP = q; vN = R * nm; vUv = vec2(p.x * .5 + .5, .5 - p.y * .5);
  float w = ${DIST.toFixed(1)} - q.z; gl_Position = vec4(q.xy * ${DIST.toFixed(1)} / S, -q.z * .3 * w, w); }`;
// the studio: a wide soft box up and to the left, a strip on the right, a low kicker, a dark floor line; metal mirrors
// it, enamel is its colour under a clear glaze that mirrors it faintly
const FS = `precision highp float; varying vec3 vP; varying vec3 vN; varying vec2 vUv;
uniform sampler2D A; uniform sampler2D B; uniform mat3 R; uniform int mode; uniform vec3 hi; uniform vec3 lo;
float env(vec3 r) {
  float sky = mix(.1, .62, smoothstep(-.35, .9, r.y));
  float key = smoothstep(.55, .93, dot(r, normalize(vec3(-.5, .62, .6)))) * 1.9;
  float strip = exp(-pow((r.x - .72) / .2, 2.)) * smoothstep(-.5, .5, r.y) * .95;
  float kick = smoothstep(.72, .97, dot(r, normalize(vec3(-.78, -.42, .3)))) * .5;
  float line = exp(-pow((r.y + .06) / .14, 2.)) * .2;
  return max(0., sky + key + strip + kick - line);
}
void main() {
  vec3 n = normalize(vN); float metal = 1., ao = 1., alpha = 1.; vec3 alb = vec3(0.);
  if (mode < 2) {
    vec4 a = texture2D(A, vUv), b = texture2D(B, vUv);
    alpha = a.a; if (alpha < .02) discard;
    vec2 xy = b.rg * 2. - 1.; n = vec3(xy, sqrt(max(.04, 1. - dot(xy, xy)))); if (mode == 1) n.z = -n.z;
    n = normalize(R * n); metal = b.b; ao = b.a; alb = a.rgb / max(alpha, .02); alb *= alb * (1.12 - .24 * vUv.y);
  }
  vec3 v = normalize(vec3(0., 0., ${DIST.toFixed(1)}) - vP), r = reflect(-v, n);
  float e = env(r), f = pow(1. - max(dot(n, v), 0.), 5.);
  float lit = max(dot(n, normalize(vec3(-.4, .55, .74))), 0.);
  float em = mix(e, .3 + 1. * lit * lit, .62); // satin: half mirror, half its own soft light
  vec3 m = mix(lo, hi, smoothstep(.1, 1., em)) * em * 1.2 + f * .2; if (mode == 2) m *= .8;
  vec3 en = alb * (.56 + .6 * lit) * ao + (.025 + .3 * f) * e;
  vec3 c = mix(en, m, metal);
  c = c / (1. + .22 * c); gl_FragColor = vec4(sqrt(c) * alpha, alpha);
}`;

// squared Euclidean distance to the nearest zero of f, in place (Felzenszwalb), rows then columns
function edt(f: Float32Array, n: number) {
  const d = new Float32Array(n), v = new Int32Array(n), z = new Float32Array(n + 1), g = new Float32Array(n);
  const pass = (at: number, step: number) => {
    for (let i = 0; i < n; i++) g[i] = f[at + i * step];
    let k = 0; v[0] = 0; z[0] = -1e20; z[1] = 1e20;
    for (let q = 1; q < n; q++) {
      let s = 0;
      do { const p = v[k]; s = (g[q] + q * q - (g[p] + p * p)) / (2 * q - 2 * p); } while (s <= z[k] && --k >= 0);
      k++; v[k] = q; z[k] = s; z[k + 1] = 1e20;
    }
    k = 0;
    for (let q = 0; q < n; q++) { while (z[k + 1] < q) k++; const p = v[k]; d[q] = (q - p) * (q - p) + g[p]; }
    for (let i = 0; i < n; i++) f[at + i * step] = d[i];
  };
  for (let x = 0; x < n; x++) pass(x, n);
  for (let y = 0; y < n; y++) pass(y * n, 1);
}

const sheet = (n: number) => { const c = document.createElement('canvas'); c.width = c.height = n; const g = c.getContext('2d', { willReadFrequently: true })!; g.setTransform(n / 200, 0, 0, n / 200, n / 2, n / 2); g.lineJoin = g.lineCap = 'round'; return g; };
const place = (g: CanvasRenderingContext2D, n: number, m?: number[]) => g.setTransform((n / 200) * (m?.[0] ?? 1), 0, 0, (n / 200) * (m?.[1] ?? 1), n / 2 + (n / 200) * (m?.[2] ?? 0), n / 2 + (n / 200) * (m?.[3] ?? 0));

// the level struck on the back: a Roman numeral as bars, else a star
function markPath(mark: string): [string, number[]] {
  const cs = [...mark].filter((c) => 'IVX'.includes(c));
  if (!cs.length) return [STAR5, [0.6, 0.6, 0, 0]];
  let x = 0, d = '';
  for (const c of cs) {
    if (c === 'I') { d += `M${x} -16V16`; x += 14; }
    else { d += c === 'V' ? `M${x} -16L${x + 9} 16L${x + 18} -16` : `M${x} -16L${x + 18} 16M${x + 18} -16L${x} 16`; x += 32; }
  }
  return [d, [1.5, 1.5, (-(x - 14) / 2) * 1.5, 0]];
}

// one side as two textures: colour (alpha the outline) and relief (normal x, y; metal; shade)
function maps(art: Art, n: number, back: string | null) {
  const out = new Path2D(art.out), u = n / 200;
  const col = sheet(n), met = sheet(n);
  col.fillStyle = back === null ? art.base : '#000'; col.fill(out);
  col.save(); col.clip(out); met.save(); met.clip(out);
  met.strokeStyle = met.fillStyle = '#fff';
  const cells: Cell[] = back === null ? art.cells : [['', ...markPath(back)]];
  const wire = back === null ? WIRE : WIRE * 0.8;
  for (const [fill, d, m] of cells) {
    const p = new Path2D(d), s = Math.abs(m?.[0] ?? 1);
    place(col, n, m); place(met, n, m);
    if (fill[0] === '~') { // a band: its colour along the path, a wire on each side (what lay under it goes)
      const [, c, w] = fill.split('~');
      col.strokeStyle = c; col.lineWidth = +w / s; col.stroke(p);
      met.lineWidth = (+w + wire) / s; met.stroke(p);
      met.globalCompositeOperation = 'destination-out'; met.lineWidth = (+w - wire) / s; met.stroke(p); met.globalCompositeOperation = 'source-over';
      continue;
    }
    if (fill === 'M') met.fill(p);
    else if (fill) { col.fillStyle = fill; col.fill(p); met.globalCompositeOperation = 'destination-out'; met.fill(p); met.globalCompositeOperation = 'source-over'; }
    met.lineWidth = wire / s; met.stroke(p);
  }
  col.restore(); met.restore();
  const cd = col.getImageData(0, 0, n, n), md = met.getImageData(0, 0, n, n).data, N = n * n;
  const din = new Float32Array(N), dout = new Float32Array(N), h = new Float32Array(N), t = new Float32Array(N);
  // the rim: whatever lies within its width of the outside (true for joined outlines too)
  for (let i = 0; i < N; i++) din[i] = cd.data[i * 4 + 3] > 127 ? 1e12 : 0;
  edt(din, n);
  for (let i = 0; i < N; i++) {
    const d = Math.sqrt(din[i]);
    let on = RIM * u - d + 0.5;
    if (back !== null) on = Math.max(on, wire * u * 0.5 - Math.abs(d - 15 * u) + 0.5); // the back: one more line inside the rim
    md[i * 4 + 3] = Math.max(md[i * 4 + 3], 255 * Math.min(1, Math.max(0, on)));
  }
  for (let i = 0; i < N; i++) { const on = md[i * 4 + 3] > 127; din[i] = on ? 1e12 : 0; dout[i] = on ? 0 : 1e12; }
  edt(din, n); edt(dout, n);
  const half = (WIRE * u) / 2, swell = 7 * u, on = (i: number) => md[i * 4 + 3] > 127;
  // enamel: sunk at its wires, swelling to a flat cushion; smoothed wide, so no crease runs down a cell's middle
  if (back === null) {
    for (let i = 0; i < N; i++) h[i] = half * 0.95 * (1 - Math.exp(-Math.sqrt(dout[i]) / swell));
    const r = Math.max(1, Math.round(2.2 * u)), box = (src: Float32Array, dst: Float32Array, step: number, line: number) => {
      for (let l = 0; l < n; l++) {
        let sum = 0; const at = l * line;
        for (let i = -r; i <= r; i++) sum += src[at + Math.min(n - 1, Math.max(0, i)) * step];
        for (let i = 0; i < n; i++) { dst[at + i * step] = sum / (2 * r + 1); sum += src[at + Math.min(n - 1, i + r + 1) * step] - src[at + Math.max(0, i - r) * step]; }
      }
    };
    for (let k = 0; k < 2; k++) { box(h, t, 1, n); box(t, h, n, 1); }
  }
  for (let i = 0; i < N; i++) if (on(i)) { const q = 1 - Math.min(1, (Math.sqrt(din[i]) - 0.5) / half); h[i] = Math.max(h[i], half * 0.2) + half * 0.62 * (1 - q * q * q * q); } // a strip with a flat top and soft shoulders
  for (let k = 0; k < 2; k++) { // soften the stairs of the mask: 1-2-1 across, then down
    for (let i = 1; i < N - 1; i++) t[i] = (h[i - 1] + 2 * h[i] + h[i + 1]) / 4;
    for (let i = n; i < N - n; i++) h[i] = (t[i - n] + 2 * t[i] + t[i + n]) / 4;
  }
  const rel = new Uint8Array(N * 4);
  for (let y = 1; y < n - 1; y++) for (let x = 1; x < n - 1; x++) {
    const i = y * n + x, gx = (h[i + 1] - h[i - 1]) / 2, gy = (h[i + n] - h[i - n]) / 2, l = 1 / Math.sqrt(gx * gx + gy * gy + 1);
    rel[i * 4] = 127.5 - 127.5 * gx * l; rel[i * 4 + 1] = 127.5 + 127.5 * gy * l;
    rel[i * 4 + 2] = back === null ? md[i * 4 + 3] : 255;
    rel[i * 4 + 3] = back === null ? 255 * (0.78 + 0.22 * Math.min(1, Math.sqrt(dout[i]) / (4 * u))) : 255;
  }
  return { col: cd, rel };
}

// the outline as points, for the edge
function outline(d: string, count: number) {
  const pts: number[][] = [];
  for (const sub of d.split(/(?=M)/)) {
    const el = document.createElementNS('http://www.w3.org/2000/svg', 'path'); el.setAttribute('d', sub);
    const len = el.getTotalLength(), k = Math.max(24, Math.round((count * len) / 500)), loop: number[] = [];
    for (let i = 0; i < k; i++) { const q = el.getPointAtLength((i / k) * len); loop.push(q.x / 100, -q.y / 100); }
    pts.push(loop);
  }
  return pts;
}

/** One badge on a canvas: `draw(yaw, pitch)` in degrees. Throws without WebGL. */
export function badge(canvas: HTMLCanvasElement, code: string, metal: string, mark: string, n: number, S: number) {
  const gl = canvas.getContext('webgl', { alpha: true, antialias: true, premultipliedAlpha: true, powerPreference: 'low-power' });
  if (!gl) throw new Error('no webgl');
  const art = ART[code];
  const sh = (type: number, src: string) => { const s = gl.createShader(type)!; gl.shaderSource(s, src); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s) ?? 'shader'); return s; };
  const prog = gl.createProgram()!;
  gl.attachShader(prog, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, FS)); gl.linkProgram(prog); gl.useProgram(prog);
  const U = (k: string) => gl.getUniformLocation(prog, k);
  const tex = (unit: number, data: ImageData | Uint8Array) => {
    const t = gl.createTexture(); gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, t);
    if (data instanceof Uint8Array) gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, n, n, 0, gl.RGBA, gl.UNSIGNED_BYTE, data);
    else { gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, data); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false); }
    gl.generateMipmap(gl.TEXTURE_2D); // n is a power of two
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    return t;
  };
  const front = maps(art, n, null), rear = maps(art, n, mark);
  tex(0, front.col); tex(1, front.rel); tex(2, rear.col); tex(3, rear.rel);

  // two faces and the wall between them
  const v: number[] = [];
  const quad = (z: number) => { for (const [x, y] of [[-1, -1], [1, -1], [1, 1], [-1, -1], [1, 1], [-1, 1]]) v.push(x, y, z, 0, 0, z > 0 ? 1 : -1); };
  quad(THICK); quad(-THICK);
  const wallAt = v.length / 6;
  for (const loop of outline(art.out, 260)) {
    const k = loop.length / 2;
    let area = 0;
    for (let i = 0; i < k; i++) { const j = (i + 1) % k; area += loop[i * 2] * loop[j * 2 + 1] - loop[j * 2] * loop[i * 2 + 1]; }
    const o = area > 0 ? 1 : -1; // outward whatever way the path runs
    const nrm = (i: number) => { const a = (i + k - 1) % k, b = (i + 1) % k, tx = loop[b * 2] - loop[a * 2], ty = loop[b * 2 + 1] - loop[a * 2 + 1], l = Math.hypot(tx, ty) || 1; return [(o * ty) / l, (-o * tx) / l]; };
    for (let i = 0; i < k; i++) {
      const j = (i + 1) % k, [ax, ay] = [loop[i * 2], loop[i * 2 + 1]], [bx, by] = [loop[j * 2], loop[j * 2 + 1]], na = nrm(i), nb = nrm(j);
      const z = THICK;
      const A1 = [ax, ay, z, na[0], na[1], 0], A0 = [ax, ay, -z, na[0], na[1], 0], B1 = [bx, by, z, nb[0], nb[1], 0], B0 = [bx, by, -z, nb[0], nb[1], 0];
      v.push(...A1, ...A0, ...B1, ...B1, ...A0, ...B0);
    }
  }
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(v), gl.STATIC_DRAW);
  const ap = gl.getAttribLocation(prog, 'p'), an = gl.getAttribLocation(prog, 'nm');
  gl.enableVertexAttribArray(ap); gl.vertexAttribPointer(ap, 3, gl.FLOAT, false, 24, 0);
  gl.enableVertexAttribArray(an); gl.vertexAttribPointer(an, 3, gl.FLOAT, false, 24, 12);
   gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  const [hi, lo] = METAL[metal] ?? METAL.g;
  gl.uniform3fv(U('hi'), hi); gl.uniform3fv(U('lo'), lo); gl.uniform1f(U('S'), S);
  const uR = U('R'), uMode = U('mode'), uA = U('A'), uB = U('B');

  return {
    draw(yaw: number, pitch: number) {
      const a = (yaw * Math.PI) / 180, b = (pitch * Math.PI) / 180, ca = Math.cos(a), sa = Math.sin(a), cb = Math.cos(b), sb = Math.sin(b);
      gl.uniformMatrix3fv(uR, false, [ca, sa * sb, -sa * cb, 0, cb, sb, sa, -ca * sb, ca * cb]); // column-major: pitch about x after yaw about y
      gl.viewport(0, 0, canvas.width, canvas.height);
      gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.enable(gl.DEPTH_TEST); gl.uniform1i(uMode, 2); gl.drawArrays(gl.TRIANGLES, wallAt, v.length / 6 - wallAt);
      gl.disable(gl.DEPTH_TEST); // the face I see lies in front of every wall: over them all, whatever the depth buffer's grain
      const facing = ca * cb > 0; // the eye is far: one face shows at a time
      gl.uniform1i(uMode, facing ? 0 : 1); gl.uniform1i(uA, facing ? 0 : 2); gl.uniform1i(uB, facing ? 1 : 3);
      gl.drawArrays(gl.TRIANGLES, facing ? 0 : 6, 6);
    },
    free() { gl.getExtension('WEBGL_lose_context')?.loseContext(); },
  };
}

/** The badge in `host`, turning with the tilt and the finger (`state`: tilt -1..1, spin in degrees); draws only when
 *  something moved. Returns its removal. Throws without WebGL. */
export function mountBadge(host: HTMLElement, o: { code: string; metal: string; mark: string; size: number; state: () => { x: number; y: number; spin: number }; watch?: HTMLElement; still?: boolean }): () => void {
  const canvas = document.createElement('canvas'), dpr = Math.min(3, devicePixelRatio || 1), px = Math.round(o.size * 1.5);
  canvas.width = canvas.height = Math.round(px * dpr);
  canvas.style.cssText = `position:absolute;left:50%;top:50%;width:${px}px;height:${px}px;translate:-50% -50%;pointer-events:none`;
  const b = badge(canvas, o.code, o.metal, o.mark, 512, 1.5);
  host.append(canvas);
  // it arrives on one last turn, slowing to face me
  const t0 = performance.now();
  let raf = 0, shown = '';
  const frame = () => {
    const t = (performance.now() - t0) / 1000, s = o.state(), turn = o.still ? 0 : 360 * (1 - Math.min(1, t / 0.9)) ** 3;
    const yaw = s.x * 24 + s.spin + turn, pitch = s.y * 12, key = `${yaw.toFixed(2)},${pitch.toFixed(2)}`;
    if (key !== shown) { shown = key; b.draw(yaw, pitch); }
    raf = t < 0.9 || !o.watch ? requestAnimationFrame(frame) : 0; // then asleep until the stage's styles change
  };
  frame();
  const mo = new MutationObserver(() => { if (!raf) raf = requestAnimationFrame(frame); });
  if (o.watch) mo.observe(o.watch, { attributes: true, attributeFilter: ['style'], subtree: true });
  return () => { mo.disconnect(); cancelAnimationFrame(raf); b.free(); canvas.remove(); };
}
