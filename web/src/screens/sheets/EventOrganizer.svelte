<script lang="ts">
  // The organizing team's tools on the event sheet, one group: the door (Member+), attendees, edit (Head+), a co-host's
  // door and leave, a door helper's Mark row. The update composer is the sheet's own (a snippet), shown under the group.
  import UserCheck from '@lucide/svelte/icons/user-check';
  import ScanLine from '@lucide/svelte/icons/scan-line';
  import QrCode from '@lucide/svelte/icons/qr-code';
  import MonitorUp from '@lucide/svelte/icons/monitor-up';
  import UsersRound from '@lucide/svelte/icons/users-round';
  import Pencil from '@lucide/svelte/icons/pencil';
  import Link from '@lucide/svelte/icons/link';
  import Plus from '@lucide/svelte/icons/plus';
  import Megaphone from '@lucide/svelte/icons/megaphone';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import type { Snippet } from 'svelte';
  import { api, type DoorAudience, type EventCard, type EventFull, type Id, type Membership } from '../../lib/api';
  import { t } from '../../lib/i18n/index.svelte';
  import { may, inner, RANK } from '../../lib/perms';
  import { say } from '../../lib/state/ui.svelte';
  import { eventById, studioChanged } from '../../lib/state/data.svelte';
  import { session } from '../../lib/state/session.svelte';
  import { sheets, registration } from '../../lib/state/sheets';
  import { nameOf } from '../../lib/short';
  import { nowTs } from '../../lib/time';
  import { haptic, shareCard } from '../../lib/tg';
  import { count } from '../../lib/stats';

  let { id, e, detail = $bindable(), preview, mem, coMem, head, crew, cancelled, started, over, writing, toggleWriting, composer }: {
    id: Id; e: EventCard; detail: EventFull | null; preview: boolean; mem: Membership | null; coMem: Membership | null;
    head: boolean; crew: boolean; cancelled: boolean; started: boolean; over: boolean;
    writing: boolean; toggleWriting: () => void; composer: Snippet;
  } = $props();

  const doorOver = $derived((e.endsAt ?? e.startsAt + 6 * 3600) <= nowTs()); // the server's door (DOOR_LATE without an end)
  const register = (runs: boolean) => registration(e, runs, session.me?.vol?.org);

  // whom the door records (server checkin.set_audience), right under the Mark row where the organizer lands
  const AUD = { both: 'mk.aBoth', guests: 'mk.aGuests', team: 'mk.aTeam' } as const;
  async function setAud(a: DoorAudience) {
    if (!detail) return;
    const was = detail.audience;
    detail.audience = a; haptic.tap();
    try { await api.setAudience(id, a); } catch { detail.audience = was; haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
  // a co-hosted event's other club (server cohosts.py): its event team works the door and reads the list; its Vice+
  // may leave. Editing, price and seats stay the host's
  const coCrew = $derived(!preview && e.status === 'published' && !crew && may(coMem, 'events'));
  const coLead = $derived(!preview && !!coMem && RANK[coMem.role] >= RANK.vice);

  async function leaveCohost() {
    if (!e.coHost || !(await sheets.ask({ title: t('co.leaveAsk', { club: nameOf(e.org) }), text: t('co.leaveText'), ok: t('co.leave'), cancel: t('common.cancel'), danger: true }))) return;
    const was = e.coHost, card = eventById(id);
    if (card) card.coHost = null; // at once; back if the server says no
    if (detail) detail = { ...detail, coHost: null };
    try { await api.cohostEnd(id); haptic.soft(); studioChanged(); }
    catch { if (card) card.coHost = was; if (detail) detail = { ...detail, coHost: was }; haptic.error(); say(t('common.error'), 'warning_3d'); }
  }

  // ---- "+N seats": when it's full, the club's Head+ add seats right here; the waitlist moves in ----
  let addingSeats = $state(false);
  async function addSeats(n: number) {
    addingSeats = true;
    try { detail = await api.addSeats(id, n); studioChanged(); haptic.ok(); say(t('seats.added', { n }), 'raising_hands_3d_default'); }
    catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
    finally { addingSeats = false; }
  }

  // "My link": the same card with my badge code in its button, so who signs up by it counts for me (EventManage's "Who brought")
  const myLink = $derived(!!mem && e.status === 'published' && !started && !e.guestHost && !e.externalUrl && !inner(e) && !preview);
  // the team's tools group has a row to show (a guest host's event leaves a Member nothing)
  // a door helper (server crew.py): someone a running club's President or Vice asked to help at this event's door
  const helper = $derived(!preview && !crew && !coCrew && e.status === 'published' ? detail?.myCrew ?? null : null);
  const crewLead = $derived(!preview && detail?.crew != null && e.status === 'published' && !over && !e.guestHost && !inner(e));
  const tooled = $derived((crew && (!e.guestHost || head)) || myLink || coCrew || coLead || !!helper);
  function shareMine() {
    haptic.tap(); count('do.share');
    shareCard({ kind: 'ev', id: String(id), mine: '1' })
      .then((sent) => { if (sent) say(t('event.myLinkSent'), 'party_popper_3d'); })
      .catch(() => { haptic.error(); say(t('common.error'), 'warning_3d'); });
  }
</script>

<!-- the event's own people: everything they do with it in one group of plain rows, under its own heading -->
{#if tooled || (head && crew)}
  <Group caption={t('event.tools')}>
    {#if crew}
      {#if e.guestHost}{:else if inner(e)}<Row icon={UserCheck} title={t('studio.marks')} accessory="chevron" onclick={() => sheets.scanner(id, true)} />
        {#if head && !doorOver}<Row icon={QrCode} title={t('scr.showQr')} accessory="chevron" onclick={() => sheets.eventQr(id)} />{/if}
      <!-- the registration mode: the scanner and the event's QR on this phone, one switch apart -->
      {:else}<Row icon={ScanLine} title={t('mk.title')} accessory="chevron" onclick={() => register(head)} />
        {#if head && detail && !over && !e.guestHost}<Row icon={UserCheck} title={t('mk.audience')} value={t(AUD[detail.audience ?? 'both'])}
          menu={(['both', 'guests', 'team'] as const).map((a) => ({ label: t(AUD[a]), checked: a === (detail?.audience ?? 'both'), onselect: () => void setAud(a) }))} />{/if}
      {/if}
      {#if head}
        {#if !e.guestHost}<Row icon={UsersRound} title={t('studio.attendees')} accessory="chevron" onclick={() => sheets.attendees(id)} />{/if}
        {#if e.teamMax}<Row icon={UsersRound} title={t('tm.board')} value={detail?.teams?.count ? String(detail.teams.count) : undefined} accessory="chevron" onclick={() => sheets.teams(id)} />{/if}
        <!-- full before it starts: more seats right here, the waitlist moves in -->
        {#if e.seats && !cancelled && !started && e.taken >= e.seats}<Row icon={Plus} title={t('seats.addRow')} disabled={addingSeats}
          menu={[5, 10, 20].map((n) => ({ label: `+${n}`, onselect: () => void addSeats(n) }))} />{/if}
        <Row icon={Megaphone} title={t('upd.write')} accessory="disclosure" open={writing} onclick={toggleWriting} />
        <Row icon={Pencil} title={t('studio.edit')} accessory="chevron" onclick={() => sheets.editor(e.org.id, id)} />
      {/if}
    {/if}
    {#if coCrew}
      <Row icon={ScanLine} title={t('mk.title')} accessory="chevron" onclick={() => register(true)} />
      <Row icon={UsersRound} title={t('studio.attendees')} accessory="chevron" onclick={() => sheets.attendees(id)} />
      {#if !over}<Row icon={MonitorUp} title={t('scr.title')} accessory="chevron" onclick={() => sheets.screens(undefined, id)} />{/if}
    {/if}
    <!-- a door helper: the same Mark screen as the club's own (QR, scanner; a «door» helper the lists too) -->
    {#if helper}<Row icon={ScanLine} title={t('mk.title')} accessory="chevron" onclick={() => (helper === 'scan' ? sheets.scannerOnly(id) : sheets.scanner(id, false, true))} />{/if}
    {#if coLead && crewLead}<Row icon={UsersRound} title={t('crew.title')} count={detail?.crew?.length ?? 0} accessory="chevron" onclick={() => sheets.crew(id, () => void api.event(id).then((d) => (detail = d)).catch(() => {}))} />{/if}
    {#if myLink}<Row icon={Link} title={t('event.myLink')} onclick={shareMine} />{/if}
    {#if coLead}<Row tone="destructive" title={t('co.leave')} onclick={leaveCohost} />{/if}
  </Group>
  {#if head && crew && writing}{@render composer()}{/if}
{/if}
