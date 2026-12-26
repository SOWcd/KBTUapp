<script lang="ts">
  // The event sheet's footer: an island over the content (the tab bar's glass), what to know before the tap, then the
  // one action, alone (Going / price / ticket / waitlist; yes or no to a meeting; the album after the event).
  import ExternalLink from '@lucide/svelte/icons/external-link';
  import Ticket from '@lucide/svelte/icons/ticket';
  import Check from '@lucide/svelte/icons/check';
  import UsersRound from '@lucide/svelte/icons/users-round';
  import Camera from '@lucide/svelte/icons/camera';
  import Images from '@lucide/svelte/icons/images';
  import Button from '../../../ui/Button.svelte';
  import type { EventCard, EventFull, Id } from '../../../lib/api';
  import { goingBusy } from '../../../lib/state/data.svelte';
  import { toggleGoing, declineInvite } from '../../../lib/state/going';
  import { session } from '../../../lib/state/session.svelte';
  import { inner } from '../../../lib/perms';
  import { t, money } from '../../../lib/i18n/index.svelte';
  import { relDay, time, nowTs } from '../../../lib/time';
  import { appStartParam } from '../../../lib/links';
  import { openLink } from '../../../lib/tg';
  import { sheets } from '../../../lib/state/sheets';

  type Props = { id: Id; e: EventCard; detail: EventFull | null; preview: boolean; crew: boolean; going: boolean; inLine: boolean; full: boolean;
    cancelled: boolean; started: boolean; over: boolean; shut: boolean; regShut: boolean; teamOnly: boolean; asked: boolean;
    adding: number; pick: () => void; all: () => void };
  let { id, e, detail, preview, crew, going, inLine, full, cancelled, started, over, shut, regShut, teamOnly, asked, adding, pick, all }: Props = $props();

  const st = $derived(e.my?.status);
  const signup = $derived(e.externalUrl ? appStartParam(e.externalUrl) : undefined);
  // ponytail: asking to come as a guest is off (owner, Nov 14, people lost at the Talent Show door): the club's own people
  // read a plain no; the ask flow (server seats.team_ask) stays for when it comes back, its button here in git history
  const noGuest = $derived(teamOnly && !cancelled && !over && !e.externalUrl);
  // still open and I'm not in: said right over the button (closed: the button itself says so)
  const regNote = $derived(!!e.regUntil && e.regUntil > nowTs() && !cancelled && !started && !e.externalUrl && !inLine && !e.santa); // a Santa game: its own row names the deadline
  // a 1st-year takes a paid event's free seat
  const freeMe = $derived(!!e.price && !!e.freeLeft && !!session.me?.student?.freeFirst);
  async function leaveWaitlist() {
    if (st !== 'waitlist' || goingBusy.has(id)) return;
    const yes = await sheets.ask({ title: t('event.leaveWaitlist'), ok: t('event.leaveWaitlist'), cancel: t('common.cancel'), danger: true });
    if (yes && st === 'waitlist' && !goingBusy.has(id)) toggleGoing(id);
  }
  // a club meeting: "can't" says why
  async function cantCome() {
    const why = await sheets.askText({ title: t('meet.whyTitle'), text: t('meet.whyText'), ok: t('meet.send'), cancel: t('common.cancel'),
      placeholder: t('meet.whyPh'), max: 140 });
    if (why) declineInvite(id, why);
  }
</script>

<div class="island glass glass-pill" inert={preview}>
{#if st === 'hold' && e.my?.holdUntil}<p class="tnote">{t('pay.until', { time: time(e.my.holdUntil) })}</p>
{:else if noGuest}<p class="tnote">{t('ta.cant')}</p>
{:else if regNote}<p class="tnote">{t('event.regUntil', { when: relDay(e.regUntil!) + ', ' + time(e.regUntil!) })}</p>{/if}<!-- the deadline where the decision is made -->
<div class="actions btns">
  {#if cancelled}
    <Button kind="neutral" size="l" full disabled>{t('event.cancelledLong')}</Button>
  {:else if asked}
    <!-- yes or no, changeable -->
    {@const leaders = e.visibility === 'leaders' && !crew}
    {#if st === 'cancelled'}
      <Button kind="neutral" size="l" full onclick={() => toggleGoing(id)}>{t(leaders ? 'lead.changed' : 'meet.changed')}</Button>
    {:else}
      <div class="ans btns"><Button kind="secondary" size="l" full onclick={() => (leaders ? declineInvite(id) : cantCome())}>{t('lead.no')}</Button>
        <Button kind="primary" size="l" full onclick={() => toggleGoing(id)}>{t('lead.yes')}</Button></div>
    {/if}
  {:else if over && detail?.canAddPhotos && !e.meeting}
    <Button kind="primary" size="l" full loading={adding > 0} onclick={pick}>{#snippet icon()}<Camera size={18} />{/snippet}{t('album.addMine')}</Button>
  {:else if over && detail?.photos.length && !e.meeting}
    <Button kind="secondary" size="l" full onclick={all}>{#snippet icon()}<Images size={18} />{/snippet}{t('album.see')}</Button>
  {:else if over}
    <Button kind="neutral" size="l" full disabled>{t('event.over')}</Button>
  {:else if signup}
    <Button kind="primary" size="l" full onclick={() => sheets.deepLink(signup)}>{t('event.register')}</Button>
  {:else if e.externalUrl}
    <Button kind="primary" size="l" full onclick={() => openLink(e.externalUrl!)}>{#snippet icon()}<ExternalLink size={18} />{/snippet}{t(e.externalUrl.startsWith('https://t.me/') ? 'event.externalTg' : 'event.external')}</Button>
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
  {:else if e.guestList && st !== 'hold'}
    <!-- tickets come from the organizers' imported list (server guests.py): no sign-up here, the ticket shows once matched -->
    <p class="tnote gl">{t('event.guestList')}</p>
  {:else if st === 'hold'}
    <!-- before "started": a seat held just before the start is still paid for until its time runs out -->
    <Button kind="primary" size="l" full onclick={() => sheets.pay(id)}>{t('event.pay', { price: money(e.price ?? 0) })}</Button>
  {:else if shut}
    <Button kind="neutral" size="l" full disabled>{t('event.started')}</Button>
  {:else if st === 'waitlist'}
    <div class="waitlist">
      <span class="tnote" role="status">{t('event.notifyOn')}</span>
      <Button kind="plain" full loading={goingBusy.has(id)} onclick={leaveWaitlist}>{t('event.leaveWaitlist')}</Button>
    </div>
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
  /* the one primary action, alone, in a glass island over the content. The main button is calm: white with ink words
     on the dark, ink with white words on the light (the accent's blue shouted over every poster) */
  .island { --cta: var(--ink); } /* its box is base.css's .island.glass */
  :global(:root[data-theme='light']) .island { --cta: var(--on-accent); }
  .island :global(.btn.k-primary:not(.red):not(.done):not(:disabled)) { --body: var(--text); color: var(--cta); --rim-lo: rgba(11, 20, 51, 0.2); }
  .waitlist { flex: 1; min-width: 0; display: flex; flex-direction: column; }
  .actions { display: flex; gap: 8px; align-items: center; }
  .tnote { margin: 6px var(--s-3) 8px; text-align: center; color: var(--text-2); font: 450 var(--fs-sub)/1.3 var(--font-text); }
  .gl { flex: 1; margin: 0; padding: var(--s-2) var(--s-4); text-wrap: pretty; }
  .ans { flex: 1; display: flex; gap: 8px; min-width: 0; }
  .ans > :global(*) { flex: 1 1 auto; min-width: 0; } /* side by side, each around its own words */
  @media (max-width: 350px) { .yes :global(svg) { display: none; } } /* the words stay on one line */
  .yes { flex: 1; display: flex; align-items: center; justify-content: center; gap: 6px; min-width: 0; min-height: var(--ctl-m); padding: 0 var(--s-5); white-space: nowrap; border-radius: var(--r-full);
    background: var(--success-soft); color: var(--success-text); font: 600 var(--fs-body)/1 var(--font-text); }
</style>
