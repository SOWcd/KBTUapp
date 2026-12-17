<script lang="ts">
  // The event sheet resolves the route once for the hero and this row. The 2GIS mark stays out of the start chunk.
  import MapIcon from '@lucide/svelte/icons/map';
  import { campusPlace } from '../lib/campusPlace';
  import { t, placeOf } from '../lib/i18n/index.svelte';
  import type { eventPlace } from '../lib/map';
  import { sheets } from '../lib/state/sheets';
  import { openLink } from '../lib/tg';
  import Row from './Row.svelte';
  import TwoGisMark from './TwoGisMark.svelte';

  let { place, found }: { place: string; found: NonNullable<ReturnType<typeof eventPlace>> } = $props();
  const hasText = $derived(!!place.trim());
</script>

{#if found.kind === 'room'}
  <Row icon={MapIcon} title={placeOf(place)} whole value={campusPlace(place) ? undefined : found.floor ? t('route.floor', { n: found.floor }) : t('route.basement')}
    accessory="chevron" onclick={() => sheets.map(place)} />
{:else if found.kind === 'campus'}
  <Row icon={MapIcon} title={placeOf(place)} accessory="chevron" onclick={() => sheets.map(place)} />
{:else}
  {@const url = found.url}
  <Row title={hasText ? placeOf(place) : t('event.route')} subtitle={hasText ? t('event.route') : undefined} accessory="external" onclick={() => openLink(url)}>
    {#snippet lead()}<span class="gis"><TwoGisMark size={22} /></span>{/snippet}
  </Row>
{/if}

<style>
  .gis { width: 24px; display: grid; place-items: center; }
</style>
