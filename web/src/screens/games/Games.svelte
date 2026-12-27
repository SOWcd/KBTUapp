<script lang="ts">
  // Games (the app's menu: ui/places.ts, the web bar's shelf): the one door to every game. A cover a game: a black stage with the game's one rendered
  // object (assets/games: pictures made offline, a few KB each), its name and how many play set on the cover itself; one
  // tap starts it. A bento: a wide cover, then two small ones, in turn. A game opens out of its cover (ui/rise.ts; chess is a
  // page of its own kind) and over this, so Back lands here again, the game gone back into its cover.
  // The capsule names the sheet ("Games"), so the covers start at its very top. Chess shows only to whom it is open
  // (`chess`: chessPlayer, lib/state/session) and carries one white tag: the challenges waiting, else that it is new.
  // Covers are pictures: black with white light in both themes, never the theme's surface.
  // Links, the bot's buttons and the chess capsule open their game directly, never through here.
  import Users from '@lucide/svelte/icons/users';
  import Gamepad2 from '@lucide/svelte/icons/gamepad-2';
  import { t } from '../../lib/i18n/index.svelte';
  import { gw } from '../../lib/i18n/games';
  import { cw } from '../../lib/i18n/chess';
  import { aw } from '../../lib/i18n/alias';
  import { mw } from '../../lib/i18n/mafia';
  import { openChessLobby } from '../../lib/games/chess';
  import { session } from '../../lib/state/session.svelte';
  import { riseFrom, sheets } from '../../lib/state/sheets';
  import type { Overlay } from '../../lib/state/ui.svelte';
  import { haptic } from '../../lib/tg';
  import Sheet from '../../ui/Sheet.svelte';
  import { art } from './Cover.svelte';

  let { overlay, chess = false }: { overlay: Overlay; chess?: boolean } = $props();
  const invites = $derived(session.me?.chessInvites ?? 0);
  const games = $derived([
    // a room of phones: none with the store reviewer
    ...(session.me?.demo ? [] : [{ id: 'spy' as const, name: gw('spy.title'), line: gw('spy.f.players'), open: (): void => void sheets.spy() }]),
    { id: 'mafia' as const, name: mw('title'), line: mw('f.players'), open: (): void => void sheets.mafia() },
    { id: 'alias' as const, name: aw('title'), line: aw('f.players'), open: (): void => void sheets.alias() },
    ...(chess ? [{ id: 'chess' as const, name: cw('title'), line: cw('duo'), open: (): void => void openChessLobby() }] : []),
  ]);
</script>

<Sheet {overlay} icon={Gamepad2} title={t('games.title')}>
  <div class="deck">
    {#each games as g, i (g.id)}
      <button class="card" data-game={g.id} style:--i={i} onclick={(ev) => { haptic.tap(); if (g.id !== 'chess') riseFrom(ev.currentTarget); g.open(); }}>
        <img class="art" src={art(g.id)} alt="" width="640" height="640" decoding="async" draggable="false" />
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
  .deck { display: grid; grid-template-columns: 1fr 1fr; gap: var(--s-3); padding: var(--s-1) 0 var(--s-2); }
  /* a cover: black, its picture fading into it on every side; concentric with the sheet's corner. The words are on it */
  .card { position: relative; isolation: isolate; overflow: hidden; overflow: clip; display: flex; flex-direction: column; justify-content: flex-end; align-items: flex-start; min-width: 0;
    aspect-ratio: 5 / 6; padding: var(--s-4); border-radius: var(--r-l); background: black;
    color: white; text-align: left; transition: transform var(--t-spring) var(--ease-bounce); }
  /* the hair edge lies over the picture, so it runs all the way round */
  .card::before { content: ''; position: absolute; inset: 0; border-radius: inherit; box-shadow: inset 0 0 0 1px var(--line-2); pointer-events: none; }
  .card:active { transform: scale(0.97); transition: transform var(--t-press); }
  /* the object: above the words on a small cover; it drifts a little, each in its own time (only the compositor moves
     it); under another sheet and for reduced motion it rests */
  .art { position: absolute; z-index: -1; top: -15%; left: 50%; width: 116%; height: auto; max-width: none; transform: translateX(-50%); pointer-events: none;
    animation: drift 7s calc(var(--i) * -1.7s) ease-in-out infinite alternate; animation-play-state: var(--sheet-loop, running); }
  @keyframes drift { from { translate: 0 -2px; } to { translate: 0 3px; } }
  @media (prefers-reduced-motion: reduce) { .art { animation: none; } }
  /* a small cover's words stand on black: the picture's foot sinks into it */
  .card::after { content: ''; position: absolute; z-index: -1; inset: 45% 0 0; background: linear-gradient(transparent, black 62%); }
  .tx { display: flex; flex-direction: column; gap: var(--s-1); min-width: 0; max-width: 100%; }
  .tx b { font: 700 var(--fs-t3)/1.1 var(--font-display); letter-spacing: -0.022em; }
  .tx i { display: flex; align-items: center; gap: 6px; font: 500 var(--fs-sub)/1.3 var(--font-text); opacity: 0.72; }
  .tx i :global(svg) { flex: none; }
  /* chess's one word: the challenges waiting, else "new"; a calm white capsule, the only solid white on the sheet */
  .tag { position: absolute; top: var(--s-4); left: var(--s-4); padding: 5px 9px; border-radius: var(--r-full); background: white; color: black; font: 700 var(--fs-micro)/1 var(--font-text); letter-spacing: 0.06em; text-transform: uppercase; white-space: nowrap; }
  /* a wide cover: the object large on the right, the name large on the left */
  .card:nth-child(3n + 1) { grid-column: span 2; aspect-ratio: auto; min-height: 152px; justify-content: center; padding: var(--s-5); }
  .card:nth-child(3n + 1) .art { top: 46%; left: auto; right: -2%; width: auto; height: 122%; transform: translateY(-50%); }
  .card:nth-child(3n + 1):has(.tag) { padding-block: calc(var(--s-4) + var(--fs-micro) + 14px); } /* a large name stays under the tag */
  .card:nth-child(3n + 1)::after { content: none; }
  .card:nth-child(3n + 1) .tx { max-width: 58%; }
  .card:nth-child(3n + 1) .tx b { font-size: var(--fs-t1); }
  /* 320 px: a name is never broken inside a word; the type steps down */
  @media (max-width: 350px) {
    .card { padding: var(--s-3); }
    .card:nth-child(3n + 1) .tx b { font-size: var(--fs-sec); }
    .tx b { font-size: var(--fs-card); }
  }
</style>
