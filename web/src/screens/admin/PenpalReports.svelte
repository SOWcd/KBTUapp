<script lang="ts">
  // Admin → pen pal reports (server penpal.reports), the app's staff alone: a reported pen pal thread, whole, with both
  // its people behind their masks (a tap opens the profile). Each side can be banned from the pen pal (asked first,
  // Undo on the toast, and its row then lifts it); "Handled" takes the report off the list. The server logs each look.
  import { staffOnly } from '../../lib/state/staffGate.svelte';
  import Mail from '@lucide/svelte/icons/mail';
  import { api, type Id, type PenpalReport } from '../../lib/api';
  import { data } from '../../lib/state/data.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { say, type Overlay } from '../../lib/state/ui.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/staff';
  import { ago } from '../../lib/time';
  import { haptic } from '../../lib/tg';
  import Avatar from '../../ui/Avatar.svelte';
  import Button from '../../ui/Button.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Sheet from '../../ui/Sheet.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  staffOnly(() => overlay, 'staff');
  let list = $state<PenpalReport[] | null>(null);
  const mask = (n: number) => t(`pp.mask${n}` as 'pp.mask0');
  const SIDES = ['a', 'b'] as const;
  $effect(() => { api.penpalReports().then((l) => (list = l)).catch(() => (list = [])); });
  async function done(id: Id) {
    try {
      await api.penpalReportDone(id);
      list = (list ?? []).filter((r) => r.id !== id);
      if (data.inbox) data.inbox.penpal = list.length;
      haptic.ok();
    } catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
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
  {#if list && !list.length}<EmptyState icon={Mail} title={sw('ppa.repNone')} />{/if}
  {#each list ?? [] as r (r.id)}
    <Group caption={ago(r.at)}>
      {#each SIDES as s (s)}
        {@const p = r[s].person}
        <Row dense title={p ? `${mask(r[s].mask)} · ${p.name}` : mask(r[s].mask)} subtitle={r.by === s ? sw('ppa.repBy') : undefined}
          accessory={p ? 'chevron' : 'none'} onclick={p ? () => sheets.person(p.id) : undefined}>
          {#snippet lead()}{#if p}<Avatar person={p} size={36} tappable={false} />{/if}{/snippet}
        </Row>
        {#if p}<Row dense title={sw(r[s].banned ? 'ppa.unban' : 'ppa.ban')} tone={r[s].banned ? 'action' : 'destructive'} onclick={() => void ban(r, s, !r[s].banned)} />{/if}
      {/each}
    </Group>
    <div class="log">
      {#each r.msgs as m (m.id)}<p class="selectable" class:to={!m.fromA}><b>{mask(m.fromA ? r.a.mask : r.b.mask)}</b>{m.text}</p>{/each}
    </div>
    <div class="act"><Button kind="tinted" full onclick={() => done(r.id)}>{sw('ppa.repDone')}</Button></div>
  {/each}
</Sheet>

<style>
  .log { display: flex; flex-direction: column; align-items: flex-start; gap: var(--s-2); margin: var(--s-3) 0; }
  .log p { max-width: 86%; margin: 0; padding: var(--s-2) var(--s-3); border-radius: var(--r-l); background: var(--fill); font: 450 var(--fs-body)/1.45 var(--font-text); overflow-wrap: anywhere; }
  .log p.to { align-self: flex-end; background: var(--accent-soft); }
  .log b { display: block; color: var(--text-2); font: 600 var(--fs-cap)/1.3 var(--font-text); }
  .act { margin-bottom: var(--s-6); }
</style>
