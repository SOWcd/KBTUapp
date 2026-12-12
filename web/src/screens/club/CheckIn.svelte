<script lang="ts">
  // An event's one Check-in (owner, Dec 11: one button at the event, nothing beside it). Two choices, each a switch:
  // who, on top: Guests | Team; how: QR | Scanner. It opens on Guests + QR: the event's roll call (Roll.svelte), its
  // rotating code on this phone; a guest's own camera reads it and they are in, a free event seating whoever has no
  // seat yet on the spot (server roll.came). Scanner: this phone reads their ticket or badge (Scanner.svelte, the door's
  // rules). Team: the club's own roll call, the same two ways (its Scanner reads a badge onto the board).
  //   roll   may run the roll calls (the club's events right): the QR that checks in, and Team
  //   scan   may work the door's scanner;  names, qr, only: the scanner's own (Scanner.svelte)
  // Without `roll` the QR is the entrance's (a guest's camera opens their ticket for the scanner), and it opens on
  // the scanner: a helper's job. One way and no Team: no switch at all.
  // The look still being chosen (lib/variant.ts `checkin`): `dock`, QR | Scanner in a capsule at the thumb, or `top`,
  // both switches stacked on top.
  import { untrack } from 'svelte';
  import QrCode from '@lucide/svelte/icons/qr-code';
  import ScanLine from '@lucide/svelte/icons/scan-line';
  import ScanQrCode from '@lucide/svelte/icons/scan-qr-code';
  import type { Id } from '../../lib/api';
  import type { Overlay } from '../../lib/state/ui.svelte';
  import { eventById } from '../../lib/state/data.svelte';
  import { telegramAppLink } from '../../lib/links';
  import { QR_TONE, QR_LOOK, skinOf } from '../../lib/awards';
  import { variant } from '../../lib/variant';
  import { t } from '../../lib/i18n/index.svelte';
  import { haptic } from '../../lib/tg';
  import Pane from '../../ui/Pane.svelte';
  import Segmented from '../../ui/Segmented.svelte';
  import Qr from '../../ui/Qr.svelte';
  import LookMark from '../../ui/LookMark.svelte';
  import OrgLogo from '../../ui/OrgLogo.svelte';
  import Roll from './Roll.svelte';
  import Scanner from './Scanner.svelte';

  let { overlay, id, roll = false, scan = true, names = false, qr = false, only = false, ondone }:
    { overlay: Overlay; id: Id; roll?: boolean; scan?: boolean; names?: boolean; qr?: boolean; only?: boolean; ondone?: () => void } = $props();

  type Who = 'guests' | 'team';
  type Way = 'qr' | 'scan';
  const e = $derived(eventById(id));
  const dock = variant('checkin') === 'dock';
  const team = $derived(roll && !!e);
  let who = $state<Who>('guests');
  let way = $state<Way>(untrack(() => (roll || !scan ? 'qr' : 'scan')));
  // the guests' QR: the roll call's, else the entrance's (the door screen's)
  const both = $derived(who === 'team' || ((roll || qr) && scan));
  const eskin = $derived(e?.org ? skinOf(e.org) : undefined); // the entrance QR wears the club's look, as its tickets do
  function toWho(w: Who) { haptic.tap(); if (w === 'guests' && !scan) way = 'qr'; }
  const whos = $derived([{ value: 'guests' as Who, label: t('evr.guests') }, { value: 'team' as Who, label: t('evr.team') }]);
  const ways = $derived([{ value: 'qr' as Way, label: 'QR', icon: QrCode }, { value: 'scan' as Way, label: t('studio.scanner'), icon: ScanLine }]);
  // no large title of its own (the switch is the page's head): the capsule names it from the start
  $effect(() => { if (overlay.quiet) overlay.quiet = false; });
</script>

{#snippet how()}<Segmented items={ways} bind:value={way} label={t('mk.title')} onchange={() => haptic.tap()} />{/snippet}

<Pane {overlay} title={t('mk.title')} icon={ScanQrCode} bare>
  <div class="ci" class:dock>
    {#if team || (!dock && both)}
      <header class="top">
        {#if team}<Segmented items={whos} bind:value={who} label={t('mk.title')} onchange={toWho} />{/if}
        {#if !dock && both}{@render how()}{/if}
      </header>
    {/if}

    {#if who === 'team' && e}
      <Roll {overlay} org={e.org.id} embed {way} />
    {:else if way === 'scan'}
      <Scanner {overlay} {id} {names} {qr} {only} {ondone} />
    {:else if roll}
      <Roll {overlay} event={id} embed />
    {:else}
      <!-- the entrance's QR: a guest's own camera opens the app on their ticket (tk_: no ticket -> the event, its sign-up) -->
      <div class="entry">
        <div class="plate"><Qr text={telegramAppLink(`tk_${id}`)} tone={eskin ? QR_LOOK[eskin] : QR_TONE}>{#if eskin}<LookMark look={eskin} />{:else if e?.org}<OrgLogo org={e.org} />{/if}</Qr></div>
        <p class="t-foot">{t('mk.entryHint')}</p>
      </div>
    {/if}

    {#if dock && both}<nav class="ways" aria-label={t('mk.title')}>{@render how()}</nav>{/if}
  </div>
</Pane>

<style>
  .ci { display: flex; flex-direction: column; gap: var(--gap-group); }
  .top { display: flex; flex-direction: column; gap: var(--s-2); }
  /* the dock: the page is at least the screen, so the capsule rests at its foot and holds there while a long board
     scrolls under it (sticky: it keeps its own room, no row ends up beneath it). 28 px into the pane's 40 px tail: it
     sits 12 px over the home bar, where the tab bar does. Solid, no blur: a list scrolls under it. */
  .ci.dock { min-height: calc(var(--app-h, 100dvh) - var(--page-top) - var(--safe-bottom) - 12px); margin-bottom: -28px; }
  .ways { position: sticky; bottom: calc(var(--safe-bottom) + 12px); z-index: var(--z-sticky); align-self: center; width: min(100%, 264px); margin-top: auto;
    --ctl-s: 48px; border-radius: var(--r-full); background: var(--surface-solid); box-shadow: 0 0 0 0.5px var(--line-2), var(--elev-3); }
  .entry { display: grid; justify-items: center; gap: var(--s-3); padding-top: var(--s-4); }
  .plate { width: min(78vw, 300px); aspect-ratio: 1; padding: var(--s-4); border-radius: var(--r-l); background: white; }
  .entry p { margin: 0; max-width: 30ch; text-align: center; color: var(--text-3); }
</style>
