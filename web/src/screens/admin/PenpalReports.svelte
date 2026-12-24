<script lang="ts">
  // Admin → pen pal reports (server penpal.reports), the app's staff alone: a reported pen pal thread, whole, with both
  // its people behind their masks (a tap opens the profile). Each side can be banned from the pen pal (asked first,
  // Undo on the toast, and its row then lifts it); "Handled" takes the report off the list. The server logs each look.
  import { staffOnly } from '../../lib/state/staffGate.svelte';
  import Mail from '@lucide/svelte/icons/mail';
  import { api, type PenpalReport } from '../../lib/api';
  import { sheets } from '../../lib/state/sheets';
  import { say, type Overlay } from '../../lib/state/ui.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/staff';
  import { ago } from '../../lib/time';
  import { haptic } from '../../lib/tg';
  import Sheet from '../../ui/Sheet.svelte';
  import ReportedChats, { type ReportSide } from './ReportedChats.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  staffOnly(() => overlay, 'staff');
  function side(r: PenpalReport, s: 'a' | 'b'): ReportSide {
    const { person, mask, banned } = r[s], as = t(`pp.mask${mask}` as 'pp.mask0');
    return { person, as, title: person ? `${as} · ${person.name}` : as, subtitle: r.by === s ? sw('ppa.repBy') : undefined,
      ban: person ? { title: sw(banned ? 'ppa.unban' : 'ppa.ban'), on: banned, toggle: () => void ban(r, s, !banned) } : undefined };
  }
  async function ban(r: PenpalReport, side: 'a' | 'b', on: boolean) {
    if (on && !(await sheets.ask({ title: sw('ppa.banAsk'), text: sw('ppa.banText'), ok: sw('ppa.ban'), cancel: t('common.cancel'), danger: true }))) return;
    try {
      await api.penpalBan(r.id, side, on);
      r[side].banned = on;
      haptic.ok();
      if (on) say(sw('ppa.banned'), 'locked_3d', () => void ban(r, side, false));
    } catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
</script>

<Sheet {overlay} icon={Mail} full title={sw('cap.penpalReports')} heading={sw('ppa.repTitle')}>
  <ReportedChats icon={Mail} none={sw('ppa.repNone')} handled={sw('ppa.repDone')} inbox="penpal" load={api.penpalReports} done={api.penpalReportDone}
    caption={(r) => ago(r.at)} sides={(r) => [side(r, 'a'), side(r, 'b')]} first={(r, i) => r.msgs[i].fromA} />
</Sheet>
