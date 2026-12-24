<script lang="ts">
  // Admin → Events outside KBTU: a pasted link becomes a draft per event (server logic/outside.py), each opened,
  // checked and published or dropped on its own page (OutsideEvent). The published ones keep their views and "Going"
  // here: the numbers the partner is told.
  import Globe from '@lucide/svelte/icons/globe';
  import { staffOnly } from '../../lib/state/staffGate.svelte';
  import { api, ApiErr, type OutsideEvent } from '../../lib/api';
  import { open, say, type Overlay } from '../../lib/state/ui.svelte';
  import { fmtNum, t } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/staff';
  import { haptic } from '../../lib/tg';
  import { dayMonthShort, time } from '../../lib/time';
  import Pane from '../../ui/Pane.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Field from '../../ui/Field.svelte';
  import Button from '../../ui/Button.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import OutsideEventPane from './OutsideEvent.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  staffOnly(() => overlay);
  let list = $state<OutsideEvent[] | null>(null), failed = $state(false);
  const load = async () => {
    failed = false;
    try { list = await api.outsideQueue(); } catch { failed = true; }
  };
  void load();
  const drafts = $derived(list?.filter((e) => e.status === 'draft') ?? []);
  const live = $derived(list?.filter((e) => e.status === 'published') ?? []);
  const when = (e: OutsideEvent) => dayMonthShort(e.startsAt) + (e.timed ? `, ${time(e.startsAt)}` : '');

  let url = $state(''), busy = $state(false);
  async function read(ev: Event) {
    ev.preventDefault();
    busy = true;
    try {
      const { made, over, had } = await api.outsideImport(url.trim());
      if (made) { url = ''; haptic.ok(); say(sw('out.made', { n: made }), 'sparkles_3d'); await load(); }
      else { haptic.error(); say(sw(had ? 'out.had' : over ? 'out.over' : 'out.none'), 'thinking_face_3d'); }
    } catch (e) {
      haptic.error();
      const code = e instanceof ApiErr ? e.code : '';
      say(code === 'bad_input' ? sw('out.badLink') : code === 'not_found' ? sw('out.noPage')
        : e instanceof ApiErr && e.message === 'assistant' ? sw('out.busy') : t('common.error'), 'warning_3d');
    } finally { busy = false; }
  }
</script>

<Pane {overlay} icon={Globe} title={sw('out.title')} capsuleTitle={sw('cap.outside')}>
  <div class="page">
    <form class="new" novalidate onsubmit={read}>
      <Field label={sw('out.link')} type="url" bind:value={url} placeholder="https://t.me/…" maxlength={500} enterkeyhint="go" />
      <Button kind="primary" size="l" full type="submit" loading={busy} disabled={!url.trim()}>{sw('out.read')}</Button>
      <p class="hint">{sw('out.lead')}</p>
    </form>

    {#if drafts.length}
      <Group caption={sw('out.drafts')}>
        {#each drafts as e (e.id)}
          <Row dense title={e.title} subtitle={[when(e), e.place].filter(Boolean).join(' · ')} accessory="chevron"
            onclick={() => { haptic.tap(); open(OutsideEventPane, { event: e, onchange: load }); }} />
        {/each}
      </Group>
    {/if}
    {#if live.length}
      <Group caption={sw('out.live')} footnote={sw('out.countsNote')}>
        {#each live as e (e.id)}
          <Row dense title={e.title} subtitle={`${when(e)}${e.over ? `, ${sw('out.isOver')}` : ''} · ${sw('out.counts', { views: fmtNum(e.views), going: fmtNum(e.going) })}`}
            accessory="chevron" onclick={() => { haptic.tap(); open(OutsideEventPane, { event: e, onchange: load }); }} />
        {/each}
      </Group>
    {/if}
    {#if !list}
      {#if failed}<EmptyState inline text={t('common.error')} onretry={load} />{:else}<Skeleton n={3} />{/if}
    {/if}
  </div>
</Pane>

<style>
  .page { display: flex; flex-direction: column; gap: var(--s-6); }
  .new { display: flex; flex-direction: column; gap: var(--s-3); }
  .hint { padding: 0 var(--s-4); font: var(--type-sub); color: var(--text-3); }
</style>
