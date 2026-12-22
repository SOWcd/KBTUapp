<script lang="ts">
  import ChevronLeft from '@lucide/svelte/icons/chevron-left';
  import ChevronRight from '@lucide/svelte/icons/chevron-right';
  import X from '@lucide/svelte/icons/x';
  import Flag from '@lucide/svelte/icons/flag';
  import ChessPawn from '@lucide/svelte/icons/chess-pawn';
  import Handshake from '@lucide/svelte/icons/handshake';
  import Volume2 from '@lucide/svelte/icons/volume-2';
  import VolumeX from '@lucide/svelte/icons/volume-x';
  import type { ChessSide } from '../../lib/api/chess';
  import { chessResultLabel, clockGroup, clockLabel } from '../../lib/games/chess';
  import { cw } from '../../lib/i18n/chess';
  import { t } from '../../lib/i18n/index.svelte';
  import type { Overlay } from '../../lib/state/ui.svelte';
  import Avatar from '../../ui/Avatar.svelte';
  import Button from '../../ui/Button.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import Pane from '../../ui/Pane.svelte';
  import Board from './ChessBoard.svelte';
  import ChessResult from './ChessResult.svelte';
  import ChessEvaluationGraph from './ChessEvaluationGraph.svelte';
  import ChessReviewSummary from './ChessReviewSummary.svelte';
  import ChessReviewIcon from './ChessReviewIcon.svelte';
  import { createChessMatch, opposite } from './chessMatch.svelte';

  let { overlay, id }: { overlay: Overlay; id: number } = $props();
  const match = createChessMatch(() => id, () => overlay.closing);
  const game = $derived(match.game);
  const boardFen = $derived(match.boardFen);

  function evaluationLabel(score: number) {
    const prefix = score < 0 ? '−' : score > 0 ? '+' : '';
    return `${prefix}${Math.abs(score) > 9000 ? `M${10000 - Math.abs(score)}` : (Math.abs(score) / 100).toFixed(2)}`;
  }
</script>

{#snippet player(side: ChessSide)}
  {#if game}
    {@const p = side === 'w' ? game.white : game.black}
    {@const edge = side === 'w' ? match.balance : -match.balance}
    {@const active = match.activeSide === side}
    {@const time = match.timeLeft(side)}
    <div class="player">
      <Avatar person={p} size={38} tappable={false} />
      <div class="who">
        <strong>{p.name}</strong>
        <span>{cw(side === 'w' ? 'white' : 'black')}{#if game.ranked} · {side === 'w' ? game.whiteRating : game.blackRating}{/if}</span>
      </div>
      {#if edge > 0}<span class="material" aria-label={cw('materialEdge', { n: edge })}>+{edge}</span>{/if}
      <span class={['clock', { active, low: active && match.low(side) }]} aria-label={`${p.name} ${time}`}>{time}</span>
    </div>
  {/if}
{/snippet}

<Pane {overlay} title={cw('title')} icon={ChessPawn} bare>
  <div class="court">
    <h1 class="sr-only">{cw('title')}</h1>
    {#if match.gone}
      <p class="message">{cw('unavailable')}</p>
    {:else if game && boardFen}
      <div class="match">
        <span>{cw(game.spectator && !game.result ? 'watchGame' : game.ranked ? clockGroup(game.control) : 'casual')} <span class="middle">·</span> {clockLabel(game.control)}</span>
        <IconButton icon={match.sound ? Volume2 : VolumeX} kind="gray" size="s" label={cw(match.sound ? 'soundOn' : 'soundOff')} on={match.sound} onclick={match.toggleSound} />
      </div>
      {#if match.showResult}
        <ChessResult {game} title={chessResultLabel(game)} viewBoard={match.showBoard} />
        {#if game.moves.length}
          <Button full kind="secondary" size="m" onclick={match.openAnalysis}>{cw('gameReport')}</Button>
          {#if match.accuracy}
            <ChessReviewSummary reviews={match.reviews} accuracy={match.accuracy} />
          {:else if match.analysisError}
            <p role="status">{cw('stockfishUnavailable')}</p>
            <Button kind="plain" size="m" onclick={() => void match.runAnalysis()}>{t('common.retry')}</Button>
          {:else if match.analyzing}
            <p>{cw('stockfishProgress', { current: match.reviews.length, total: game.moves.length })}</p>
          {/if}
        {/if}
      {:else}
        {#if !match.showAnalysis && !match.mateFall}{@render player(opposite(game.side))}{/if}
        <div class="position" role="presentation" onpointerdowncapture={match.finishIntro} onkeydowncapture={match.finishIntro}>
          <Board fen={boardFen} side={game.side} theme={game.theme} opponentTheme={match.intro ? game.opponentTheme : undefined} step={match.step} playable={match.playable} premovable={match.premovable}
            premove={match.premove} reviewGrade={match.reviewGrade} mateFall={match.mateFall} move={match.chooseMove} illegal={match.illegalMove} />
          {#if match.intro}
            <div class="opening" aria-live="polite">
              <div data-chess-theme={game.opponentTheme}><span>{cw('opponentTheme')}</span><strong>{cw(game.opponentTheme)}</strong></div>
              <div data-chess-theme={game.theme}><span>{cw('ownTheme')}</span><strong>{cw(game.theme)}</strong></div>
            </div>
          {/if}
        </div>
        {#if !match.showAnalysis && !match.mateFall}{@render player(game.side)}{/if}
        {#if !match.mateFall}
          <div class="playline">
            <div class={['turn', { mine: match.playable }]} aria-live="polite">
              {#if match.offline}{cw('reconnect')}
              {:else if match.premove !== undefined}{cw('premove')}
              {:else if match.current}<span class="signal"></span>{match.status}
              {:else}{cw('moveNo', { current: match.reviewing ?? 0, total: game.moves.length })}{/if}
            </div>
            <div class="actions">
              {#if match.premove !== undefined}
                <IconButton icon={X} kind="plain" size="s" label={cw('cancelPremove')} onclick={match.cancelPremove} />
              {/if}
              <IconButton icon={ChevronLeft} kind="gray" size="l" label={cw('prev')} disabled={(match.reviewing ?? game.moves.length) === 0 || match.pending}
                onclick={() => match.navigate(-1)} />
              <IconButton icon={ChevronRight} kind="gray" size="l" label={cw('next')} disabled={match.current || match.pending}
                onclick={() => match.navigate(1)} />
            </div>
          </div>
          {#if match.showAnalysis && (match.review || match.evaluation !== undefined || match.analyzing || match.analysisError)}
            <div class="analysis surface">
              {#if match.review}
                {@const review = match.review}
                <ChessReviewIcon grade={review.grade} size="large" />
                <div class="analysisText"><strong>{review.played} · {cw(review.grade)}</strong></div>
                {#if review.grade !== 'best'}
                  <Button full kind="gray" size="m" onclick={match.toggleSuggestion}>
                    {match.showingSuggestion ? cw('stockfishPlayed') : cw('stockfishBest', { move: review.best })}
                  </Button>
                {/if}
              {/if}
              {#if match.evaluation !== undefined}
                <p>{cw('positionEval', { score: evaluationLabel(match.evaluation) })}</p>
              {/if}
              {#if match.analyzing}
                <p>{cw('stockfishProgress', { current: match.reviews.length, total: game.moves.length })}</p>
              {:else if match.analysisError}
                <p role="status">{cw('stockfishUnavailable')}</p>
                <Button kind="plain" size="s" onclick={() => void match.runAnalysis()}>{t('common.retry')}</Button>
              {/if}
            </div>
          {:else if !match.current && !match.showAnalysis}
            <Button full kind="secondary" size="m" onclick={match.goLive}>{cw('live')}</Button>
          {/if}
        {/if}
      {/if}
      {#if game.result}
        {#if match.showAnalysis && match.graphScores.length > 1}
          <ChessEvaluationGraph scores={match.graphScores} total={game.moves.length} ply={match.reviewPly} selectPly={match.selectPly} />
        {/if}
        {#if match.viewBoard}
          <Button full kind="plain" size="m" onclick={match.returnToResult}>{cw('viewResult')}</Button>
        {/if}
      {:else if !game.spectator && game.drawBy && game.drawBy !== game.side}
        <div class="draw surface">
          <span>{cw('askDraw')}</span>
          <Button kind="secondary" size="m" disabled={match.pending} onclick={() => void match.act('decline')}>{cw('decline')}</Button>
          <Button kind="primary" size="m" disabled={match.pending} onclick={() => void match.act('draw')}>{cw('accept')}</Button>
        </div>
      {:else if !game.spectator}
        <div class="gameActions">
          <Button kind="plain" size="m" disabled={match.pending || game.moves.length < 2 || game.drawBy !== null} onclick={() => void match.act('draw')}>
            {#snippet icon()}<Handshake size={18} />{/snippet}{cw(game.drawBy ? 'offered' : 'offer')}
          </Button>
          <Button kind="plain" size="m" disabled={match.pending} onclick={() => void match.resign()}>
            {#snippet icon()}<Flag size={17} />{/snippet}{cw('resign')}
          </Button>
        </div>
      {/if}
    {:else}
      <p class="message" role="status">{match.offline ? cw('reconnect') : t('web.loading')}</p>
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
