<script lang="ts">
  // A week as a board: six days across, the hours down, each class a block where it stands. A subject is the number
  // it has in the list under the board; a kept week is ink, one only looked at is quiet. Two classes at one time are
  // drawn where they collide. small: the same week as a thumbnail, blocks only.
  import { clash, dayTs, place, type Class } from '../../lib/spring/look.svelte';
  import { weekday, weekdayShort } from '../../lib/time';
  import { t } from '../../lib/i18n/index.svelte';

  type Props = { week: Class[]; span: [number, number]; no?: (code: string) => number; ink?: boolean; small?: boolean; label?: string };
  let { week, span, no, ink = false, small = false, label }: Props = $props();
  const days = $derived([1, 2, 3, 4, 5, 6].map((wd) => ({ wd, list: week.filter((c) => c.weekday === wd) })));
  const marks = $derived(Array.from({ length: Math.floor((span[1] - span[0]) / 120) + 1 }, (_, i) => span[0] + i * 120));
  const said = (c: Class) => `${weekday(dayTs(c.weekday))}, ${c.begins}–${c.ends}: ${c.title}, ${t(`list.kind.${c.kind}Long`)}${c.room ? `, ${c.room}` : ''}`;
</script>

{#if small}
  <span class="board small" aria-hidden="true">
    {#each days as d (d.wd)}
      <span class="day">{#each d.list as c (c.id + c.begins)}{@const at = place(c, span)}<i class:ink style:top="{at.top}%" style:height="{at.height}%"></i>{/each}</span>
    {/each}
  </span>
{:else}
  <div class="board" role="img" aria-label={label}>
    <div class="hours fs-micro num" aria-hidden="true">
      {#each marks as m (m)}<span style:top="{(100 * (m - span[0])) / (span[1] - span[0])}%">{m / 60}</span>{/each}
    </div>
    {#each days as d (d.wd)}
      <div class="col">
        <span class="name fs-micro" aria-hidden="true">{weekdayShort(dayTs(d.wd))}</span>
        <div class="day">
          {#each marks as m (m)}<hr style:top="{(100 * (m - span[0])) / (span[1] - span[0])}%" />{/each}
          {#each d.list as c (c.id + c.begins)}
            {@const at = place(c, span)}
            <span class="block fs-cap num" class:ink class:hit={week.some((o) => clash(c, o))} style:top="{at.top}%" style:height="{at.height}%" title={said(c)}>{no?.(c.code) ?? ''}</span>
          {/each}
        </div>
      </div>
    {/each}
  </div>
  <ul class="sr">{#each week as c (`${c.id} ${c.weekday} ${c.begins}`)}<li>{said(c)}</li>{/each}</ul>
{/if}

<style>
  .board { display: grid; grid-template-columns: 18px repeat(6, minmax(0, 1fr)); gap: var(--s-1); }
  .hours { position: relative; margin-top: 22px; color: var(--text-3); }
  .hours span { position: absolute; right: 2px; transform: translateY(-50%); }
  .col { display: flex; flex-direction: column; gap: var(--s-2); min-width: 0; }
  .name { height: 14px; text-align: center; color: var(--text-2); overflow: hidden; }
  .day { position: relative; height: 300px; }
  hr { position: absolute; left: 0; right: 0; height: 0.5px; margin: 0; border: 0; background: var(--separator); }
  /* a block keeps a hair of the ground between itself and the next class: an inset edge of the card's own colour */
  .block { position: absolute; left: 0; right: 0; display: grid; place-items: center; min-height: 14px; border-radius: var(--r-xs); background: var(--fill-2); color: var(--text);
    box-shadow: inset 0 0 0 1px var(--surface-solid); transition: background-color var(--t-base) var(--ease), color var(--t-base) var(--ease); animation: land var(--t-spring) var(--ease-spring) backwards; }
  .block.ink { background: var(--text); color: var(--bg); }
  .block.hit { background: var(--danger-soft); color: var(--danger-text); box-shadow: inset 0 0 0 1px var(--danger-text); }
  @keyframes land { from { opacity: 0; transform: scale(0.9); } }
  .small { grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 2px; width: 100%; }
  .small .day { height: 34px; }
  .small i { position: absolute; left: 0; right: 0; min-height: 2px; border-radius: var(--r-xs); background: var(--text-3); }
  .small i.ink { background: var(--text); }
  .sr { position: absolute; width: 1px; height: 1px; margin: -1px; padding: 0; overflow: hidden; clip-path: inset(50%); white-space: nowrap; list-style: none; }
</style>
