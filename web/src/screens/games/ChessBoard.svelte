<script lang="ts">
  import { Chess, SQUARES, type Color, type PieceSymbol, type Square } from 'chess.js';
  import ChessPiece from './ChessPiece.svelte';
  import ChessReviewIcon from './ChessReviewIcon.svelte';
  import type { MoveGrade } from '../../lib/games/chessAnalysis';
  import type { ChessTheme } from '../../lib/api/chess';
  import { canPremove } from '../../lib/games/chessPosition';
  import { cw } from '../../lib/i18n/chess';
  import { haptic } from '../../lib/tg';

  type Piece = { type: PieceSymbol; color: Color };
  let { fen, side, step, playable, premovable, premove, theme, opponentTheme, reviewGrade, mateFall, move, illegal }: {
    fen: string; side: Color; step?: string; playable: boolean; premovable: boolean; premove?: string;
    theme: ChessTheme; opponentTheme?: ChessTheme; reviewGrade?: MoveGrade; mateFall?: boolean; move: (uci: string) => void; illegal: () => void;
  } = $props();

  const position = $derived(new Chess(fen));
  const squares = $derived(side === 'w' ? SQUARES : SQUARES.slice().reverse());
  const turn = $derived(position.turn());
  const check = $derived(position.isCheck());
  let selection = $state<{ fen: string; square: Square }>();
  const selected = $derived(selection?.fen === fen ? selection.square : undefined);
  let focus = $state<Square>('e2');
  let choices = $state<{ fen: string; from: Square; to: Square }>();
  const interactive = $derived(playable || premovable);
  const promotion = $derived(choices?.fen === fen && interactive ? choices : undefined);
  let drag = $state<{ fen: string; id: number; from: Square; piece: Piece; x: number; y: number; left: number; top: number; size: number; startX: number; startY: number; moved: boolean; touch: boolean; over?: Square }>();
  let dragClick = false;
  const targets = $derived(selected && playable ? position.moves({ square: selected, verbose: true }) : []);
  // the dots: my legal moves on my turn; while premoving, every square the piece could reach once the board changes
  const legal = $derived(new Set<Square>(playable ? targets.map((m) => m.to)
    : selected && premovable ? SQUARES.filter((to) => canPremove(position, selected, to) && position.get(to)?.color !== side) : []));

  function allowed(from: Square, to: Square): boolean {
    return playable ? legal.has(to) : premovable && canPremove(position, from, to);
  }

  function choose(square: Square) {
    if (!interactive || promotion) return;
    if (selected && allowed(selected, square) && (playable || position.get(square)?.color !== side)) {
      if (position.get(selected)?.type === 'p' && square[1] === (side === 'w' ? '8' : '1')) choices = { fen, from: selected, to: square };
      else move(selected + square);
      selection = undefined;
    } else {
      if (selected && selected !== square && position.get(square)?.color !== side) illegal();
      selection = position.get(square)?.color === side && selected !== square ? { fen, square } : undefined;
      if (selection) haptic.tap();
    }
  }

  function press(e: PointerEvent, from: Square) {
    const piece = position.get(from);
    if (!interactive || promotion || e.button !== 0 || !e.isPrimary || piece?.color !== side) return;
    const cell = e.currentTarget as HTMLElement;
    const r = cell.parentElement!.getBoundingClientRect();
    cell.setPointerCapture(e.pointerId);
    drag = { fen, id: e.pointerId, from, piece, x: e.clientX - r.left, y: e.clientY - r.top,
             left: r.left, top: r.top, size: r.width, startX: e.clientX, startY: e.clientY, moved: false, touch: e.pointerType === 'touch' };
  }

  function slide(e: PointerEvent) {
    if (!drag || drag.fen !== fen || e.pointerId !== drag.id) return;
    if (!drag.moved && Math.hypot(e.clientX - drag.startX, e.clientY - drag.startY) <= 7) return;
    if (!drag.moved) { selection = { fen, square: drag.from }; drag.moved = true; }
    drag.x = e.clientX - drag.left;
    drag.y = e.clientY - drag.top;
    const x = Math.floor(drag.x * 8 / drag.size), y = Math.floor(drag.y * 8 / drag.size);
    drag.over = x >= 0 && x < 8 && y >= 0 && y < 8 ? squares[y * 8 + x] : undefined;
  }

  function release(e: PointerEvent) {
    if (!drag || drag.fen !== fen || e.pointerId !== drag.id) return;
    const { moved, left, top, size, from } = drag;
    drag = undefined;
    if (!moved) return;
    dragClick = true;
    setTimeout(() => { dragClick = false; }, 0);
    const x = Math.floor((e.clientX - left) * 8 / size);
    const y = Math.floor((e.clientY - top) * 8 / size);
    if (x < 0 || x >= 8 || y < 0 || y >= 8) return;
    const to = squares[y * 8 + x];
    if (allowed(from, to)) choose(to);
    else if (to !== from && position.get(to)?.color !== side) illegal();
  }

  function arrows(e: KeyboardEvent, i: number) {
    const next = { ArrowLeft: i % 8 ? i - 1 : i, ArrowRight: i % 8 < 7 ? i + 1 : i, ArrowUp: i - 8, ArrowDown: i + 8 }[e.key];
    if (next === undefined) return;
    e.preventDefault();
    const board = (e.currentTarget as HTMLElement).parentElement;
    if (squares[next]) board?.querySelector<HTMLButtonElement>(`[data-square="${squares[next]}"]`)?.focus();
  }

  function origin(square: Square, piece: Piece): Square | undefined {
    if (!step) return;
    if (step.slice(2, 4) === square) return step.slice(0, 2) as Square;
    const [from, rank, to] = step;
    if (from === 'e' && step[3] === rank && (to === 'g' || to === 'c') && position.get(`${to}${rank}` as Square)?.type === 'k' &&
        piece.type === 'r' && square === `${to === 'g' ? 'f' : 'd'}${rank}`) {
      return `${to === 'g' ? 'h' : 'a'}${rank}` as Square;
    }
  }
</script>

<div class="board" data-chess-theme={theme} aria-label={check ? `${cw('title')} · ${cw('check')}` : cw('title')} role="group">
  {#each squares as square, i (square)}
    {@const piece = position.get(square)}
    {@const dark = (i + Math.floor(i / 8)) % 2 === 1}
    {@const last = step?.slice(0, 2) === square || step?.slice(2, 4) === square}
    {@const queued = premove?.slice(0, 2) === square || premove?.slice(2, 4) === square}
    <button type="button" class={['cell', { dark, last, queued, over: drag?.moved && drag.over === square, chosen: selected === square, check: check && piece?.type === 'k' && piece.color === turn,
      target: legal.has(square) && piece, emptyTarget: legal.has(square) && !piece }]} data-square={square} tabindex={square === focus ? 0 : -1}
      aria-label={piece ? cw('square', { piece: `${cw(piece.color === 'w' ? 'white' : 'black')} · ${cw(piece.type)}`, square }) : square}
      onfocus={() => (focus = square)} onkeydown={(e) => arrows(e, i)}
      onclick={() => { if (!dragClick) choose(square); }}
      onpointerdown={(e) => press(e, square)} onpointermove={slide} onpointerup={release}
      onpointercancel={() => (drag = undefined)}>
      {#if opponentTheme && i < 32}
        <span class="opponent" data-chess-theme={opponentTheme} aria-hidden="true"></span>
      {/if}
      {#if i % 8 === 0}<span class="rank" aria-hidden="true">{square[1]}</span>{/if}
      {#if i >= 56}<span class="file" aria-hidden="true">{square[0]}</span>{/if}
      {#if piece && !(drag?.moved && drag.fen === fen && drag.from === square)}
        {@const from = origin(square, piece)}
        {@const index = from ? squares.indexOf(from) : i}
        {#key from ? step : `${piece.color}${piece.type}`}
          <span class={['piece', { slide: from, fall: mateFall && check && piece.type === 'k' && piece.color === turn }]} style:--dx={`${(index % 8 - i % 8) * 100}%`}
            style:--dy={`${(Math.floor(index / 8) - Math.floor(i / 8)) * 100}%`}>
            <ChessPiece type={piece.type} color={piece.color} />
          </span>
        {/key}
      {/if}
      {#if reviewGrade && step?.slice(2, 4) === square}
        <span class="reviewIcon"><ChessReviewIcon grade={reviewGrade} size="fill" /></span>
      {/if}
    </button>
  {/each}
  {#if drag?.moved && drag.fen === fen}<div class={['drag', { touch: drag.touch }]} style:left={`${drag.x}px`} style:top={`${drag.y}px`}>
    <ChessPiece type={drag.piece.type} color={drag.piece.color} />
  </div>{/if}
  {#if promotion}
    <div class="promote" role="group" aria-label={cw('promote')}>
      {#each ['q', 'r', 'b', 'n'] as type (type)}
        <button type="button" aria-label={cw(type as PieceSymbol)} onclick={() => {
          if (promotion) move(promotion.from + promotion.to + type);
          choices = undefined;
        }}><ChessPiece type={type as PieceSymbol} color={side} /></button>
      {/each}
    </div>
  {/if}
</div>

<style>
  .board { display: grid; grid-template: repeat(8, minmax(0, 1fr)) / repeat(8, minmax(0, 1fr)); position: relative; aspect-ratio: 1;
    border-radius: var(--r-s); overflow: hidden; isolation: isolate; touch-action: none; user-select: none; }
  .board[data-chess-theme='larpers'] { box-shadow: 0 0 0 2px var(--chess-frame), 0 0 0 4px var(--chess-cover); }
  .cell { padding: 0; border: 0; position: relative; display: grid; place-items: center; min-width: 0; min-height: 0;
    background: var(--chess-light); color: var(--chess-dark-ink); cursor: pointer; }
  .dark { background: var(--chess-dark); color: var(--chess-light-ink); }
  .opponent { position: absolute; inset: 0; pointer-events: none; background: var(--chess-light);
    animation: settle-theme 1450ms var(--ease) both; }
  .dark .opponent { background: var(--chess-dark); }
  .piece { position: relative; }
  @keyframes settle-theme { 0%, 72% { opacity: 1; } 100% { opacity: 0; } }
  :global(html.lowfx) .opponent { animation: none; }
  .cell:focus-visible { outline: 2px solid currentColor; outline-offset: -3px; z-index: 2; }
  .last { background: var(--chess-last-light); color: var(--chess-dark-ink); }
  .dark.last { background: var(--chess-last-dark); }
  .chosen { box-shadow: inset 0 0 0 2px currentColor; }
  .check { background: var(--chess-check); color: var(--chess-dark-ink); }
  .queued { background: var(--chess-premove); color: var(--chess-light-ink); }
  .target::before, .emptyTarget::before { content: ''; position: absolute; border-radius: var(--r-full); }
  .target::before { inset: 3%; outline: 2px solid currentColor; outline-offset: -3px; opacity: .6; }
  .emptyTarget::before { width: 24%; aspect-ratio: 1; background: currentColor; opacity: .42; }
  .rank, .file { position: absolute; font: var(--type-micro); line-height: 1; pointer-events: none; z-index: 1; }
  .rank { top: 3px; left: 3px; }
  .file { right: 3px; bottom: 2px; }
  .reviewIcon { position: absolute; z-index: 3; inset: 1px 1px auto auto; width: 53%; height: auto;
    max-width: 24px; pointer-events: none; }
  .piece, .drag { width: 100%; height: 100%; pointer-events: none; }
  .slide { animation: chess-move 155ms var(--ease) both; z-index: 2; }
  .fall { z-index: 3; transform-origin: 55% 78%; animation: king-fall 610ms var(--ease) 145ms both; }
  @keyframes king-fall {
    0% { transform: rotate(0deg); }
    67% { transform: translate(8%, 9%) rotate(76deg); }
    84% { transform: translate(8%, 9%) rotate(69deg); }
    100% { transform: translate(8%, 9%) rotate(73deg); }
  }
  @keyframes chess-move { from { transform: translate(var(--dx), var(--dy)); } to { transform: translate(0, 0); } }
  .drag { position: absolute; z-index: 3; width: 13.5%; height: 13.5%; transform: translate(-50%, -52%); }
  /* under a finger the piece would be hidden: it rides above it, larger, and the square it would land on is ringed */
  .drag.touch { transform: translate(-50%, -125%) scale(1.7); }
  .over { box-shadow: inset 0 0 0 3px currentColor; }
  .promote { position: absolute; inset: 0; z-index: 4; display: flex; justify-content: center; align-items: center; gap: var(--s-1); background: var(--scrim); }
  .promote button { width: 17%; min-width: var(--tap); aspect-ratio: 1; border: 0; padding: 0; border-radius: var(--r-s); background: var(--chess-light); }
  @media (prefers-reduced-motion: reduce) { .slide, .opponent, .fall { animation: none; } }
</style>
