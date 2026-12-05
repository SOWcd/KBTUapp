<script lang="ts">
  // Games (Profile's row): the one door to every game, as squares like Profile's own pair: the game's mark in the
  // card's ink, its name, one quiet line of what it takes. A game opens over this, so Back lands here again. Chess
  // shows only to whom it is open (`chess`: Profile's own rule), with its waiting challenges as the corner's count.
  // Links, the bot's buttons and the chess capsule open their game directly, never through here.
  import HatGlasses from '@lucide/svelte/icons/hat-glasses';
  import ChessPawn from '@lucide/svelte/icons/chess-pawn';
  import Speech from '@lucide/svelte/icons/speech';
  import VenetianMask from '@lucide/svelte/icons/venetian-mask';
  import Gamepad2 from '@lucide/svelte/icons/gamepad-2';
  import { t } from '../../lib/i18n/index.svelte';
  import { gw } from '../../lib/i18n/games';
  import { cw } from '../../lib/i18n/chess';
  import { aw } from '../../lib/i18n/alias';
  import { mw } from '../../lib/i18n/mafia';
  import { openChessLobby } from '../../lib/games/chess';
  import { session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import type { Overlay } from '../../lib/state/ui.svelte';
  import { haptic } from '../../lib/tg';
  import Sheet from '../../ui/Sheet.svelte';
  import Badge from '../../ui/Badge.svelte';

  let { overlay, chess = false }: { overlay: Overlay; chess?: boolean } = $props();
  const invites = $derived(session.me?.chessInvites ?? 0);
  const games = $derived([
    { id: 'spy', icon: HatGlasses, name: gw('spy.title'), line: gw('spy.f.players'), n: 0, open: () => void sheets.spy() },
    { id: 'mafia', icon: VenetianMask, name: mw('title'), line: mw('f.phone'), n: 0, open: () => void sheets.mafia() },
    { id: 'alias', icon: Speech, name: aw('title'), line: aw('f.phone'), n: 0, open: () => void sheets.alias() },
    ...(chess ? [{ id: 'chess', icon: ChessPawn, name: cw('title'), line: cw('leaderboard'), n: invites, open: () => void openChessLobby() }] : []),
  ]);
</script>

<Sheet {overlay} icon={Gamepad2} heading={t('games.title')}>
  <div class="grid">
    {#each games as g (g.id)}
      <button class="sq" data-game={g.id} aria-label={g.n ? `${g.name}, ${g.line}, ${g.n}` : undefined} onclick={() => { haptic.tap(); g.open(); }}>
        <span class="mark" aria-hidden="true"><g.icon size={44} strokeWidth={1.5} /></span>
        <span class="ft"><b>{g.name}</b><i>{g.line}</i></span>
        <span class="n"><Badge n={g.n} /></span>
      </button>
    {/each}
  </div>
</Sheet>

<style>
  .grid { display: grid; grid-template-columns: 1fr 1fr; gap: var(--s-3); padding-bottom: var(--s-4); }
  /* content on the sheet: a solid fill, concentric with the sheet's corner */
  .sq { position: relative; aspect-ratio: 1; display: flex; flex-direction: column; justify-content: space-between; padding: var(--s-4);
    border-radius: var(--r-l); background: var(--surface-2); color: var(--text); text-align: left; transition: transform 0.15s; }
  .sq:active { transform: scale(0.97); }
  .mark { display: flex; }
  .ft { display: flex; flex-direction: column; gap: 2px; }
  .ft b { font: 700 var(--fs-body)/1.2 var(--font-text); }
  .ft i { font: 500 var(--fs-sub)/1.3 var(--font-text); color: var(--text-2); }
  .n { position: absolute; top: var(--s-3); right: var(--s-3); display: flex; }
</style>
