<script lang="ts">
  import type { MoveGrade, MoveReview } from '../../lib/games/chessAnalysis';
  import { cw } from '../../lib/i18n/chess';
  import { i18n } from '../../lib/i18n/index.svelte';

  let { reviews, icons, accuracy }: { reviews: MoveReview[]; icons: Record<MoveGrade, string>; accuracy: [number | null, number | null] } = $props();
  const grades: readonly MoveGrade[] = ['best', 'excellent', 'good', 'inaccuracy', 'mistake', 'blunder'];
  const players = $derived([0, 1].map((side) => {
    const moves = reviews.filter((_, i) => i % 2 === side);
    return {
      accuracy: accuracy[side],
      counts: Object.fromEntries(grades.map((grade) => [grade, moves.filter((move) => move.grade === grade).length])),
    };
  }));
  const percent = $derived(new Intl.NumberFormat(i18n.lang, { style: 'percent', maximumFractionDigits: 1 }));
</script>

<section class="summary surface" aria-label={cw('stockfishGrades')}>
  <table>
    <thead>
      <tr><th scope="col">{cw('stockfishGrades')}</th><th scope="col">{cw('white')}</th><th scope="col">{cw('black')}</th></tr>
    </thead>
    <tbody>
      <tr class="accuracy">
        <th scope="row">{cw('stockfishAccuracy')}</th>
        {#each players as player, side (side)}
          <td>{player.accuracy === null ? '—' : percent.format(player.accuracy / 100)}</td>
        {/each}
      </tr>
      {#each grades as grade (grade)}
        <tr>
          <th scope="row"><span><img src={icons[grade]} alt="" width="20" height="20" draggable="false" />{cw(grade)}</span></th>
          {#each players as player, side (side)}<td>{player.counts[grade]}</td>{/each}
        </tr>
      {/each}
    </tbody>
  </table>
</section>

<style>
  .summary { padding: var(--s-1) var(--s-3); border-radius: var(--r-m); }
  table { width: 100%; border-collapse: collapse; font: var(--type-sub); }
  th, td { padding: var(--s-2) var(--s-1); text-align: center; }
  th:first-child { text-align: start; }
  th { font-weight: 600; }
  thead, td { color: var(--text-2); }
  tbody th, tbody td { border-top: 1px solid var(--line); }
  td { font-variant-numeric: tabular-nums; }
  th span { display: flex; align-items: center; gap: var(--s-2); }
  .accuracy td { font: var(--type-heading); color: var(--text); }
</style>
