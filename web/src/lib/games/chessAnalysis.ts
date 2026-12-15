import { Chess } from 'chess.js';
import workerUrl from 'stockfish/bin/stockfish-19-lite-single.js?url';
import wasmUrl from 'stockfish/bin/stockfish-19-lite-single.wasm?url';

export type MoveGrade = 'best' | 'excellent' | 'good' | 'inaccuracy' | 'mistake' | 'blunder';
export type MoveReview = { grade: MoveGrade; played: string; best: string; bestUci: string; evaluation: number };

function moveGrade(loss: number): MoveGrade {
  if (loss <= 20) return 'excellent';
  if (loss <= 50) return 'good';
  if (loss <= 100) return 'inaccuracy';
  if (loss <= 200) return 'mistake';
  return 'blunder';
}

export async function analyzeGame(moves: string[], first: number, signal: AbortSignal, onMove: (move: MoveReview) => void) {
  if (signal.aborted) throw signal.reason;
  // Stockfish reads the WASM location from the worker's fragment. Vite hashes the two assets independently.
  const wasm = new URL(wasmUrl, location.href).href;
  const worker = new Worker(`${workerUrl}#${encodeURIComponent(wasm)}`);
  try {
    await exchange(worker, 'uciok', signal, 'uci');
    await exchange(worker, 'readyok', signal, 'setoption name Hash value 16', 'isready');
    const board = new Chess();
    for (const move of moves.slice(0, first)) board.move(move);

    let position = first ? `position startpos moves ${moves.slice(0, first).join(' ')}` : 'position startpos';
    for (let ply = first; ply < moves.length; ply++) {
      const move = moves[ply];
      const best = await exchange(worker, 'bestmove ', signal, position, 'go nodes 18000');
      const bestMove = best.line.split(' ')[1];
      let grade: MoveGrade = 'best';
      if (best.score === undefined) throw new Error('Stockfish returned no evaluation');
      if (move !== bestMove) {
        const played = await exchange(worker, 'bestmove ', signal, `go nodes 18000 searchmoves ${move}`);
        if (played.score === undefined) throw new Error('Stockfish returned no evaluation');
        grade = moveGrade(best.score - played.score);
      }
      const bestSan = board.move(bestMove).san;
      board.undo();
      const playedSan = board.move(move).san;
      onMove({ grade, played: playedSan, best: bestSan, bestUci: bestMove, evaluation: ply % 2 ? -best.score : best.score });
      position += `${ply ? '' : ' moves'} ${move}`;
    }
    const sign = board.turn() === 'w' ? 1 : -1;
    if (board.isCheckmate()) return -sign * 10000;
    if (board.isDraw()) return 0;
    const final = await exchange(worker, 'bestmove ', signal, position, 'go nodes 18000');
    if (final.score === undefined) throw new Error('Stockfish returned no evaluation');
    return sign * final.score;
  } finally {
    worker.terminate();
  }
}

function exchange(worker: Worker, until: string, signal: AbortSignal, ...commands: string[]) {
  if (signal.aborted) throw signal.reason;
  return new Promise<{ line: string; score?: number }>((resolve, reject) => {
    let score: number | undefined;
    const timer = setTimeout(() => fail(new Error('Stockfish timed out')), 12000);
    function cleanup() {
      clearTimeout(timer);
      worker.removeEventListener('message', receive);
      worker.removeEventListener('error', fail);
      signal.removeEventListener('abort', abort);
    }
    function fail(error: unknown) { cleanup(); reject(error); }
    function abort() { fail(signal.reason); }
    function receive({ data }: MessageEvent<string>) {
      if (typeof data !== 'string') return;
      if (data.startsWith(until)) {
        cleanup();
        resolve({ line: data, score });
        return;
      }
      const evaluation = /\bscore (cp|mate) (-?\d+)\b/.exec(data);
      if (evaluation && !/\b(?:upperbound|lowerbound)\b/.test(data)) {
        const value = Number(evaluation[2]);
        // Mate scores outrank centipawns while preserving the preference for a quicker mate.
        score = evaluation[1] === 'mate' ? (value > 0 ? 1 : -1) * (10000 - Math.min(999, Math.abs(value)))
          : Math.min(9000, Math.max(-9000, value));
      }
    }
    worker.addEventListener('message', receive);
    worker.addEventListener('error', fail);
    signal.addEventListener('abort', abort, { once: true });
    for (const command of commands) worker.postMessage(command);
  });
}
