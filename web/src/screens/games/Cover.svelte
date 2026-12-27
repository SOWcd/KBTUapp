<script module lang="ts">
  /** a game's rendered object (assets/games: pictures made offline, a few KB each), by the game's id */
  const FILES = import.meta.glob('../../assets/games/*.webp', { eager: true, query: '?url', import: 'default' }) as Record<string, string>;
  export const art = (id: string) => FILES[`../../assets/games/${id}.webp`];
</script>

<script lang="ts">
  // A game's first screen opens on the cover it was picked by (Games.svelte): the same object on the same black stage,
  // in both themes: the page comes out of the picked cover with this one on it (data-rise). The name is the capsule's, so nothing is written here.
  let { id }: { id: 'spy' | 'mafia' | 'alias' } = $props();
</script>

<div class="stage" data-rise><img src={art(id)} alt="" width="640" height="640" decoding="async" draggable="false" /></div>

<style>
  .stage { position: relative; isolation: isolate; overflow: hidden; height: 196px; margin-top: var(--s-1); border-radius: var(--r-l); background: black; }
  /* the hair edge lies over the picture, so it runs all the way round */
  .stage::after { content: ''; position: absolute; inset: 0; border-radius: inherit; box-shadow: inset 0 0 0 1px var(--line-2); }
  img { position: absolute; top: 50%; left: 50%; width: 256px; height: 256px; transform: translate(-50%, -50%);
    animation: drift 7s ease-in-out infinite alternate; animation-play-state: var(--sheet-loop, running); }
  @keyframes drift { from { translate: 0 -2px; } to { translate: 0 3px; } }
  :global(html.lowfx) img { animation: none; }
  @media (prefers-reduced-motion: reduce) { img { animation: none; } }
</style>
