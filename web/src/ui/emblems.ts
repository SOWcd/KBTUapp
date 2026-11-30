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

/** the family's star (the ticket's inlay, the last level's mark): 15 tall round 0 0 */
export const STAR = 'M0-15 3.97-5.46 14.27-4.64 6.42 2.09 8.82 12.14 0 6.75-8.82 12.14-6.42 2.09-14.27-4.64-3.97-5.46Z';
const TICKET = 'M-45-31H45a8 8 0 0 1 8 8V-7.5a7.5 7.5 0 0 0 0 15V23a8 8 0 0 1-8 8H-45a8 8 0 0 1-8-8V7.5a7.5 7.5 0 0 0 0-15V-23a8 8 0 0 1 8-8Z';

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
};
