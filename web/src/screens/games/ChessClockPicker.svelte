<script lang="ts">
  import { clockGroup, clockLabel } from '../../lib/games/chess';
  import { cw } from '../../lib/i18n/chess';

  let { controls, control = $bindable(), custom = false, disabled = false }: {
    controls: string[]; control: string; custom?: boolean; disabled?: boolean;
  } = $props();

  let editing = $state(false);
  let minutes = $state(10);
  let seconds = $state(0);
  const groups = $derived((['bullet', 'blitz', 'rapid'] as const).map((title) => ({
    title, times: controls.filter((time) => clockGroup(time) === title),
  })).filter((group) => group.times.length));

  function draft() {
    control = Number.isInteger(minutes) && minutes >= 1 && minutes <= 120 &&
      Number.isInteger(seconds) && seconds >= 0 && seconds <= 60 ? `${minutes}+${seconds}` : '';
  }
</script>

<fieldset {disabled}>
  <legend>{cw('clock')}</legend>
  {#each groups as group (group.title)}
    <div class="times">
      <span>{cw(group.title)}</span>
      {#each group.times as time (time)}
        <button type="button" aria-label={clockLabel(time)} aria-pressed={!editing && control === time}
          onclick={() => { editing = false; control = time; }}>{time}</button>
      {/each}
    </div>
  {/each}
  {#if custom}
    <button class="custom" type="button" aria-expanded={editing} onclick={() => { editing = true; draft(); }}>{cw('clockCustom')}</button>
    {#if editing}
      <div class="fields">
        <label><span>{cw('clockBase')}</span>
          <input type="number" min="1" max="120" step="1" inputmode="numeric" value={minutes}
            oninput={(e) => { minutes = e.currentTarget.valueAsNumber; draft(); }} />
        </label>
        <label><span>{cw('clockExtra')}</span>
          <input type="number" min="0" max="60" step="1" inputmode="numeric" value={seconds}
            oninput={(e) => { seconds = e.currentTarget.valueAsNumber; draft(); }} />
        </label>
      </div>
    {/if}
  {/if}
</fieldset>

<style>
  fieldset { margin: 0; min-width: 0; padding: 0; border: 0; display: grid; gap: var(--s-2); }
  legend { padding: 0; margin-bottom: var(--s-2); font: var(--type-cap); color: var(--text-2); }
  .times { display: flex; gap: var(--s-1); align-items: center; flex-wrap: wrap; }
  .times span { flex: 0 0 4em; font: var(--type-cap); color: var(--text-2); }
  button, input {
    min-height: var(--tap); padding: var(--s-1) var(--s-2); border: 1px solid var(--line); border-radius: var(--r-s);
    background: var(--surface-2); color: var(--text); font: var(--type-body); font-variant-numeric: tabular-nums;
  }
  button[aria-pressed=true], button[aria-expanded=true] {
    border-color: var(--text);
    box-shadow: inset 0 0 0 1px var(--text);
  }
  .custom { justify-self: start; }
  .fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--s-2); }
  label { display: grid; gap: var(--s-1); font: var(--type-cap); color: var(--text-2); }
  input { width: 100%; min-width: 0; }
</style>
