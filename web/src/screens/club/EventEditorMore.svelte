<script lang="ts">
  // The event editor's "More" (EventEditor pushes it, and each of its rows pushes its own page): the questions at
  // sign-up, teams, volunteers, the videos and the rules' PDF, the co-host, the partner, the memo to DMP.
  import X from '@lucide/svelte/icons/x';
  import Gift from '@lucide/svelte/icons/gift';
  import Clapperboard from '@lucide/svelte/icons/clapperboard';
  import Phone from '@lucide/svelte/icons/phone';
  import ListChecks from '@lucide/svelte/icons/list-checks';
  import HandHeart from '@lucide/svelte/icons/hand-heart';
  import Handshake from '@lucide/svelte/icons/handshake';
  import Blend from '@lucide/svelte/icons/blend';
  import Mail from '@lucide/svelte/icons/mail';
  import Plus from '@lucide/svelte/icons/plus';
  import UsersRound from '@lucide/svelte/icons/users-round';
  import FileText from '@lucide/svelte/icons/file-text';
  import Segmented from '../../ui/Segmented.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Field from '../../ui/Field.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import Button from '../../ui/Button.svelte';
  import OrgLogo from '../../ui/OrgLogo.svelte';
  import SearchField from '../../ui/SearchField.svelte';
  import { nameOf } from '../../lib/short';
  import { session } from '../../lib/state/session.svelte';
  import { t, tn } from '../../lib/i18n/index.svelte';
  import { cw } from '../../lib/i18n/club';
  import { sw } from '../../lib/i18n/staff';
  import { teamSize } from '../../lib/teams';
  import { SANTA_ON } from '../../lib/santa';
  import { dropCo, dropDoc, pickCo, pickDoc } from './editorActions';
  import type { Editor } from './editorState.svelte';

  let { ed, page }: { ed: Editor; page: 'more' | 'form' | 'vol' | 'teams' | 'partner' | 'cohost' } = $props();
  const f = $derived(ed.f);
  const err = $derived(ed.err);
  const tried = $derived(ed.tried);
  let docPick = $state<HTMLInputElement>();
</script>

{#if page === 'more'}
  <!-- the rare things, each a row with its own page -->
  {#if ed.tickets || ed.teamsOk || f.teams}
    <Group caption={t('ex.tickets')}>
      {#if ed.tickets}<Row icon={ListChecks} title={sw('ed.form')} value={tried && err.form ? '' : ed.askVal} invalid={tried && !!err.form} accessory="chevron" onclick={() => ed.open('form')} />{/if}
      {#if ed.teamsOk || f.teams}<Row icon={UsersRound} title={sw('ed.teams')} value={tried && (err.teams || err.teamCap) ? '' : f.teams && ed.teamsOk ? `${teamSize(+f.teamMin, +f.teamMax)}${+f.teamCap > 0 ? ' · ' + sw('ed.teamCapN', { n: +f.teamCap }) : ''}` : t('ex.no')} invalid={tried && !!(err.teams || err.teamCap)} accessory="chevron" onclick={() => ed.open('teams')} />{/if}
      {#if ed.tickets && !ed.plain}<Row icon={HandHeart} title={sw('ed.vol')} value={f.vol ? f.volN : t('ex.no')} accessory="chevron" onclick={() => ed.open('vol')} />{/if}
    </Group>
  {/if}
  <input hidden type="file" accept="application/pdf" bind:this={docPick} onchange={(ev) => pickDoc(ed, ev)} /><!-- outside: Rows' lines need them adjacent -->
  <Group>
    {#if !ed.plain}<Row icon={Clapperboard} title={sw('ed.video')} value={ed.vidN ? String(ed.vidN) : t('ex.no')} accessory="chevron" onclick={() => ed.open('video')} />{/if}
    {#if ed.saved && !ed.plain && !ed.member}
      {#if ed.saved.doc && !ed.docUp}<Row icon={FileText} title={ed.saved.doc.title ?? t('event.doc')} value={tn('ed.docPages', ed.saved.doc.pages.length)}
        menu={[{ label: sw('ed.docReplace'), onselect: () => docPick?.click() }, { label: sw('ed.photoRemove'), destructive: true, onselect: () => dropDoc(ed) }]} />
      {:else if ed.docUp}<Row icon={FileText} title={ed.docName} value={sw('ed.docUp')} />
      {:else}<Row icon={FileText} title={sw('ed.docAdd')} accessory="chevron" onclick={() => docPick?.click()} />{/if}
    {/if}
    {#if ed.coOk}<Row icon={Blend} title={t('co.invite')} value={ed.coVal} accessory="chevron" onclick={() => ed.open('cohost')} />{/if}
    {#if ed.canPartner && !ed.isMeeting && (ed.saved?.guestHost || ed.kri.known.partner)}<Row icon={Handshake} title={sw('ed.partner')} value={tried && (err.host || err.link) ? '' : f.partner ? f.host.trim() || t('ed.need') : t('ex.no')}
      invalid={tried && !!(err.host || err.link)} accessory="chevron" onclick={() => ed.open('partner')} />{/if}
    {#if ed.full && !ed.member && !f.placeUrl && !f.leaders && (!ed.asStaff || ed.lent)}<Row icon={Mail} title={t('studio.memoShort')} value={ed.memoN ? String(ed.memoN) : t('ex.no')} accessory="chevron" onclick={() => ed.open('memo')} />{/if}
  </Group>

{:else if page === 'form'}
  <!-- what a participant is asked, in one place: the phone first, a ready-made one; then the event's
       own questions (Oct 30): up to five, text or a choice; with the forum's policy section -->
  <Group footnote={sw('ed.formPhoneHint')}><Row icon={Phone} title={sw('ed.formPhone')} accessory="switch" checked={f.needsPhone} onchange={(v) => (f.needsPhone = v)} /></Group>
  <!-- Secret Santa (server santa.py): sign-up asks a wishlist, the draw is in the event's management; fixed once drawn.
       Out of season (owner, Dec 30) only an event that already has it shows it -->
  {#if !f.partner && (SANTA_ON || ed.saved?.santa)}<Group footnote={t('santa.edHint')}><Row icon={Gift} title={t('santa.title')} accessory="switch" checked={f.santa} disabled={!!ed.saved?.santa?.drawn} onchange={(v) => (f.santa = v)} /></Group>{/if}
  {#if session.board}
  {#if ed.formFrom?.undo}<p class="hint">{sw('ed.formTaken')}</p>
    <span class="lone"><Button kind="gray" size="s" onclick={ed.formFrom.undo}>{sw('ed.formBack')}</Button></span>
  {:else if ed.formWhy}<p class="hint">{ed.formWhy}</p>{/if}
  {#each ed.f.form as q, i (i)}
    <div class="qc">
      <div class="qrow"><Field label={cw('cast.qText')} bind:value={q.label} maxlength={80} placeholder={sw('ed.formQ')} />
        <IconButton icon={X} kind="plain" size="s" label={sw('ed.photoRemove')} onclick={() => (f.form = f.form.filter((_, k) => k !== i))} /></div>
      <Segmented items={[{ value: 'text', label: sw('ed.formText') }, { value: 'choice', label: sw('ed.formChoice') }]} bind:value={q.kind} label={cw('cast.qText')} />
      {#if q.kind === 'choice'}<Field label={sw('ed.formOptsL')} bind:value={q.opts} maxlength={300} placeholder={sw('ed.formOpts')} />{/if}
      <Group><Row title={sw('ed.formReq')} accessory="switch" checked={q.required} onchange={(v) => (q.required = v)} /></Group>
    </div>
  {/each}
  {#if tried && err.form}<p class="err">{err.form}</p>{/if}
  {#if f.form.length < 5}<span class="lone"><Button kind="tinted" size="s" onclick={() => (f.form = [...f.form, { label: '', kind: 'text', opts: '', required: false }])}>
    {#snippet icon()}<Plus size={16} />{/snippet}{sw('ed.formAdd')}</Button></span>{/if}
  <p class="hint">{sw('ed.formHint')}</p>
  {/if}

{:else if page === 'vol'}
  <!-- volunteers: students apply, the organizers say yes or no in the event's management -->
  <Group footnote={sw('ed.volHint')}><Row title={sw('ed.vol')} accessory="switch" checked={f.vol} onchange={(v) => (f.vol = v)} /></Group>
  {#if f.vol}
    <Field label={sw('ed.volN')} bind:value={ed.f.volN} type="number" inputmode="numeric" />
    <Group><Row title={sw('ed.volSenior')} accessory="switch" checked={f.volSenior} onchange={(v) => (f.volSenior = v)} /></Group>
  {/if}

{:else if page === 'teams'}
  <!-- team events: captains make teams and invite by link, the organizers form the rest (Teams in the event's screen) -->
  <Group footnote={!ed.teamsOk ? sw('ed.teamsFree') : f.paid ? sw('ed.teamsPaid') : sw('ed.teamsHint')}><Row title={sw('ed.teamsOn')} accessory="switch" checked={f.teams && ed.teamsOk} disabled={!ed.teamsOk} onchange={(v) => (f.teams = v)} /></Group>
  {#if f.teams && ed.teamsOk}
    <div class="two">
      <Field label={sw('ed.teamMin')} bind:value={ed.f.teamMin} type="number" inputmode="numeric" />
      <Field label={sw('ed.teamMax')} bind:value={ed.f.teamMax} type="number" inputmode="numeric" />
    </div>
    {#if err.teams}<p class="err">{err.teams}</p>{/if}
    <Field label={sw('ed.teamCap')} bind:value={ed.f.teamCap} type="number" inputmode="numeric" placeholder={t('ex.unlimited')}
      error={err.teamCap || undefined} />
    {#if ed.capSeats}<p class="t-foot capn">{sw('ed.teamCapSeats', { n: ed.capSeats })}</p>{/if}
  {/if}

{:else if page === 'partner'}
  <Group footnote={sw('ed.partnerHint')}><Row title={sw('ed.partner')} accessory="switch" checked={f.partner} onchange={(v) => (f.partner = v)} /></Group>
  {#if f.partner}
    <Field label={sw('ed.partnerHost')} bind:value={ed.f.host} maxlength={60} placeholder={sw('ed.partnerHostPh')} error={tried && err.host ? err.host : undefined} />
    <Field label={sw('ed.partnerLink')} bind:value={ed.f.link} type="url" inputmode="url" maxlength={500} placeholder="https://" error={tried && err.link ? err.link : undefined} />
  {/if}

{:else if page === 'cohost'}
  {@const co = ed.co}
  {#if co && co.status !== 'declined'}
    <Group footnote={t('co.hint')}>
      <Row title={nameOf(co.org)} subtitle={t(co.status === 'accepted' ? 'co.accepted' : co.status === 'pending' ? 'co.pending' : 'co.afterSave')}>
        {#snippet lead()}<OrgLogo org={co.org} size={30} />{/snippet}
        {#snippet trailing()}<IconButton icon={X} kind="gray" size="s" label={t('co.remove')} onclick={() => dropCo(ed)} />{/snippet}
      </Row>
    </Group>
  {:else}
    {#if co}<p class="hint">{t('co.declined', { club: nameOf(co.org) })}</p>{/if}
    <SearchField bind:value={ed.coQ} placeholder={t('co.search')} />
    <Group footnote={t('co.hint')}>
      {#each ed.coFound as o (o.id)}
        <Row dense title={nameOf(o)} onclick={() => pickCo(ed, o)}>{#snippet lead()}<OrgLogo org={o} size={30} />{/snippet}</Row>
      {:else}<Row dense title={t('co.none')} />{/each}
    </Group>
  {/if}
{/if}

<style>
  .err { margin: calc(var(--s-2) * -1) var(--s-4) 0; font: 450 var(--fs-sub)/1.3 var(--font-text); color: var(--danger-text); }
  .capn { margin: calc(var(--s-2) * -1) var(--s-4) 0; }
  .hint { margin: 0 var(--s-4); font: 450 var(--fs-sub)/1.4 var(--font-text); font-style: normal; color: var(--text-3); }
  .lone { align-self: flex-start; }
  .two { display: grid; grid-template-columns: 1fr 1fr; gap: var(--s-2); }

  /* the questions at sign-up, one block each */
  .qc { display: flex; flex-direction: column; gap: var(--s-2); padding-bottom: var(--s-3); border-bottom: 0.5px solid var(--separator); }
  .qrow { display: flex; align-items: flex-end; gap: var(--s-1); }
  .qrow > :global(:first-child) { flex: 1; min-width: 0; }
  .qrow > :global(:last-child) { margin-bottom: 7px; }
</style>
