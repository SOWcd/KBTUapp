// The medals' pictures (ui/Medallion draws them): each one a few parts struck in the level's metal over its own enamel.
// A picture is data, not markup: layers back to front, each riding the tilt by its depth (z), each part a path in a
// box round 0 0 (the field's middle; keep within ~55 of it, and above y 50 where the level's plate sits).
// Kinds: n struck bright (the near metal), f in shade (the far metal), i enamel laid into the metal, a the enamel's
// bright accent, c a line cut into the metal, s a bright line of metal, l a line in shade (s and l: never one straight
// line, its gradient would have no box: draw that as a thin n or f bar). lo and hi: the part shows from this level,
// or only below it (Recruiter's friends).
export interface Part { k: 'n' | 'f' | 'i' | 'a' | 'c' | 's' | 'l'; d: string; w?: number; dash?: string; t?: string; lo?: number; hi?: number }
export interface Layer { z: number; t?: string; p: Part[] }
/** e, the enamel: its light, body and depth (the field's gradient), the inlay's tone, the bright accent */
export interface Emblem { e: readonly string[]; layers: Layer[] }

const N = (d: string, t?: string): Part => ({ k: 'n', d, t });
const F = (d: string, t?: string): Part => ({ k: 'f', d, t });
const I = (d: string, t?: string): Part => ({ k: 'i', d, t });
const A = (d: string, t?: string): Part => ({ k: 'a', d, t });
const C = (d: string, w = 2.2, dash?: string): Part => ({ k: 'c', d, w, dash });
const S = (d: string, w = 6): Part => ({ k: 's', d, w });
const L = (d: string, w = 2.4): Part => ({ k: 'l', d, w });

// enamels: light, body, depth, the inlay, the accent
const BLUE = ['rgb(46, 62, 196)', 'rgb(18, 22, 96)', 'rgb(5, 5, 26)', 'rgb(12, 14, 58)', 'rgb(110, 150, 255)']; // KBTU blue sinking into night
const CRIMSON = ['rgb(156, 32, 73)', 'rgb(90, 14, 46)', 'rgb(27, 5, 15)', 'rgb(60, 10, 32)', 'rgb(255, 130, 170)'];
const EMERALD = ['rgb(19, 115, 78)', 'rgb(9, 64, 46)', 'rgb(3, 21, 16)', 'rgb(7, 43, 31)', 'rgb(110, 236, 176)'];
const GRAPHITE = ['rgb(62, 70, 89)', 'rgb(29, 34, 47)', 'rgb(8, 9, 15)', 'rgb(18, 21, 31)', 'rgb(120, 230, 170)'];
const PLUM = ['rgb(120, 43, 120)', 'rgb(68, 18, 73)', 'rgb(20, 5, 24)', 'rgb(46, 12, 50)', 'rgb(240, 150, 240)'];
const STEEL = ['rgb(41, 83, 134)', 'rgb(18, 42, 79)', 'rgb(5, 12, 26)', 'rgb(12, 28, 54)', 'rgb(130, 190, 255)'];
const PETROL = ['rgb(17, 102, 120)', 'rgb(8, 55, 71)', 'rgb(3, 16, 24)', 'rgb(6, 37, 49)', 'rgb(255, 222, 140)'];
const ROYAL = ['rgb(89, 46, 164)', 'rgb(46, 20, 101)', 'rgb(13, 6, 32)', 'rgb(31, 13, 68)', 'rgb(190, 150, 255)'];
const INDIGO = ['rgb(56, 48, 160)', 'rgb(27, 20, 95)', 'rgb(8, 6, 30)', 'rgb(18, 13, 64)', 'rgb(255, 220, 120)'];
const FOREST = ['rgb(32, 112, 56)', 'rgb(14, 62, 33)', 'rgb(4, 20, 11)', 'rgb(10, 42, 22)', 'rgb(170, 240, 120)'];
const VIOLET = ['rgb(120, 40, 168)', 'rgb(60, 16, 101)', 'rgb(17, 5, 32)', 'rgb(40, 11, 68)', 'rgb(255, 150, 230)'];
const AZURE = ['rgb(28, 96, 180)', 'rgb(12, 47, 110)', 'rgb(4, 13, 34)', 'rgb(9, 31, 74)', 'rgb(120, 196, 255)'];
const EMBER = ['rgb(163, 49, 28)', 'rgb(95, 20, 14)', 'rgb(28, 6, 6)', 'rgb(64, 13, 10)', 'rgb(255, 170, 80)'];
const STORM = ['rgb(48, 73, 120)', 'rgb(22, 34, 68)', 'rgb(6, 10, 22)', 'rgb(15, 23, 46)', 'rgb(255, 224, 110)'];
const AMBER = ['rgb(152, 68, 20)', 'rgb(90, 34, 9)', 'rgb(27, 10, 3)', 'rgb(60, 23, 6)', 'rgb(255, 196, 90)'];
const OCEAN = ['rgb(25, 76, 120)', 'rgb(11, 40, 71)', 'rgb(3, 12, 23)', 'rgb(8, 27, 48)', 'rgb(150, 210, 255)'];
const TEAL = ['rgb(12, 104, 112)', 'rgb(6, 57, 64)', 'rgb(2, 18, 21)', 'rgb(4, 38, 43)', 'rgb(120, 240, 230)'];
const CORAL = ['rgb(171, 60, 48)', 'rgb(103, 25, 23)', 'rgb(30, 7, 8)', 'rgb(68, 16, 15)', 'rgb(255, 180, 150)'];

/** the family's star (the ticket's inlay, the last level's mark): 15 tall round 0 0 */
export const STAR = 'M0-15 3.97-5.46 14.27-4.64 6.42 2.09 8.82 12.14 0 6.75-8.82 12.14-6.42 2.09-14.27-4.64-3.97-5.46Z';
const TICKET = 'M-45-31H45a8 8 0 0 1 8 8V-7.5a7.5 7.5 0 0 0 0 15V23a8 8 0 0 1-8 8H-45a8 8 0 0 1-8-8V7.5a7.5 7.5 0 0 0 0-15V-23a8 8 0 0 1 8-8Z';
const FLAME = 'M2-52C6-34 28-22 28 6a28 28 0 0 1-56 0C-28-8-20-16-15-27C-12-18-8-13-5-13C-9-28-4-42 2-52Z';
const INNER = 'M0-4C2 6 13 10 13 21a13 13 0 0 1-26 0C-13 13-4 8 0-4Z';
const HEART = 'M0 42C-42 14-48-10-40-27C-31-44-8-42 0-23C8-42 31-44 40-27C48-10 42 14 0 42Z';

export const EMBLEMS: Record<string, Emblem> = {
  // Season ticket: two tickets, the near one's star inlaid
  regular: { e: BLUE, layers: [
    { z: 2.5, t: 'rotate(15) translate(5 -5)', p: [F(TICKET)] },
    { z: 6, t: 'rotate(-12)', p: [N(TICKET), C('M27-22V22', 2.6, '0.1 6.2'), I(STAR, 'translate(-13 0)')] },
  ] },
  // Chief activist: the microphone, its voice going out
  activist: { e: CRIMSON, layers: [
    { z: 2.5, p: [L('M15.2-42.1A31 31 0 0 1 35.5-15.7', 3.4), L('M18.6-51.5A41 41 0 0 1 45.4-16.6', 3.4)] },
    { z: 6, t: 'translate(-6 4) rotate(32)', p: [
      N('M-8 6H8L5.5 46a5.5 5.5 0 0 1-11 0Z'),
      F('M-8 0h16a3 3 0 0 1 3 3v2a3 3 0 0 1 -3 3h-16a3 3 0 0 1 -3 -3v-2a3 3 0 0 1 3 -3Z'),
      N('M-21 -20a21 21 0 1 0 42 0a21 21 0 1 0 -42 0Z'),
      C('M-19.5-27Q0-21 19.5-27M-21-18Q0-11 21-18M-18-9Q0-3 18-9M-7.5-40Q-13-20-7.5-1M7.5-40Q13-20 7.5-1', 1.7),
    ] },
  ] },
  // Bug hunter: the beetle, its spots enamel
  bugs: { e: EMERALD, layers: [
    { z: 2.5, t: 'rotate(-18)', p: [
      F('M-15.1 -9.8L-36.1 -20.8A2 2 0 0 0 -37.9 -17.2L-16.9 -6.2A2 2 0 0 0 -15.1 -9.8ZM-20 5L-41 5A2 2 0 0 0 -41 9L-20 9A2 2 0 0 0 -20 5ZM-17.1 19.3L-36.1 31.3A2 2 0 0 0 -33.9 34.7L-14.9 22.7A2 2 0 0 0 -17.1 19.3ZM16.9 -6.2L37.9 -17.2A2 2 0 0 0 36.1 -20.8L15.1 -9.8A2 2 0 0 0 16.9 -6.2ZM20 9L41 9A2 2 0 0 0 41 5L20 5A2 2 0 0 0 20 9ZM14.9 22.7L33.9 34.7A2 2 0 0 0 36.1 31.3L17.1 19.3A2 2 0 0 0 14.9 22.7Z'),
      L('M-5-32Q-8-46-18-48M5-32Q8-46 18-48', 2.6),
    ] },
    { z: 6, t: 'rotate(-18)', p: [
      F('M-11.5 -24a11.5 11.5 0 1 0 23 0a11.5 11.5 0 1 0 -23 0Z'),
      N('M0-23C16-23 25-10 25 6C25 22 14 35 0 35C-14 35-25 22-25 6C-25-10-16-23 0-23Z'),
      C('M0-21V33', 2),
      I('M-16 -6a5 5 0 1 0 10 0a5 5 0 1 0 -10 0ZM6 -6a5 5 0 1 0 10 0a5 5 0 1 0 -10 0ZM-17.5 13a4.5 4.5 0 1 0 9 0a4.5 4.5 0 1 0 -9 0ZM8.5 13a4.5 4.5 0 1 0 9 0a4.5 4.5 0 1 0 -9 0Z'),
    ] },
  ] },
  // Vibe coder: a terminal's window, the brackets standing off it
  coder: { e: GRAPHITE, layers: [
    { z: 2.5, p: [
      F('M-36 -38h72a10 10 0 0 1 10 10v50a10 10 0 0 1 -10 10h-72a10 10 0 0 1 -10 -10v-50a10 10 0 0 1 10 -10Z'),
      C('M-46-22H46', 2),
      I('M-38.4 -30a2.4 2.4 0 1 0 4.8 0a2.4 2.4 0 1 0 -4.8 0ZM-29.4 -30a2.4 2.4 0 1 0 4.8 0a2.4 2.4 0 1 0 -4.8 0ZM-20.4 -30a2.4 2.4 0 1 0 4.8 0a2.4 2.4 0 1 0 -4.8 0Z'),
    ] },
    { z: 7, p: [
      S('M-17-12L-34 5L-17 22', 7),
      S('M17-12L34 5L17 22', 7),
      N('M3.7 -15.2L-10.3 22.8A3.5 3.5 0 0 0 -3.7 25.2L10.3 -12.8A3.5 3.5 0 0 0 3.7 -15.2Z'),
    ] },
  ] },
  // Couch critic: the couch, and what it has to say
  critic: { e: PLUM, layers: [
    { z: 2.5, p: [
      F('M12-54H40a8 8 0 0 1 8 8v12a8 8 0 0 1-8 8H27l-9 9v-9h-6a8 8 0 0 1-8-8v-12a8 8 0 0 1 8-8Z'),
      I('M13.4 -40a2.6 2.6 0 1 0 5.2 0a2.6 2.6 0 1 0 -5.2 0ZM23.4 -40a2.6 2.6 0 1 0 5.2 0a2.6 2.6 0 1 0 -5.2 0ZM33.4 -40a2.6 2.6 0 1 0 5.2 0a2.6 2.6 0 1 0 -5.2 0Z'),
    ] },
    { z: 6, t: 'translate(-3 5) scale(1.14)', p: [
      F('M-38 34h5a2 2 0 0 1 2 2v4a2 2 0 0 1 -2 2h-5a2 2 0 0 1 -2 -2v-4a2 2 0 0 1 2 -2ZM33 34h5a2 2 0 0 1 2 2v4a2 2 0 0 1 -2 2h-5a2 2 0 0 1 -2 -2v-4a2 2 0 0 1 2 -2Z'),
      N('M-30 24V-2a10 10 0 0 1 10-10H20a10 10 0 0 1 10 10V24Z'),
      N('M-25 12h50a5 5 0 0 1 5 5v10a5 5 0 0 1 -5 5h-50a5 5 0 0 1 -5 -5v-10a5 5 0 0 1 5 -5Z'),
      C('M0 14V30', 1.8),
      N('M-38 2h2a8 8 0 0 1 8 8v18a8 8 0 0 1 -8 8h-2a8 8 0 0 1 -8 -8v-18a8 8 0 0 1 8 -8Z'),
      N('M36 2h2a8 8 0 0 1 8 8v18a8 8 0 0 1 -8 8h-2a8 8 0 0 1 -8 -8v-18a8 8 0 0 1 8 -8Z'),
    ] },
  ] },
  // Attendance required: the calendar's leaf, ticked
  dmp: { e: STEEL, layers: [
    { z: 2.5, t: 'rotate(10) translate(5 -3)', p: [F('M-25 -31h50a9 9 0 0 1 9 9v48a9 9 0 0 1 -9 9h-50a9 9 0 0 1 -9 -9v-48a9 9 0 0 1 9 -9Z')] },
    { z: 6, t: 'rotate(-6)', p: [
      N('M-25 -30h50a9 9 0 0 1 9 9v48a9 9 0 0 1 -9 9h-50a9 9 0 0 1 -9 -9v-48a9 9 0 0 1 9 -9Z'),
      C('M-33-11H33', 2.4),
      N('M-19.4 -40L-19.4 -24A3.4 3.4 0 0 0 -12.6 -24L-12.6 -40A3.4 3.4 0 0 0 -19.4 -40Z'),
      N('M12.6 -40L12.6 -24A3.4 3.4 0 0 0 19.4 -24L19.4 -40A3.4 3.4 0 0 0 12.6 -40Z'),
      C('M-15 11l10 10l20-22', 6),
    ] },
  ] },
  // Early bird: the door still ajar, the first light through it
  first_in: { e: PETROL, layers: [
    { z: 2.5, p: [
      F('M-34.6 -25.3L-46 -29A2 2 0 0 0 -47.2 -25.2L-35.8 -21.5A2 2 0 0 0 -34.6 -25.3ZM-20.1 -43.1L-27.2 -52.8A2 2 0 0 0 -30.4 -50.5L-23.4 -40.8A2 2 0 0 0 -20.1 -43.1ZM2 -49L2 -61A2 2 0 0 0 -2 -61L-2 -49A2 2 0 0 0 2 -49ZM23.4 -40.8L30.4 -50.5A2 2 0 0 0 27.2 -52.8L20.1 -43.1A2 2 0 0 0 23.4 -40.8ZM35.8 -21.5L47.2 -25.2A2 2 0 0 0 46 -29L34.6 -25.3A2 2 0 0 0 35.8 -21.5Z'),
      F('M-36 42h72a2 2 0 0 1 2 2v4a2 2 0 0 1 -2 2h-72a2 2 0 0 1 -2 -2v-4a2 2 0 0 1 2 -2Z'),
    ] },
    { z: 6, p: [
      A('M-17 43V-12a17 17 0 0 1 34 0V43Z'),
      F('M-17-27L3-17V49L-17 43Z'),
      N('M-27 43V-12a27 27 0 0 1 54 0V43H17V-12a17 17 0 0 0-34 0V43Z'),
    ] },
  ] },
  // Honor medal: a piece of the app, the star on it
  honor: { e: ROYAL, layers: [
    { z: 2.5, p: [
      F('M40 -46Q41.6 -37.6 50 -36Q41.6 -34.4 40 -26Q38.4 -34.4 30 -36Q38.4 -37.6 40 -46ZM-43 -29Q-41.9 -23.1 -36 -22Q-41.9 -20.9 -43 -15Q-44.1 -20.9 -50 -22Q-44.1 -23.1 -43 -29ZM42 24Q43 29 48 30Q43 31 42 36Q41 31 36 30Q41 29 42 24Z'),
    ] },
    { z: 6, t: 'translate(-4 4) rotate(-10) scale(1.3)', p: [
      N('M-24-24H-7a9 9 0 1 1 14 0H24V-7a9 9 0 1 1 0 14V24H7a9 9 0 1 0-14 0H-24V7a9 9 0 1 0 0-14Z'),
      I(STAR, 'scale(0.75)'),
    ] },
  ] },
  // Idea generator: the bulb, lit
  ideas: { e: INDIGO, layers: [
    { z: 2.5, p: [
      F('M-29.6 0.8L-40 6.8A2 2 0 0 0 -38 10.2L-27.6 4.2A2 2 0 0 0 -29.6 0.8ZM-32.2 -21.7L-44 -23.8A2 2 0 0 0 -44.7 -19.8L-32.8 -17.8A2 2 0 0 0 -32.2 -21.7ZM-19.7 -40.6L-27.4 -49.8A2 2 0 0 0 -30.5 -47.2L-22.7 -38A2 2 0 0 0 -19.7 -40.6ZM2 -47L2 -59A2 2 0 0 0 -2 -59L-2 -47A2 2 0 0 0 2 -47ZM22.7 -38L30.5 -47.2A2 2 0 0 0 27.4 -49.8L19.7 -40.6A2 2 0 0 0 22.7 -38ZM32.8 -17.8L44.7 -19.8A2 2 0 0 0 44 -23.8L32.2 -21.7A2 2 0 0 0 32.8 -17.8ZM27.6 4.2L38 10.2A2 2 0 0 0 40 6.8L29.6 0.8A2 2 0 0 0 27.6 4.2Z'),
    ] },
    { z: 6, p: [
      F('M-12 14H12V28a7 7 0 0 1-7 7H-5a7 7 0 0 1-7-7Z'),
      C('M-12 21H12M-12 28H12', 2),
      N('M-13 15C-13 5-24-1-24-14a24 24 0 0 1 48 0C24-1 13 5 13 15Z'),
      A('M-6 10V-5L0-13L6-5V10H2.5V-3.5L0-7L-2.5-3.5V10Z'),
    ] },
  ] },
  // Recruiter: me in the middle, one more friend lit on the orbit each level
  referral: { e: BLUE, layers: [
    { z: 2.5, p: [
      L('M-42 0a42 42 0 1 0 84 0a42 42 0 1 0 -84 0Z', 1.4),
      { ...F('M1.1 0L1.1 -42A1.1 1.1 0 0 0 -1.1 -42L-1.1 0A1.1 1.1 0 0 0 1.1 0Z'), lo: 1 },
      { ...F('M0.8 0.7L27.8 -31.5A1.1 1.1 0 0 0 26.2 -32.9L-0.8 -0.7A1.1 1.1 0 0 0 0.8 0.7Z'), lo: 2 },
      { ...F('M0.2 1.1L41.6 -6.2A1.1 1.1 0 0 0 41.2 -8.4L-0.2 -1.1A1.1 1.1 0 0 0 0.2 1.1Z'), lo: 3 },
      { ...F('M-0.5 1L35.8 22A1.1 1.1 0 0 0 36.9 20L0.5 -1A1.1 1.1 0 0 0 -0.5 1Z'), lo: 4 },
      { ...F('M-1 0.4L13.3 39.8A1.1 1.1 0 0 0 15.4 39.1L1 -0.4A1.1 1.1 0 0 0 -1 0.4Z'), lo: 5 },
      { ...F('M-1 -0.4L-15.4 39.1A1.1 1.1 0 0 0 -13.3 39.8L1 0.4A1.1 1.1 0 0 0 -1 -0.4Z'), lo: 6 },
      { ...F('M-0.6 -1L-36.9 20A1.1 1.1 0 0 0 -35.8 22L0.6 1A1.1 1.1 0 0 0 -0.6 -1Z'), lo: 7 },
      { ...F('M0.2 -1.1L-41.2 -8.4A1.1 1.1 0 0 0 -41.6 -6.2L-0.2 1.1A1.1 1.1 0 0 0 0.2 -1.1Z'), lo: 8 },
      { ...F('M0.8 -0.7L-26.2 -32.9A1.1 1.1 0 0 0 -27.8 -31.5L-0.8 0.7A1.1 1.1 0 0 0 0.8 -0.7Z'), lo: 9 },
      { ...F('M-3.2 -42a3.2 3.2 0 1 0 6.4 0a3.2 3.2 0 1 0 -6.4 0Z'), hi: 1 },
      { ...F('M23.8 -32.2a3.2 3.2 0 1 0 6.4 0a3.2 3.2 0 1 0 -6.4 0Z'), hi: 2 },
      { ...F('M38.2 -7.3a3.2 3.2 0 1 0 6.4 0a3.2 3.2 0 1 0 -6.4 0Z'), hi: 3 },
      { ...F('M33.2 21a3.2 3.2 0 1 0 6.4 0a3.2 3.2 0 1 0 -6.4 0Z'), hi: 4 },
      { ...F('M11.2 39.5a3.2 3.2 0 1 0 6.4 0a3.2 3.2 0 1 0 -6.4 0Z'), hi: 5 },
      { ...F('M-17.6 39.5a3.2 3.2 0 1 0 6.4 0a3.2 3.2 0 1 0 -6.4 0Z'), hi: 6 },
      { ...F('M-39.6 21a3.2 3.2 0 1 0 6.4 0a3.2 3.2 0 1 0 -6.4 0Z'), hi: 7 },
      { ...F('M-44.6 -7.3a3.2 3.2 0 1 0 6.4 0a3.2 3.2 0 1 0 -6.4 0Z'), hi: 8 },
      { ...F('M-30.2 -32.2a3.2 3.2 0 1 0 6.4 0a3.2 3.2 0 1 0 -6.4 0Z'), hi: 9 },
    ] },
    { z: 5, p: [
      { ...N('M-6 -42a6 6 0 1 0 12 0a6 6 0 1 0 -12 0Z'), lo: 1 },
      { ...N('M21 -32.2a6 6 0 1 0 12 0a6 6 0 1 0 -12 0Z'), lo: 2 },
      { ...N('M35.4 -7.3a6 6 0 1 0 12 0a6 6 0 1 0 -12 0Z'), lo: 3 },
      { ...N('M30.4 21a6 6 0 1 0 12 0a6 6 0 1 0 -12 0Z'), lo: 4 },
      { ...N('M8.4 39.5a6 6 0 1 0 12 0a6 6 0 1 0 -12 0Z'), lo: 5 },
      { ...N('M-20.4 39.5a6 6 0 1 0 12 0a6 6 0 1 0 -12 0Z'), lo: 6 },
      { ...N('M-42.4 21a6 6 0 1 0 12 0a6 6 0 1 0 -12 0Z'), lo: 7 },
      { ...N('M-47.4 -7.3a6 6 0 1 0 12 0a6 6 0 1 0 -12 0Z'), lo: 8 },
      { ...N('M-33 -32.2a6 6 0 1 0 12 0a6 6 0 1 0 -12 0Z'), lo: 9 },
    ] },
    { z: 8, p: [N('M0 -21L5.2 -7.1L20 -6.5L8.4 2.7L12.3 17L0 8.8L-12.3 17L-8.4 2.7L-20 -6.5L-5.2 -7.1Z')] },
  ] },
  // Season: the semester's sparkle, two more behind it
  season: { e: FOREST, layers: [
    { z: 2.5, p: [
      F('M31 -47Q33.6 -33.6 47 -31Q33.6 -28.4 31 -15Q28.4 -28.4 15 -31Q28.4 -33.6 31 -47Z'),
      F('M-33 19Q-31.2 28.2 -22 30Q-31.2 31.8 -33 41Q-34.8 31.8 -44 30Q-34.8 28.2 -33 19Z'),
    ] },
    { z: 6, p: [N('M-4 -42Q4 -6 40 2Q4 10 -4 46Q-12 10 -48 2Q-12 -6 -4 -42Z'), I('M-4 -13Q-1 -1 11 2Q-1 5 -4 17Q-7 5 -19 2Q-7 -1 -4 -13Z')] },
  ] },
  // Life of the party: the mirror ball
  soul: { e: VIOLET, layers: [
    { z: 2.5, p: [
      F('M-41 -35Q-39.2 -25.8 -30 -24Q-39.2 -22.2 -41 -13Q-42.8 -22.2 -52 -24Q-42.8 -25.8 -41 -35ZM43 -20Q44.3 -13.3 51 -12Q44.3 -10.7 43 -4Q41.7 -10.7 35 -12Q41.7 -13.3 43 -20ZM38 25Q39.4 32.6 47 34Q39.4 35.4 38 43Q36.6 35.4 29 34Q36.6 32.6 38 25ZM-40 21Q-38.9 26.9 -33 28Q-38.9 29.1 -40 35Q-41.1 29.1 -47 28Q-41.1 26.9 -40 21Z'),
    ] },
    { z: 6, p: [
      F('M-1.6 -54L-1.6 -28A1.6 1.6 0 0 0 1.6 -28L1.6 -54A1.6 1.6 0 0 0 -1.6 -54Z'),
      F('M-4 -31h8a2 2 0 0 1 2 2v3a2 2 0 0 1 -2 2h-8a2 2 0 0 1 -2 -2v-3a2 2 0 0 1 2 -2Z'),
      N('M-31 6a31 31 0 1 0 62 0a31 31 0 1 0 -62 0Z'),
      C('M-30-2Q0 6 30-2M-29 14Q0 24 29 14M-23-14Q0-8 23-14M-20 28Q0 35 20 28M0-25V37M-14-21Q-23 6-14 33M14-21Q23 6 14 33', 1.6),
    ] },
  ] },
  // Patron: the heart, enamel at its core
  sponsor: { e: AZURE, layers: [
    { z: 2.5, p: [
      F('M40 -48Q41.6 -39.6 50 -38Q41.6 -36.4 40 -28Q38.4 -36.4 30 -38Q38.4 -39.6 40 -48ZM-44 -37Q-42.9 -31.1 -37 -30Q-42.9 -28.9 -44 -23Q-45.1 -28.9 -51 -30Q-45.1 -31.1 -44 -37ZM44 20Q45 25 50 26Q45 27 44 32Q43 27 38 26Q43 25 44 20Z'),
    ] },
    { z: 6, t: 'translate(0 -2)', p: [N(HEART), A(HEART, 'translate(0 1) scale(0.5)')] },
  ] },
  // Streak: the flame kept alive
  streak: { e: EMBER, layers: [
    { z: 2.5, t: 'translate(9 2) rotate(16) scale(1.06)', p: [F(FLAME)] },
    { z: 6, t: 'translate(-3 2)', p: [N(FLAME), A(INNER, 'translate(0 1)')] },
  ] },
  // Team-building terror: the thunderhead and its bolt
  team: { e: STORM, layers: [
    { z: 2.5, p: [
      F('M-25.8 13.2L-32.8 29.2A2 2 0 0 0 -29.2 30.8L-22.2 14.8A2 2 0 0 0 -25.8 13.2ZM24.2 13.2L17.2 29.2A2 2 0 0 0 20.8 30.8L27.8 14.8A2 2 0 0 0 24.2 13.2ZM-11.8 29.2L-16.8 41.2A2 2 0 0 0 -13.2 42.8L-8.2 30.8A2 2 0 0 0 -11.8 29.2ZM28.1 33.3L24.1 43.3A2 2 0 0 0 27.9 44.7L31.9 34.7A2 2 0 0 0 28.1 33.3Z'),
    ] },
    { z: 5, t: 'translate(-1 -10)', p: [N('M-30 10a17 17 0 0 1-2-34a24 24 0 0 1 44-8a19 19 0 0 1 20 42Z')] },
    { z: 8, t: 'translate(1 4)', p: [N('M5-10L-11 16H0L-7 42L17 10H5L13-10Z')] },
  ] },
  // Perfect pitch: the headphones, a note between them
  anthem: { e: INDIGO, layers: [
    { z: 2.5, t: 'translate(0 4)', p: [
      F('M-13 22a8 8 0 1 0 16 0a8 8 0 1 0 -16 0ZM3.8 22L3.8 -8A1.8 1.8 0 0 0 0.2 -8L0.2 22A1.8 1.8 0 0 0 3.8 22ZM2-10q12 2 13 14q-6-7-13-5Z'),
    ] },
    { z: 6, t: 'translate(0 -4)', p: [
      S('M-35 12V-2a35 35 0 0 1 70 0V12', 7),
      N('M-37 4h3a9 9 0 0 1 9 9v20a9 9 0 0 1 -9 9h-3a9 9 0 0 1 -9 -9v-20a9 9 0 0 1 9 -9Z'),
      N('M34 4h3a9 9 0 0 1 9 9v20a9 9 0 0 1 -9 9h-3a9 9 0 0 1 -9 -9v-20a9 9 0 0 1 9 -9Z'),
    ] },
  ] },
  // Fuel: the drop that keeps the flame
  supporter: { e: AMBER, layers: [
    { z: 2.5, p: [
      F('M38 -44Q39.6 -35.6 48 -34Q39.6 -32.4 38 -24Q36.4 -32.4 28 -34Q36.4 -35.6 38 -44ZM-42 -27Q-40.9 -21.1 -35 -20Q-40.9 -18.9 -42 -13Q-43.1 -18.9 -49 -20Q-43.1 -21.1 -42 -27ZM42 24Q43 29 48 30Q43 31 42 36Q41 31 36 30Q41 29 42 24Z'),
    ] },
    { z: 6, t: 'translate(0 2)', p: [N('M0-50C12-28 29-10 29 10a29 29 0 0 1-58 0C-29-10-12-28 0-50Z'), A(INNER, 'translate(0 -4) scale(1.1)')] },
  ] },
  // Club founder: the arch raised, its keystone set
  club_founder: { e: OCEAN, layers: [
    { z: 2.5, p: [F('M-52 42h104a2 2 0 0 1 2 2v5a2 2 0 0 1 -2 2h-104a2 2 0 0 1 -2 -2v-5a2 2 0 0 1 2 -2Z')] },
    { z: 5, p: [
      N('M-44 44V8a44 44 0 0 1 88 0V44H24V8a24 24 0 0 0-48 0V44Z'),
      C('M-44 8H-24M24 8H44M-44 26H-24M24 26H44M20.8-4L38.1-14M12-12.8L22-30.1M-20.8-4L-38.1-14M-12-12.8L-22-30.1', 1.8),
    ] },
    { z: 8, p: [N('M-12-44H12L7.5-13H-7.5Z'), I(STAR, 'translate(0 -29) scale(0.42)')] },
  ] },
  // Stand-up comic: the laughing mask
  creator_laugh: { e: TEAL, layers: [
    { z: 2.5, p: [
      F('M-37.1 -23.7L-45.8 -28.7A2 2 0 0 0 -47.8 -25.3L-39.1 -20.3A2 2 0 0 0 -37.1 -23.7ZM-20.3 -39.1L-25.3 -47.8A2 2 0 0 0 -28.7 -45.8L-23.7 -37.1A2 2 0 0 0 -20.3 -39.1ZM2 -44L2 -54A2 2 0 0 0 -2 -54L-2 -44A2 2 0 0 0 2 -44ZM23.7 -37.1L28.7 -45.8A2 2 0 0 0 25.3 -47.8L20.3 -39.1A2 2 0 0 0 23.7 -37.1ZM39.1 -20.3L47.8 -25.3A2 2 0 0 0 45.8 -28.7L37.1 -23.7A2 2 0 0 0 39.1 -20.3Z'),
    ] },
    { z: 6, t: 'rotate(-8)', p: [
      N('M-31-30Q0-42 31-30V2a31 36 0 0 1-62 0Z'),
      I('M-22-10q8-11 16 0q-8-5-16 0ZM6-10q8-11 16 0q-8-5-16 0Z'),
      I('M-19 8H19a19 20 0 0 1-38 0Z'),
    ] },
  ] },
  // Meeting of the century: the hand raised in hello
  creator_found: { e: CORAL, layers: [
    { z: 2.5, p: [L('M30-40a44 44 0 0 1 14 26', 3), L('M-36-34a44 44 0 0 0-10 22', 3)] },
    { z: 6, t: 'translate(0 6) rotate(-10)', p: [
      N('M-8.6 -4.6L-11.6 -32.6A5.4 5.4 0 0 0 -22.4 -31.4L-19.4 -3.4A5.4 5.4 0 0 0 -8.6 -4.6Z'),
      N('M0.9 -6.1L0.4 -41.1A5.4 5.4 0 0 0 -10.4 -40.9L-9.9 -5.9A5.4 5.4 0 0 0 0.9 -6.1Z'),
      N('M10.9 -5.8L12.4 -38.8A5.4 5.4 0 0 0 1.6 -39.2L0.1 -6.2A5.4 5.4 0 0 0 10.9 -5.8Z'),
      N('M20.1 -3.2L24.1 -28.2A5.2 5.2 0 0 0 13.9 -29.8L9.9 -4.8A5.2 5.2 0 0 0 20.1 -3.2Z'),
      N('M-13 12L-35 -1A5.8 5.8 0 0 0 -41 9L-19 22A5.8 5.8 0 0 0 -13 12Z'),
      N('M-20-8H20V16a20 20 0 0 1-40 0Z'),
    ] },
  ] },
};
