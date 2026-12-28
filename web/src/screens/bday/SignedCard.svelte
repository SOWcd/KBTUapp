<script lang="ts">
  // The card its owner sees: their name gathered from live particles, the greeting, then each signature, a name and a
  // ready wish. Nobody signed: still a whole card with the app's own wish, and no count of anything. The offer shows the
  // same card with made-up signers (no id, a glyph for a face).
  // Signing happens on the card too: `children` (the wishes to pick from) stand where the signatures do.
  //   who    whose card it is, for the one who signs: their face on it
  //   note   one quiet line: the day, "this week", "this card is yours"
  //   live   the name in particles; false on every card but a screen's first (one live field a screen): plain words
  import type { Component, Snippet } from 'svelte';
  import type { BdaySign } from '../../lib/api';
  import { bw, type BdayWord } from '../../lib/i18n/bday';
  import Avatar from '../../ui/Avatar.svelte';
  import Particles from '../recap/Particles.svelte';

  type Who = { id: number; name: string; avatar: string | null };
  let { name, signs = [], who, note, live = true, children }: { name: string; signs?: (BdaySign & { icon?: Component<any> })[]; who?: Who; note?: string; live?: boolean; children?: Snippet } = $props();
</script>

<article class="card">
  <header class:signing={!!who}>
    {#if who}<div class="face"><Avatar person={who} size={44} /></div>{/if}
    {#if live}<div class="cloud"><Particles text={name} /></div>{/if}
    <h3 aria-label={bw('hi', { name })}>{live ? bw('w1') : bw('hi', { name })}</h3>
    {#if note}<p class="note">{note}</p>{/if}
  </header>
  {#if children}<div class="pick">{@render children()}</div>
  {:else if signs.length}
    <ul>
      {#each signs as s, i (s.id ?? i)}
        <li style:--i={Math.min(i, 10)}>
          {#if s.icon}<span class="glyph"><s.icon size={18} strokeWidth={2} /></span>{:else}<Avatar person={{ id: s.id, name: s.name, avatar: s.photo }} size={36} />{/if}
          <span class="by"><b>{s.name}</b>{bw(`w${s.wish}` as BdayWord)}</span>
        </li>
      {/each}
    </ul>
  {:else}<div class="app"><p>{bw('app')}</p><span>{__APP_NAME__}</span></div>{/if}
</article>

<style>
  .card { overflow: hidden; border-radius: var(--r-l); background: var(--surface); box-shadow: var(--elev-1); text-align: left; }
  header { padding: var(--s-5) var(--s-5) 0; text-align: center; }
  h3 { font: var(--type-section); letter-spacing: var(--track-section); overflow-wrap: anywhere; text-wrap: balance; }
  .cloud { aspect-ratio: 5 / 2; margin: 0 calc(-1 * var(--s-3)) var(--s-1); }
  .signing .cloud { aspect-ratio: 7 / 2; } /* the wishes are what a signer came for: all five in sight on a usual phone */
  .face { display: flex; justify-content: center; margin-bottom: var(--s-1); }
  .note { margin-top: var(--s-1); font: var(--type-body); color: var(--text-3); }

  ul { display: grid; gap: var(--s-3); margin: 0; padding: var(--s-5); list-style: none; }
  li { display: flex; align-items: center; gap: var(--s-3); }
  .glyph { flex: none; display: grid; place-items: center; width: 36px; height: 36px; border-radius: 50%; background: var(--fill); color: var(--text-2); }
  .by { display: grid; gap: 2px; min-width: 0; font: var(--type-body); color: var(--text-2); overflow-wrap: anywhere; }
  b { font: 600 var(--fs-body)/1.3 var(--font-text); color: var(--text); }

  .app { padding: var(--s-4) var(--s-5) var(--s-5); text-align: center; font: var(--type-row); letter-spacing: var(--track-row); color: var(--text-2); text-wrap: balance; }
  .app span { display: block; margin-top: var(--s-2); font: var(--type-cap); color: var(--text-3); }

  /* the wishes to pick from: rows on the card itself */
  .pick { margin-top: var(--s-4); border-top: 0.5px solid var(--separator); }

  @media (prefers-reduced-motion: no-preference) { li { animation: rise var(--t-slow) var(--ease) calc(200ms + var(--i) * 45ms) both; } }
  :global(html.lowfx) li { animation: none; }
  @keyframes rise { from { opacity: 0; transform: translateY(8px); } }
</style>
