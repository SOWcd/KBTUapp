<script lang="ts">
  import { statusLayer } from '../../lib/statusColor';
  // Studio → a new event or an edit, full screen, on the app's solid ground. One calm page does the common case: KRI
  // first (paste the announcement or say it in a few words: the card below fills in, and KRI asks only what is still
  // missing, in that same line; no second mode), the event's card itself with the name typed on its cover, one surface
  // with when, where and a few words, tickets, and the actions at the page's end (a small island floats up once it is
  // ready and that end is out of sight). Everything else is a named row that pushes its own page, as iOS Settings
  // does (Telegram's Back pops it; one Back, no Done). The cover is one photo aimed by itself (lib/photoFile autoFocus);
  // each format, the Feed's tall slide, the card and a list's thumbnail, can take its own crop or its own photo.
  // Publishing runs an instant check first (lib/eventCheck.ts: a trip once went out free while its text asked 7500
  // tenge) with a one-tap fix per note. A new event or a draft: "Publish" or "Draft"; a published one: "Save" (the
  // server tells registered people when the time or place moves). Leaving with changes asks. An official club's Vice+
  // can make it paid. A member without the "events" right makes a draft and sends it to the club's President
  // and Vices, who approve (it goes out) or return it with a reason (server organizing.submit_event).
  // Its parts: the state (editorState: the form, its rules in editorForm, KRI in editorKri), what is sent
  // (editorActions), and the pages (EventEditorKri, EventEditorPages, EventEditorMore, EventMediaFields, PlaceFields).
  import { keyboard } from '../../lib/state/keyboard.svelte';
  import { onMount, untrack } from 'svelte';
  import MemoAsksForm from './MemoAsks.svelte';
  import Trash from '@lucide/svelte/icons/trash-2';
  import ImagePlus from '@lucide/svelte/icons/image-plus';
  import MapPin from '@lucide/svelte/icons/map-pin';
  import VideoCall from '@lucide/svelte/icons/video';
  import Eye from '@lucide/svelte/icons/eye';
  import Sparkles from '@lucide/svelte/icons/sparkles';
  import AlignLeft from '@lucide/svelte/icons/align-left';
  import Ticket from '@lucide/svelte/icons/ticket';
  import Users from '@lucide/svelte/icons/users';
  import Clock from '@lucide/svelte/icons/clock';
  import Calendar from '@lucide/svelte/icons/calendar';
  import Flag from '@lucide/svelte/icons/flag';
  import Globe from '@lucide/svelte/icons/globe';
  import SlidersHorizontal from '@lucide/svelte/icons/sliders-horizontal';
  import ShieldCheck from '@lucide/svelte/icons/shield-check';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Notice from '../../ui/Notice.svelte';
  import Tag from '../../ui/Tag.svelte';
  import Poster from '../../ui/Poster.svelte';
  import Button from '../../ui/Button.svelte';
  import type { Id } from '../../lib/api';
  import { close, removeOverlay, hideChrome, say, type Overlay } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/staff';
  import { weekdayShort, dayMonthShort } from '../../lib/time';
  import { haptic } from '../../lib/tg';
  import { scale } from 'svelte/transition';
  import { backOut } from 'svelte/easing';
  import { grow } from '../../ui/grow';
  import type { Marked } from '../../lib/eventFill';
  import PlaceFields from './PlaceFields.svelte';
  import EventMediaFields from './EventMediaFields.svelte';
  import EventEditorKri from './EventEditorKri.svelte';
  import EventEditorPages from './EventEditorPages.svelte';
  import EventEditorMore from './EventEditorMore.svelte';
  import { Editor } from './editorState.svelte';
  import { giveBack, publish, remove, showPreview, submit } from './editorActions';

  let { overlay, org, id, staff = false }: { overlay: Overlay; org: Id; id?: Id; staff?: boolean } = $props();
  const ed = new Editor(untrack(() => ({ overlay, org, id, staff })));
  const f = $derived(ed.f);
  const err = $derived(ed.err);
  const ai = $derived(ed.kri.ai);
  let panel: HTMLDivElement;

  onMount(() => {
    ed.panel = panel;
    panel.animate([{ transform: 'translate3d(0,100%,0)' }, { transform: 'none' }], { duration: 380, easing: 'cubic-bezier(.2,.9,.25,1)' });
    if (id) ed.load(); else ed.restoreText();
    const chrome = hideChrome(false, true);
    return () => { ed.media.stop.abort(); chrome(); };
  });

  function leave() {
    if (ed.gone) return;
    ed.gone = true;
    const a = panel.animate([{ transform: 'none' }, { transform: 'translate3d(0,100%,0)' }], { duration: 260, easing: 'cubic-bezier(.4,0,1,1)', fill: 'forwards' });
    a.onfinish = () => removeOverlay(overlay.id);
  }
  // Back, ✕ or a swipe: leave at once, or ask first when something would be lost
  let asking = false;
  $effect(() => {
    if (!overlay.closing) return;
    if (ed.stack.length) { overlay.closing = false; ed.back(); return; } // an open page goes first (one Back)
    if (!ed.dirty) { leave(); return; }
    overlay.closing = false;
    if (asking) return;
    asking = true;
    sheets.ask({ title: t('ed.leaveAsk'), text: t('ed.leaveText'), ok: t('ed.leaveGo'), cancel: t('ed.stay'), danger: true }).then((yes) => { asking = false; if (yes) ed.closeClean(); });
  });

  // ---- the way out: the actions sit at the page's end, after the last card, where filling it in top to bottom
  // finishes. A small glass island with the main action floats up only once the event is ready to go and that end is
  // out of sight (never while typing, never for a Save with nothing changed)
  let finish = $state<HTMLElement>();
  let finishSeen = $state(true);
  $effect(() => {
    if (!finish) return;
    const io = new IntersectionObserver(([x]) => { finishSeen = x.isIntersecting; });
    io.observe(finish);
    return () => io.disconnect();
  });
  const island = $derived(ed.ready && !finishSeen && !ed.pick && !ed.loading && !keyboard.h && (ed.goKind !== 'save' || ed.dirty));
</script>

<!-- KRI filled this row: a quiet monochrome mark until the organiser touches it -->
{#snippet aiMark(k: Marked)}{#if ai.includes(k)}<span class="aim"><Sparkles size={14} strokeWidth={2.2} /></span>{/if}{/snippet}
<!-- a day on its chip: the weekday gives way on a narrow phone, the date never does -->
{#snippet day(ts: number | null)}{#if ts != null && Number.isFinite(ts)}<span class="wd">{`${weekdayShort(ts)}, `}</span>{dayMonthShort(ts)}{:else}—{/if}{/snippet}
{#snippet startAt()}
  <label class="tv">{@render day(ed.dayTs)}<input type="date" bind:value={ed.f.date} aria-label={sw('ed.date')} /></label>
  <label class="tv">{f.start || '—'}<input type="time" bind:value={ed.f.start} aria-label={sw('ed.start')} /></label>
{/snippet}
{#snippet endAt()}
  <label class="tv" class:ph={!f.endDate}>{@render day(ed.endDay)}<input type="date" bind:value={ed.f.endDate} min={f.date} aria-label={sw('ed.endDate')} /></label>
  <label class="tv" class:ph={!f.end}>{f.end || '—'}<input type="time" bind:value={ed.f.end} aria-label={sw('ed.end')} /></label>
{/snippet}
{#snippet placeMark()}{@render aiMark('place')}{#if f.placeUrl && !f.tba && !f.online}<Tag tone="success">{t('event.route')}</Tag>{/if}{/snippet}
{#snippet whenMark()}{@render aiMark('when')}{/snippet}
{#snippet aboutMark()}{@render aiMark('about')}{/snippet}

<!-- One solid page, the app's ground (no wash in the event's colour: that stays inside its cover). Top to bottom: the
     announcement that fills it, the event itself as the Afisha will show it (its name typed on the cover), the few facts
     every event needs on one surface, tickets, the rest behind two rows, and the way out at the end. Telegram's Back
     is the only Back: it pops a pushed page first, and asks before dropping changes. -->
<div class="panel" use:statusLayer={'page'} bind:this={panel} inert={ed.loading} style:--kbh="{keyboard.h}px" oninputcapture={ed.touch} onchangecapture={ed.touch} onclickcapture={ed.touch}>
  <div class="body scroll" inert={!!ed.pick}>
    {#if ed.kri.on}<EventEditorKri {ed} />{/if}

    {#if ed.review?.reason && ed.review.mine}<Notice tone="warning" text={t('rv.returned', { why: t(`rv.why.${ed.review.reason}`) })} />
    {:else if ed.review?.askedAt && ed.review.mine}<Notice tone="accent" text={sw('rv.waiting')} />
    {:else if ed.judge}<Notice tone="accent" text={sw('rv.from')} />{/if}

    <!-- the event as the Afisha shows it: the cover, the name typed on it, its line under the name; two round glass
         controls float over the picture (the preview, the cover's page) -->
    <div class="card" class:bad={ed.tried && err.title} class:marked={ai.includes('title')} class:busy={ed.media.uploading === 'cover'} style:--c={ed.tint}>
      <button class="art" onclick={() => ed.open('cover')} aria-label={sw('ed.cover')}><Poster item={ed.media.art} big radius={0} fmt="card" /></button>
      <i class="veil" aria-hidden="true"></i>
      <div class="tools">
        <button class="tool glass glass-pill" onclick={() => showPreview(ed)} aria-label={t('ed.preview')}><Eye size={18} /></button>
        <button class="tool glass glass-pill" onclick={() => ed.open('cover')}><ImagePlus size={18} /><span>{sw('ed.cover')}</span></button>
      </div>
      <div class="words">
        <textarea use:grow={4 * 34} class="name" oninput={() => ed.kri.unmark('title')} rows="1" bind:value={ed.f.title} maxlength="80" placeholder={t('ex.name')} aria-label={t('ex.name')} enterkeyhint="done"></textarea>
        <p class="line ellipsis">{ed.cardLine}</p>
      </div>
    </div>
    {#if ed.tried && err.title}<p class="err">{err.title}</p>{/if}
    <!-- whose event it is, one quiet line under the card; the full sentence on a tap -->
    {#if ed.asStaff}<button class="who" onclick={() => { haptic.tap(); say(t('mg.asStaff'), 'locked_3d'); }}><ShieldCheck size={14} strokeWidth={2.4} />
      <span class="ellipsis">{ed.clubNames[2] || ed.clubNames[0]} · {sw('ed.asAdmin')}</span></button>{/if}
    {#if ed.castLike}
      <!-- a casting made as an event (JCC): the club's recruitment does it properly -->
      <Notice tone="accent" text={sw('ed.castHint')} action={{ label: sw('ed.castOpen'), onclick: () => { close(overlay.id); sheets.roundSetup(org); } }} />
    {/if}

    <!-- what every event needs, on one surface: when it starts and ends (the phone's own pickers under each part),
         where, and a few words -->
    <div class="when" onchangecapture={() => ed.kri.unmark('when')}>
      <Group>
        <Row icon={Calendar} title={sw('ed.start')} trailing={startAt} detail={whenMark} />
        <Row icon={Flag} title={sw('ed.end')} trailing={endAt} />
        <Row icon={f.online ? VideoCall : MapPin} title={ed.placeVal || ''} placeholder={t('ex.placeAdd')} invalid={ed.tried && !!err.place} detail={placeMark} accessory="chevron" onclick={() => ed.open('place')} />
        <Row icon={AlignLeft} title={ed.aboutLine} placeholder={sw('ex.aboutAdd')} detail={aboutMark} accessory="chevron" onclick={() => ed.open('about')} />
      </Group>
    </div>
    {#if ed.tried && err.when}<p class="err">{err.when}</p>{/if}

    {#if ed.tickets}
      <Group caption={t('ex.tickets')} footnote={!ed.canPrice && !ed.isMeeting && !ed.member ? (ed.full ? sw('ed.paidRight') : sw('ed.paidOfficial')) : undefined}>
        {#if ed.canPrice}<Row icon={Ticket} title={t('ex.price')} value={ed.tried && ed.priceBad ? '' : ed.priceVal} invalid={ed.tried && ed.priceBad} accessory="chevron" onclick={() => ed.open('price')} />
        {:else}<Row icon={Ticket} title={t('ex.price')} value={ed.priceVal} />{/if}
        <Row icon={Users} title={sw('ed.seats')} value={ed.tried && err.seats ? '' : ed.seatsVal} invalid={ed.tried && !!err.seats} accessory="chevron" onclick={() => ed.open('seats')} />
        <Row icon={Clock} title={t('ex.regUntil')} value={ed.tried && err.reg ? '' : ed.regVal} invalid={ed.tried && !!err.reg} accessory="chevron" onclick={() => ed.open('reg')} />
      </Group>
    {/if}

    <Group>
      {#if !f.partner && !ed.plain || ed.school}<Row icon={Globe} title={t('ex.who')} value={ed.audienceVal} accessory="chevron" onclick={() => ed.open('who')} />{/if}
      <Row icon={SlidersHorizontal} title={t('ex.more')} value={ed.tried && ed.moreBad ? '' : ed.moreVal} invalid={ed.tried && ed.moreBad} accessory="chevron" onclick={() => ed.open('more')} />
    </Group>

    <!-- the way out, at the end of the form: the main action (a calm ink capsule), the draft beside it in the quiet fill -->
    <div class="finish" bind:this={finish}>
      {#if ed.member && ed.goKind === 'send'}<p class="dh">{sw('rv.sendHint')}</p>{/if}
      <Button kind="primary" size="l" full loading={ed.busy === ed.goKind} disabled={ed.goKind === 'save' && !ed.dirty} onclick={() => publish(ed)}>{ed.goLabel}</Button>
      {#if !ed.live && ed.goKind !== 'save' || ed.judge}
        <div class="alt">
          {#if !ed.live && ed.goKind !== 'save'}<Button kind="gray" full loading={ed.busy === 'draft'} disabled={!!ed.busy && ed.busy !== 'draft'} onclick={() => submit(ed, 'draft')}>{sw('ed.saveDraft')}</Button>{/if}
          {#if ed.judge}<Button kind="gray" full onclick={(ev) => giveBack(ed, ev)}>{t('rv.return')}</Button>{/if}
        </div>
      {/if}
    </div>

    {#if ed.saved?.status === 'draft' && (!ed.member || ed.review?.mine)}
      <Group><Row icon={Trash} title={sw('ed.delete')} tone="destructive" onclick={() => remove(ed)} /></Group>
    {/if}
  </div>

  {#if island}
    <!-- ready to go and the end out of sight: the main action floats up as a small island, never a bar -->
    <div class="dock"><div class="island glass glass-pill" in:scale={{ duration: 400, start: 0.6, easing: backOut }} out:scale={{ duration: 150, start: 0.9 }}>
      <Button kind="primary" loading={ed.busy === ed.goKind} onclick={() => publish(ed)}>{ed.goLabel}</Button>
    </div></div>
  {/if}

  <!-- a page pushed over the main one: one thing at a time; Telegram's Back pops it -->
  {#if ed.pick}
    {@const pick = ed.pick}
    {#key pick}
    <div class="page">
      <div class="pg scroll">
        {#if pick === 'cover' || ed.fmt && f.cover}
          <EventMediaFields bind:f={ed.f} media={ed.media} page={ed.fmt ?? 'cover'} open={ed.open} />
        {:else if pick === 'place'}
          <PlaceFields bind:f={ed.f} bind:choice={ed.placeChoice} error={ed.tried ? err.place : ''} tbaHint={sw('ed.tbaHint')} />
        {:else if pick === 'video'}
          <EventMediaFields bind:f={ed.f} media={ed.media} page="video" open={ed.open} />
        {:else if pick === 'memo'}
          <MemoAsksForm bind:memo={ed.f.memo} seats={f.cap === 'limited' ? f.seats : ''} date={f.date} flat />
        {:else if pick === 'about' || pick === 'price' || pick === 'seats' || pick === 'reg' || pick === 'who' || pick === 'check'}
          <EventEditorPages {ed} page={pick} />
        {:else if pick === 'more' || pick === 'form' || pick === 'vol' || pick === 'teams' || pick === 'partner' || pick === 'cohost'}
          <EventEditorMore {ed} page={pick} />
        {/if}
      </div>
    </div>
    {/key}
  {/if}
</div>

<style>
  /* the app's own ground, solid: the event's colour stays inside its cover */
  .panel { position: absolute; inset: 0; z-index: var(--z-sheet); display: flex; flex-direction: column; overflow: hidden; background: var(--bg);
    --up: max(0px, var(--kbh, 0px) - var(--safe-bottom)); }

  /* the main page and a pushed one: surfaces on a 16 px rhythm, up to the screen's edge under Telegram's buttons */
  .body, .pg { position: relative; flex: 1; min-height: 0; display: flex; flex-direction: column; gap: var(--s-4);
    padding: calc(max(48px, var(--top)) + var(--s-2)) var(--gutter) calc(var(--safe-bottom) + var(--s-8) + var(--up)); }
  .body > :global(*), .pg > :global(*) { flex-shrink: 0; } /* a scrolling column must not squeeze its rows */
  .body > :global(section:not(.kri)), .pg > :global(section) { margin-top: var(--s-1); }
  .err { margin: calc(var(--s-2) * -1) var(--s-4) 0; font: 450 var(--fs-sub)/1.3 var(--font-text); color: var(--danger-text); }
  .aim { display: inline-flex; color: var(--text-2); }

  /* the event's cover, as the Afisha card: the words on the picture itself over a clean dark scrim, no box */
  .card { position: relative; isolation: isolate; overflow: hidden; display: flex; flex-direction: column; justify-content: flex-end; min-height: 216px;
    border-radius: var(--r-group); background: var(--c); box-shadow: var(--shadow-card), var(--card-rim); transition: opacity var(--t-base) var(--ease); }
  .card.busy { opacity: 0.6; }
  .card.bad { box-shadow: inset 0 0 0 1.5px var(--danger); }
  .card.marked:not(.bad) { box-shadow: var(--shadow-card), inset 0 0 0 1px var(--text-2); }
  .art { position: absolute; inset: 0; z-index: -2; }
  .art:active { transform: none; }
  .veil { position: absolute; inset: 0; z-index: -1; pointer-events: none; background: linear-gradient(to top, rgba(0, 0, 0, 0.74), rgba(0, 0, 0, 0.28) 48%, rgba(0, 0, 0, 0) 76%); }
  .tools { position: absolute; top: var(--s-3); right: var(--s-3); display: flex; gap: var(--s-2); }
  .tool { display: inline-flex; align-items: center; justify-content: center; gap: 6px; min-width: 38px; height: 38px; padding: 0 var(--s-3); border-radius: var(--r-full);
    color: var(--text); font: 600 var(--fs-sub)/1 var(--font-text); }
  .tool:active { transform: scale(0.94); }
  .words { display: flex; flex-direction: column; gap: 2px; padding: 72px var(--s-5) var(--s-5); pointer-events: none; }
  .name { pointer-events: auto; width: 100%; resize: none; field-sizing: content; min-height: 1.18em; padding: 0; background: none; border-radius: var(--r-xs);
    color: var(--on-accent); font: 700 var(--fs-t1)/1.18 var(--font-display); letter-spacing: -0.02em; text-shadow: 0 1px 12px rgba(0, 0, 0, 0.35); }
  .name::placeholder { color: rgba(255, 255, 255, 0.62); }
  .line { font: 500 var(--fs-body)/1.3 var(--font-text); color: rgba(255, 255, 255, 0.82); }
  .who { align-self: center; max-width: 100%; display: inline-flex; align-items: center; gap: 5px; padding: 2px var(--s-2); margin-top: calc(var(--s-2) * -1);
    font: 500 var(--fs-sub)/1.3 var(--font-text); color: var(--text-2); }

  /* the start and the end: the day and the time as two small fills, the phone's picker under each */
  .tv { position: relative; flex: none; padding: 7px var(--s-2); border-radius: var(--r-xs); background: var(--fill); color: var(--text); font: 600 var(--fs-body)/1 var(--font-text); white-space: nowrap; }
  .tv input { position: absolute; inset: 0; width: 100%; opacity: 0; }
  .tv.ph { color: var(--text-3); } /* nothing chosen: the end's day as it follows from the start */
  .when :global(.end) { display: inline-flex; align-items: center; gap: 6px; }
  .when :global(.tt) { white-space: nowrap; } /* "Start" whole beside its two chips */
  @media (max-width: 359px) { .wd { display: none; } }

  /* the way out at the form's end; the island that floats up while that end is out of sight */
  .finish { display: flex; flex-direction: column; gap: var(--s-2); margin-top: var(--s-2); }
  .alt { display: flex; gap: var(--s-2); }
  .dh { align-self: center; padding: 0 var(--s-4); text-align: center; font: 500 var(--fs-cap)/1.3 var(--font-text); color: var(--text-2); }
  .dock { position: absolute; left: 0; right: 0; bottom: calc(var(--safe-bottom) + var(--s-3)); z-index: 2; display: flex; justify-content: center; pointer-events: none; }
  .island { padding: 6px; border-radius: var(--r-full); pointer-events: auto; }

  /* a pushed page: the same solid ground, in from the right as iOS pushes */
  .page { position: absolute; inset: 0; z-index: 1; display: flex; flex-direction: column; background: var(--bg);
    animation: push 340ms var(--ease-spring) backwards; }
  @keyframes push { from { transform: translate3d(100%, 0, 0); } }
  :global(html.lowfx) .page { animation: none; }
</style>
