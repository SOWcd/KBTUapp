<script lang="ts">
  // Games (Profile's row): the one door to every game. A cover a game: a black stage with the game's one lit object
  // (GameArt), its name and how many play set on the cover itself; one tap starts it. A game opens over this, so Back
  // lands here again. The capsule names the sheet ("Games"), so the covers start at its very top. Chess shows only to
  // whom it is open (`chess`: Profile's own rule) and carries one white tag: the challenges waiting, else that it is new.
  // Covers are pictures: black with white light in both themes, never the theme's surface.
  // Links, the bot's buttons and the chess capsule open their game directly, never through here.
  // ?games=a|b|c: three layouts for the owner to pick from (a stage a game, posters, one index).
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

<Sheet {overlay} icon={Gamepad2} title={t('games.title')}>
  <div class="deck v-{v}">
    {#each games as g, i (g.id)}
      <button class="card" data-game={g.id} style:--i={i} onclick={() => { haptic.tap(); g.open(); }}>
        <span class="art"><GameArt id={g.id} /></span>
        <span class="tx">
          <b>{g.name}</b>
          <i><Users size={14} />{g.line}</i>
        </span>
        {#if g.id === 'chess'}<span class="tag">{invites ? `${cw('invites')} · ${invites}` : cw('fresh')}</span>{/if}
      </button>
    {/each}
  </div>
</Sheet>

<style>
  .deck { display: grid; gap: var(--s-3); padding: var(--s-1) 0 var(--s-2); }
  /* a cover: black, lit from above where its object stands; concentric with the sheet's corner. The words are on it */
  .card { position: relative; isolation: isolate; overflow: hidden; display: flex; flex-direction: column; justify-content: flex-end; align-items: flex-start; min-width: 0;
    border-radius: var(--r-l); background: radial-gradient(90% 130% at var(--lx, 76%) 0%, rgb(50, 50, 56), rgb(13, 13, 15) 58%, black); box-shadow: inset 0 0 0 1px var(--line-2);
    color: white; text-align: left; transition: transform var(--t-spring) var(--ease-bounce); }
  .card:active { transform: scale(0.97); transition: transform var(--t-press); }
  /* the object: it drifts a little, each in its own time; under another sheet and for reduced motion it rests */
  .art { position: absolute; z-index: -1; aspect-ratio: 1; display: flex; pointer-events: none;
    animation: drift 7s calc(var(--i) * -1.7s) ease-in-out infinite alternate; animation-play-state: var(--sheet-loop, running); }
  @keyframes drift { from { translate: 0 -2px; } to { translate: 0 3px; } }
  @media (prefers-reduced-motion: reduce) { .art { animation: none; } }
  .tx { display: flex; flex-direction: column; gap: var(--s-1); min-width: 0; max-width: 100%; }
  .tx b { font: 700 var(--fs-t3)/1.1 var(--font-display); letter-spacing: -0.022em; }
  .tx i { display: flex; align-items: center; gap: 6px; font: 500 var(--fs-sub)/1.3 var(--font-text); opacity: 0.72; }
  .tx i :global(svg) { flex: none; }
  /* chess's one word: the challenges waiting, else "new"; a calm white capsule, the only solid white on the sheet */
  .tag { flex: none; padding: 5px 9px; border-radius: var(--r-full); background: white; color: black; font: 700 var(--fs-micro)/1 var(--font-text); letter-spacing: 0.06em; text-transform: uppercase; white-space: nowrap; }

  /* a: a stage a game, wide; the object large on the right and past the cover's edge, the name large on the left */
  .v-a .card { aspect-ratio: 7 / 3; padding: var(--s-4) var(--s-5); }
  .v-a .art { top: -7%; right: -1%; height: 114%; }
  .v-a .tx { max-width: 58%; }
  .v-a .tx b { font-size: var(--fs-t1); }
  .v-a .tag { order: -1; margin-bottom: auto; }

  /* b: posters, two by two; the object above, the words under it */
  .v-b { grid-template-columns: 1fr 1fr; }
  .v-b .card { --lx: 50%; aspect-ratio: 3 / 4; padding: var(--s-4); }
  .v-b .art { top: 5%; left: 9%; width: 82%; }
  .v-b .tag { position: absolute; top: var(--s-3); left: var(--s-3); }

  /* c: one index, a black slab of rows with hairlines; the object small on the left, the name beside it */
  .v-c { gap: 0; overflow: hidden; border-radius: var(--r-l); background: black; box-shadow: inset 0 0 0 1px var(--line-2); }
  .v-c .card { --lx: 12%; flex-direction: row; align-items: center; justify-content: flex-start; gap: var(--s-3); min-height: 96px; padding: 0 var(--s-5) 0 var(--s-2);
    border-radius: 0; box-shadow: none; overflow: visible; background: radial-gradient(60% 160% at 12% 0%, rgb(44, 44, 50), transparent 70%); }
  .v-c .card:active { transform: none; opacity: 0.7; }
  .v-c .card + .card::before { content: ''; position: absolute; top: 0; left: 104px; right: 0; height: 1px; background: white; opacity: 0.12; }
  .v-c .art { position: relative; flex: none; width: 88px; }
  .v-c .tx { flex: 1; }

  /* 320 px: a name is never broken inside a word; the type steps down, and the index's tag leaves the row's line */
  @media (max-width: 350px) {
    .v-a .tx b { font-size: var(--fs-sec); }
    .v-b .card { padding: var(--s-3); }
    .v-b .art { top: 4%; left: 14%; width: 72%; }
    .v-b .tx b { font-size: var(--fs-card); }
    .v-c .tag { position: absolute; top: var(--s-3); right: var(--s-3); }
  }
</style>
