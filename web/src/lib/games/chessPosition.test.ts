import { Chess } from 'chess.js';
import { describe, expect, it } from 'vitest';
import { canPremove, materialBalance, moveInPosition } from './chessPosition';

describe('live chess position', () => {
  it('scores captures and promotions for the side ahead', () => {
    const game = new Chess();
    expect(materialBalance(game.fen())).toBe(0);
    for (const san of ['e4', 'd5', 'exd5', 'Qxd5']) game.move(san);
    expect(materialBalance(game.fen())).toBe(0);
    const promotion = moveInPosition('4k3/P7/8/8/8/8/8/4K3 w - - 0 1', 'a7a8q');
    expect(materialBalance(promotion!.after)).toBe(9);
  });

  it('allows a speculative capture and validates it against the opponent’s reply', () => {
    const board = new Chess();
    for (const san of ['e4', 'a6', 'e5']) board.move(san);
    expect(canPremove(board, 'e5', 'd6')).toBe(true);
    expect(canPremove(board, 'e5', 'd4')).toBe(false);
    expect(canPremove(board, 'g1', 'g3')).toBe(false);
    const missed = new Chess(board.fen());
    missed.move('b6');
    expect(moveInPosition(missed.fen(), 'e5d6')).toBeUndefined();
    board.move('d5');
    const played = moveInPosition(board.fen(), 'e5d6');
    expect(played?.captured).toBe('p');
    expect(materialBalance(played!.after)).toBe(1);
  });
});
