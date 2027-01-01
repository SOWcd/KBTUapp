<script lang="ts">
  // Create or edit a club post, with an optional photo and offline casting (no sign-up).
  // Editing keeps its audience and sends only changed fields; casting times stay editable until it ends.
  import ImagePlus from '@lucide/svelte/icons/image-plus';
  import X from '@lucide/svelte/icons/x';
  import { untrack } from 'svelte';
  import { api, ApiErr, type Id, type Media, type Post, type PostPatch, type PostTag } from '../../lib/api';
  import { areaOn, session } from '../../lib/state/session.svelte';
  import { data, phrase, loadNews, loadCastings } from '../../lib/state/data.svelte';
  import { close, say, type Overlay } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/staff';
  import { byRank, may, mayViceTeam } from '../../lib/perms';
  import CalendarPlus from '@lucide/svelte/icons/calendar-plus';
  import { POST_TAGS, castingOn } from '../../lib/posts';
  import { dateInput, fromInputs, nowTs, time } from '../../lib/time';
  import { shrink } from '../../lib/photoFile';
  import { haptic } from '../../lib/tg';
  import { burst } from '../../ui/burst';
  import Sheet from '../../ui/Sheet.svelte';
  import SquarePen from '@lucide/svelte/icons/square-pen';
  import Button from '../../ui/Button.svelte';
  import OrgLogo from '../../ui/OrgLogo.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Field from '../../ui/Field.svelte';
  import DateField from '../../ui/DateField.svelte';
  import Chip from '../../ui/Chip.svelte';
  import Segmented from '../../ui/Segmented.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Lock from '@lucide/svelte/icons/lock';

  let { overlay, org, post, casting = false }: { overlay: Overlay; org: Id; post?: Post; casting?: boolean } = $props();
  const mine = $derived([...(session.me?.memberships ?? [])].filter((m) => may(m, 'posts')).sort(byRank));
  const pick = $derived(org);
  const club = $derived(mine.find((m) => m.org.id === pick)?.org);
  // "Important" messages the club's members (once a day per club), so it's Vice+'s
  const important = $derived(mayViceTeam(mine.find((m) => m.org.id === pick)));
  const events = $derived(may(mine.find((m) => m.org.id === pick), 'events'));
  // a student initiative writes news from the Ascent's collab step on (server clubs.stories_open): till then, which step
  const locked = $derived(!post && !!mine.find((m) => m.org.id === pick)?.storiesLocked);
  const broadcast = $derived(!!data.orgs.find((o) => o.id === pick)?.canBroadcast || club?.kind === 'office' || club?.kind === 'app');

  const was = untrack(() => post); // the post as it was when the form opened
  let title = $state(was?.title ?? '');
  let body = $state(was?.body ?? '');
  let tag = $state<string | null>(was?.tag ?? null); // older posts may carry a free-text label: kept unless changed
  let toClubs = $state(true);
  let pinned = $state(was?.pinned ?? false);
  let photo = $state<Media | null>(was?.photo ?? null);
  const wasCast = was?.casting;
  const castFixed = !!wasCast && !castingOn(wasCast); // over or cancelled: its time stays as it was
  // svelte-ignore state_referenced_locally
  let isCasting = $state(!!wasCast || casting); // Studio's own Casting row opens with it on
  let fromDate = $state(wasCast ? dateInput(wasCast.from) : ''), fromTime = $state(wasCast ? time(wasCast.from) : '');
  let toDate = $state(wasCast ? dateInput(wasCast.to) : ''), toTime = $state(wasCast ? time(wasCast.to) : '');
  let place = $state(wasCast?.place ?? '');
  const castFrom = $derived(fromInputs(fromDate, fromTime)), castTo = $derived(fromInputs(toDate, toTime));
  const castShown = $derived(isCasting && !castFixed);
  const castErr = $derived(!castShown ? null
    : Number.isNaN(castFrom) || Number.isNaN(castTo) ? t('casting.needWhen')
    : castTo <= castFrom ? sw('ed.endEarly') : castTo - castFrom > 14 * 86400 || castTo <= nowTs() ? t('casting.badTime') : null);
  const noPlace = $derived(castShown && place.trim().length < 2);
  // with a last day it goes to the club's followers, and a Head may mark it (server newsfeed.IMPORTANT); a casting or a post to
  // every club keeps the members' message above
  const followed = $derived(areaOn('importantNews') && !isCasting && (was ? was.audience === 'public' : !(broadcast && toClubs)));
  const canMark = $derived(followed || important || was?.tag === 'important');
  const label = $derived(tag === 'important' && !canMark ? null : tag);
  const hadDay = was?.importantUntil ? dateInput(was.importantUntil) : '';
  let day = $state(hadDay);
  const firstDay = () => dateInput(nowTs() + 3 * 3600); // from 21:00 today is too late (server newsfeed._until)
  const dated = $derived(followed && label === 'important');
  // an older important post without a day may stay so
  const noDay = $derived(dated && (day ? day !== hadDay && day < firstDay() : was?.tag !== 'important' || !!hadDay));
  const patch = $derived.by(() => {
    const p: PostPatch = {};
    if (!was) return p;
    if (title.trim() !== was.title) p.title = title.trim();
    if (body.trim() !== was.body) p.body = body.trim();
    if (label !== was.tag) p.tag = label;
    if (dated && day && day !== hadDay) p.importantUntil = fromInputs(day, '12:00');
    if ((photo?.url ?? null) !== (was.photo?.url ?? null)) p.photoId = photo?.id ?? null;
    if (pinned !== was.pinned) p.pinned = pinned;
    if (wasCast && castShown && (castFrom !== wasCast.from || castTo !== wasCast.to || place.trim() !== wasCast.place)) p.casting = { from: castFrom, to: castTo, place: place.trim() };
    return p;
  });
  const changed = $derived(Object.keys(patch).length > 0);
  let uploading = $state(false);
  let busy = $state(false);
  let createKey: string | undefined; // the draft may already be published after a lost reply
  // A missing headline focuses the input instead of disabling Publish; Field exposes it through its wrapper.
  let titleBox = $state<HTMLElement>();
  let tried = $state(false);
  const noTitle = $derived(title.trim().length < 2);
  const needTitle = () => { tried = true; haptic.error(); titleBox?.querySelector('input')?.focus(); return noTitle; };
  const castWrong = () => { if (castErr || noPlace || noDay) { tried = true; haptic.error(); return true; } return false; };

  async function pickPhoto(ev: Event) {
    const el = ev.currentTarget as HTMLInputElement, file = el.files?.[0];
    el.value = '';
    if (!file) return;
    if (file.size > 30 * 1024 * 1024) { say(t('ed.photoBig'), 'pleading_face_3d'); return; }
    uploading = true;
    try { photo = await api.uploadPhoto(await shrink(file)); haptic.ok(); }
    catch { haptic.error(); say(t('ed.photoBad'), 'pleading_face_3d'); }
    finally { uploading = false; }
  }

  async function submit() {
    if (busy || (noTitle && needTitle()) || castWrong()) return;
    busy = true;
    try {
      if (was) Object.assign(was, await api.updatePost(was.id, patch)); // update an open story or club page in place
      else {
        createKey ??= crypto.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`;
        await api.createPost(pick, { title: title.trim(), body: body.trim(), tag: label as PostTag | null, photoId: photo?.id ?? null, audience: broadcast && toClubs ? 'clubs' : 'public', pinned,
          ...(dated ? { importantUntil: fromInputs(day, '12:00') } : {}),
          ...(isCasting ? { casting: { from: castFrom, to: castTo, place: place.trim() } } : {}) }, createKey);
      }
      leaving = true;
      haptic.ok();
      if (was) say(phrase('post.saved'), 'sparkles_3d');
      else { burst(); say(sw('post.published'), 'party_popper_3d'); }
      void loadNews();
      if (isCasting) void loadCastings();
      close(overlay.id);
    } catch (e) { haptic.error(); const why = e instanceof ApiErr ? e.message : ''; say(why === 'important_week' ? sw('post.importantWeek') : why === 'important_day' ? sw('post.needDay') : t(!was && e instanceof ApiErr ? e.message === 'link_title' ? 'post.linkTitle' : e.message === 'ascent' ? 'post.locked' : e.message === 'casting_live' ? 'casting.oneLive' : 'common.error' : 'common.error'), 'warning_3d'); }
    finally { busy = false; }
  }

  // leaving with something written (or changed) asks first (Back, a tap outside, a pull down)
  let leaving = false;
  const hold = () => !leaving && (was ? changed : !!(title.trim() || body.trim() || photo || place.trim()));
  async function onhold() {
    if (await sheets.ask({ title: sw('post.discard'), text: sw('post.discardText'), ok: sw('post.leave'), cancel: t('common.cancel'), danger: true })) { leaving = true; close(overlay.id); }
  }
</script>

{#snippet castSwitch()}<Group><Row title={t('casting.mark')} accessory="switch" checked={isCasting} onchange={(on) => (isCasting = on)} /></Group>{/snippet}

<Sheet {overlay} icon={SquarePen} full title={was ? t('post.edit') : sw('post.new')} {hold} {onhold}>
  <!-- before the Ascent's step a club writes no news, but a casting is open to every club -->
  {#if locked && !isCasting}
    <div class="stack">
      {@render castSwitch()}
      <EmptyState icon={Lock} title={`${t('post.locked')} · ${t('op.collab')}`} action={{ label: t('op.title'), onclick: () => { close(overlay.id); requestAnimationFrame(() => document.getElementById('ascent')?.scrollIntoView({ behavior: 'smooth', block: 'center' })); } }} />
    </div>
  {:else}
  <div class="stack">
    <!-- the club chosen in Studio, no picker -->
    {#if club}
      <p class="from"><OrgLogo org={club} size={22} /><b>{club.name}</b></p>
    {/if}
    <!-- an event announces itself in News once published: no post for it as well -->
    {#if !was && events}<Group><Row icon={CalendarPlus} title={sw('post.eventTip')} accessory="chevron" onclick={() => sheets.editor(pick)} /></Group>{/if}

    {#if photo}
      <div class="shot"><img draggable="false" src={photo.url} alt="" /><span class="rm"><IconButton icon={X} kind="glass" size="s" label={sw('ed.photoRemove')} onclick={() => (photo = null)} /></span></div>
    {:else}
      <label class="add" class:busy={uploading}>
        <ImagePlus size={24} /><span>{sw('post.photo')}</span>
        <input type="file" accept="image/*" onchange={pickPhoto} disabled={uploading} />
      </label>
    {/if}

    <div bind:this={titleBox}><Field label={sw('post.title')} bind:value={title} maxlength={120} error={tried && noTitle ? sw('post.needTitle') : undefined} /></div>
    <Field label={sw('post.text')} multiline rows={3} bind:value={body} maxlength={2000} placeholder={t('post.body')} />

    {#if !was}{@render castSwitch()}{/if}
    {#if castShown}
      <div class="when">
        <DateField label={sw('ed.start')} bind:value={fromDate} onchange={() => (toDate ||= fromDate)} bad={tried && !!castErr} />
        <DateField label={t('casting.time')} type="time" bind:value={fromTime} bad={tried && !!castErr} />
        <DateField label={sw('ed.end')} bind:value={toDate} min={fromDate} bad={tried && !!castErr} />
        <DateField label={t('casting.time')} type="time" bind:value={toTime} bad={tried && !!castErr} />
      </div>
      {#if tried && castErr}<p class="err">{castErr}</p>{/if}
      <Field label={t('casting.place')} bind:value={place} maxlength={80} placeholder={t('casting.placeHint')} error={tried && noPlace ? t('casting.needPlace') : undefined} />
    {/if}

    <span class="lbl">{sw('post.tag')}</span>
    <div class="wrap">
      <Chip selected={label === null} onclick={() => (tag = null)}>{sw('post.noTag')}</Chip>
      {#each POST_TAGS.filter((x) => x !== 'important' || canMark) as x (x)}<Chip selected={label === x} onclick={() => (tag = x)}>{t(`tag.${x}`)}</Chip>{/each}
    </div>
    {#if dated}
      <DateField label={sw('post.lastDay')} bind:value={day} min={firstDay()} bad={tried && noDay} />
      {#if tried && noDay}<p class="err">{sw('post.needDay')}</p>{/if}
      {#if !hadDay}<p class="hint">{sw('post.importantFollow')}</p>{/if}
    {/if}
    {#if label === 'important' && important && !was && !(broadcast && toClubs)}<p class="hint">{sw('post.importantNote')}</p>{/if}

    {#if broadcast && !was}
      <span class="lbl">{sw('post.audience')}</span>
      <Segmented items={[{ value: 'clubs', label: sw('post.toClubs') }, { value: 'public', label: sw('post.toPublic') }]} value={toClubs ? 'clubs' : 'public'} label={sw('post.audience')}
        onchange={(v) => (toClubs = v === 'clubs')} />
      {#if toClubs}<p class="hint">{sw('post.clubsNote')}</p>{/if}
    {/if}

    <Group footnote={sw('post.pinNote')}><Row title={sw('post.pin')} accessory="switch" checked={pinned} onchange={(on) => (pinned = on)} /></Group>
  </div>
  {/if}

  {#snippet footer()}
    {#if locked && !isCasting}<!-- no button: nothing to write yet -->
    {:else}<Button kind="primary" size="l" full loading={busy} disabled={uploading || (was ? !changed : !(title.trim() || body.trim() || photo))} onclick={submit}>{was ? t('common.save') : sw('post.publish')}</Button>{/if}
  {/snippet}
</Sheet>

<style>
  .stack { display: flex; flex-direction: column; gap: var(--s-3); }
  .stack > :global(section:last-child) { margin-top: var(--s-2); }
  .from { display: flex; align-items: center; gap: var(--s-2); font: 600 var(--fs-body)/1 var(--font-text); }
  .lbl { margin: var(--s-2) var(--s-4) -6px; font: 450 var(--fs-sub)/1.2 var(--font-text); color: var(--text-3); }
  .hint { margin: 0 var(--s-4); font: 450 var(--fs-sub)/1.4 var(--font-text); color: var(--text-3); }
  .when { display: grid; grid-template-columns: minmax(0, 1fr) 124px; gap: var(--s-3) var(--s-2); }
  .when :global(.fl > input[type="time"]) { padding: 0 var(--s-2) 0 var(--s-3); } /* the time in its narrow 124 px column */
  .err { margin: 0 var(--s-4); font: 450 var(--fs-sub)/1.35 var(--font-text); color: var(--danger-text); }
  .wrap { display: flex; flex-wrap: wrap; gap: var(--s-2); padding-block: var(--s-1); }

  .add { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 6px; height: 112px; border-radius: var(--r-group); color: var(--accent-text);
    background: var(--accent-soft); font: 600 var(--fs-body)/1 var(--font-text); }
  .add input { display: none; }
  .add.busy { opacity: 0.6; animation: pulse 1.1s ease-in-out infinite; }
  @keyframes pulse { 50% { opacity: 0.35; } }
  .shot { position: relative; }
  .shot img { width: 100%; aspect-ratio: 16 / 10; object-fit: cover; border-radius: var(--r-group); display: block; animation: in 360ms cubic-bezier(.2, .9, .25, 1) backwards; }
  @keyframes in { from { opacity: 0; transform: scale(0.96); } }
  .rm { position: absolute; top: var(--s-2); right: var(--s-2); }
</style>
