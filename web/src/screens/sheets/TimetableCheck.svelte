<script lang="ts">
  // What my pictures said, before any of it is my week: a day a block, the doubtful classes marked "Check", each opened to
  // correct or delete, a missed one added. Save waits for every day and time. It takes the place of the days the pictures
  // showed; the others stay. The bot's button opens it too (schedcheck).
  import { onMount, untrack } from 'svelte';
  import CalendarDays from '@lucide/svelte/icons/calendar-days';
  import { api, ApiErr, type DraftClass, type ScheduleDraft } from '../../lib/api';
  import { dayName } from '../../lib/classes';
  import { t, type Key } from '../../lib/i18n/index.svelte';
  import { lessonKind } from '../../lib/i18n/subjects';
  import { errorText, keepSchedule } from '../../lib/state/data.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { close, open, overlays, say, type Overlay } from '../../lib/state/ui.svelte';
  import { haptic } from '../../lib/tg';
  import Sheet from '../../ui/Sheet.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Button from '../../ui/Button.svelte';
  import Notice from '../../ui/Notice.svelte';
  import Segmented from '../../ui/Segmented.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import PicturePick from './PicturePick.svelte';
  import TimetableClass from './TimetableClass.svelte';

  type Said = { ok: number; n: number; why: Key | null };
  let { overlay, read }: { overlay: Overlay; read?: Said } = $props();
  let said = $state(untrack(() => read)); // pictures that gave nothing: said on top, the rest is here
  let draft = $state<ScheduleDraft | null>(null), items = $state<DraftClass[]>([]), term = $state('');
  let failed = $state(false), busy = $state(false), dirty = $state(false), reading = $state(false), leaving = false;

  async function load() {
    failed = false;
    try { draft = await api.scheduleDraft(); items = draft.classes; term = draft.term; dirty = false; }
    catch { failed = true; }
  }
  onMount(load);

  const blank = (c: DraftClass) => !c.weekday || !c.begins || !c.ends;
  const order = (c: DraftClass) => `${c.weekday ?? 0}${c.begins ?? ''}`;
  const days = $derived([null, 1, 2, 3, 4, 5, 6].map((wd) => ({ wd, list: items.filter((c) => c.weekday === wd).sort((a, b) => order(a).localeCompare(order(b))) })).filter((d) => d.list.length));
  const ready = $derived(items.length > 0 && !items.some(blank));
  const missed = $derived(said && said.ok < said.n ? [t('tt.some', { k: said.ok, n: said.n }), said.why && t(said.why)].filter(Boolean).join(' ') : '');
  // one week at a time: another term's saved one goes whole, whatever days these pictures show
  const wipes = $derived(!!draft?.saved && draft.saved !== term);
  const termName = (x: string) => (x.endsWith('spring') ? t('acad.spring') : x.endsWith('fall') ? t('acad.fall') : x);

  const edit = (c: DraftClass) => open(TimetableClass, { item: $state.snapshot(c), onsave: (to: DraftClass) => { items = items.map((x) => (x === c ? to : x)); dirty = true; },
    ondelete: () => { items = items.filter((x) => x !== c); dirty = true; } });
  const add = () => open(TimetableClass, { onsave: (c: DraftClass) => { items = [...items, c]; dirty = true; } });

  async function save() {
    if (!draft || busy || reading) return;
    if (wipes && draft.saved && !(await sheets.ask({ title: t('tt.wipe', { term: termName(draft.saved) }), text: t('tt.wipeText'), ok: t('common.save'), cancel: t('common.cancel'), danger: true }))) return;
    busy = true;
    try {
      keepSchedule(await api.saveSchedule({ days: draft.days, term, upto: draft.upto, reads: draft.reads, revision: draft.revision, classes: items.map(({ check: _, ...c }) => c) }));
      leaving = true;
      haptic.ok(); say(t('tt.saved'));
      close(overlay.id);
      if (!overlays.some((o) => !o.closing && o.stat === 'sheet.week')) void sheets.week();
    } catch (e) {
      haptic.error(); say(e instanceof ApiErr && e.message === 'old_term' ? t('tt.old') : errorText(e), 'warning_3d');
    } finally { busy = false; }
  }
  async function redo() {
    if (!(await sheets.ask({ title: t('tt.redo'), text: t('tt.redoText'), ok: t('tt.redo'), cancel: t('common.cancel'), danger: true }))) return;
    try { await api.dropScheduleDraft(); } catch (e) { haptic.error(); say(errorText(e), 'warning_3d'); return; }
    said = undefined;
    await load();
  }
  const hold = () => dirty && !leaving;
  async function onhold() {
    if (await sheets.ask({ title: t('ed.leaveAsk'), text: t('ed.leaveText'), ok: t('ed.leaveGo'), cancel: t('common.cancel'), danger: true })) { leaving = true; close(overlay.id); }
  }
</script>

<Sheet {overlay} full title={t('tt.title')} icon={CalendarDays} {hold} {onhold}>
  <div class="week">
    {#if missed}<Notice tone="warning" text={missed} />{/if}
    {#if failed}<EmptyState onretry={load} />
    {:else if !draft}<Skeleton n={6} />
    {:else}
      {#if draft.other}
        <Segmented label={t('tt.title')} items={[draft.term, draft.other].sort().map((x) => ({ value: x, label: termName(x) }))} bind:value={term} onchange={() => (dirty = true)} />
      {:else if draft.term !== draft.now}<p class="t-foot">{termName(draft.term)}</p>{/if}
      {#each days as d (d.wd)}
        <Group caption={d.wd ? dayName(d.wd) : t('tt.noDay')}>
          {#each d.list as c (c)}
            {@const lk = lessonKind(c.kind)}
            <Row dense title={c.subject} subtitle={[lk && t(`list.kind.${lk}Long`), c.room, c.teacher].filter(Boolean).join(' · ')}
              value={c.check.length || blank(c) ? t('tt.check') : undefined} whole invalid={!!c.check.length || blank(c)} accessory="chevron" disabled={reading} onclick={() => edit(c)}>
              {#snippet lead()}<span class="tm num"><b>{c.begins ?? '–'}</b><small>{c.ends ?? '–'}</small></span>{/snippet}
            </Row>
          {/each}
        </Group>
      {:else}<EmptyState text={t(draft.pictures ? 'tt.none' : 'tt.empty')} />{/each}
      {#if !ready && items.length}<p class="t-foot">{t('tt.need')}</p>{/if}
      <Group footnote={wipes ? t('tt.wipeText') : draft.saved && draft.days.length ? t('tt.days', { days: draft.days.map(dayName).join(', ') }) : undefined}>
        <Row tone="add" title={t('tt.add')} disabled={reading} onclick={add} />
      </Group>
      <!-- more pictures read the whole draft again: only while nothing here is corrected by hand (saved days stay, so the rest can come after Save) -->
      {#if !dirty}<div class="btns"><PicturePick bind:reading kind="secondary" label={t('tt.pickMore')} onread={(r) => { said = r; if (r.ok) void load(); }} /></div>{/if}
      {#if draft.pictures}<Group><Row tone="destructive" title={t('tt.redo')} disabled={reading} onclick={redo} /></Group>{/if}
    {/if}
  </div>
  {#snippet footer()}<Button kind="primary" size="l" full disabled={!ready || reading} loading={busy} onclick={save}>{t('common.save')}</Button>{/snippet}
</Sheet>

<style>
  .week { display: flex; flex-direction: column; gap: var(--gap-group); }
  .btns { display: flex; }
  .tm { width: 46px; display: flex; flex-direction: column; gap: 2px; }
  .tm b { font: 700 var(--fs-body)/1.2 var(--font-text); }
  .tm small { font: 450 var(--fs-sub)/1.2 var(--font-text); color: var(--text-3); }
</style>
