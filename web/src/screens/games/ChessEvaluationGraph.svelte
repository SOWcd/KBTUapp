<script lang="ts">
  import { cw } from '../../lib/i18n/chess';

  let { scores, total, ply, selectPly }: {
    scores: number[]; total: number; ply: number; selectPly: (ply: number) => void;
  } = $props();

  const x = (index: number) => (100 * index / total).toFixed(3);
  // Compress large leads so swings close to an even position stay readable.
  const y = (score: number) => (50 - 46 * Math.tanh(score / 350)).toFixed(3);
  const points = $derived(scores.map((score, index) => `${x(index)},${y(score)}`).join(' '));
  const cursor = $derived(x(ply));
</script>

<section class="graph surface" aria-label={cw('evaluationGraph')}>
  <h2>{cw('evaluationGraph')}</h2>
  <div class="plot">
    <div class="axis" aria-hidden="true"><span>{cw('white')}</span><span>{cw('black')}</span></div>
    <div class="timeline">
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
        <line class="baseline" x1="0" x2="100" y1="50" y2="50" vector-effect="non-scaling-stroke" />
        <polygon class="area" points={`0,50 ${points} ${x(scores.length - 1)},50`} />
        <polyline class="evaluation" {points} vector-effect="non-scaling-stroke" />
        <line class="cursor" x1={cursor} x2={cursor} y1="0" y2="100" vector-effect="non-scaling-stroke" />
      </svg>
      <input type="range" min="0" max={total} value={ply}
        aria-label={cw('evaluationGraph')}
        aria-valuetext={cw('moveNo', { current: ply, total })}
        oninput={(e) => selectPly(e.currentTarget.valueAsNumber)} />
    </div>
  </div>
</section>

<style>
  .graph { display: grid; gap: var(--s-2); padding: var(--s-3); border-radius: var(--r-m); }
  h2 { margin: 0; font: var(--type-sub); }
  .plot { display: flex; gap: var(--s-2); }
  .axis { display: grid; align-content: space-between; color: var(--text-2); font: var(--type-cap); }
  .timeline { position: relative; flex: 1; min-width: 0; height: calc(var(--s-10) + var(--s-8)); min-height: var(--tap); }
  svg, input { position: absolute; inset: 0; width: 100%; height: 100%; }
  .baseline { stroke: var(--line); }
  .area { fill: var(--surface-2); }
  .evaluation { fill: none; stroke: var(--text); stroke-width: 1.5; stroke-linejoin: round; }
  .cursor { stroke: var(--text-2); stroke-dasharray: 3 3; }
  input { margin: 0; appearance: none; opacity: 0; cursor: pointer; }
  input::-webkit-slider-runnable-track { height: 100%; }
  input::-webkit-slider-thumb { appearance: none; width: 0; height: 100%; }
  input::-moz-range-track { height: 100%; }
  input::-moz-range-thumb { width: 0; height: 100%; border: 0; }
  .timeline:focus-within { outline: 2px solid var(--text-2); outline-offset: 2px; }
</style>
