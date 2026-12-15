/** From the position scores in White's perspective, return the game accuracy for each color. */
export function gameAccuracy(scores: number[]): [number | null, number | null] {
  const chances = scores.map((score) => 100 / (1 + Math.exp(-0.00368208 * Math.max(-1000, Math.min(1000, score)))));
  const size = Math.max(2, Math.min(8, Math.floor((scores.length - 1) / 10)));
  const moves: { accuracy: number; weight: number }[][] = [[], []];
  for (let i = 0; i + 1 < chances.length; i++) {
    const start = Math.max(0, i - size + 2);
    const window = chances.slice(start, start + size);
    const mean = window.reduce((sum, p) => sum + p, 0) / window.length;
    const deviation = Math.sqrt(window.reduce((sum, p) => sum + (p - mean) ** 2, 0) / window.length);
    const weight = Math.max(.5, Math.min(12, deviation));
    const loss = (chances[i] - chances[i + 1]) * (i % 2 ? -1 : 1);
    const accuracy = Math.max(0, Math.min(100, 103.1668100711649 * Math.exp(-0.04354415386753951 * loss) - 3.166924740191411 + 1));
    moves[i % 2].push({ accuracy, weight });
  }

  function combine(plies: typeof moves[number]): number | null {
    if (!plies.length) return null;
    let weighted = 0, weights = 0, reciprocal = 0;
    for (const { accuracy, weight } of plies) {
      weighted += accuracy * weight;
      weights += weight;
      reciprocal += 1 / Math.max(1, accuracy);
    }
    return (weighted / weights + plies.length / reciprocal) / 2;
  }
  return [combine(moves[0]), combine(moves[1])];
}
