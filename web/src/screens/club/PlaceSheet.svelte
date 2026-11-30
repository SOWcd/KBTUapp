<script lang="ts">
  // "Change the place" of an event we co-host (server cohosts.place): the editor's place page alone. Our event team
  // moves it to another room, venue or meeting link; everything else of the event stays the host's.
  import MapPin from '@lucide/svelte/icons/map-pin';
  import { api, type Id } from '../../lib/api';
  import { campusPlace } from '../../lib/campusPlace';
  import { placeOf, t } from '../../lib/i18n/index.svelte';
  import { placeBody, placeError, splitGis, type PlaceChoice, type PlaceForm } from '../../lib/placeForm';
  import { eventById, phrase, studioChanged } from '../../lib/state/data.svelte';
  import { close, say, type Overlay } from '../../lib/state/ui.svelte';
  import { haptic } from '../../lib/tg';
  import Button from '../../ui/Button.svelte';
  import Sheet from '../../ui/Sheet.svelte';
  import PlaceFields from './PlaceFields.svelte';

  let { overlay, id }: { overlay: Overlay; id: Id } = $props();

  // the form as the editor fills it from a saved event: a campus room in the reader's language
  function formOf(): PlaceForm {
    const e = eventById(id);
    if (!e) return { place: '', placeUrl: '', online: false, onlineUrl: '', tba: false };
    const room = !!campusPlace(e.place);
    return { place: room ? placeOf(e.place) : e.place, placeUrl: room ? '' : e.placeUrl ?? '', online: e.online, onlineUrl: e.onlineUrl ?? '',
      tba: !e.place && !e.placeUrl && !e.online };
  }
  let f = $state(formOf());
  let choice = $state<PlaceChoice | null>(null);
  let tried = $state(false);
  const err = $derived(placeError(f, choice));
  $effect(() => { if (splitGis(f)) { choice = 'elsewhere'; haptic.ok(); say(phrase('say.gisLink'), 'globe_with_meridians_3d'); } });

  let busy = false; // one save per tap
  async function save() {
    tried = true;
    if (err) { haptic.error(); return; }
    const e = eventById(id);
    if (!e || busy) return;
    busy = true;
    const body = placeBody(f), was = { place: e.place, placeUrl: e.placeUrl, online: e.online, onlineUrl: e.onlineUrl };
    Object.assign(e, body); // optimistic: the row under this sheet shows it at once
    close(overlay.id);
    try {
      const x = await api.cohostPlace(id, body);
      Object.assign(e, { place: x.place, placeUrl: x.placeUrl, online: x.online, onlineUrl: x.onlineUrl }); // a room as the server keeps it
      studioChanged(); haptic.ok(); say(t(body.place ? 'studio.moved' : 'pd.saved'), 'sparkles_3d');
    } catch { Object.assign(e, was); haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
</script>

<Sheet {overlay} icon={MapPin} full title={t('ed.place')}>
  <div class="pg"><PlaceFields bind:f bind:choice error={tried ? err : ''} /></div>
  {#snippet footer()}
    <Button kind="primary" size="l" full onclick={save}>{t('common.save')}</Button>
  {/snippet}
</Sheet>

<style>
  .pg { display: flex; flex-direction: column; gap: var(--s-4); margin-top: var(--s-1); }
</style>
