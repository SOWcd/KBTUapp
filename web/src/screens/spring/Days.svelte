<script lang="ts">
  // A week day by day, in words: each day a group, each class a row with its times, kind, room and group.
  import { dayTs, type Class } from '../../lib/spring/look.svelte';
  import { weekday } from '../../lib/time';
  import { t } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/spring';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';

  let { week }: { week: Class[] } = $props();
  const days = $derived([1, 2, 3, 4, 5, 6].map((wd) => ({ wd, list: week.filter((c) => c.weekday === wd) })).filter((d) => d.list.length));
  const name = (wd: number) => { const s = weekday(dayTs(wd)); return s.charAt(0).toUpperCase() + s.slice(1); };
</script>

{#each days as d (d.wd)}
  <Group caption={name(d.wd)}>
    {#each d.list as c (c.id + c.begins)}
      <Row dense title={c.title} subtitle={[t(`list.kind.${c.kind}Long`), c.room, sw('group', { g: c.group })].filter(Boolean).join(' · ')}>
        {#snippet lead()}<span class="tm num"><b class="fs-body">{c.begins}</b><small class="fs-sub">{c.ends}</small></span>{/snippet}
      </Row>
    {/each}
  </Group>
{/each}

<style>
  .tm { width: 46px; display: flex; flex-direction: column; gap: 2px; }
  .tm b { font-weight: 700; }
  .tm small { color: var(--text-3); }
</style>
