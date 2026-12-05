<script lang="ts">
  // Games (Profile's row): the one door to every game, a card a game: its drawing (GameArt), its name, how many play;
  // one tap starts it. A game opens over this, so Back lands here again. Chess shows only to whom it is open (`chess`:
  // Profile's own rule) and carries its one quiet word: the challenges waiting for an answer, else that it is new here.
  // Links, the bot's buttons and the chess capsule open their game directly, never through here.
  // ?games=a|b|c: three layouts for the owner to pick from (posters, a shelf, a bento).
  // shortcut: a link switch, not a setting; once he picks, delete the two losing variants' CSS and this switch
  import Users from '@lucide/svelte/icons/users';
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
  import GameArt from './GameArt.svelte';

  let { overlay, chess = false }: { overlay: Overlay; chess?: boolean } = $props();
  const asked = new URLSearchParams(location.search).get('games');
  const v = asked === 'b' || asked === 'c' ? asked : 'a';
  const invites = $derived(session.me?.chessInvites ?? 0);
  const games = $derived([
    { id: 'spy' as const, name: gw('spy.title'), line: gw('spy.f.players'), open: (): void => void sheets.spy() },
    { id: 'mafia' as const, name: mw('title'), line: mw('f.players'), open: (): void => void sheets.mafia() },
    { id: 'alias' as const, name: aw('title'), line: aw('f.players'), open: (): void => void sheets.alias() },
    ...(chess ? [{ id: 'chess' as const, name: cw('title'), line: cw('duo'), open: (): void => void openChessLobby() }] : []),
  ]);
</script>

<Sheet {overlay} icon={Gamepad2} heading={t('games.title')}>
  <div class="deck v-{v}">
    {#each games as g (g.id)}
      <button class="card" data-game={g.id} onclick={() => { haptic.tap(); g.open(); }}>
        <span class="art"><GameArt id={g.id} /></span>
        <span class="tx">
          {#if g.id === 'chess'}
            {#if invites}<span class="note"><span class="dot"></span>{cw('invites')} · {invites}</span>
            {:else}<span class="note new">{cw('fresh')}</span>{/if}
          {/if}
          <b>{g.name}</b>
          <i><Users size={14} />{g.line}</i>
        </span>
      </button>
    {/each}
  </div>
</Sheet>

<style>
  .deck { display: grid; grid-template-columns: 1fr 1fr; gap: var(--s-3); padding-bottom: var(--s-4); }
  /* content on the sheet: a solid fill, concentric with the sheet's corner */
  .card { position: relative; overflow: hidden; display: flex; flex-direction: column; justify-content: flex-end; min-width: 0; padding: var(--s-4);
    aspect-ratio: 3 / 4; border-radius: var(--r-l); background: var(--surface-2); color: var(--text); text-align: left; transition: transform 0.15s; }
  .card:active { transform: scale(0.97); }
  /* the art: one drawing per game in the card's own ink, over the words */
  .art { position: absolute; top: var(--s-3); right: 15%; width: 70%; aspect-ratio: 1; display: flex; pointer-events: none; }
  .tx { position: relative; display: flex; flex-direction: column; gap: var(--s-1); min-width: 0; }
  .tx b { font: 700 var(--fs-t3)/1.15 var(--font-text); letter-spacing: -0.02em; }
  .tx i { display: flex; align-items: center; gap: 6px; font: 500 var(--fs-sub)/1.3 var(--font-text); color: var(--text-2); }
  .tx i :global(svg) { flex: none; opacity: 0.7; }
  /* the chess card's quiet word: who waits for an answer, else that the game is new here */
  .note { display: flex; align-items: center; gap: 6px; font: 600 var(--fs-cap)/1.3 var(--font-text); color: var(--text-2); }
  .note .dot { width: 6px; height: 6px; border-radius: 50%; background: var(--accent-text); }
  .note.new { font-size: var(--fs-micro); letter-spacing: 0.08em; text-transform: uppercase; color: var(--text-3); }
  .v-a .note { position: absolute; left: 0; bottom: calc(100% + var(--s-2)); }

  /* b: a shelf, one wide card a game, the art on its right */
  .v-b { grid-template-columns: 1fr; }
  .v-b .card { aspect-ratio: auto; min-height: 116px; justify-content: center; padding: var(--s-4) var(--s-5); }
  .v-b .art { top: 50%; right: var(--s-2); width: auto; height: 120%; transform: translateY(-50%); }
  .v-b .tx { max-width: 62%; }

  /* c: a bento, a wide card then two small ones, in turn */
  .v-c .card { aspect-ratio: 5 / 6; }
  .v-c .card:nth-child(3n + 1) { grid-column: span 2; aspect-ratio: auto; min-height: 132px; justify-content: center; padding: var(--s-5); }
  .v-c .card:nth-child(3n + 1) .art { top: 50%; right: var(--s-3); width: auto; height: 112%; transform: translateY(-50%); }
  .v-c .card:nth-child(3n + 1) b { font-size: var(--fs-t1); }
  .v-c .card:not(:nth-child(3n + 1)) .art { width: 60%; top: var(--s-2); right: 20%; }
  .v-c .card:not(:nth-child(3n + 1)) .note { position: absolute; left: 0; bottom: calc(100% + var(--s-2)); }
</style>
