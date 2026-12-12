// The badge's turn on its lanyard (screens/profile/Hero.svelte), as keyframes sampled from one damped spring: the card,
// the strap, the clip, the shade and the glint all read the same angle at the same moment, so nothing in the turn has a
// curve of its own (the turn it replaces had four, joined at corners, and jerked). Every frame is transform or opacity:
// the compositor plays them, the main thread only starts them.
// Three turns while the owner picks (?turn=<name>, in Telegram the start link turn<name>; kept on the device):
//   spring  one quick half turn in depth that settles with a small overshoot
//   swing   the same turn, heavier, and the lanyard sways from its top as the badge comes round
//   fold    no turn in depth: the card gives a little and the sides dissolve into each other
// shortcut: a link switch, not a setting; once he picks, the other two and this switch go

export const TURNS = ['spring', 'swing', 'fold'] as const;
export type Turn = (typeof TURNS)[number];
export const pickTurn = (asked: string | null): Turn => TURNS.find((k) => k === asked) ?? 'spring';

/** ms and damping of each turn in depth (damping 0.72 overshoots by 4%, about 7 degrees of the half turn; 0.6 by 9%) */
export const TURN = { spring: { ms: 610, zeta: 0.75, back: 28 }, swing: { ms: 900, zeta: 0.6, back: 20 } } as const;

/** A damped spring let go at 0 and settling at 1, at n + 1 even moments of its run (the last is 1 exactly) */
export function spring(zeta: number, n = 48): number[] {
  const decay = Math.log(500), wd = (decay / zeta) * Math.sqrt(1 - zeta * zeta), k = zeta / Math.sqrt(1 - zeta * zeta);
  return Array.from({ length: n + 1 }, (_, i) => {
    const u = i / n;
    return i === n ? 1 : 1 - Math.exp(-decay * u) * (Math.cos(wd * u) + k * Math.sin(wd * u));
  });
}

export type TurnFrames = {
  card: Keyframe[];  // the two-sided card: the half turn itself, stepping back a little while edge-on
  hang: Keyframe[];  // the strap and the clip: the same turn, but they show the same side before and after it
  shade: Keyframe[]; // both sides' shade: the light leaves a side as it turns away
  glint: Keyframe[]; // the arriving side's glint: one pass of light as it comes face on
  edge: number;      // when (0..1) the card stands edge-on: the sides swap there
};

const RAD = Math.PI / 180;
/** `to`: true turns the face away (0 to 180 degrees), false brings it back. `back`: px the card steps back edge-on. */
export function turnFrames(to: boolean, zeta: number, back: number): TurnFrames {
  const p = spring(zeta), n = p.length - 1, from = to ? 0 : 180, end = to ? 180 : 0;
  const ang = p.map((v) => from + (end - from) * v);
  let edge = 1;
  for (let i = 1; i <= n; i++) if ((ang[i - 1] - 90) * (ang[i] - 90) <= 0) { edge = (i - 1 + (90 - ang[i - 1]) / (ang[i] - ang[i - 1])) / n; break; }
  const at = (a: number, shown: number) => {
    const edgeOn = Math.sin(a * RAD);
    return `translateY(${(-2.5 * edgeOn).toFixed(1)}px) translateZ(${(-back * edgeOn).toFixed(1)}px) rotateY(${shown.toFixed(2)}deg)`;
  };
  const hang: Keyframe[] = [];
  ang.forEach((a, i) => {
    const u = i / n;
    // edge-on it is a line: there it jumps half a turn, unseen, and its word reads the right way round again
    if (i && u > edge && (i - 1) / n <= edge) hang.push({ offset: edge, transform: at(90, to ? 90 : -90) }, { offset: edge, transform: at(90, to ? -90 : 90) });
    hang.push({ offset: u, transform: at(a, u <= edge ? a - from : a - end) });
  });
  return {
    edge, hang,
    card: ang.map((a, i) => ({ offset: i / n, transform: at(a, a) })),
    shade: ang.map((a, i) => ({ offset: i / n, opacity: +(0.5 * Math.max(0, Math.sin(a * RAD))).toFixed(3) })),
    glint: ang.map((a, i) => {
      const q = Math.max(0, Math.min(1, (to ? a - 90 : 90 - a) / 90)); // how far the arriving side has come round
      return { offset: i / n, opacity: +Math.sin(Math.PI * q).toFixed(3), transform: `translateX(${(-52 + 43 * q).toFixed(1)}%)` };
    }),
  };
}

/** The lanyard's sway as the badge comes round (swing): let go at rest, a kick to one side, damped out */
export const sway = (dir: number): Keyframe[] => Array.from({ length: 41 }, (_, f) => {
  const s = (f / 40) * 1.2;
  return { transform: `rotate(${f === 40 ? 0 : +(dir * 2.6 * Math.exp(-3.2 * s) * Math.sin(8 * s)).toFixed(2)}deg)` };
});
