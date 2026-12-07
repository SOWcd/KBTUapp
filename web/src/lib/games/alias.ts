// Alias's rules that need no screen (screens/games/Alias.svelte).

/** a new array in a random order (Fisher-Yates) */
export function shuffled<T>(list: readonly T[], rnd: () => number = Math.random): T[] {
  const a = [...list];
  for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; }
  return a;
}

/** After team `turn` has played: the winner, once every team has had the same number of turns and one team alone
 *  is at the top with the goal reached; else null (a tie at the top plays one more circle). */
export function winner(scores: readonly number[], turn: number, goal: number): number | null {
  if (turn !== scores.length - 1) return null;
  const top = Math.max(...scores);
  return top >= goal && scores.indexOf(top) === scores.lastIndexOf(top) ? scores.indexOf(top) : null;
}
