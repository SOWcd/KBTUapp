<script lang="ts">
  // Counts stay readable without colour or the bars. One shared scale, including the zero choices.
  let { rows, total }: { rows: { label: string; count: number }[]; total: number } = $props();
</script>

<ul class="counts">
  {#each rows as row (row.label)}
    <li>
      <div class="label"><span>{row.label}</span><strong class="num">{row.count}</strong></div>
      <div class="track" aria-hidden="true"><div class="fill" style:transform="scaleX({total ? row.count / total : 0})"></div></div>
    </li>
  {/each}
</ul>

<style>
  .counts { display: flex; flex-direction: column; gap: var(--s-4); list-style: none; margin: 0; padding: var(--s-4); }
  .label { display: flex; align-items: baseline; justify-content: space-between; gap: var(--s-3); font: var(--type-body); }
  .label span { min-width: 0; overflow-wrap: anywhere; }
  strong { flex: none; font-weight: 600; }
  .track { height: var(--s-2); margin-top: var(--s-2); overflow: hidden; border-radius: var(--r-full); background: var(--fill); }
  .fill { height: 100%; background: var(--text); border-radius: inherit; transform-origin: left; }
</style>
