<script lang="ts">
  // One week, opened from its card or its slip (look B): day by day in words, and here it is kept, as the main or the
  // spare. The main one, from my own day in January, becomes my timetable (it asks before it replaces the week I
  // have), and goes to a friend.
  import CalendarDays from '@lucide/svelte/icons/calendar-days';
  import { close, say, type Overlay } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import type { Builder } from '../../lib/spring/look.svelte';
  import { dayMonth } from '../../lib/time';
  import { haptic } from '../../lib/tg';
  import { t } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/spring';
  import Sheet from '../../ui/Sheet.svelte';
  import Button from '../../ui/Button.svelte';
  import Days from './Days.svelte';

  let { overlay, b, set, name, onsend }: { overlay: Overlay; b: Builder; set: number[]; name: string; onsend?: () => void } = $props();
  let busy = $state(false);
  const main = $derived(b.is(set, 'main')), spare = $derived(b.is(set, 'spare'));
  const fromDay = $derived(b.from ? dayMonth(Date.parse(`${b.from}T12:00:00Z`) / 1000) : '');
  function keep(kind: 'main' | 'spare') { haptic.ok(); b.keep(kind, set); close(overlay.id); }
  async function apply() {
    if (b.replaces && !(await sheets.ask({ title: sw('applyAsk'), text: sw('applyText'), ok: sw('applyOk'), cancel: t('common.cancel') }))) return;
    busy = true;
    try { await b.apply(); haptic.ok(); say(sw('applied'), 'party_popper_3d'); }
    catch { haptic.error(); say(sw('failed'), 'warning_3d'); }
    finally { busy = false; }
  }
</script>

<Sheet {overlay} tall title={sw('capWeek')} heading={main ? sw('main') : spare ? sw('spare') : name} icon={CalendarDays}>
  <div class="col"><Days week={b.week(set)} /></div>
  {#snippet footer()}
    {#if main}
      {#if b.applied}<p class="t-foot note" role="status">{sw('applied')}</p>
      {:else if b.from}<p class="t-foot note">{sw('from', { date: fromDay })}</p>{/if}
      {#if !b.applied && !b.from}<Button kind="primary" size="l" full loading={busy} onclick={apply}>{sw('apply')}</Button>{/if}
      <Button kind={b.applied || b.from ? 'primary' : 'plain'} size={b.applied || b.from ? 'l' : 'm'} full onclick={onsend}>{sw('send')}</Button>
    {:else}
      <Button kind="primary" size="l" full onclick={() => keep('main')}>{sw('keepMain')}</Button>
      {#if !spare}<Button kind="plain" full onclick={() => keep('spare')}>{sw('keepSpare')}</Button>{/if}
    {/if}
  {/snippet}
</Sheet>

<style>
  .col { display: flex; flex-direction: column; gap: var(--gap-group); }
  .note { margin: 0 var(--s-2) var(--s-2); text-align: center; }
</style>
