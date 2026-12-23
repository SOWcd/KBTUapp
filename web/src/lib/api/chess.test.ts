import { expect, it, vi } from 'vitest';

vi.mock('./client', () => ({ call: vi.fn() }));
import { startedLeg, type ChessTournament, type TournamentGame } from './chess';

const leg = (id: number, g: Partial<TournamentGame>): TournamentGame =>
  ({ id, leg: 1, result: null, game: null, white: 1, black: 2, watch: false, active: false, canReady: true, ready: false, ...g });
const board = (...games: TournamentGame[]) => ({ matches: [{ games }] }) as unknown as ChessTournament;

it('the phone that waited on a leg opens the game the other ready started, once', () => {
  const waiting = board(leg(1, { ready: true }), leg(2, {}));
  const started = board(leg(1, { ready: true, game: 40, active: true, canReady: false }), leg(2, {}));
  expect(startedLeg(waiting, started)).toBe(40);
  expect(startedLeg(started, started)).toBeNull(); // already open: the next poll opens nothing
  expect(startedLeg(undefined, started)).toBeNull(); // the page opened on a running game: its Play button, no jump
  expect(startedLeg(board(leg(1, {})), started)).toBeNull(); // not waiting on it
  expect(startedLeg(waiting, board(leg(1, { ready: true, game: 40, active: true, watch: true })))).toBeNull(); // someone else's board
});
