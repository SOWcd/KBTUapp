<script lang="ts">
  // Admin → Santa reports (server santa.reports), the app's staff alone: a reported Secret Santa thread, whole, with
  // both its people (a tap opens the profile, where the staff's own tools are). "Handled" takes it off the list.
  import { staffOnly } from '../../lib/state/staffGate.svelte';
  import Gift from '@lucide/svelte/icons/gift';
  import { api, type PersonRef, type SantaReport } from '../../lib/api';
  import type { Overlay } from '../../lib/state/ui.svelte';
  import { sw } from '../../lib/i18n/staff';
  import { ago } from '../../lib/time';
  import Sheet from '../../ui/Sheet.svelte';
  import ReportedChats, { type ReportSide } from './ReportedChats.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  staffOnly(() => overlay, 'staff');
  const side = (person: PersonRef | null, role: 'santa.repSanta' | 'santa.repTo', by: boolean): ReportSide =>
    ({ person, title: person?.name, subtitle: sw(role) + (by ? ' · ' + sw('santa.repBy') : ''), as: sw(role) });
  const sides = (r: SantaReport): [ReportSide, ReportSide] => [side(r.giver, 'santa.repSanta', r.byGiver), side(r.to, 'santa.repTo', !r.byGiver)];
</script>

<Sheet {overlay} icon={Gift} full title={sw('cap.reports')} heading={sw('santa.repTitle')}>
  <ReportedChats icon={Gift} none={sw('santa.repNone')} handled={sw('santa.repDone')} inbox="santa" load={api.santaReports} done={api.santaReportDone}
    caption={(r) => `${r.title} · ${ago(r.at)}`} {sides} first={(r, i) => r.msgs[i].fromGiver} />
</Sheet>
