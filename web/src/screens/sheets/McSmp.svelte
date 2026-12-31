<script lang="ts">
  import { untrack } from 'svelte';
  import Gamepad2 from '@lucide/svelte/icons/gamepad-2';
  import CalendarDays from '@lucide/svelte/icons/calendar-days';
  import Hourglass from '@lucide/svelte/icons/hourglass';
  import ScrollText from '@lucide/svelte/icons/scroll-text';
  import GraduationCap from '@lucide/svelte/icons/graduation-cap';
  import Copy from '@lucide/svelte/icons/copy';
  import MapPin from '@lucide/svelte/icons/map-pin';
  import { fw } from '../../lib/i18n/forumb';
  import Check from '@lucide/svelte/icons/check';
  import X from '@lucide/svelte/icons/x';
  import Download from '@lucide/svelte/icons/download';
  import { api, ApiErr } from '../../lib/api';
  import { t } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/staff';
  import { data } from '../../lib/state/data.svelte';
  import { invalidateMc, loadMc, mcTeamAllowed } from '../../lib/state/mc.svelte';
  import { session, signIn } from '../../lib/state/session.svelte';
  import { count } from '../../lib/stats';
  import { sheets } from '../../lib/state/sheets';
  import { close, say, type Overlay } from '../../lib/state/ui.svelte';
  import { downloadFile, haptic, openLink } from '../../lib/tg';
  import { ago } from '../../lib/time';
  import type { McGraduate, McSync } from '../../lib/api/types';
  const RULES = 'https://docs.google.com/document/d/1sWBrtthgq6j8XrL3pEDFQkC7wtqCXjVr/edit';
  import Sheet from '../../ui/Sheet.svelte';
  import Button from '../../ui/Button.svelte';
  import Field from '../../ui/Field.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import Notice from '../../ui/Notice.svelte';
  import { copyText } from '../../ui/copy';

  const NICK = /^[A-Za-z0-9_]{3,16}$/;
  let { overlay, team = false }: { overlay: Overlay; team?: boolean } = $props();
  let nickname = $state(untrack(() => data.mc?.mine?.nickname ?? ''));
  let discord = $state(untrack(() => data.mc?.mine?.discord ?? ''));
  let editing = $state(false);
  let rules = $state(false), consent = $state(false), busy = $state(false), error = $state(''), taken = $state(false);
  let dirty = $state(false);
  const mine = $derived(data.mc?.mine);
  const student = $derived(session.me?.student);
  const needsSignIn = $derived(!team && !student);
  const form = $derived(!team && data.mc?.eligible && data.mc.open && (!mine || editing));
  const valid = $derived(NICK.test(nickname) && discord.trim().length > 0 && discord.trim().length <= 80 && rules && consent);
  // "the season · the deadline" in every language: one fact a line
  const facts = $derived(t('mc.dates').split(' · '));
  const holder = $derived(student ? `${student.firstName} ${student.lastName}` : '');
  const year = $derived(student?.course ? t('mc.year', { year: student.course }) : '');
  // the server's block, top-down: grass, the jagged edge, earth (a strong, b mid, c faint)
  const BLOCK = [...'aabaabaabcbccccc'];
  // the guest's first sight: the server's world in the same squares, a column a digit (its height of 5), then a square sun
  const LAND = [...'223344433221111122334332'].flatMap((col, x) => Array.from({ length: 5 }, (_, y) => {
    const depth = y - (5 - Number(col));
    return depth < 0 ? (x > 12 && x < 15 && y < 2 ? 'b' : '') : 'abc'[Math.min(depth, 2)];
  }));
  const id = $props.id();
  $effect(() => { if (!dirty && data.mc) { nickname = data.mc.mine?.nickname ?? ''; discord = data.mc.mine?.discord ?? ''; } });
  $effect(() => { untrack(() => { void loadMc(team); }); });
  let signInShown = false;
  $effect(() => {
    if (needsSignIn && !signInShown && !overlay.closing) { signInShown = true; count('mc.signin.show'); }
  });
  function enter() {
    count('mc.signin.tap'); haptic.tap(); close(overlay.id);
    signIn(() => { void sheets.mc(); }, 'mc');
  }

  function failed(e: unknown) {
    taken = e instanceof ApiErr && e.code === 'conflict';
    error = t(taken ? 'mc.taken' : e instanceof ApiErr && e.code === 'closed' ? 'mc.closed' : 'common.error');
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
  let grads = $state<McGraduate[] | null>(null), wrong = ''; // wrong: a refused nick, there to correct at the next try
  $effect(() => { if (team && mcTeamAllowed()) untrack(() => { api.mcGrads().then((x) => { grads ??= x; }, () => say(t('common.error'), 'warning_3d')); }); });
  async function addGrad() {
    if (busy) return;
    const nick = await sheets.askText({ title: sw('mc.gradAdd'), text: sw('mc.gradAsk'), ok: t('crew.add'), cancel: t('common.cancel'), placeholder: t('mc.nick'), max: 16, line: true, exact: true, value: wrong });
    if (nick === null) return;
    wrong = nick;
    if (!NICK.test(nick)) { haptic.error(); say(t('mc.nickHelp'), 'warning_3d'); return; }
    busy = true;
    try { grads = await api.mcGradAdd(nick); wrong = ''; haptic.ok(); }
    catch (e) {
      const had = e instanceof ApiErr && e.code === 'conflict';
      haptic.error(); say(t(had ? 'mc.taken' : 'common.error'), 'warning_3d');
      if (had) api.mcGrads().then((x) => { grads = x; }, () => {}); // perhaps my own first try, its answer lost on the way
    }
    finally { busy = false; }
  }
  async function removeGrad(g: McGraduate) {
    if (busy || !(await sheets.ask({ title: sw('mc.gradRemoveAsk', { nick: g.nickname }), ok: sw('mc.gradRemove'), cancel: t('common.cancel'), danger: true }))) return;
    const before = grads;
    busy = true; grads = grads?.filter((x) => x.id !== g.id) ?? null;
    try { grads = await api.mcGradRemove(g.id); }
    catch { grads = before; say(t('common.error'), 'warning_3d'); }
    finally { busy = false; }
  }
  async function exportCsv() {
    busy = true;
    try { const f = await api.mcCsv(); downloadFile(new URL(f.url, location.origin).href, f.name); }
    catch { say(t('common.error'), 'warning_3d'); }
    finally { busy = false; }
  }
</script>

<!-- a guest decides one thing (sign in): the sheet is as tall as its invitation, which carries the name itself -->
<Sheet {overlay} title="KBTU SMP" heading={needsSignIn ? undefined : 'KBTU SMP'} icon={Gamepad2} tall={!needsSignIn} footer={form ? action : undefined}>
  <div class="mc">
    {#if needsSignIn}
      <!-- the invitation, cut like the pass it becomes: the world and what it is, under the tear when -->
      <section class="pass">
        <div class="main">
          <span class="land" aria-hidden="true">{#each LAND as c, i (i)}<i class={c}></i>{/each}</span>
          <h2 class="nick">KBTU SMP</h2>
          <p class="what fs-row">{fw('forumb.mc.lead')}</p>
          <p class="about fs-body dim">{t('mc.about')}</p>
        </div>
        <div class="stub">
          <i class="perf" aria-hidden="true"></i>
          {@render dates()}
        </div>
      </section>
      <div class="go">
        <Button kind="primary" size="l" full onclick={enter}>{t('mc.signIn')}</Button>
        {#if data.mc && !data.mc.open}<Notice icon={Hourglass} text={t('mc.closed')} />{:else}<p class="fs-sub faint">{t('mc.signInHelp')}</p>{/if}
      </div>
    {:else}
    <header class="lead">
      {@render dates()}
      {#if !team}<p class="fs-body dim">{t('mc.about')}</p>{/if}
    </header>
    {/if}
    <!-- the server's place in the Forum: builds with their coordinates -->
    {#if !team && session.me?.forumMc}<Group><Row icon={MapPin} title={fw('forumb.mc.row')} accessory="chevron" onclick={() => sheets.smp()} /></Group>{/if}
    {#if team && mcTeamAllowed()}
      {#if sync}
        <!-- the organizer's game server pulls the whitelist with this token (tools/mc-sync in the repo) -->
        <Group caption={sw('mc.sync')} footnote={sync.token ? sw('mc.syncOnce') : undefined}>
          <Row title={sw(sync.since ? 'mc.syncOn' : 'mc.syncOff')} subtitle={sync.since && sync.fetchedAt ? ago(sync.fetchedAt) : undefined}>
            {#snippet lead()}<i class="dot" class:on={!!sync?.since}></i>{/snippet}
            {#snippet trailing()}<Button kind="gray" size="s" disabled={busy} onclick={rotate}>{sw(sync?.since ? 'mc.syncRotate' : 'mc.syncNew')}</Button>{/snippet}
          </Row>
          {#if sync.token}
            <div class="token">
              <output class="fs-sub selectable" aria-label={sw('mc.sync')}>{sync.token}</output>
              <IconButton icon={Copy} size="s" label={t('tgc.copy')} onclick={() => copyText(sync?.token ?? '', t('tgc.copied'))} />
            </div>
          {/if}
          {#if sync.since}<div class="cut"><Row tone="destructive" title={sw('mc.syncRevoke')} disabled={busy} onclick={revoke} /></div>{/if}
        </Group>
      {/if}
      {#if grads}
        <!-- graduates have no account to apply with: the team adds a nick and hands the code over itself -->
        <Group caption={sw('mc.grads')} note={grads.length ? String(grads.length) : undefined} footnote={grads.length ? sw('mc.gradNote') : undefined}>
          {#each grads as g (g.id)}
            <Row dense title={g.nickname} subtitle={[g.code, g.by ? sw('mc.gradBy', { name: g.by }).replaceAll(' ', '\u00a0') : ''].filter(Boolean).join(' · ')}>
              {#snippet trailing()}
                <IconButton icon={Copy} size="s" label={`${t('tgc.copy')}: ${g.nickname}`} onclick={() => copyText(g.code, t('tgc.copied'))} />
                <IconButton icon={X} size="s" label={`${sw('mc.gradRemove')}: ${g.nickname}`} disabled={busy} onclick={() => removeGrad(g)} />
              {/snippet}
            </Row>
          {/each}
          <Row tone="add" title={sw('mc.gradAdd')} disabled={busy} onclick={addGrad} />
        </Group>
      {/if}
      {#if data.mcApps}
        <Group caption={sw('mc.apps')} note={data.mcApps.length ? String(data.mcApps.length) : undefined}>
          {#snippet aside()}
            <span class="csv"><Button kind="gray" size="s" loading={busy} onclick={exportCsv}>{#snippet icon()}<Download size={16} strokeWidth={2} />{/snippet}{sw('mc.export')}</Button></span>
          {/snippet}
          {#each data.mcApps as person (person.nickname)}
            <Row dense title={person.nickname} subtitle={[person.name, person.year ? t('mc.year', { year: person.year }) : '', person.discord].filter(Boolean).join(' · ')} whole />
          {:else}
            <p class="none fs-body dim">{sw('mc.empty')}</p>
          {/each}
        </Group>
      {:else if !data.mcFailed}<Skeleton kind="rows" n={3} />{/if}
    {:else if needsSignIn}<!-- the invitation above is the whole of it -->
    {:else if !team && data.mc}
      {#if mine && !editing}
        <!-- the application as a pass: who plays under which names, and under the tear the code for the first login -->
        <section class="pass">
          <div class="main">
            <span class="block" aria-hidden="true">{#each BLOCK as c, i (i)}<i class={c}></i>{/each}</span>
            {#if holder}<p class="who fs-sub dim">{holder}{year ? ` · ${year}` : ''}</p>{/if}
            <p class="lbl">{t('mc.nick')}</p>
            <p class="nick selectable">{mine.nickname}</p>
            <p class="lbl">{t('mc.discord')}</p>
            <p class="disc fs-row selectable">{mine.discord}</p>
          </div>
          <div class="stub">
            <i class="perf" aria-hidden="true"></i>
            <p class="lbl">{t('mc.code')}</p>
            <div class="coderow">
              <output class="code selectable" aria-label={t('mc.code')}><span>{mine.code.slice(0, 5)}</span><span>{mine.code.slice(5)}</span></output>
              <IconButton icon={Copy} size="s" label={t('tgc.copy')} onclick={() => copyText(mine?.code ?? '', t('tgc.copied'))} />
            </div>
          </div>
        </section>
        <p class="help fs-sub faint">{t('mc.codeHelp')}</p>
      {/if}
      {#if !data.mc.eligible}<Notice text={t('mc.student')} />{/if}
      {#if !data.mc.open}<Notice icon={Hourglass} text={t('mc.closed')} />{/if}
      {#if form}
        <form onsubmit={(e) => { e.preventDefault(); void save(); }} oninput={() => { dirty = true; taken = false; error = ''; }}>
          <div class="nickf">
            <Field label={t('mc.nick')} bind:value={nickname} maxlength={16} autocomplete="off" enterkeyhint="next" error={taken ? error : undefined} />
            {#if !taken}<p class="hint fs-sub faint">{t('mc.nickHelp')}</p>{/if}
          </div>
          <Field label={t('mc.discord')} bind:value={discord} maxlength={80} autocomplete="off" enterkeyhint="done" />
          {#if holder}<Group><Row icon={GraduationCap} title={holder} subtitle={year || undefined} /></Group>{/if}
          <Group>
            <!-- the organizer's (óte entertainment) regulation, a public Google Doc -->
            <Row icon={ScrollText} title={t('mc.rules')} accessory="external" onclick={() => openLink(RULES, true)} />
            <label class="ck" for={`${id}-rules`}>
              <input id={`${id}-rules`} type="checkbox" bind:checked={rules} /><i class="tick" aria-hidden="true"><Check size={16} strokeWidth={3} /></i>
              <span class="fs-body">{t('mc.readRules')}</span>
            </label>
            <label class="ck" for={`${id}-consent`}>
              <input id={`${id}-consent`} type="checkbox" bind:checked={consent} /><i class="tick" aria-hidden="true"><Check size={16} strokeWidth={3} /></i>
              <span class="fs-sub dim">{t('mc.consent')}</span>
            </label>
          </Group>
        </form>
      {:else if mine}
        <div class="acts">
          {#if data.mc.open && data.mc.eligible}<Button kind="gray" full onclick={() => { editing = true; rules = false; consent = false; }}>{t('mc.edit')}</Button>{/if}
          <Button kind="plain" destructive disabled={busy} onclick={withdraw}>{t('mc.withdraw')}</Button>
        </div>
      {/if}
    {:else if !data.mcFailed}<Skeleton kind="rows" n={3} />{/if}
    {#if data.mcFailed}<Button kind="gray" onclick={() => loadMc(team)}>{t('common.retry')}</Button>{/if}
    {#if error && !taken}<p class="error fs-sub" role="alert">{error}</p>{/if}
  </div>
</Sheet>

{#snippet dates()}
  <ul class="facts fs-body">
    {#each facts as fact, i (fact)}
      {@const Mark = i ? Hourglass : CalendarDays}
      <li><Mark size={16} strokeWidth={2} aria-hidden="true" />{fact}</li>
    {/each}
  </ul>
{/snippet}

<!-- the form's one action floats over it (the sheet's footer); an edit can be left as it was -->
{#snippet action()}
  {#if mine}
    <div class="btns">
      <Button kind="gray" size="l" full disabled={busy} onclick={() => { editing = false; dirty = false; taken = false; error = ''; }}>{t('common.cancel')}</Button>
      <Button kind="primary" size="l" full loading={busy} disabled={!valid} onclick={save}>{t('common.save')}</Button>
    </div>
  {:else}
    <Button kind="primary" size="l" full loading={busy} disabled={!valid} onclick={save}>{t('mc.apply')}</Button>
  {/if}
{/snippet}

<style>
  .mc { display: flex; flex-direction: column; gap: var(--gap-group); }
  .lead, form { display: flex; flex-direction: column; gap: var(--s-4); }
  .facts { display: flex; flex-wrap: wrap; gap: var(--s-2) var(--s-4); margin: 0; padding: 0; list-style: none; }
  .facts li { display: flex; align-items: center; gap: var(--s-2); font-weight: 600; }
  .facts :global(svg) { flex: none; color: var(--text-3); }

  /* the pass: one card torn in two at the notches, the code on its stub. Each half is cut by its own mask */
  .pass { --notch: 10px; display: flex; flex-direction: column; }
  .main, .stub { position: relative; display: flex; flex-direction: column; padding: var(--s-5); background: var(--surface); }
  .main { border-radius: var(--r-l) var(--r-l) 0 0; padding-bottom: var(--s-6);
    -webkit-mask: radial-gradient(circle at 0 100%, transparent var(--notch), black calc(var(--notch) + 0.5px)) left / 51% 100% no-repeat,
      radial-gradient(circle at 100% 100%, transparent var(--notch), black calc(var(--notch) + 0.5px)) right / 51% 100% no-repeat;
    mask: radial-gradient(circle at 0 100%, transparent var(--notch), black calc(var(--notch) + 0.5px)) left / 51% 100% no-repeat,
      radial-gradient(circle at 100% 100%, transparent var(--notch), black calc(var(--notch) + 0.5px)) right / 51% 100% no-repeat; }
  .stub { border-radius: 0 0 var(--r-l) var(--r-l); padding-top: var(--s-6);
    -webkit-mask: radial-gradient(circle at 0 0, transparent var(--notch), black calc(var(--notch) + 0.5px)) left / 51% 100% no-repeat,
      radial-gradient(circle at 100% 0, transparent var(--notch), black calc(var(--notch) + 0.5px)) right / 51% 100% no-repeat;
    mask: radial-gradient(circle at 0 0, transparent var(--notch), black calc(var(--notch) + 0.5px)) left / 51% 100% no-repeat,
      radial-gradient(circle at 100% 0, transparent var(--notch), black calc(var(--notch) + 0.5px)) right / 51% 100% no-repeat; }
  .perf { position: absolute; top: -1px; left: calc(var(--notch) + var(--s-2)); right: calc(var(--notch) + var(--s-2)); border-top: 2px dashed var(--line-2); }
  .block { position: absolute; top: var(--s-5); right: var(--s-5); display: grid; grid-template-columns: repeat(4, 7px); gap: 2px; }
  .block i { width: 7px; height: 7px; background: var(--fill-2); }
  .block .a { background: var(--text); }
  .block .b { background: var(--text-3); }
  /* the land runs from edge to edge of the card; its squares keep their shape at any width */
  .land { display: grid; grid: repeat(5, auto) / auto-flow 1fr; gap: 2px; margin: 0 calc(-1 * var(--s-5)) var(--s-5); }
  .land i { aspect-ratio: 1; }
  .land .a { background: var(--text); }
  .land .b { background: var(--text-3); }
  .land .c { background: var(--fill-2); }
  .what { margin: calc(-1 * var(--s-2)) 0 var(--s-2); font-weight: 600; }
  .about { margin: 0; }
  .stub .facts { flex-direction: column; }
  .go { display: flex; flex-direction: column; gap: var(--s-3); }
  .go p { margin: 0 var(--s-4); text-align: center; text-wrap: balance; }
  .who { margin: 0 var(--s-10) var(--s-4) 0; }
  .lbl { margin: 0 0 var(--s-1); font: var(--type-cap); color: var(--text-3); }
  .nick { margin: 0 0 var(--s-4); font: var(--type-title); letter-spacing: var(--track-title); overflow-wrap: anywhere; }
  .disc { margin: 0; font-weight: 600; overflow-wrap: anywhere; }
  .coderow { display: flex; align-items: center; justify-content: space-between; gap: var(--s-3); }
  .code { display: flex; flex-wrap: wrap; gap: 0 var(--s-3); font: var(--type-title); letter-spacing: 0.08em; font-variant-numeric: tabular-nums; }
  .help { margin: calc(var(--s-3) - var(--gap-group)) var(--s-4) 0; }
  .acts { display: flex; flex-direction: column; align-items: center; gap: var(--s-2); }

  .nickf { display: flex; flex-direction: column; gap: 6px; }
  .hint { margin: 0; padding: 0 var(--s-4); }
  /* an agreement: the whole row is its checkbox (the input lies over it, unseen), a round tick at the start */
  .ck { position: relative; display: flex; align-items: flex-start; gap: var(--s-3); min-height: var(--row-h); padding: 13px var(--s-4); }
  .ck::before { content: ''; position: absolute; top: 0; left: calc(var(--s-4) + 24px + var(--s-3)); right: 0; height: 0.5px; background: var(--separator); }
  .ck input { position: absolute; inset: 0; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: pointer; }
  .tick { flex: none; display: grid; place-items: center; width: 24px; height: 24px; border-radius: var(--r-full); box-shadow: inset 0 0 0 1.5px var(--text-3);
    color: transparent; transition: background-color var(--t-fast); }
  .ck input:checked + .tick { background: var(--text); box-shadow: none; color: var(--bg); }
  .ck input:focus-visible + .tick { outline: 2px solid var(--text); outline-offset: 2px; }
  .ck span { align-self: center; min-width: 0; }

  /* the organizer's side */
  .dot { display: block; width: 8px; height: 8px; margin: 0 var(--s-2); border-radius: var(--r-full); background: var(--text-3); }
  .dot.on { background: var(--success); }
  .token { position: relative; display: flex; align-items: center; gap: var(--s-3); padding: var(--s-3) var(--s-4); }
  /* the token is no Row, so the lines round it are drawn here */
  .cut { position: relative; }
  .token::before, .cut::before { content: ''; position: absolute; top: 0; left: var(--s-4); right: 0; height: 0.5px; background: var(--separator); }
  .token output { flex: 1; min-width: 0; overflow-wrap: anywhere; color: var(--text-2); }
  .csv { align-self: center; margin-left: auto; }
  .none { margin: 0; padding: var(--s-4); }
  .error { margin: 0; text-align: center; color: var(--danger-text); }
</style>
