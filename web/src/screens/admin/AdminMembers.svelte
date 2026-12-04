<script lang="ts">
  // Admin → Member list (a client's deployment; server logic/memberlist.py): the organiser's own .xlsx or .csv, read in
  // the browser. A row needs an e-mail (found wherever it sits); the cells without digits are the name, family name
  // first, and the first cell with a digit is the ID. The first row is shown before anything is sent, so a wrong
  // layout is seen here and not after people fail to confirm. Uploading adds and updates; it removes nobody.
  import FileSpreadsheet from '@lucide/svelte/icons/file-spreadsheet';
  import { staffOnly } from '../../lib/state/staffGate.svelte';
  import { api, type MemberCounts } from '../../lib/api';
  import { say, type Overlay } from '../../lib/state/ui.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/staff';
  import { haptic } from '../../lib/tg';
  import { readSheet, SheetError } from '../../lib/sheet';
  import Pane from '../../ui/Pane.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Button from '../../ui/Button.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  staffOnly(() => overlay);
  type Loaded = Awaited<ReturnType<typeof api.memberLoad>>;
  let counts = $state<MemberCounts | null>(null), done = $state<Loaded | null>(null);
  $effect(() => { api.memberCounts().then((c) => (counts = c)).catch(() => say(t('common.error'), 'warning_3d')); });

  const MAIL = /^\S+@\S+\.\S+$/;
  let input = $state<HTMLInputElement>(), file = $state(''), rows = $state<string[][]>([]), busy = $state(false);
  /** [name, ID, e-mail] of a sheet row; null without an e-mail (a header, an empty line) */
  function member(r: string[]): string[] | null {
    const cells = r.map((c) => c.trim()).filter(Boolean), at = cells.findIndex((c) => MAIL.test(c));
    if (at < 0) return null;
    const rest = cells.filter((_, i) => i !== at);
    return [rest.filter((c) => !/\d/.test(c)).join(' '), rest.find((c) => /\d/.test(c)) ?? '', cells[at]];
  }
  async function picked() {
    const f = input?.files?.[0];
    if (input) input.value = ''; // the same file again after a fix still fires
    if (!f) return;
    done = null;
    try {
      const got = (await readSheet(f)).map(member).filter((r): r is string[] => r != null);
      if (!got.length) throw new SheetError('empty');
      rows = got; file = f.name; haptic.ok();
    } catch (e) {
      haptic.error();
      const why = e instanceof SheetError ? e.message : '';
      say(t(why === 'big' ? 'gl.err.big' : why === 'xls' ? 'gl.err.xls' : why === 'empty' ? 'gl.err.empty' : 'gl.err.read'), 'warning_3d');
    }
  }
  async function load() {
    if (busy) return;
    busy = true;
    try { done = await api.memberLoad(rows); counts = done; rows = []; file = ''; haptic.ok(); }
    catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
    finally { busy = false; }
  }
  const pick = () => { haptic.tap(); input?.click(); };
</script>

<Pane {overlay} title={sw('adm.memberList')}>
  <div class="page stagger">
    <input bind:this={input} type="file" hidden onchange={picked}
      accept=".xlsx,.csv,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" />
    <Group>
      <Row title={sw('adm.memberList.confirmed')} value={counts ? String(counts.confirmed) : '…'} />
      <Row title={sw('adm.memberList.waiting')} value={counts ? String(counts.waiting) : '…'} />
    </Group>
    {#if done}
      <Group footnote={done.bad ? sw('adm.memberList.badHint') : undefined}>
        <Row dense title={sw('adm.memberList.added')} value={String(done.added)} />
        {#if done.updated}<Row dense title={sw('adm.memberList.updated')} value={String(done.updated)} />{/if}
        {#if done.known}<Row dense title={sw('adm.memberList.known')} value={String(done.known)} />{/if}
        {#if done.bad}<Row dense title={sw('adm.memberList.bad')} value={String(done.bad)} invalid />{/if}
      </Group>
    {/if}
    {#if rows.length}
      <Group caption={sw('adm.memberList.first')}>
        <Row icon={FileSpreadsheet} title={file} subtitle={`${sw('adm.memberList.rows')}: ${rows.length}`} value={t('gl.other')} onclick={pick} />
        <Row dense title={rows[0][0] || '—'} subtitle={[rows[0][1], rows[0][2]].filter(Boolean).join(' · ')} />
      </Group>
      <Button kind="primary" size="l" full loading={busy} onclick={load}>{sw('adm.memberList.load')}</Button>
    {:else}
      <p class="t-foot hint">{sw('adm.memberList.hint')}</p>
      <Button kind={done ? 'secondary' : 'primary'} size="l" full onclick={pick}>{#snippet icon()}<FileSpreadsheet size={19} />{/snippet}{sw('adm.memberList.pick')}</Button>
    {/if}
  </div>
</Pane>

<style>
  .page { display: flex; flex-direction: column; gap: var(--gap-group); }
  .hint { margin: 0; color: var(--text-3); padding: 0 var(--s-2); }
</style>
