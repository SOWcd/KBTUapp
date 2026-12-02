import { Chess, type PieceSymbol, type Square } from 'chess.js';

const POINTS: Record<PieceSymbol, number> = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 0 };

export function materialBalance(fen: string): number {
  let balance = 0;
  for (const piece of fen.split(' ', 1)[0]) {
    const type = piece.toLowerCase();
    balance += (POINTS[type as PieceSymbol] ?? 0) * (piece === type ? -1 : 1);
  }
  return balance;
}

export function moveInPosition(fen: string, uci: string) {
  try {
    return new Chess(fen).move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] });
  } catch {
    return undefined;
  }
}

// An opponent move can clear a line, create a capture, or make a square unsafe.
export function canPremove(board: Chess, from: Square, to: Square): boolean {
  const piece = board.get(from);
  if (!piece || from === to) return false;
  const file = to.charCodeAt(0) - from.charCodeAt(0);
  const rank = Number(to[1]) - Number(from[1]);
  const x = Math.abs(file), y = Math.abs(rank);
  switch (piece.type) {
    case 'p': {
      const forward = piece.color === 'w' ? rank : -rank;
      return (forward === 1 && x <= 1) ||
        (forward === 2 && x === 0 && from[1] === (piece.color === 'w' ? '2' : '7'));
    }
    case 'n': return x * y === 2;
    case 'b': return x === y;
    case 'r': return x === 0 || y === 0;
    case 'q': return x === y || x === 0 || y === 0;
    case 'k': return Math.max(x, y) === 1 ||
      (y === 0 && x === 2 && from === (piece.color === 'w' ? 'e1' : 'e8'));
  }
}
