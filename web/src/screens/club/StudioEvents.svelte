<script lang="ts">
  import type { EventCard } from '../../lib/api';
  import { t } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/staff';
  import { haptic } from '../../lib/tg';
  import { endOf } from '../../lib/eventTime';
  import { nowTs } from '../../lib/time';
  import Section from '../../ui/Section.svelte';
  import Segmented from '../../ui/Segmented.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Poster from '../../ui/Poster.svelte';
  import Tag from '../../ui/Tag.svelte';

  let { events, upcoming, drafts, today, next, staff, seg = $bindable(0), all = $bindable(false), openRow, when, going }: {
    events: EventCard[]; upcoming: EventCard[]; drafts: EventCard[]; today: boolean; next?: EventCard;
    staff: boolean; seg?: number; all?: boolean;
    openRow: (event: EventCard) => void;
    when: (event: EventCard) => string; going: (event: EventCard) => string;
  } = $props();
  const over = (e: EventCard) => endOf(e) <= nowTs();
  const past = $derived(events.filter((e) => e.status !== 'draft' && over(e)).reverse());
  // the event of the day is on top with its door: not twice
  const soon = $derived(today ? upcoming.filter((e) => e !== next) : upcoming);
  const segs = $derived(staff ? [[t('studio.upcoming'), soon], [t('studio.drafts'), drafts], [t('studio.past'), past]] as const : [[t('studio.upcoming'), soon], [t('studio.past'), past]] as const);
  const at = $derived(Math.min(seg, segs.length - 1));
  const list = $derived(segs[at][1]);

  // the tab's events: about six, then the rest on a tap (a summary, not the whole archive at once)
  const PEEK = 6;
  const shown = $derived(all ? list : list.slice(0, PEEK));
</script>

<Section title={sw('studio.events')} count={events.length}>
  <Segmented label={sw('studio.events')} items={segs.map(([label, l], i) => ({ value: i, label: label + (l.length ? ' · ' + l.length : '') }))} value={at} onchange={(v) => { seg = v; all = false; }} />
  <Group>
    {#each shown as e (e.id)}
      <Row dense whole title={e.title} subtitle={when(e)} value={e.status === 'draft' || e.status === 'cancelled' ? undefined : going(e)} accessory="chevron" onclick={() => openRow(e)}>
        {#snippet lead()}<Poster item={e} size={40} radius={10} dim={e.status === 'cancelled'} />{/snippet}
        {#snippet detail()}{#if e.status === 'cancelled'}<Tag tone="danger">{t('event.cancelled')}</Tag>{:else if e.toCheck}<Tag tone="warning">{t('studio.chipCheck', { n: e.toCheck })}</Tag>{/if}{/snippet}
      </Row>
    {:else}
      <Row title="" placeholder={t('studio.empty')} />
    {/each}
    {#if list.length > PEEK}<Row tone="action" title="{t('common.all')} · {list.length}" accessory="disclosure" open={all} onclick={() => { haptic.tap(); all = !all; }} />{/if}
  </Group>
</Section>
