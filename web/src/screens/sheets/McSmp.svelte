<script lang="ts">
  import { untrack } from 'svelte';
  import Gamepad2 from '@lucide/svelte/icons/gamepad-2';
  import { api, ApiErr } from '../../lib/api';
  import { t } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/staff';
  import { data, invalidateMc, loadMc, mcTeamAllowed } from '../../lib/state/data.svelte';
  import { session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { say, type Overlay } from '../../lib/state/ui.svelte';
  import { downloadFile, haptic, openLink } from '../../lib/tg';
  import { ago } from '../../lib/time';
  import type { McSync } from '../../lib/api/types';
  const RULES = 'https://docs.google.com/document/d/1sWBrtthgq6j8XrL3pEDFQkC7wtqCXjVr/edit';
  import Sheet from '../../ui/Sheet.svelte';
  import Button from '../../ui/Button.svelte';
  import Field from '../../ui/Field.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';

  let { overlay, team = false }: { overlay: Overlay; team?: boolean } = $props();
  let nickname = $state(untrack(() => data.mc?.mine?.nickname ?? ''));
  let discord = $state(untrack(() => data.mc?.mine?.discord ?? ''));
  let editing = $state(false);
  let rules = $state(false), consent = $state(false), busy = $state(false), error = $state('');
  let dirty = $state(false);
  const mine = $derived(data.mc?.mine);
  const student = $derived(session.me?.student);
  const form = $derived(!team && data.mc?.eligible && data.mc.open && (!mine || editing));
  const valid = $derived(/^[A-Za-z0-9_]{3,16}$/.test(nickname) && discord.trim().length > 0 && discord.trim().length <= 80 && rules && consent);
  const id = $props.id();
  $effect(() => { if (!dirty && data.mc) { nickname = data.mc.mine?.nickname ?? ''; discord = data.mc.mine?.discord ?? ''; } });
  $effect(() => { untrack(() => { void loadMc(team); }); });

  function failed(e: unknown) {
    error = t(e instanceof ApiErr && e.code === 'conflict' ? 'mc.taken' : e instanceof ApiErr && e.code === 'closed' ? 'mc.closed' : 'common.error');
    haptic.error();
  }
  async function save() {
    if (!valid || busy) return;
    busy = true; error = ''; haptic.tap(); invalidateMc();
    try {
      data.mc = await api.mcSave(nickname, discord.trim());
      editing = false; dirty = false; haptic.ok();
    } catch (e) { failed(e); } finally { busy = false; }
  }
  async function withdraw() {
    if (busy || !(await sheets.ask({ title: t('mc.withdrawAsk'), ok: t('mc.withdraw'), cancel: t('common.cancel'), danger: true }))) return;
    const before = data.mc;
    busy = true; invalidateMc();
    if (before) data.mc = { ...before, mine: null };
    try { data.mc = await api.mcWithdraw(); dirty = false; rules = false; consent = false; }
    catch (e) { data.mc = before; failed(e); }
    finally { busy = false; }
  }
  let sync = $state<McSync | null>(null);
  $effect(() => { if (team && mcTeamAllowed()) untrack(() => { api.mcSync().then((x) => { sync ??= x; }, () => {}); }); });
  async function rotate() {
    if (busy || (sync?.since && !(await sheets.ask({ title: sw('mc.syncRotateAsk'), ok: sw('mc.syncRotate'), cancel: t('common.cancel') })))) return;
    busy = true;
    try { sync = await api.mcSyncRotate(); haptic.ok(); }
    catch { say(t('common.error'), 'warning_3d'); }
    finally { busy = false; }
  }
  async function revoke() {
    if (busy || !(await sheets.ask({ title: sw('mc.syncRevokeAsk'), ok: sw('mc.syncRevoke'), cancel: t('common.cancel'), danger: true }))) return;
    busy = true;
    try { sync = await api.mcSyncRevoke(); }
    catch { say(t('common.error'), 'warning_3d'); }
    finally { busy = false; }
  }
  async function exportCsv() {
    busy = true;
    try { const f = await api.mcCsv(); downloadFile(new URL(f.url, location.origin).href, f.name); }
    catch { say(t('common.error'), 'warning_3d'); }
    finally { busy = false; }
  }
</script>

<Sheet {overlay} title="KBTU SMP" icon={Gamepad2}>
  <div class="mc">
    <p class="fs-body">{t('mc.dates')}</p>
    <p class="fs-sub sub">{t('mc.about')}</p>
    {#if team && mcTeamAllowed()}
      <Button kind="secondary" loading={busy} onclick={exportCsv}>{sw('mc.export')}</Button>
      {#if sync}
        <!-- the organizer's game server pulls the whitelist with this token (tools/mc-sync in the repo) -->
        <Group><Row title={sw('mc.sync')} subtitle={sync.since ? sw('mc.syncOn') + (sync.fetchedAt ? ` · ${ago(sync.fetchedAt)}` : '') : sw('mc.syncOff')} whole /></Group>
        {#if sync.token}
          <output class="fs-sub token selectable" aria-label={sw('mc.sync')}>{sync.token}</output>
          <p class="fs-sub sub">{sw('mc.syncOnce')}</p>
        {/if}
        <Button kind="secondary" disabled={busy} onclick={rotate}>{sw(sync.since ? 'mc.syncRotate' : 'mc.syncNew')}</Button>
        {#if sync.since}<Button kind="destructive" disabled={busy} onclick={revoke}>{sw('mc.syncRevoke')}</Button>{/if}
      {/if}
      {#if data.mcApps}
        <Group>
          {#each data.mcApps as person (person.nickname)}
            <Row title={person.nickname} subtitle={[person.name, person.year ? t('mc.year', { year: person.year }) : '', person.discord].filter(Boolean).join(' · ')} whole />
          {/each}
        </Group>
        {#if !data.mcApps.length}<p class="fs-body">{sw('mc.empty')}</p>{/if}
      {:else if !data.mcFailed}<Skeleton kind="rows" n={3} />{/if}
    {:else if !team && data.mc}
      {#if student}<p class="fs-sub sub">{student.firstName} {student.lastName}{student.course ? ` · ${t('mc.year', { year: student.course })}` : ''}</p>{/if}
      {#if mine}
        <Group><Row title={mine.nickname} subtitle={mine.discord} whole /></Group>
        <p class="fs-sub sub">{t('mc.code')}</p>
        <output class="code selectable" aria-label={t('mc.code')}>{mine.code}</output>
        <p class="fs-sub sub">{t('mc.codeHelp')}</p>
      {/if}
      {#if !data.mc.eligible}<p class="fs-body">{t('mc.student')}</p>{/if}
      {#if !data.mc.open}<p class="fs-body">{t('mc.closed')}</p>{/if}
      {#if form}
        <form onsubmit={(e) => { e.preventDefault(); void save(); }} oninput={() => { dirty = true; }}>
          <Field label={t('mc.nick')} bind:value={nickname} maxlength={16} autocomplete="off" enterkeyhint="next" />
          <p class="fs-sub sub">{t('mc.nickHelp')}</p>
          <Field label={t('mc.discord')} bind:value={discord} maxlength={80} autocomplete="off" enterkeyhint="done" />
          <!-- the organizer's (óte entertainment) regulation, a public Google Doc -->
          <a class="rules" href={RULES} target="_blank" rel="noopener" onclick={(e) => { e.preventDefault(); openLink(RULES, true); }}>{t('mc.rules')}</a>
          <label class="agreement" for={`${id}-rules`}><input id={`${id}-rules`} type="checkbox" bind:checked={rules} />{t('mc.readRules')}</label>
          <label class="agreement" for={`${id}-consent`}><input id={`${id}-consent`} type="checkbox" bind:checked={consent} />{t('mc.consent')}</label>
          <Button kind="primary" full loading={busy} disabled={!valid} onclick={save}>{t(mine ? 'common.save' : 'mc.apply')}</Button>
        </form>
      {:else if mine && data.mc.open}
        <Button kind="secondary" onclick={() => { editing = true; rules = false; consent = false; }}>{t('mc.edit')}</Button>
      {/if}
      {#if mine}<Button kind="destructive" disabled={busy} onclick={withdraw}>{t('mc.withdraw')}</Button>{/if}
    {:else if !data.mcFailed}<Skeleton kind="rows" n={3} />{/if}
    {#if data.mcFailed}<Button kind="secondary" onclick={() => loadMc(team)}>{t('common.retry')}</Button>{/if}
    {#if error}<p class="error fs-sub" role="alert">{error}</p>{/if}
  </div>
</Sheet>

<style>
  .mc, form { display: flex; flex-direction: column; gap: var(--s-4); }
  .token { overflow-wrap: anywhere; }
  .code { font: 700 var(--fs-t1)/1.2 var(--font-display); letter-spacing: var(--s-1); overflow-wrap: anywhere; }
  .agreement { display: flex; align-items: center; gap: var(--s-3); min-height: var(--ctl-m); font: 450 var(--fs-body)/1.4 var(--font-text); }
  input { flex: none; width: var(--s-5); height: var(--s-5); accent-color: var(--text); }
  .rules { display: flex; align-items: center; min-height: var(--ctl-m); text-decoration: underline; }
  section { padding-top: var(--s-4); border-top: 1px solid var(--line); }
  .error { color: var(--danger-text); }
</style>
