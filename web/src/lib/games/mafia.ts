// Mafia's rules that need no screen (screens/games/Mafia.svelte).
import { shuffled } from './alias';

export type MafiaRole = 'mafia' | 'doctor' | 'detective' | 'citizen';
export const MAFIA_PLAYERS = [4, 16] as const;
/** the most mafia a table of `n` may have: a third, so the city always starts in the majority */
export const maxMafia = (n: number) => Math.floor(n / 3);

/** a role for each of `n` players, in a random order; the doctor and the detective only while a citizen is still left */
export function deal(n: number, mafia: number, doctor: boolean, detective: boolean, rnd: () => number = Math.random): MafiaRole[] {
  const roles: MafiaRole[] = Array(Math.min(mafia, maxMafia(n))).fill('mafia');
  if (doctor && roles.length < n - 1) roles.push('doctor');
  if (detective && roles.length < n - 1) roles.push('detective');
  while (roles.length < n) roles.push('citizen');
  return shuffled(roles, rnd);
}

/** who has won with these players out: the city once no mafia is left, the mafia once it is no fewer than the rest */
export function verdict(roles: readonly MafiaRole[], out: readonly boolean[]): 'city' | 'mafia' | null {
  const alive = roles.filter((_, i) => !out[i]), m = alive.filter((r) => r === 'mafia').length;
  return !m ? 'city' : m * 2 >= alive.length ? 'mafia' : null;
}
