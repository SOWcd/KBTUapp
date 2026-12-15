import { SvelteMap } from 'svelte/reactivity';

// A report is generated on this device. Keep its own player's summary in memory only.
const reports = new SvelteMap<number, number>();
let owner: number | undefined;

export function rememberAccuracy(viewer: number, game: number, accuracy: number) {
  if (owner !== viewer) reports.clear();
  owner = viewer;
  reports.set(game, accuracy);
}

export function ownTournamentAccuracy(viewer: number, games: number[]) {
  if (owner !== viewer) return [];
  return games.flatMap((id) => {
    const accuracy = reports.get(id);
    return accuracy === undefined ? [] : [accuracy];
  });
}
