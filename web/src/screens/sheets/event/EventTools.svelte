<script lang="ts">
  // The event's own people: everything they do with it in one group of plain rows, under its own heading. The door
  // (Member+), attendees, more seats, an update, edit (Head+); a co-host's event team; a door helper; "My link".
  import UserCheck from '@lucide/svelte/icons/user-check';
  import ScanLine from '@lucide/svelte/icons/scan-line';
  import QrCode from '@lucide/svelte/icons/qr-code';
  import UsersRound from '@lucide/svelte/icons/users-round';
  import Pencil from '@lucide/svelte/icons/pencil';
  import Plus from '@lucide/svelte/icons/plus';
  import Link from '@lucide/svelte/icons/link';
  import Megaphone from '@lucide/svelte/icons/megaphone';
  import Group from '../../../ui/Group.svelte';
  import Row from '../../../ui/Row.svelte';
  import Field from '../../../ui/Field.svelte';
  import Button from '../../../ui/Button.svelte';
  import { api, ApiErr, type DoorAudience, type EventCard, type EventFull, type Id, type Membership } from '../../../lib/api';
  import { say } from '../../../lib/state/ui.svelte';
  import { studioChanged } from '../../../lib/state/data.svelte';
  import { session } from '../../../lib/state/session.svelte';
  import { may, inner, RANK } from '../../../lib/perms';
  import { t } from '../../../lib/i18n/index.svelte';
  import { haptic } from '../../../lib/tg';
  import { sheets, registration } from '../../../lib/state/sheets';
  import { nameOf } from '../../../lib/short';

  type Props = { id: Id; e: EventCard; detail: EventFull | null; preview: boolean; mem: Membership | null; coMem: Membership | null; crew: boolean; head: boolean;
    over: boolean; started: boolean; cancelled: boolean; share: (mine: boolean) => void; reload: () => void;
    onchange: (d: EventFull) => void; put: (p: Partial<EventFull>) => void; patch: (p: Partial<EventCard>) => void; oops: () => void };
  let { id, e, detail, preview, mem, coMem, crew, head, over, started, cancelled, share, reload, onchange, put, patch, oops }: Props = $props();

  const register = (runs: boolean) => registration(e, runs, session.me?.vol?.org);
  // whom the door records (server checkin.set_audience), right under the Mark row where the organizer lands
  const AUD = { both: 'mk.aBoth', guests: 'mk.aGuests', team: 'mk.aTeam' } as const;
  async function setAud(a: DoorAudience) {
    if (!detail) return;
    const was = detail.audience;
    put({ audience: a }); haptic.tap();
    try { await api.setAudience(id, a); } catch { put({ audience: was }); oops(); }
  }
  // a co-hosted event's other club (server cohosts.py): its event team works the door and reads the list; its Vice+
  // may leave. Editing, price and seats stay the host's
  const coCrew = $derived(!preview && e.status === 'published' && !crew && may(coMem, 'events'));
  const coLead = $derived(!preview && !!coMem && RANK[coMem.role] >= RANK.vice);
  async function leaveCohost() {
    if (!e.coHost || !(await sheets.ask({ title: t('co.leaveAsk', { club: nameOf(e.org) }), text: t('co.leaveText'), ok: t('co.leave'), cancel: t('common.cancel'), danger: true }))) return;
    const was = e.coHost;
    patch({ coHost: null }); // at once; back if the server says no
    try { await api.cohostEnd(id); haptic.soft(); studioChanged(); }
    catch { patch({ coHost: was }); oops(); }
  }
  // "+N seats": when it's full, the club's Head+ add seats right here; the waitlist moves in
  let adding = $state(false);
  async function addSeats(n: number) {
    adding = true;
    try { onchange(await api.addSeats(id, n)); studioChanged(); haptic.ok(); say(t('seats.added', { n }), 'raising_hands_3d_default'); }
    catch { oops(); }
    finally { adding = false; }
  }
  // the organizer's update: Head+ write here, it shows under the title
  let writing = $state(false), draft = $state(''), sending = $state(false);
  async function sendUpdate() {
    sending = true;
    try {
      put({ updates: await api.postUpdate(id, draft.trim()) });
      draft = ''; writing = false;
      haptic.ok(); say(t('upd.sent'), 'party_popper_3d');
    } catch (err) { haptic.error(); say(err instanceof ApiErr && err.code === 'rate_limited' ? t('upd.tooMany') : t('common.error'), 'warning_3d'); }
    finally { sending = false; }
  }
  // mine: "My link", the same card as Share (every student's card carries their share code, server seats.ev_ref), so who signs up by it counts for me (EventManage's "Who brought")
  const myLink = $derived(!!mem && e.status === 'published' && !started && !e.guestHost && !e.externalUrl && !inner(e) && !preview);
  // a door helper (server crew.py): someone a running club's President or Vice asked to help at this event's door
  const helper = $derived(!preview && !crew && !coCrew && e.status === 'published' ? detail?.myCrew ?? null : null);
  const crewLead = $derived(!preview && detail?.crew != null && e.status === 'published' && !over && !e.guestHost && !inner(e));
  // the team's tools group has a row to show (a guest host's event leaves a Member nothing)
  const tooled = $derived((crew && (!e.guestHost || head)) || myLink || coCrew || coLead || !!helper);
</script>

{#if tooled || (head && crew)}
  <Group caption={t('event.tools')}>
    <!-- the roll call: always, whatever the event's day or status (server roll.py); the door's scanner under it -->
    {#if head}<Row icon={QrCode} title={t('mk.title')} accessory="chevron" onclick={() => sheets.roll({ event: id })} />{/if}
    {#if crew}
      {#if e.guestHost}{:else if inner(e)}<Row icon={UserCheck} title={t('studio.marks')} accessory="chevron" onclick={() => sheets.scanner(id, true)} />
      <!-- the registration mode: the scanner and the event's QR on this phone, one switch apart -->
      {:else}<Row icon={ScanLine} title={t(head ? 'studio.scanner' : 'mk.title')} accessory="chevron" onclick={() => register(head)} />
        {#if head && detail && !over && !e.guestHost}<Row icon={UserCheck} title={t('mk.audience')} value={t(AUD[detail.audience ?? 'both'])}
          menu={(['both', 'guests', 'team'] as const).map((a) => ({ label: t(AUD[a]), checked: a === (detail?.audience ?? 'both'), onselect: () => void setAud(a) }))} />{/if}
      {/if}
      {#if head}
        {#if !e.guestHost}<Row icon={UsersRound} title={t('studio.attendees')} accessory="chevron" onclick={() => sheets.attendees(id)} />{/if}
        {#if e.teamMax}<Row icon={UsersRound} title={t('tm.board')} value={detail?.teams?.count ? String(detail.teams.count) : undefined} accessory="chevron" onclick={() => sheets.teams(id)} />{/if}
        <!-- full before it starts: more seats right here, the waitlist moves in -->
        {#if e.seats && !cancelled && !started && e.taken >= e.seats}<Row icon={Plus} title={t('seats.addRow')} disabled={adding}
          menu={[5, 10, 20].map((n) => ({ label: `+${n}`, onselect: () => void addSeats(n) }))} />{/if}
        <Row icon={Megaphone} title={t('upd.write')} accessory="disclosure" open={writing} onclick={() => (writing = !writing)} />
        <Row icon={Pencil} title={t('studio.edit')} accessory="chevron" onclick={() => sheets.editor(e.org.id, id)} />
      {/if}
    {/if}
    {#if coCrew}
      <Row icon={ScanLine} title={t('mk.title')} accessory="chevron" onclick={() => register(true)} />
      <Row icon={UsersRound} title={t('studio.attendees')} accessory="chevron" onclick={() => sheets.attendees(id)} />
    {/if}
    <!-- a door helper: the same Mark screen as the club's own (QR, scanner; a «door» helper the lists too) -->
    {#if helper}<Row icon={ScanLine} title={t('mk.title')} accessory="chevron" onclick={() => (helper === 'scan' ? sheets.scannerOnly(id) : sheets.scanner(id, false, true))} />{/if}
    {#if coLead && crewLead}<Row icon={UsersRound} title={t('crew.title')} count={detail?.crew?.length ?? 0} accessory="chevron" onclick={() => sheets.crew(id, () => void reload())} />{/if}
    {#if myLink}<Row icon={Link} title={t('event.myLink')} onclick={() => share(true)} />{/if}
    {#if coLead}<Row tone="destructive" title={t('co.leave')} onclick={leaveCohost} />{/if}
  </Group>
  {#if head && crew && writing}
    <div class="ups">
      <Field label={t('upd.write')} bind:value={draft} multiline rows={2} maxlength={300} placeholder={t('upd.placeholder')} />
      <div class="up-acts"><span class="fs-sub faint">{t('upd.note')}</span>
        <Button kind="primary" size="s" loading={sending} disabled={draft.trim().length < 2} onclick={sendUpdate}>{t('upd.send')}</Button></div>
    </div>
  {/if}
{/if}

<style>
  .ups { display: flex; flex-direction: column; gap: var(--s-2); }
  .up-acts { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding-left: var(--s-4); }
</style>
