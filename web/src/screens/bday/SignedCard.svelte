<script lang="ts">
  // The card its owner sees: the greeting, then each signature, a name and a ready wish. Nobody signed: still a whole
  // card with the app's own wish, and no count of anything. The offer shows the same card with made-up signers (no id).
  // Signing happens on the card too: `children` (the wishes to pick from) stand where the signatures do.
  //   who    whose card it is, for the one who signs: their face on it
  //   note   one quiet line: the day, "this week", "this card is yours"
  //   live   look a: the name gathers from particles; false on every card but a screen's first (one live field a screen)
  // Three looks to pick from (lib/ux.ts bdayLook): a the name in live particles on the app's own surface, b a dark
  // printed pass (the same paint in both themes) a sheen crosses once, c a flat letter with one line per wish.
  import type { Snippet } from 'svelte';
  import type { BdaySign } from '../../lib/api';
  import { bw, type BdayWord } from '../../lib/i18n/bday';
  import { bdayLook as look } from '../../lib/ux';
  import Avatar from '../../ui/Avatar.svelte';
  import Particles from '../recap/Particles.svelte';

  type Who = { id: number; name: string; avatar: string | null };
  let { name, signs = [], who, note, live = true, children }: { name: string; signs?: BdaySign[]; who?: Who; note?: string; live?: boolean; children?: Snippet } = $props();
  const cloud = $derived(look === 'a' && live);
  // the letter: a wish once, everyone who chose it under it; many signatures stay a short card
  const lines = $derived([1, 2, 3, 4, 5].map((w) => ({ w, by: signs.filter((s) => s.wish === w) })).filter((g) => g.by.length));
</script>

<article class="card {look}" class:theme-dark={look === 'b'}>
  <header>
    {#if look === 'b'}
      <p class="top"><span>{#if who}<Avatar person={who} size={28} />{:else}{__APP_NAME__}{/if}</span><span>{note}</span></p>
    {:else if who}<div class="face"><Avatar person={who} size={44} /></div>{/if}
    {#if cloud}<div class="cloud"><Particles text={name} /></div>{/if}
    <h3 aria-label={bw('hi', { name })}>{cloud ? bw('w1') : bw('hi', { name })}</h3>
    {#if note && look !== 'b'}<p class="note">{note}</p>{/if}
  </header>
  {#if children}<div class="pick">{@render children()}</div>
  {:else if !signs.length}<div class="app"><p>{bw('app')}</p><span>{__APP_NAME__}</span></div>
  {:else if look === 'c'}
    <ul class="lines">
      {#each lines as g, i (g.w)}
        <li style:--i={i}>
          <b>{bw(`w${g.w}` as BdayWord)}</b>
          <span class="faces">{#each g.by.slice(0, 6) as s, j (s.id ?? j)}<Avatar person={{ id: s.id, name: s.name, avatar: s.photo }} size={24} />{/each}</span>
          <span>{g.by.map((s) => s.name).join(', ')}</span>
        </li>
      {/each}
    </ul>
  {:else}
    <ul class="signs">
      {#each signs as s, i (s.id ?? i)}
        <li style:--i={Math.min(i, 10)}><Avatar person={{ id: s.id, name: s.name, avatar: s.photo }} size={36} /><span class="by"><b>{s.name}</b>{bw(`w${s.wish}` as BdayWord)}</span></li>
      {/each}
    </ul>
  {/if}
</article>

<style>
  .card { position: relative; border-radius: var(--r-l); text-align: left; }
  .a, .b { overflow: hidden; }
  .a { background: var(--surface); box-shadow: var(--elev-1); }
  /* the pass's paint over its own black: the same card on a light sheet as on a dark one */
  .b { background: var(--bg); box-shadow: var(--elev-1); color: var(--text); }
  .b::before { content: ''; position: absolute; inset: 0; background: var(--ticket-glass); pointer-events: none; }
  .b header, .b ul, .b .app, .b .pick { position: relative; }
  /* the sheen stays inside the pass: it crosses once as the card opens, then the pass is still */
  .b::after { content: ''; position: absolute; inset: 0; background: var(--pass-sheen); transform: translateX(-100%); pointer-events: none; }

  header { padding: var(--s-5) var(--s-5) 0; }
  .c header { padding: 0 var(--s-1); }
  h3 { font: var(--type-section); letter-spacing: var(--track-section); overflow-wrap: anywhere; text-wrap: balance; }
  .b h3, .c h3 { font: var(--type-title); letter-spacing: var(--track-title); }
  .a h3, .a .note { text-align: center; }
  .cloud { aspect-ratio: 5 / 2; margin: 0 calc(-1 * var(--s-3)) var(--s-1); }
  .face { display: flex; margin-bottom: var(--s-3); }
  .a .face { justify-content: center; margin-bottom: 0; }
  .note { margin-top: var(--s-1); font: var(--type-body); color: var(--text-3); }
  .top { display: flex; align-items: center; justify-content: space-between; gap: var(--s-3); min-height: var(--s-7); margin-bottom: var(--s-6); font: var(--type-cap); color: var(--text-3); }
  .top span { display: inline-flex; }

  ul { display: grid; margin: 0; padding: 0; list-style: none; }
  .signs { gap: var(--s-3); padding: var(--s-5); }
  .b .signs, .b .app { margin-top: var(--s-5); border-top: 1px dashed var(--ticket-line); }
  .signs li { display: flex; align-items: center; gap: var(--s-3); }
  .by { display: grid; gap: 2px; min-width: 0; font: var(--type-body); color: var(--text-2); overflow-wrap: anywhere; }
  b { font: 600 var(--fs-body)/1.3 var(--font-text); color: var(--text); }

  .lines { margin-top: var(--s-5); }
  .lines li { display: grid; gap: var(--s-2); padding: var(--s-4) var(--s-1); border-top: 0.5px solid var(--separator); font: var(--type-body); color: var(--text-2); overflow-wrap: anywhere; }
  .lines b { font: var(--type-heading); letter-spacing: var(--track-heading); }
  .faces { display: flex; gap: var(--s-1); }

  .app { padding: var(--s-4) var(--s-5) var(--s-5); font: var(--type-row); letter-spacing: var(--track-row); color: var(--text-2); text-wrap: balance; }
  .a .app { text-align: center; }
  .c .app { margin-top: var(--s-5); padding: var(--s-4) var(--s-1) 0; border-top: 0.5px solid var(--separator); }
  .app span { display: block; margin-top: var(--s-2); font: var(--type-cap); color: var(--text-3); }

  /* the wishes to pick from: rows on the card itself; the letter has no surface, so its rows get one */
  .pick { margin-top: var(--s-4); border-top: 0.5px solid var(--separator); }
  .c .pick { border-top: 0; border-radius: var(--r-l); background: var(--surface); box-shadow: var(--elev-1); overflow: hidden; }

  @media (prefers-reduced-motion: no-preference) {
    .b::after { animation: sheen 1400ms var(--ease) 300ms both; }
    li { animation: rise var(--t-slow) var(--ease) calc(200ms + var(--i) * 45ms) both; }
  }
  :global(html.lowfx) .b::after, :global(html.lowfx) li { animation: none; }
  @keyframes sheen { to { transform: translateX(100%); } }
  @keyframes rise { from { opacity: 0; transform: translateY(8px); } }
</style>
