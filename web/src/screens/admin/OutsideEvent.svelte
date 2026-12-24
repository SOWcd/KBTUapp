<script lang="ts">
  // One event outside KBTU, as the AI read it: checked, corrected, then published or dropped (server logic/outside.py
  // save: the form and the status go together). A dropped or taken down card comes back from the toast's Undo.
  import Globe from '@lucide/svelte/icons/globe';
  import X from '@lucide/svelte/icons/x';
  import ImagePlus from '@lucide/svelte/icons/image-plus';
  import { staffOnly } from '../../lib/state/staffGate.svelte';
  import { api, ApiErr, type Media, type OutsideEvent } from '../../lib/api';
  import { shrink } from '../../lib/photoFile';
  import { close, say, type Overlay } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/staff';
  import { haptic, openLink } from '../../lib/tg';
  import { dateInput, time } from '../../lib/time';
  import Pane from '../../ui/Pane.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Field from '../../ui/Field.svelte';
  import DateField from '../../ui/DateField.svelte';
  import Button from '../../ui/Button.svelte';
  import IconButton from '../../ui/IconButton.svelte';

  let { overlay, event: e, onchange }: { overlay: Overlay; event: OutsideEvent; onchange: () => void } = $props();
  staffOnly(() => overlay);
  // the form as it was typed: an end past midnight keeps no date of its own, and the server's 23:59 for "the last day" no hour
  // svelte-ignore state_referenced_locally
  const late = e.timed && !!e.endsAt && e.endsAt - e.startsAt < 86400 && time(e.endsAt) <= time(e.startsAt);
  // svelte-ignore state_referenced_locally
  const last = e.endsAt && !late && dateInput(e.endsAt) !== dateInput(e.startsAt) ? dateInput(e.endsAt) : '';
  // svelte-ignore state_referenced_locally
  let f = $state({ title: e.title, description: e.description, place: e.place, url: e.url, date: dateInput(e.startsAt), start: e.timed ? time(e.startsAt) : '',
    endDate: last, end: e.endsAt && !(last && time(e.endsAt) === '23:59') ? time(e.endsAt) : '' });
  // svelte-ignore state_referenced_locally
  let cover = $state<Media | null>(e.cover);
  let busy = $state(false), uploading = $state(false);

  async function pickPhoto(ev: Event) {
    const el = ev.currentTarget as HTMLInputElement, file = el.files?.[0];
    el.value = '';
    if (!file) return;
    if (file.size > 30 * 1024 * 1024) { say(t('ed.photoBig'), 'pleading_face_3d'); return; }
    uploading = true;
    try { cover = await api.uploadPhoto(await shrink(file)); haptic.ok(); }
    catch { haptic.error(); say(t('ed.photoBad'), 'pleading_face_3d'); }
    finally { uploading = false; }
  }

  async function save() {
    busy = true;
    const first = e.status === 'draft';
    try {
      await api.outsideSave(e.id, { ...f, status: 'published', ...((cover?.id ?? null) !== (e.cover?.id ?? null) ? { coverId: cover?.id ?? null } : {}) });
      haptic.ok(); say(sw(first ? 'out.published' : 'out.saved'), first ? 'party_popper_3d' : 'sparkles_3d');
      onchange(); close(overlay.id);
    } catch (x) {
      haptic.error();
      const why = x instanceof ApiErr ? x : null;
      say(why?.code === 'closed' ? sw('out.over') : why?.message === 'url' ? sw('out.badLink') : why?.message === 'date' || why?.message === 'end' ? sw('out.badDate')
        : t('common.error'), 'warning_3d');
    } finally { busy = false; }
  }
  async function drop() {
    const was = e.status;
    if (was === 'published' && !(await sheets.ask({ title: sw('out.takeDownAsk', { title: e.title }), ok: sw('out.takeDown'), cancel: t('common.cancel'), danger: true }))) return;
    busy = true;
    const fail = () => { haptic.error(); say(t('common.error'), 'warning_3d'); };
    try {
      await api.outsideSave(e.id, { status: 'dropped' });
      haptic.soft();
      say(sw('out.dropped'), 'file_cabinet_3d', () => { api.outsideSave(e.id, { status: was }).then(onchange, fail); });
      onchange(); close(overlay.id);
    } catch { fail(); } finally { busy = false; }
  }
</script>

<Pane {overlay} icon={Globe} title={e.title} capsuleTitle={sw('cap.outside')}>
  <div class="page">
    {#if cover}
      <div class="shot"><img draggable="false" src={cover.url} alt="" /><span class="rm"><IconButton icon={X} kind="glass" size="s" label={sw('ed.photoRemove')} onclick={() => (cover = null)} /></span></div>
    {:else}
      <label class="add" class:busy={uploading}><ImagePlus size={24} /><span>{sw('ed.cover')}</span>
        <input type="file" accept="image/*" onchange={pickPhoto} disabled={uploading} /></label>
    {/if}
    <Field label={sw('out.name')} bind:value={f.title} maxlength={80} />
    <div class="when">
      <DateField label={sw('ed.date')} bind:value={f.date} />
      <DateField label={sw('ed.start')} type="time" bind:value={f.start} />
      <DateField label={sw('ed.endDate')} bind:value={f.endDate} min={f.date} />
      <DateField label={sw('ed.end')} type="time" bind:value={f.end} />
    </div>
    {#if !f.start}<p class="hint">{sw('out.noTime')}</p>{/if}
    <Field label={t('ed.place')} bind:value={f.place} maxlength={80} />
    <Field label={sw('out.url')} type="url" bind:value={f.url} maxlength={500} />
    <Field label={sw('ed.about')} multiline bind:value={f.description} maxlength={2000} />
    <Group><Row title={sw('out.source')} value={e.source.replace('https://', '')} accessory="external" onclick={() => openLink(e.source)} /></Group>
    <div class="btns">
      <Button kind="primary" size="l" full loading={busy} disabled={uploading || f.title.trim().length < 2 || !f.date || !f.url.trim()} onclick={save}>{e.status === 'draft' ? sw('ed.publish') : t('common.save')}</Button>
      <Button kind="plain" size="m" full destructive disabled={busy} onclick={drop}>{sw(e.status === 'draft' ? 'out.drop' : 'out.takeDown')}</Button>
    </div>
  </div>
</Pane>

<style>
  .page { display: flex; flex-direction: column; gap: var(--s-4); }
  .when { display: grid; grid-template-columns: minmax(0, 1fr) 124px; gap: var(--s-3) var(--s-2); }
  .when :global(.fl > input[type="time"]) { padding: 0 var(--s-2) 0 var(--s-3); } /* the time in its narrow 124 px column */
  .hint { padding: 0 var(--s-4); font: var(--type-sub); color: var(--text-3); }
  .btns { display: flex; flex-direction: column; gap: var(--s-2); margin-top: var(--s-2); }
  .add { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: var(--s-2); height: 112px; border-radius: var(--r-group); color: var(--text-2);
    background: var(--fill); font: var(--type-label); }
  .add input { display: none; }
  .add.busy { opacity: 0.6; }
  .shot { position: relative; }
  .shot img { display: block; width: 100%; aspect-ratio: 16 / 10; object-fit: cover; border-radius: var(--r-group); }
  .rm { position: absolute; top: var(--s-2); right: var(--s-2); }
</style>
