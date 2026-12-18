<script lang="ts">
  import type { MoveGrade } from '../../lib/games/chessAnalysis';

  let { grade, size = 'small' }: { grade: MoveGrade; size?: 'small' | 'large' | 'fill' } = $props();
  const symbols: Record<MoveGrade, string> = {
    best: '✓',
    excellent: '!',
    good: '+',
    inaccuracy: '??',
    mistake: '?',
    blunder: '×',
  };
</script>

<span aria-hidden="true" data-chess-grade={grade} class={['badge', size, grade]}>
  {symbols[grade]}
</span>

<style>
  .badge {
    flex: none; aspect-ratio: 1; width: var(--s-5); box-sizing: border-box;
    display: grid; place-items: center; border-radius: 28%;
    color: var(--chess-review-symbol); font: 700 var(--fs-cap)/1 var(--font-text);
  }
  .large { width: var(--s-8); font-size: var(--fs-body); }
  .fill { width: 100%; }
  .best { background: var(--chess-review-green); }
  .excellent { background: var(--chess-review-teal); }
  .good { background: var(--chess-review-gray); }
  .inaccuracy {
    background: var(--chess-review-yellow);
    letter-spacing: -.035em;
    -webkit-text-stroke: 1px var(--chess-review-symbol-edge);
    paint-order: stroke fill;
  }
  .mistake { background: var(--chess-review-orange); }
  .blunder { background: var(--chess-review-red); }
</style>
