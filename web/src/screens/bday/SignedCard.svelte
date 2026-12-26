<script lang="ts">
  // The card its owner sees: the greeting, then each signature, a name and a ready wish. Nobody signed: still a whole
  // card with the app's own wish, and no count of anything. The offer shows the same card with made-up signers (no id).
  // Plain on purpose: its look is a designer's next step.
  import type { BdaySign } from '../../lib/api';
  import { bw, type BdayWord } from '../../lib/i18n/bday';
  import Avatar from '../../ui/Avatar.svelte';
  import Card from '../../ui/Card.svelte';

  let { name, signs }: { name: string; signs: BdaySign[] } = $props();
</script>

<Card>
  <h3>{bw('hi', { name })}</h3>
  {#if signs.length}
    <ul>
      {#each signs as s, i (s.id ?? i)}
        <li><Avatar person={{ id: s.id, name: s.name, avatar: s.photo }} size={36} /><span><b>{s.name}</b>{bw(`w${s.wish}` as BdayWord)}</span></li>
      {/each}
    </ul>
  {:else}<p>{bw('app')}</p>{/if}
</Card>

<style>
  h3 { font: var(--type-section); letter-spacing: -0.02em; overflow-wrap: anywhere; }
  p { margin-top: var(--s-2); font: var(--type-body); color: var(--text-2); }
  ul { display: grid; gap: var(--s-3); margin: var(--s-4) 0 0; padding: 0; list-style: none; }
  li { display: flex; align-items: center; gap: var(--s-3); }
  span { display: grid; min-width: 0; font: var(--type-body); color: var(--text-2); overflow-wrap: anywhere; }
  b { font: var(--type-label); color: var(--text); }
</style>
