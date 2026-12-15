<script lang="ts">
  import CalendarDays from '@lucide/svelte/icons/calendar-days';
  import { untrack } from 'svelte';
  import { cw } from '../../lib/i18n/cv';
  import { i18n, t } from '../../lib/i18n/index.svelte';
  import { session } from '../../lib/state/session.svelte';
  import { close, type Overlay } from '../../lib/state/ui.svelte';
  import Button from '../../ui/Button.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Sheet from '../../ui/Sheet.svelte';
  import CvWheel from './CvWheel.svelte';

  let { overlay, owner, ending = false, initial, other, onpick }: {
    overlay: Overlay; owner: number; ending?: boolean; initial?: string; other?: string;
    onpick: (date?: string) => void;
  } = $props();
  const today = new Date();
  const current = { y: today.getFullYear(), m: today.getMonth() };
  const firstYear = 1950;
  const years = Array.from({ length: current.y + 11 - firstYear }, (_, i) => String(firstYear + i));
  const currentMonth = monthKey(String(current.y), current.m);
  const months = $derived.by(() => {
    const format = new Intl.DateTimeFormat(i18n.lang, { month: 'long' });
    return Array.from({ length: 12 }, (_, i) => format.format(new Date(2000, i, 1)));
  });
  const chosen = untrack(() => [initial, other].find((value) => value && value !== 'present'));
  let year = $state(chosen ? Number(chosen.slice(0, 4)) - firstYear : current.y - firstYear);
  let month = $state(chosen ? Number(chosen.slice(5, 7)) - 1 : current.m);
  let ongoing = $state(untrack(() => initial === 'present'));
  const date = $derived(monthKey(years[year], month));
  const selected = $derived(ongoing ? currentMonth : date);
  const boundary = $derived(other === 'present' ? currentMonth : other);
  const valid = $derived(!boundary || (ending ? selected >= boundary : selected <= boundary));
  const mine = $derived(session.me?.id === owner && !!session.me.student);
  $effect(() => { if (!mine) close(overlay.id); });

  function monthKey(year: string, month: number) {
    return `${year}-${String(month + 1).padStart(2, '0')}`;
  }

  function save(value?: string) {
    if (!mine || overlay.closing) return;
    onpick(value);
    close(overlay.id);
  }
</script>

<Sheet {overlay} title={cw('title')} heading={cw(ending ? 'endDate' : 'startDate')} icon={CalendarDays}>
  {#if mine}
    <div class="picker">
      {#if ending}
        <Group><Row title={cw('present')} accessory="switch" checked={ongoing} onchange={(value) => (ongoing = value)} /></Group>
      {/if}
      {#if !ongoing}
        <Group>
          <div class="wheels">
            <CvWheel label={cw('month')} items={months} bind:index={month} />
            <CvWheel label={cw('year')} items={years} bind:index={year} />
          </div>
        </Group>
      {/if}
      {#if !valid}<p class="fs-sub dim" role="status">{cw('cvDateOrder')}</p>{/if}
      {#if initial}
        <Group><Row title={cw('clearDate')} tone="destructive" onclick={() => save()} /></Group>
      {/if}
    </div>
  {/if}
  {#snippet footer()}
    <Button kind="primary" size="l" full disabled={!mine || !valid} onclick={() => save(ongoing ? 'present' : date)}>{t('me.done')}</Button>
  {/snippet}
</Sheet>

<style>
  .picker { display: grid; gap: var(--s-3); }
  .wheels { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 1fr); gap: var(--s-2); padding: var(--s-3); }
  .picker > p { padding-inline: var(--s-4); }
</style>
