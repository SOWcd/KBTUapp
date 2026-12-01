<script lang="ts" generics="F extends PlaceForm">
  // An event's place, its fields: online with its link, or a place (a room in the main building, the second building,
  // the dormitory, a venue with its 2GIS link), and "not known yet" only for a place. The editor's place page and the
  // co-host's "change the place" (PlaceSheet).
  import { EVENT_BUILDINGS } from '../../lib/campusPlace';
  import { t } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/staff';
  import { badGisOf, placeKindOf, PLACE_OPTIONS, type PlaceChoice, type PlaceForm } from '../../lib/placeForm';
  import { haptic } from '../../lib/tg';
  import Field from '../../ui/Field.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import CampusPlacePicker from './CampusPlacePicker.svelte';

  // f: the form, changed in place; choice: the kind tapped (null: read from the place); error: what is wrong, once a
  // save was tried; tbaHint: the footnote under "not known yet"
  let { f = $bindable(), choice = $bindable(null), error = '', tbaHint }: { f: F; choice?: PlaceChoice | null; error?: string; tbaHint?: string } = $props();
  const type = $derived(choice ?? placeKindOf(f) ?? 'room');
  const badGis = $derived(badGisOf(f));

  function choose(c: PlaceChoice) {
    haptic.select();
    if (c === type) return;
    if (c === 'bldg2' || c === 'dorm') f.place = EVENT_BUILDINGS[c];
    else if (type === 'bldg2' || type === 'dorm') f.place = '';
    choice = c;
    f.placeUrl = '';
  }
</script>

<Group><Row title={t('event.online')} accessory="switch" checked={f.online} onchange={(v) => { f.online = v; if (v) f.tba = false; }} /></Group>
{#if f.online}
  <Field label={sw('ed.onlineLink')} bind:value={f.onlineUrl} type="url" inputmode="url" maxlength={500} placeholder="https://meet.google.com/…" enterkeyhint="done"
    error={error || undefined} />
{:else}
  {#if !f.tba}
    <Group>
      {#each Object.keys(PLACE_OPTIONS) as PlaceChoice[] as c (c)}
        <Row title={sw(PLACE_OPTIONS[c])} accessory="check" checked={type === c} onclick={() => choose(c)} />
      {/each}
    </Group>
    {#if type === 'room'}
      <CampusPlacePicker bind:value={() => f.place, (v) => { choice = 'room'; f.place = v; }} placeholder="305" error={error || undefined} />
    {:else if type === 'elsewhere'}
      <Field label={sw('ed.placeAddress')} bind:value={() => f.place, (v) => { choice = 'elsewhere'; f.place = v; }} maxlength={600} enterkeyhint="done"
        error={error && !badGis ? error : undefined} />
      <Field label={sw('ed.placeLink')} bind:value={f.placeUrl} type="url" inputmode="url" maxlength={500} placeholder="https://2gis.kz/…" enterkeyhint="done"
        error={error && badGis ? error : undefined} />
    {/if}
  {/if}
  <Group footnote={tbaHint}><Row title={sw('ed.tba')} accessory="switch" checked={f.tba} onchange={(v) => (f.tba = v)} /></Group>
{/if}
