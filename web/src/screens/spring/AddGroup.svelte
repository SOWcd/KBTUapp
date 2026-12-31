<script lang="ts">
  // A stream the list lacks, added by hand: its number and each class (day, times, kind, room). No teacher: only the
  // university's file names one. Everyone sees it, without my name: said in one line over the button.
  import ListPlus from '@lucide/svelte/icons/list-plus';
  import { close, type Overlay } from '../../lib/state/ui.svelte';
  import { dayTs, lineOf, type Builder } from '../../lib/spring/look.svelte';
  import type { SpringMeeting } from '../../lib/spring/types';
  import { weekdayShort } from '../../lib/time';
  import { haptic } from '../../lib/tg';
  import { t } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/spring';
  import Sheet from '../../ui/Sheet.svelte';
  import Field from '../../ui/Field.svelte';
  import Chip from '../../ui/Chip.svelte';
  import Segmented from '../../ui/Segmented.svelte';
  import Button from '../../ui/Button.svelte';

  let { overlay, b, code }: { overlay: Overlay; b: Builder; code: string } = $props();
  type Draft = { weekday: number; begins: string; ends: string; kind: SpringMeeting['kind']; room: string };
  const blank = (): Draft => ({ weekday: 1, begins: '', ends: '', kind: 'lecture', room: '' });
  let label = $state(''), list = $state<Draft[]>([blank()]), bad = $state(false), busy = $state(false);
  const KINDS = (['lecture', 'practice', 'lab'] as const).map((value) => ({ value, label: t(`list.kind.${value}Long`) }));
  // a phone's number pad has no colon: 900, 9.00 and 09:00 are all nine o'clock
  const clock = (s: string) => { const m = /^(\d{1,2})[:.\s]?(\d{2})$/.exec(s.trim()); return m && Number(m[1]) < 24 && Number(m[2]) < 60 ? `${m[1].padStart(2, '0')}:${m[2]}` : ''; };
  async function send() {
    const meetings = list.map((m) => ({ ...m, begins: clock(m.begins), ends: clock(m.ends), room: m.room.trim() }));
    bad = !/^[A-Za-z0-9-]{1,12}$/.test(label.trim()) || meetings.some((m) => !m.begins || !m.ends || m.begins >= m.ends);
    if (bad) { haptic.error(); return; }
    busy = true;
    try { await b.add({ code, group: label.trim(), meetings }); haptic.ok(); close(overlay.id); }
    catch (e) { haptic.error(); b.say(lineOf(e)); }
    finally { busy = false; }
  }
</script>

<Sheet {overlay} tall title={sw('capNew')} heading={b.title(code)} icon={ListPlus}>
  <div class="col">
    <Field label={sw('label')} bind:value={label} placeholder="01" maxlength={12} autocomplete="off" enterkeyhint="next" />
    {#each list as m, i (i)}
      <fieldset>
        <legend class="fs-cap">{sw('day')}</legend>
        <div class="days">
          {#each [1, 2, 3, 4, 5, 6] as wd (wd)}<Chip full selected={m.weekday === wd} onclick={() => { haptic.select(); m.weekday = wd; }}>{weekdayShort(dayTs(wd))}</Chip>{/each}
        </div>
        <div class="two">
          <Field label={sw('begins')} bind:value={m.begins} placeholder="09:00" inputmode="numeric" maxlength={5} autocomplete="off" />
          <Field label={sw('ends')} bind:value={m.ends} placeholder="10:50" inputmode="numeric" maxlength={5} autocomplete="off" />
        </div>
        <Segmented items={KINDS} bind:value={m.kind} label={sw('kind')} />
        <Field label={sw('room')} bind:value={m.room} placeholder="305" maxlength={12} autocomplete="off" />
      </fieldset>
    {/each}
    {#if list.length < 6}<Button kind="secondary" full onclick={() => list.push(blank())}>{sw('another')}</Button>{/if}
    {#if bad}<p class="fs-sub bad" role="alert">{sw('addBad')}</p>{/if}
  </div>
  {#snippet footer()}
    <p class="t-foot note">{sw('addNote')}</p>
    <Button kind="primary" size="l" full loading={busy} onclick={send}>{sw('addOk')}</Button>
  {/snippet}
</Sheet>

<style>
  .col { display: flex; flex-direction: column; gap: var(--s-4); }
  fieldset { margin: 0; padding: var(--s-4); border: 0; border-radius: var(--r-l); background: var(--surface); display: flex; flex-direction: column; gap: var(--s-3); min-width: 0; }
  legend { float: left; width: 100%; padding: 0; color: var(--text-2); }
  .days { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--s-1); padding-block: var(--s-1); }
  .two { display: grid; grid-template-columns: 1fr 1fr; gap: var(--s-3); }
  .bad { margin: 0; color: var(--danger-text); }
  .note { margin: 0 var(--s-2) var(--s-2); text-align: center; }
</style>
