<script lang="ts">
  import { chess, type ChessGame } from '../../lib/api/chess';
  import { chessError } from '../../lib/games/chess';
  import { say } from '../../lib/state/ui.svelte';
  import { haptic } from '../../lib/tg';
  import { cw } from '../../lib/i18n/chess';
  import Button from '../../ui/Button.svelte';
  import KbtuMark from '../../ui/KbtuMark.svelte';
  import checkmate from '../../assets/chess-result/checkmate.png';
  import winner from '../../assets/chess-result/winner.png';
  import resignation from '../../assets/chess-result/resign.png';
  import timeout from '../../assets/chess-result/timeout.png';
  import draw from '../../assets/chess-result/draw.png';

  let { game, title, viewBoard }: { game: ChessGame; title: string; viewBoard: () => void } = $props();
  // one more with the same person on the same clock: an ordinary challenge, theirs to accept
  let asked = $state(false);
  async function rematch() {
    asked = true;
    try { await chess.invite((game.side === 'w' ? game.black : game.white).id, game.control, game.ranked); haptic.ok(); say(cw('sent')); }
    catch (err) { asked = false; haptic.error(); say(chessError(err), 'warning_3d'); }
  }
  const win = $derived(!game.spectator && game.result === game.side);
  const medal = $derived(game.reason === 'mate' ? checkmate : game.result === 'draw' ? draw :
    game.reason === 'resign' ? resignation : game.reason === 'flag' ? timeout : win ? winner : undefined);
  const loss = $derived(!game.spectator && game.result === (game.side === 'w' ? 'b' : 'w'));
  const delta = $derived(game.delta === null ? '' : game.delta > 0 ? `+${game.delta}` : game.delta < 0 ? `−${-game.delta}` : '0');
</script>

<section class={['outcome', { win, loss, compact: game.moves.length > 0 }]} aria-live="polite">
  <div class="medal">
    {#if medal}<img src={medal} alt="" width="62" height="62" draggable="false" />
    {:else}<KbtuMark size={41} />{/if}
  </div>
  <div class="verdict">
    <span>{cw('gameOver')}</span>
    <h2>{title}</h2>
    {#if game.reason}<p>{cw(game.reason === 'resign' ? 'resignReason' : game.reason)}</p>{/if}
  </div>
  {#if game.delta !== null}
    <div class={['change', { up: game.delta > 0, down: game.delta < 0 }]}><strong>{delta}</strong><span>Elo</span></div>
  {:else}
    <p>{cw(game.result === 'aborted' ? 'ratingUnchanged' : 'unrated')}</p>
  {/if}
  <div class="acts theme-dark">
    {#if !game.spectator}
      <Button kind="primary" onmedia size="m" disabled={asked} onclick={rematch}>{cw(asked ? 'sent' : 'rematch')}</Button>
    {/if}
    <Button kind="glass" onmedia size="m" onclick={viewBoard}>{cw('viewBoard')}</Button>
  </div>
</section>

<style>
  .acts { display: flex; flex-wrap: wrap; justify-content: center; gap: var(--s-2); }
  .outcome {
    --panel: var(--chess-result);
    --halo: var(--chess-result-glow);
    min-height: 306px; display: grid; justify-items: center; align-content: center; gap: var(--s-3); padding: var(--s-5);
    text-align: center; color: var(--chess-cover-text); border-radius: var(--r-group);
    background: radial-gradient(ellipse at 50% 0%, var(--halo), transparent 62%), var(--panel);
    box-shadow: var(--media-lift);
    animation: result-in var(--t-spring) var(--ease-bounce) both;
  }
  .compact { min-height: auto; padding: var(--s-3); gap: var(--s-2); }
  .win { --panel: var(--chess-result-win); --halo: var(--chess-result-win-glow); }
  .loss { --panel: var(--chess-result-loss); --halo: var(--chess-result-loss-glow); }
  .medal {
    width: 70px; height: 70px; display: grid; place-items: center; margin-bottom: var(--s-1);
    border: 1px solid var(--chess-result-ring); border-radius: var(--r-full);
    color: var(--chess-result-ring); box-shadow: 0 0 0 5px var(--media-chip), var(--media-lift);
    background: linear-gradient(145deg, var(--chess-medal-wash), transparent), var(--panel);
    animation: mark-in var(--t-spring) var(--ease-bounce) both;
  }
  .verdict { display: grid; gap: var(--s-1); }
  .verdict span { font: var(--type-micro); text-transform: uppercase; letter-spacing: .08em; color: var(--chess-result-muted); }
  h2 { font: var(--type-title); letter-spacing: var(--track-title); margin: 0; }
  p { margin: 0; color: var(--chess-result-muted); font: var(--type-sub); }
  .change {
    display: flex; align-items: baseline; justify-content: center; gap: var(--s-1); font-variant-numeric: tabular-nums;
    padding: var(--s-1) var(--s-3);
  }
  .change strong { font: 700 var(--fs-title)/1 var(--font-display); letter-spacing: var(--track-title); }
  .change span { font: var(--type-cap); color: var(--chess-result-muted); }
  .up { color: var(--chess-result-up); }
  .down { color: var(--chess-result-down); }
  @keyframes result-in { from { opacity: 0; transform: scale(.96); } to { opacity: 1; transform: scale(1); } }
  @keyframes mark-in { from { transform: translateY(8px) scale(.86); } to { transform: translateY(0) scale(1); } }
  :global(html.lowfx) .outcome, :global(html.lowfx) .medal { animation: none; }
  @media (prefers-reduced-motion: reduce) { .outcome, .medal { animation: none; } }
</style>
