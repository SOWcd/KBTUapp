<script lang="ts">
  import ExternalLink from '@lucide/svelte/icons/external-link';
  import Ticket from '@lucide/svelte/icons/ticket';
  import Check from '@lucide/svelte/icons/check';
  import UsersRound from '@lucide/svelte/icons/users-round';
  import Hourglass from '@lucide/svelte/icons/hourglass';
  import Camera from '@lucide/svelte/icons/camera';
  import Images from '@lucide/svelte/icons/images';
  import Button from '../../ui/Button.svelte';
  import { api, type EventCard, type EventFull, type Id } from '../../lib/api';
  import { say } from '../../lib/state/ui.svelte';
  import { eventById, declineInvite, goingBusy, toggleGoing } from '../../lib/state/data.svelte';
  import { session } from '../../lib/state/session.svelte';
  import { inner, onTeam } from '../../lib/perms';
  import { t, money } from '../../lib/i18n/index.svelte';
  import { relDay, time, nowTs } from '../../lib/time';
  import { haptic, openLink } from '../../lib/tg';
  import { sheets } from '../../lib/state/sheets';

  let { e, detail = $bindable(), id, preview, crew, going, full, cancelled, started, over, adding, pickPhotos, allPhotos }: {
    e: EventCard; detail: EventFull | null; id: Id; preview: boolean; crew: boolean; going: boolean; full: boolean;
    cancelled: boolean; started: boolean; over: boolean; adding: number; pickPhotos: () => void; allPhotos: () => void;
  } = $props();

  const st = $derived(e.my?.status);
  // the registration deadline closes "Going" for those not in yet; a 1st-year takes a paid event's free seat
  const regShut = $derived(!!e.regUntil && e.regUntil <= nowTs() && st !== 'going' && st !== 'hold' && st !== 'waitlist');
  // still open and I'm not in: said right over the button (closed: the button itself says so)
  const regNote = $derived(!!e.regUntil && e.regUntil > nowTs() && !cancelled && !started && !e.externalUrl && st !== 'going' && st !== 'hold' && st !== 'waitlist' && !e.santa); // a Santa game: its own row names the deadline
  const freeMe = $derived(!!e.price && !!e.freeLeft && !!session.me?.student?.freeFirst);
  const shut = $derived(started && !e.lateSignup); // late sign-up: "Going" stays until the end (over comes first)

  // the host club's own people come as guests by its President's or a Vice's yes (server seats.team_ask): ask, or
  // take the ask back while it waits; a yes turns this back into the usual Going
  const teamOnly = $derived(!preview && !going && st !== 'hold' && !e.guestHost && onTeam(e, session.me?.memberships));
  // ponytail: asking to come as a guest is off (owner, Nov 14, people lost at the Talent Show door): the club's own people
  // read a plain no; the ask flow (server seats.team_ask) stays for when it comes back
  const askable = false as boolean;
  const noGuest = $derived(teamOnly && !cancelled && !over && !e.externalUrl);
  function setAsk(a: EventCard['teamAsk']) { const card = eventById(id); if (card) card.teamAsk = a; if (detail) detail = { ...detail, teamAsk: a }; }
  async function teamAsk() {
    const was = e.teamAsk;
    haptic.tap(); setAsk('pending'); // at once; back if the server says no
    try { await api.teamAsk(id); haptic.ok(); say(t('ta.sent'), 'raising_hands_3d_default'); }
    catch { setAsk(was); haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
  async function teamUnask() {
    if (!(await sheets.ask({ title: t('ta.unaskAsk'), ok: t('ta.unask'), cancel: t('common.cancel') }))) return;
    setAsk(undefined);
    try { await api.teamUnask(id); haptic.soft(); }
    catch { setAsk('pending'); haptic.error(); say(t('common.error'), 'warning_3d'); }
  }

  async function cantCome() {
    const why = await sheets.askText({ title: t('meet.whyTitle'), text: t('meet.whyText'), ok: t('meet.send'), cancel: t('common.cancel'),
      placeholder: t('meet.whyPh'), max: 140 });
    if (why) declineInvite(id, why);
  }
</script>

<!-- an island over the content (the tab bar's glass): what to know before the tap, then the one action -->
<div class="island glass glass-pill" inert={preview}>
{#if noGuest}<p class="tnote">{t('ta.cant')}</p>
{:else if regNote}<p class="tnote">{t('event.regUntil', { when: relDay(e.regUntil!) + ', ' + time(e.regUntil!) })}</p>{/if}<!-- the deadline where the decision is made -->
{#if askable}<p class="tnote">{t(e.teamAsk === 'pending' ? 'ta.pendingNote' : 'ta.note')}</p>{/if}
<div class="actions btns">
  {#if cancelled}
    <Button kind="neutral" size="l" full disabled>{t('event.cancelledLong')}</Button>
  {:else if e.visibility === 'leaders' && !crew && !going && !started}
    {#if st === 'cancelled'}
      <Button kind="neutral" size="l" full onclick={() => toggleGoing(id)}>{t('lead.changed')}</Button>
    {:else}
      <div class="ans btns"><Button kind="secondary" size="l" full onclick={() => declineInvite(id)}>{t('lead.no')}</Button>
        <Button kind="primary" size="l" full onclick={() => toggleGoing(id)}>{t('lead.yes')}</Button></div>
    {/if}
  {:else if e.meeting && crew && !going && !started}
    {#if st === 'cancelled'}
      <Button kind="neutral" size="l" full onclick={() => toggleGoing(id)}>{t('meet.changed')}</Button>
    {:else}
      <div class="ans btns"><Button kind="secondary" size="l" full onclick={cantCome}>{t('lead.no')}</Button>
        <Button kind="primary" size="l" full onclick={() => toggleGoing(id)}>{t('lead.yes')}</Button></div>
    {/if}
  {:else if over && detail?.canAddPhotos && !e.meeting}
    <Button kind="primary" size="l" full loading={adding > 0} onclick={pickPhotos}>{#snippet icon()}<Camera size={18} />{/snippet}{t('album.addMine')}</Button>
  {:else if over && detail?.photos?.length && !e.meeting}
    <Button kind="secondary" size="l" full onclick={allPhotos}>{#snippet icon()}<Images size={18} />{/snippet}{t('album.see')}</Button>
  {:else if over}
    <Button kind="neutral" size="l" full disabled>{t('event.over')}</Button>
  {:else if e.externalUrl}
    <Button kind="primary" size="l" full onclick={() => openLink(e.externalUrl!)}>{#snippet icon()}<ExternalLink size={18} />{/snippet}{t(e.externalUrl.startsWith('https://t.me/') ? 'event.externalTg' : 'event.external')}</Button>
  {:else if teamOnly && askable && e.teamAsk === 'pending'}
    <Button kind="neutral" size="l" full onclick={teamUnask}>{#snippet icon()}<Hourglass size={18} />{/snippet}{t('ta.pending')}</Button>
  {:else if teamOnly && askable}
    <Button kind="secondary" size="l" full onclick={teamAsk}>{t('ta.ask')}</Button>
  {:else if teamOnly}
    <Button kind="neutral" size="l" full disabled>{#snippet icon()}<UsersRound size={18} />{/snippet}{t('event.team')}</Button>
  {:else if going && inner(e)}
    <!-- a club's own event: no ticket, just the answer, changeable until it starts -->
    <div class="ans btns">
      {#if !started}<Button kind="secondary" size="l" full onclick={() => (e.meeting ? cantCome() : e.visibility === 'leaders' ? declineInvite(id) : toggleGoing(id))}>{t(e.santa ? 'santa.out' : 'lead.no')}</Button>{/if}
      <span class="yes"><Check size={18} strokeWidth={2.6} />{t(e.santa ? 'santa.in' : 'event.youGo')}</span>
    </div>
  {:else if going}
    <Button kind="primary" size="l" full onclick={() => sheets.ticket(id)}>{#snippet icon()}<Ticket size={18} />{/snippet}{t('event.ticket')}</Button>
  {:else if e.guestList}
    <!-- tickets come from the organizers' imported list (server guests.py): no sign-up here, the ticket shows once matched -->
    <p class="tnote gl">{t('event.guestList')}</p>
  {:else if shut}
    <Button kind="neutral" size="l" full disabled>{t('event.started')}</Button>
  {:else if st === 'hold'}
    <Button kind="primary" size="l" full onclick={() => sheets.pay(id)}>{t('event.pay', { price: money(e.price ?? 0) })}</Button>
  {:else if st === 'waitlist'}
    <Button kind="neutral" size="l" full loading={goingBusy.has(id)} onclick={() => toggleGoing(id)}>{t('event.notifyOn')}</Button>
  {:else if regShut}
    <Button kind="neutral" size="l" full disabled>{t('event.regClosed')}</Button>
  {:else if full}
    <Button kind="secondary" size="l" full loading={goingBusy.has(id)} onclick={() => toggleGoing(id)}>{t('event.notify')}</Button>
  {:else}
    <Button kind="primary" size="l" full loading={goingBusy.has(id)} onclick={() => toggleGoing(id, () => sheets.pay(id))}>{e.price ? freeMe ? t('event.goFree') : t('event.goPrice', { price: money(e.price) }) : t(e.santa ? 'santa.join' : 'event.go')}</Button>
  {/if}
</div>
</div>

<style>
  /* the footer: the one primary action, alone, in a glass island over the content. The main button is calm: white with
     ink words on the dark, ink with white words on the light (the accent's blue shouted over every poster) */
  .island { --cta: var(--ink); display: flex; flex-direction: column; padding: 5px; border-radius: var(--r-xl); }
  :global(:root[data-theme='light']) .island { --cta: var(--on-accent); }
  .island :global(.btn.k-primary:not(.red):not(.done):not(:disabled)) { --body: var(--text); color: var(--cta); --rim-lo: rgba(11, 20, 51, 0.2); }
  .actions { display: flex; gap: 8px; align-items: center; }
  .tnote { margin: 6px var(--s-3) 8px; text-align: center; color: var(--text-2); font: 450 var(--fs-sub)/1.3 var(--font-text); }
  .gl { flex: 1; margin: 0; padding: var(--s-2) var(--s-4); text-wrap: pretty; }
  .ans { flex: 1; display: flex; gap: 8px; min-width: 0; }
  .ans > :global(*) { flex: 1 1 0; min-width: 0; } /* two halves, whatever each says */
  @media (max-width: 350px) { .yes :global(svg) { display: none; } } /* the words stay on one line */
  .yes { flex: 1; display: flex; align-items: center; justify-content: center; gap: 6px; min-width: 0; white-space: nowrap; border-radius: var(--r-full);
    background: var(--success-soft); color: var(--success-text); font: 600 var(--fs-body)/1 var(--font-text); }
</style>
