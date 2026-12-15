<script lang="ts">
  import { Chess, type Square } from 'chess.js';
  import { onMount } from 'svelte';
  import ChevronLeft from '@lucide/svelte/icons/chevron-left';
  import ChevronRight from '@lucide/svelte/icons/chevron-right';
  import X from '@lucide/svelte/icons/x';
  import Flag from '@lucide/svelte/icons/flag';
  import ChessPawn from '@lucide/svelte/icons/chess-pawn';
  import Handshake from '@lucide/svelte/icons/handshake';
  import Volume2 from '@lucide/svelte/icons/volume-2';
  import VolumeX from '@lucide/svelte/icons/volume-x';
  import { chess, type ChessAction, type ChessGame, type ChessSide } from '../../lib/api/chess';
  import { ApiErr } from '../../lib/api';
  import { materialBalance, moveInPosition } from '../../lib/games/chessPosition';
  import { rememberAccuracy } from '../../lib/games/chessReportStats';
  import { gameAccuracy } from '../../lib/games/chessAccuracy';
  import type { MoveReview } from '../../lib/games/chessAnalysis';
  import { chessSound } from '../../lib/games/chessSound';
  import { cw } from '../../lib/i18n/chess';
  import { t } from '../../lib/i18n/index.svelte';
  import { session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { say, type Overlay } from '../../lib/state/ui.svelte';
  import { haptic } from '../../lib/tg';
  import Avatar from '../../ui/Avatar.svelte';
  import Button from '../../ui/Button.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import Pane from '../../ui/Pane.svelte';
  import Board from './ChessBoard.svelte';
  import ChessResult from './ChessResult.svelte';
  import ChessEvaluationGraph from './ChessEvaluationGraph.svelte';
  import ChessReviewSummary from './ChessReviewSummary.svelte';
  import ChessReviewIcon from './ChessReviewIcon.svelte';
  import { chessClock, chessResultLabel, clockGroup, clockLabel } from '../../lib/games/chess';

  let { overlay, id }: { overlay: Overlay; id: number } = $props();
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

  const opposite = (side: ChessSide): ChessSide => side === 'w' ? 'b' : 'w';
  const turn = $derived(game?.fen.split(' ')[1] as ChessSide | undefined);
  const current = $derived(reviewing === null);
  const showResult = $derived(!!game?.result && !viewBoard && !mateFall);
  const history = $derived.by(() => {
    if (!game?.moves.length) return;
    const board = new Chess();
    const states: { fen: string; uci?: string; san?: string }[] = [{ fen: board.fen() }];
    for (const uci of game.moves) {
      const m = board.move({ from: uci.slice(0, 2) as Square, to: uci.slice(2, 4) as Square, promotion: uci[4] });
      states.push({ fen: m.after, uci, san: m.san });
    }
    return states;
  });
  const boardFen = $derived(suggestion?.fen ?? (reviewing === null ? preview?.fen ?? game?.fen : history?.[reviewing]?.fen));
  const step = $derived(suggestion ? suggestion.uci :
    reviewing === null ? preview?.uci ?? game?.moves.at(-1) : history?.[reviewing]?.uci);
  const canPlay = $derived(!!game && !game.spectator && !game.result && current && !gone && !overlay.closing && !pending &&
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
    if (game.result || gone || stopped || overlay.closing || !current || game.moves.length > queued.ply + 1) {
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
      const next = await chess.game(id, full ? undefined : game?.version);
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
    if (!old || pending || old.result || stopped || overlay.closing) return;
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

  function evaluationLabel(score: number) {
    const prefix = score < 0 ? '−' : score > 0 ? '+' : '';
    return `${prefix}${Math.abs(score) > 9000 ? `M${10000 - Math.abs(score)}` : (Math.abs(score) / 100).toFixed(2)}`;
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
</script>

{#snippet player(side: ChessSide)}
  {#if game}
    {@const p = side === 'w' ? game.white : game.black}
    {@const edge = side === 'w' ? balance : -balance}
    {@const active = !game.result && (preview ? opposite(game.side) : turn) === side}
    <div class="player">
      <Avatar person={p} size={38} tappable={false} />
      <div class="who">
        <strong>{p.name}</strong>
        <span>{cw(side === 'w' ? 'white' : 'black')}{#if game.ranked} · {side === 'w' ? game.whiteRating : game.blackRating}{/if}</span>
      </div>
      {#if edge > 0}<span class="material" aria-label={cw('materialEdge', { n: edge })}>+{edge}</span>{/if}
      <span class={['clock', { active, low: active && low(side) }]} aria-label={`${p.name} ${timeLeft(side)}`}>{timeLeft(side)}</span>
    </div>
  {/if}
{/snippet}

<Pane {overlay} title={cw('title')} icon={ChessPawn} bare>
  <div class="court">
    <h1 class="sr-only">{cw('title')}</h1>
    {#if gone}
      <p class="message">{cw('unavailable')}</p>
    {:else if game && boardFen}
      <div class="match">
        <span>{cw(game.spectator && !game.result ? 'watchGame' : game.ranked ? clockGroup(game.control) : 'casual')} <span class="middle">·</span> {clockLabel(game.control)}</span>
        <IconButton icon={sound ? Volume2 : VolumeX} kind="gray" size="s" label={cw(sound ? 'soundOn' : 'soundOff')} on={sound} onclick={() => {
          sound = !sound;
          chessSound.enabled = sound;
          chessSound.unlock();
        }} />
      </div>
      {#if showResult}
        <ChessResult {game} title={chessResultLabel(game)} viewBoard={() => { showAnalysis = false; viewBoard = true; }} />
        {#if game.moves.length}
          <Button full kind="secondary" size="m" onclick={openAnalysis}>{cw('gameReport')}</Button>
          {#if accuracy}
            <ChessReviewSummary {reviews} {accuracy} />
          {:else if analysisError}
            <p role="status">{cw('stockfishUnavailable')}</p>
            <Button kind="plain" size="m" onclick={() => void runAnalysis()}>{t('common.retry')}</Button>
          {:else if analyzing}
            <p>{cw('stockfishProgress', { current: reviews.length, total: game.moves.length })}</p>
          {/if}
        {/if}
      {:else}
        {#if !showAnalysis && !mateFall}{@render player(opposite(game.side))}{/if}
        <div class="position" role="presentation" onpointerdowncapture={finishIntro} onkeydowncapture={finishIntro}>
          <Board fen={boardFen} side={game.side} theme={game.theme} opponentTheme={intro ? game.opponentTheme : undefined} {step} {playable} {premovable}
            premove={queued?.uci} {reviewGrade} {mateFall} move={chooseMove} illegal={illegalMove} />
          {#if intro}
            <div class="opening" aria-live="polite">
              <div data-chess-theme={game.opponentTheme}><span>{cw('opponentTheme')}</span><strong>{cw(game.opponentTheme)}</strong></div>
              <div data-chess-theme={game.theme}><span>{cw('ownTheme')}</span><strong>{cw(game.theme)}</strong></div>
            </div>
          {/if}
        </div>
        {#if !showAnalysis && !mateFall}{@render player(game.side)}{/if}
        {#if !mateFall}
          <div class="playline">
            <div class={['turn', { mine: playable }]} aria-live="polite">
              {#if offline}{cw('reconnect')}
              {:else if queued}{cw('premove')}
              {:else if current}<span class="signal"></span>{status}
              {:else}{cw('moveNo', { current: reviewing ?? 0, total: game.moves.length })}{/if}
            </div>
            <div class="actions">
              {#if queued}
                <IconButton icon={X} kind="plain" size="s" label={cw('cancelPremove')} onclick={() => (queued = undefined)} />
              {/if}
              <IconButton icon={ChevronLeft} kind="gray" size="l" label={cw('prev')} disabled={(reviewing ?? game.moves.length) === 0 || pending}
                onclick={() => navigate(-1)} />
              <IconButton icon={ChevronRight} kind="gray" size="l" label={cw('next')} disabled={current || pending}
                onclick={() => navigate(1)} />
            </div>
          </div>
          {#if showAnalysis && (review || evaluation !== undefined || analyzing || analysisError)}
            <div class="analysis surface">
              {#if review}
                <ChessReviewIcon grade={review.grade} size="large" />
                <div class="analysisText"><strong>{review.played} · {cw(review.grade)}</strong></div>
                {#if review.grade !== 'best'}
                  <Button full kind="gray" size="m" onclick={toggleSuggestion}>
                    {suggestion ? cw('stockfishPlayed') : cw('stockfishBest', { move: review.best })}
                  </Button>
                {/if}
              {/if}
              {#if evaluation !== undefined}
                <p>{cw('positionEval', { score: evaluationLabel(evaluation) })}</p>
              {/if}
              {#if analyzing}
                <p>{cw('stockfishProgress', { current: reviews.length, total: game.moves.length })}</p>
              {:else if analysisError}
                <p role="status">{cw('stockfishUnavailable')}</p>
                <Button kind="plain" size="s" onclick={() => void runAnalysis()}>{t('common.retry')}</Button>
              {/if}
            </div>
          {:else if !current && !showAnalysis}
            <Button full kind="secondary" size="m" onclick={() => (reviewing = null)}>{cw('live')}</Button>
          {/if}
        {/if}
      {/if}
      {#if game.result}
        {#if showAnalysis && graphScores.length > 1}
          <ChessEvaluationGraph scores={graphScores} total={game.moves.length} ply={reviewPly} {selectPly} />
        {/if}
        {#if viewBoard}
          <Button full kind="plain" size="m" onclick={() => { clearSuggestion(); reviewing = null; viewBoard = false; }}>{cw('viewResult')}</Button>
        {/if}
      {:else if !game.spectator && game.drawBy && game.drawBy !== game.side}
        <div class="draw surface">
          <span>{cw('askDraw')}</span>
          <Button kind="secondary" size="m" disabled={pending} onclick={() => void act('decline')}>{cw('decline')}</Button>
          <Button kind="primary" size="m" disabled={pending} onclick={() => void act('draw')}>{cw('accept')}</Button>
        </div>
      {:else if !game.spectator}
        <div class="gameActions">
          <Button kind="plain" size="m" disabled={pending || game.moves.length < 2 || game.drawBy !== null} onclick={() => void act('draw')}>
            {#snippet icon()}<Handshake size={18} />{/snippet}{cw(game.drawBy ? 'offered' : 'offer')}
          </Button>
          <Button kind="plain" size="m" disabled={pending} onclick={() => void resign()}>
            {#snippet icon()}<Flag size={17} />{/snippet}{cw('resign')}
          </Button>
        </div>
      {/if}
    {:else}
      <p class="message" role="status">{offline ? cw('reconnect') : t('web.loading')}</p>
    {/if}
  </div>
</Pane>

<style>
  .sr-only { position: absolute; width: 1px; height: 1px; padding: 0; overflow: hidden; clip-path: inset(50%); }
  .court { width: min(100%, 490px); margin-inline: auto; display: grid; gap: var(--s-2); }
  .match, .player, .playline { display: flex; align-items: center; justify-content: space-between; gap: var(--s-2); min-width: 0; }
  .match { color: var(--text-2); font: var(--type-cap); padding-inline: var(--s-1); }
  .middle { margin-inline: var(--s-1); }
  .player { gap: var(--s-3); padding: var(--s-1) 0; }
  .who { min-width: 0; flex: 1; display: grid; gap: 2px; }
  .who strong { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font: var(--type-body); font-weight: 700; }
  .who span, .message { color: var(--text-2); font: var(--type-sub); }
  .material { padding: var(--s-1) var(--s-2); border-radius: var(--r-s); background: var(--success-soft);
    color: var(--success-text); font: var(--type-cap); font-variant-numeric: tabular-nums; }
  .clock { min-width: 4.3ch; text-align: center; font: var(--type-heading); font-variant-numeric: tabular-nums;
    padding: var(--s-2) var(--s-3); border-radius: var(--r-s); background: var(--surface-2); color: var(--text); }
  .clock.active { background: var(--text); color: var(--bg); }
  .clock.low { background: var(--danger); color: white; }
  .turn { display: flex; align-items: center; gap: var(--s-2); color: var(--text-2); font: var(--type-cap); }
  .turn.mine { color: var(--text); }
  .signal { width: 6px; height: 6px; border-radius: var(--r-full); background: currentColor; flex: none; }
  .mine .signal { background: var(--success); }
  .actions, .gameActions { display: flex; align-items: center; }
  .actions { gap: var(--s-2); }
  .gameActions { justify-content: center; flex-wrap: wrap; }
  .position { position: relative; }
  .analysis { display: flex; align-items: center; flex-wrap: wrap; gap: var(--s-2); padding: var(--s-2) var(--s-3);
    min-height: 52px; border-radius: var(--r-m); }
  .analysisText { flex: 1; min-width: 0; }
  .analysis strong { font: var(--type-body); font-weight: 700; }
  .opening {
    position: absolute; z-index: 4; inset: 0; pointer-events: none;
    display: grid; grid-template-rows: 1fr 1fr; align-items: center; justify-items: center;
    animation: opening-board 1450ms var(--ease) both;
  }
  .opening div {
    display: grid; gap: 3px; min-width: min(128px, 90%); max-width: 90%; padding: var(--s-2) var(--s-3);
    border: 1px solid var(--chess-frame); border-radius: var(--r-m); color: var(--chess-cover-text);
    background: var(--chess-cover); box-shadow: var(--media-lift); text-align: center;
    overflow-wrap: anywhere;
  }
  .opening div:first-child { align-self: end; margin-bottom: var(--s-2); }
  .opening div:last-child { align-self: start; margin-top: var(--s-2); }
  .opening span { font: var(--type-cap); color: var(--chess-cover-muted); }
  .opening strong { font: var(--type-body); font-weight: 700; }
  @keyframes opening-board {
    0% { opacity: 0; transform: scale(.97); }
    22%, 72% { opacity: 1; transform: scale(1); }
    100% { opacity: 0; transform: scale(1); }
  }
  :global(html.lowfx) .opening { animation: none; }
  @media (prefers-reduced-motion: reduce) { .opening { animation: none; } }
  p { margin: 0; font: var(--type-sub); color: var(--text-2); }
  .draw { display: flex; flex-wrap: wrap; justify-content: end; align-items: center; gap: var(--s-2); padding: var(--s-3); border-radius: var(--r-m); }
  .draw span { flex: 1 1 100%; font: var(--type-body); }
</style>
