<script lang="ts">
  // A stream the list lacks, added by hand: its number and each class (day, times, kind, room). No teacher: only the
  // university's file names one. Everyone sees it, without my name: said in one line over the button.
  import ListPlus from '@lucide/svelte/icons/list-plus';
  import { tick } from 'svelte';
  import { close, type Overlay } from '../../lib/state/ui.svelte';
  import { dayTs, lineOf, type Builder } from '../../lib/spring/look.svelte';
  import type { SpringMeeting } from '../../lib/spring/types';
  import { weekdayShort } from '../../lib/time';
  import { haptic } from '../../lib/tg';
  import { sw, type SpringWord } from '../../lib/i18n/spring';
  import Sheet from '../../ui/Sheet.svelte';
  import Field from '../../ui/Field.svelte';
  import Chip from '../../ui/Chip.svelte';
  import Segmented from '../../ui/Segmented.svelte';
  import Button from '../../ui/Button.svelte';

  let { overlay, b, code }: { overlay: Overlay; b: Builder; code: string } = $props();
  type Draft = { weekday: number; begins: string; ends: string; kind: SpringMeeting['kind']; room: string };
  const blank = (): Draft => ({ weekday: 1, begins: '', ends: '', kind: 'lecture', room: '' });
  let label = $state(''), list = $state<Draft[]>([blank()]), busy = $state(false), col = $state<HTMLElement>();
  // each field's own refusal, as the server would say it (logic/spring.py validate): the stream number, each class's time and room
  let badLabel = $state<SpringWord | ''>(''), badTime = $state<(SpringWord | '')[]>([]), badRoom = $state<boolean[]>([]);
  // short words: the long name of a lab did not fit the switch at 375
  const KINDS = ([['lecture', 'kLecture'], ['practice', 'kPractice'], ['lab', 'kLab']] as const).map(([value, k]) => ({ value, label: sw(k) }));
  // a phone's number pad has no colon: 900, 9.00 and 09:00 are all nine o'clock
  const clock = (s: string) => { const m = /^(\d{1,2})[:.\s]?(\d{2})$/.exec(s.trim()); return m && Number(m[1]) < 24 && Number(m[2]) < 60 ? `${m[1].padStart(2, '0')}:${m[2]}` : ''; };
  const digits = (s: string) => s.replace(/\D/g, '').length <= 6;
  const GROUP = /^[A-Z0-9]{1,6}(?:[-/][A-Z0-9]{1,5})?$/, ROOM = /^(?:[A-Z]?[0-9]{1,4}[A-Z]?(?:-[A-Z0-9]{1,4})?|ONLINE)?$/;
  async function send() {
    const group = label.trim().toUpperCase();
    const meetings = list.map((m) => ({ ...m, begins: clock(m.begins), ends: clock(m.ends), room: m.room.trim().toUpperCase() }));
    badLabel = GROUP.test(group) && digits(group) ? '' : 'addBadLabel';
    badTime = meetings.map((m, i) => (!m.begins || !m.ends || m.begins >= m.ends ? 'addBad'
      : meetings.slice(0, i).some((x) => x.begins && x.ends && x.begins < x.ends && x.weekday === m.weekday && x.begins < m.ends && m.begins < x.ends) ? 'addClash' : ''));
    badRoom = meetings.map((m) => !ROOM.test(m.room) || !digits(m.room));
    if (badLabel || badTime.some(Boolean) || badRoom.some(Boolean)) {
      haptic.error();
      await tick();
      col?.querySelector('.bad')?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
      return;
    }
    busy = true;
    try { await b.add({ code, group, meetings }); haptic.ok(); close(overlay.id); }
    catch (e) { haptic.error(); b.say(lineOf(e)); }
    finally { busy = false; }
  }
</script>

<Sheet {overlay} tall title={sw('capNew')} heading={b.title(code)} icon={ListPlus}>
  <div class="col" bind:this={col}>
    <Field label={sw('label')} bind:value={label} error={badLabel ? sw(badLabel) : undefined} placeholder="01" maxlength={12} autocomplete="off" enterkeyhint="next" />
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
        {#if badTime[i]}<p class="fs-sub bad" role="alert">{sw(badTime[i] as SpringWord)}</p>{/if}
        <Segmented items={KINDS} bind:value={m.kind} label={sw('kind')} />
        <Field label={sw('room')} bind:value={m.room} error={badRoom[i] ? sw('addBadRoom') : undefined} placeholder="305" maxlength={12} autocomplete="off" />
        {#if list.length > 1}<Button kind="plain" full onclick={() => { list.splice(i, 1); badTime.splice(i, 1); badRoom.splice(i, 1); }}>{sw('unclass')}</Button>{/if}
      </fieldset>
    {/each}
    {#if list.length < 6}<Button kind="secondary" full onclick={() => list.push(blank())}>{sw('another')}</Button>{/if}
    <!-- in the body, not the floating footer: there the body's own words ran under it -->
    <p class="t-foot note">{sw('addNote')}</p>
  </div>
  {#snippet footer()}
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
  /* scrolled to on a refusal: clear of the capsule above and the floating button below */
  .col :global(.bad) { scroll-margin: var(--s-6) 0 calc(var(--foot-h, 0px) + var(--s-6)); }
  .note { margin: 0 var(--s-2); text-align: center; }
</style>
