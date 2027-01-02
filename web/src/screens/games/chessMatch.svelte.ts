import { Chess } from 'chess.js';
import { onMount } from 'svelte';
import { chess, type ChessAction, type ChessGame, type ChessSide } from '../../lib/api/chess';
import { ApiErr } from '../../lib/api';
import { materialBalance, moveInPosition } from '../../lib/games/chessPosition';
import { rememberAccuracy } from '../../lib/games/chessReportStats';
import { gameAccuracy } from '../../lib/games/chessAccuracy';
import type { MoveReview } from '../../lib/games/chessAnalysis';
import { chessSound } from '../../lib/games/chessSound';
import { chessClock, chessResultLabel, clockGroup } from '../../lib/games/chess';
import { cw } from '../../lib/i18n/chess';
import { t } from '../../lib/i18n/index.svelte';
import { session } from '../../lib/state/session.svelte';
import { sheets } from '../../lib/state/sheets';
import { say } from '../../lib/state/ui.svelte';
import { haptic } from '../../lib/tg';

export const opposite = (side: ChessSide): ChessSide => side === 'w' ? 'b' : 'w';

export function createChessMatch(getId: () => number, isClosing: () => boolean) {
  let game = $state.raw<ChessGame>();
  let received = $state(0);
  let clock = $state(0);
  let pending = $state(false);
  let preview = $state<{ uci: string; fen: string; at: number; left: number }>();
  let queued = $state<{ uci: string; ply: number }>();
  let reviewing = $state<number | null>(null);
  let viewBoard = $state(false);
  let showAnalysis = $state(false);
  let analyzing = $state(false);
  let analysisError = $state(false);
  let finalEvaluation = $state<number>();
  let analysisRun: AbortController | undefined;
  const reviews = $state<MoveReview[]>([]);
  const accuracy = $derived(finalEvaluation === undefined ? undefined :
    gameAccuracy([15, ...reviews.slice(1).map((move) => move.evaluation), finalEvaluation]));
  const graphScores = $derived.by(() => {
    if (!showAnalysis) return [];
    const scores = reviews.map((move) => move.evaluation);
    if (finalEvaluation !== undefined) scores.push(finalEvaluation);
    return scores;
  });
  const reviewPly = $derived(reviewing ?? game?.moves.length ?? 0);
  const review = $derived(reviews[reviewPly - 1]);
  let suggestion = $state<{ fen: string; uci?: string }>();
  const evaluation = $derived(suggestion ? review?.evaluation : reviews[reviewPly]?.evaluation ??
    (reviewPly === game?.moves.length ? finalEvaluation : undefined));
  let suggestionTimer: ReturnType<typeof setTimeout> | undefined;
  const reviewGrade = $derived(showAnalysis && !suggestion ? review?.grade : undefined);
  let mateFall = $state(false);
  let mateTimer: ReturnType<typeof setTimeout> | undefined;
  let intro = $state(false);
  let introTimer: ReturnType<typeof setTimeout> | undefined;
  let sound = $state(chessSound.enabled);
  let offline = $state(false);
  let gone = $state(false);
  let stopped = false;

  const turn = $derived(game?.fen.split(' ')[1] as ChessSide | undefined);
  const current = $derived(reviewing === null);
  const activeSide = $derived(!game || game.result ? undefined : preview ? opposite(game.side) : turn);
  const showResult = $derived(!!game?.result && !viewBoard && !mateFall);
  const history = $derived.by(() => {
    if (!game?.moves.length) return;
    const board = new Chess();
    const states: { fen: string; uci?: string; san?: string }[] = [{ fen: board.fen() }];
    for (const uci of game.moves) {
      const m = board.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] });
      states.push({ fen: m.after, uci, san: m.san });
    }
    return states;
  });
  const boardFen = $derived(suggestion?.fen ?? (reviewing === null ? preview?.fen ?? game?.fen : history?.[reviewing]?.fen));
  const step = $derived(suggestion ? suggestion.uci :
    reviewing === null ? preview?.uci ?? game?.moves.at(-1) : history?.[reviewing]?.uci);
  const canPlay = $derived(!!game && !game.spectator && !game.result && current && !gone && !isClosing() && !pending &&
    clock < received + (game.deadline - game.now));
  const playable = $derived(canPlay && turn === game?.side);
  const premovable = $derived(canPlay && turn !== game?.side);
  const balance = $derived(boardFen ? materialBalance(boardFen) : 0);
  // a bullet game waiting on the opponent asks five times a second: at 620 ms each move cost over half a second of a minute
  const fast = $derived(!!game && !game.spectator && turn !== game.side && clockGroup(game.control) === 'bullet');
  const status = $derived(game?.result ? chessResultLabel(game) : cw(game?.spectator ? (turn === 'w' ? 'white' : 'black') :
    (preview || turn !== game?.side) ? 'wait' : 'turn'));

  function usePremove() {
    if (!queued || !game) return;
    if (game.result || gone || stopped || isClosing() || !current || game.moves.length > queued.ply + 1) {
      queued = undefined;
    } else if (playable && game.moves.length === queued.ply + 1) {
      const { uci } = queued;
      queued = undefined;
      void act('move', uci);
    }
  }

  function illegalMove() {
    chessSound.unlock();
    chessSound.play('illegal');
  }

  function chooseMove(uci: string) {
    if (playable) {
      queued = undefined;
      void act('move', uci);
    } else if (premovable && game) {
      chessSound.unlock();
      queued = { uci, ply: game.moves.length };
      chessSound.play('premove');
      haptic.tap();
    }
  }

  function apply(next: ChessGame, start: number) {
    const before = game;
    if (before && next.version < before.version) return;
    const now = performance.now();
    received = (now + start) / 2;
    clock = now;
    game = next;
    offline = false;
    if (next.result || next.moves.length !== before?.moves.length) preview = undefined;
    if (next.result || next.moves.length) finishIntro();
    if (next.result && !before?.result) {
      if (before) chessSound.play('game-end');
      if (before && next.reason === 'mate' && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
        reviewing = null;
        mateFall = true;
        mateTimer = setTimeout(() => (mateFall = false), 820);
      }
    } else if (!before && !next.spectator) {
      if (!next.moves.length && next.now - next.startedAt < 8000) {
        intro = true;
        chessSound.play('game-start');
        introTimer = setTimeout(finishIntro, 1450);
      }
    } else if (before && next.moves.length > before.moves.length && (next.spectator || next.fen.split(' ')[1] === next.side)) {
      const san = history?.at(-1)?.san;
      if (san) chessSound.move(san, false);
      haptic.soft();
    }
    usePremove();
  }

  function finishIntro() {
    clearTimeout(introTimer);
    intro = false;
  }

  async function refresh(full = false) {
    const start = performance.now();
    try {
      const next = await chess.game(getId(), full ? undefined : game?.version);
      if (stopped) return;
      if (next) apply(next, start);
      offline = false;
    } catch (err) {
      if (stopped) return;
      if (err instanceof ApiErr && ['not_found', 'need_student'].includes(err.code)) {
        gone = true;
        queued = undefined;
      } else offline = true;
    }
  }

  onMount(() => {
    let timer: ReturnType<typeof setTimeout>;
    let running = false;
    let force = true;
    async function poll() {
      if (stopped || running) return;
      clearTimeout(timer);
      if (document.hidden || gone || game?.result) return;
      running = true;
      const full = force;
      force = false;
      await refresh(full);
      running = false;
      if (!stopped && !game?.result) timer = setTimeout(poll, force ? 0 : offline ? 1800 : fast ? 200 : 620);
    }
    const visible = () => { if (!document.hidden) { force = true; void poll(); } };
    let second = 0;
    const ticker = setInterval(() => {
      if (!game || game.result || document.hidden) return;
      clock = performance.now();
      const s = Math.ceil(msLeft(game.side) / 1000);
      if (s !== second && playable && low(game.side)) chessSound.play('tick');
      second = s;
    }, 100);
    void poll();
    document.addEventListener('visibilitychange', visible);
    return () => {
      stopped = true;
      analysisRun?.abort();
      clearTimeout(mateTimer);
      clearTimeout(suggestionTimer);
      clearInterval(ticker);
      clearTimeout(introTimer);
      clearTimeout(timer);
      document.removeEventListener('visibilitychange', visible);
    };
  });

  function msLeft(side: ChessSide) {
    if (!game) return 0;
    let left = side === 'w' ? game.whiteMs : game.blackMs;
    if (!game.result) {
      if (preview && game.side === side) left = preview.left;
      else if (preview) left -= clock - preview.at;
      else if (turn === side) left = game.deadline - game.now - (clock - received);
    }
    return Math.max(0, left);
  }
  const LOW = 10_000; // the last seconds: the clock turns red, and my own ticks
  const low = (side: ChessSide) => !!game && !game.result && game.moves.length > 1 && msLeft(side) < LOW;
  function timeLeft(side: ChessSide) {
    const seconds = Math.ceil(msLeft(side) / 1000);
    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
  }

  async function act(action: ChessAction, uci?: string) {
    const old = game;
    if (!old || pending || old.result || stopped || isClosing()) return;
    const move = uci ? moveInPosition(old.fen, uci) : undefined;
    if (uci && !move) { illegalMove(); return; }
    chessSound.unlock();
    pending = true;
    const start = performance.now();
    if (uci && move) {
      preview = { uci, fen: move.after, at: start, left: Math.max(0, old.deadline - old.now - (start - received)) + chessClock(old.control).seconds * 1000 };
      chessSound.move(move.san, true);
      haptic.tap();
    }
    try {
      const next = await chess.play(old.id, action, old.version, old.moves.length, uci);
      if (stopped) return;
      apply(next, start);
      // a slow answer (the app went to the background) gives no true send time: re-read the clock once
      if (performance.now() - start > 2000) void refresh(true);
      if (uci && next.moves[old.moves.length] !== uci && !next.result) {
        chessSound.play('illegal');
        say(cw('reject'), 'warning_3d');
      }
    } catch (err) {
      if (stopped) return;
      if (err instanceof ApiErr && ['bad_input', 'conflict'].includes(err.code)) {
        if (uci) chessSound.play('illegal');
        say(cw(err.message === 'chess_stale' ? 'stale' : err.message === 'chess_draw_soon' ? 'drawSoon' : 'reject'), 'warning_3d');
      }
      else offline = true;
      void refresh(true);
    } finally {
      preview = undefined;
      pending = false;
      usePremove();
    }
  }

  async function resign() {
    const ok = await sheets.ask({ title: cw('resignAsk'), ok: cw('resign'), cancel: t('common.cancel'), danger: true });
    if (ok && !stopped) void act('resign');
  }

  function openAnalysis() {
    if (!game?.result || !game.moves.length) return;
    showAnalysis = true;
    if (!viewBoard) {
      viewBoard = true;
      selectPly(1);
      reviewSound(1);
    }
    void runAnalysis();
  }

  async function runAnalysis() {
    if (!game?.result || analyzing || !game.moves.length || finalEvaluation !== undefined) return;
    const moves = game.moves;
    const viewer = session.me?.id;
    const run = new AbortController();
    analysisRun = run;
    analyzing = true;
    analysisError = false;
    try {
      const { analyzeGame } = await import('../../lib/games/chessAnalysis');
      finalEvaluation = await analyzeGame(moves, reviews.length, run.signal, (move) => reviews.push(move));
      if (game.tournament && !game.spectator && viewer && session.me?.id === viewer) {
        const own = accuracy?.[game.side === 'w' ? 0 : 1];
        if (own != null) rememberAccuracy(viewer, game.id, own);
      }
    } catch {
      if (!run.signal.aborted) analysisError = true;
    } finally {
      analyzing = false;
      analysisRun = undefined;
    }
  }

  function reviewSound(ply: number) {
    const san = history?.[ply]?.san;
    if (!game?.result || !san) return;
    chessSound.unlock();
    chessSound.move(san, game.side === (ply % 2 ? 'w' : 'b'));
  }

  function clearSuggestion() {
    clearTimeout(suggestionTimer);
    suggestion = undefined;
  }

  function toggleSuggestion() {
    if (suggestion) { clearSuggestion(); return; }
    const fen = history?.[reviewPly - 1]?.fen;
    if (!fen || !review) return;
    const uci = review.bestUci;
    const move = moveInPosition(fen, uci);
    if (!move) return;
    chessSound.unlock();
    suggestion = { fen };
    suggestionTimer = setTimeout(() => {
      suggestion = { fen: move.after, uci };
      chessSound.move(move.san, game?.side === move.color);
    }, 110);
  }

  function selectPly(ply: number) {
    clearSuggestion();
    const total = game?.moves.length ?? 0;
    if (ply !== total) queued = undefined;
    reviewing = ply === total ? null : ply;
  }

  function navigate(by: number) {
    const total = game?.moves.length ?? 0;
    const ply = Math.max(0, Math.min(total, (reviewing ?? total) + by));
    selectPly(ply);
    reviewSound(ply);
  }

  function toggleSound() {
    sound = !sound;
    chessSound.enabled = sound;
    chessSound.unlock();
  }

  function showBoard() {
    showAnalysis = false;
    viewBoard = true;
  }

  function returnToResult() {
    clearSuggestion();
    reviewing = null;
    viewBoard = false;
  }

  return {
    get game() { return game; },
    get boardFen() { return boardFen; },
    get activeSide() { return activeSide; },
    get balance() { return balance; },
    get sound() { return sound; },
    get gone() { return gone; },
    get offline() { return offline; },
    get showResult() { return showResult; },
    get showAnalysis() { return showAnalysis; },
    get accuracy() { return accuracy; },
    get reviews() { return reviews; },
    get analysisError() { return analysisError; },
    get analyzing() { return analyzing; },
    get mateFall() { return mateFall; },
    get intro() { return intro; },
    get step() { return step; },
    get playable() { return playable; },
    get premovable() { return premovable; },
    get premove() { return queued?.uci; },
    get reviewGrade() { return reviewGrade; },
    get current() { return current; },
    get status() { return status; },
    get reviewing() { return reviewing; },
    get pending() { return pending; },
    get review() { return review; },
    get evaluation() { return evaluation; },
    get showingSuggestion() { return !!suggestion; },
    get graphScores() { return graphScores; },
    get reviewPly() { return reviewPly; },
    get viewBoard() { return viewBoard; },
    low, timeLeft, toggleSound, showBoard, returnToResult, openAnalysis, runAnalysis,
    finishIntro, chooseMove, illegalMove, navigate, toggleSuggestion, selectPly, act, resign,
    cancelPremove: () => { queued = undefined; },
    goLive: () => { reviewing = null; },
  };
}
