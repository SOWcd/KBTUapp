<script lang="ts">
  import CalendarDays from '@lucide/svelte/icons/calendar-days';
  import { untrack } from 'svelte';
  import { cw } from '../../lib/i18n/cv';
  import { i18n, t } from '../../lib/i18n/index.svelte';
  import { session } from '../../lib/state/session.svelte';
  import { nowTs, parts } from '../../lib/time';
  import { close, type Overlay } from '../../lib/state/ui.svelte';
  import Button from '../../ui/Button.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Sheet from '../../ui/Sheet.svelte';
  import CvWheel from './CvWheel.svelte';

  let { overlay, owner, ending = false, birthday = false, initial, other, onpick }: {
    overlay: Overlay; owner: number; ending?: boolean; birthday?: boolean; initial?: string; other?: string;
    onpick: (date?: string) => void;
  } = $props();
  const birth = untrack(() => birthday);
  const today = new Date();
  const current = birth ? parts(nowTs()) : { y: today.getFullYear(), m: today.getMonth(), d: today.getDate() };
  const firstYear = birth ? current.y - 101 : 1950;
  const years = Array.from({ length: (birth ? current.y - 13 : current.y + 11) - firstYear }, (_, i) => String(firstYear + i));
  const currentMonth = monthKey(String(current.y), current.m);
  const months = $derived.by(() => {
    const format = new Intl.DateTimeFormat(i18n.lang, { month: 'long' });
    return Array.from({ length: 12 }, (_, i) => format.format(new Date(2000, i, 1)));
  });
  const chosen = untrack(() => [initial, other].find((value) => value && value !== 'present'));
  let year = $state(chosen ? Number(chosen.slice(0, 4)) - firstYear : current.y - (birth ? 18 : 0) - firstYear);
  let month = $state(chosen ? Number(chosen.slice(5, 7)) - 1 : current.m);
  let day = $state(chosen && birth ? Number(chosen.slice(8, 10)) - 1 : current.d - 1);
  const days = $derived(Array.from({ length: new Date(Number(years[year]), month + 1, 0).getDate() }, (_, i) => String(i + 1)));
  let ongoing = $state(untrack(() => initial === 'present'));
  const date = $derived(monthKey(years[year], month) + (birth ? `-${String(Math.min(day + 1, days.length)).padStart(2, '0')}` : ''));
  const age = $derived(current.y - Number(years[year]) - (current.m < month || current.m === month && current.d < Math.min(day + 1, days.length) ? 1 : 0));
  const selected = $derived(ongoing ? currentMonth : date);
  const boundary = $derived(other === 'present' ? currentMonth : other);
  const valid = $derived(birth ? age >= 14 && age <= 100 : !boundary || (ending ? selected >= boundary : selected <= boundary));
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

<Sheet {overlay} title={cw('title')} heading={birth ? t('birthday.date') : cw(ending ? 'endDate' : 'startDate')} icon={CalendarDays}>
  {#if mine}
    <div class="picker">
      {#if ending}
        <Group><Row title={cw('present')} accessory="switch" checked={ongoing} onchange={(value) => (ongoing = value)} /></Group>
      {/if}
      {#if !ongoing}
        <Group footnote={birth ? t('birthday.consent') : undefined}>
          <div class="wheels" class:birthday={birth}>
            {#if birth}{#key days.length}<CvWheel label={t('birthday.day')} items={days} bind:index={day} />{/key}{/if}
            <CvWheel label={cw('month')} items={months} bind:index={month} />
            <CvWheel label={cw('year')} items={years} bind:index={year} />
          </div>
        </Group>
      {/if}
      {#if !valid}<p class="fs-sub dim" role="status">{birth ? t('birthday.age') : cw('cvDateOrder')}</p>{/if}
      {#if initial}
        <Group><Row title={cw('clearDate')} tone="destructive" onclick={() => save()} /></Group>
      {/if}
    </div>
  {/if}
  {#snippet footer()}
    <Button kind="primary" size="l" full disabled={!mine || !valid} onclick={() => save(ongoing ? 'present' : date)}>{t(birth ? 'birthday.save' : 'me.done')}</Button>
  {/snippet}
</Sheet>

<style>
  .picker { display: grid; gap: var(--s-3); }
  .wheels { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 1fr); gap: var(--s-2); padding: var(--s-3); }
  .wheels.birthday { grid-template-columns: minmax(0, 1fr) minmax(0, 2fr) minmax(0, 1fr); }
  .picker > p { padding-inline: var(--s-4); }
</style>
