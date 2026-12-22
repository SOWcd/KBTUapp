<script lang="ts">
  import QrCode from '@lucide/svelte/icons/qr-code';
  import UsersRound from '@lucide/svelte/icons/users-round';
  import type { EventCard } from '../../lib/api';
  import { session } from '../../lib/state/session.svelte';
  import { sheets, registration } from '../../lib/state/sheets';
  import { t } from '../../lib/i18n/index.svelte';
  import Button from '../../ui/Button.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Poster from '../../ui/Poster.svelte';

  let { next, staff, ours, qrDay, openRow, when, going }: {
    next: EventCard; staff: boolean; ours: boolean; qrDay: boolean;
    openRow: (event: EventCard) => void;
    when: (event: EventCard) => string; going: (event: EventCard) => string;
  } = $props();
</script>

<!-- the event of the day as the Afisha shows it (the words on its cover; a tap: its organizer's screen), the door under it -->
<section class="day" aria-label={next.title}>
  <button class="cover theme-dark" onclick={() => openRow(next)}>
    <span class="art" aria-hidden="true"><Poster item={next} big radius={0} /></span>
    <i class="veil" aria-hidden="true"></i><i class="media-rim" aria-hidden="true"></i>
    <span class="words">
      <span class="when">{when(next)}</span>
      <span class="tt clamp-2">{next.title}</span>
      <span class="num going"><UsersRound size={14} strokeWidth={2.4} />{going(next)}</span>
    </span>
  </button>
  <!-- one we co-host: its people from our side (its cover opens it as a student sees it) -->
  {#if staff && !ours}<Group><Row icon={UsersRound} title={t('studio.attendees')} accessory="chevron" onclick={() => sheets.attendees(next.id)} /></Group>{/if}
  <!-- the event's one Check-in. Its organizers: the roll call's QR, the door and the team's. One we co-host: its
       door is our event team's alone (cohosts.py). Every member at the door: the door alone. A partner's event has
       no door of ours: its roll call -->
  {#if staff && ours || !next.guestHost && (qrDay || ours || staff)}<Button kind="primary" size="l" full onclick={() => registration(next, qrDay, session.me?.vol?.org, staff && ours, !next.guestHost)}>{#snippet icon()}<QrCode size={19} />{/snippet}{t('mk.title')}</Button>{/if}
</section>

<style>
  /* the event of the day: media, dark in both themes (.theme-dark: white words), the words on the cover over a clean scrim */
  .day { display: flex; flex-direction: column; gap: var(--s-3); }
  .cover { position: relative; isolation: isolate; overflow: hidden; display: flex; flex-direction: column; justify-content: flex-end; width: 100%; min-height: 216px;
    padding: 0; border-radius: var(--r-group); background: var(--media); box-shadow: var(--media-lift); text-align: left; transition: transform var(--t-fast) var(--ease); }
  .cover:active { transform: scale(0.985); }
  .art { position: absolute; inset: 0; z-index: -2; }
  .veil { position: absolute; inset: 0; z-index: -1; pointer-events: none; background: var(--media-scrim); }
  .words { display: flex; flex-direction: column; gap: 4px; padding: 88px var(--s-5) var(--s-5); pointer-events: none; text-shadow: var(--media-text-shadow); }
  .when { font: var(--type-sub); color: var(--text-2); }
  .tt { font: var(--type-section); letter-spacing: var(--track-section); color: var(--text); }
  .going { display: inline-flex; align-items: center; gap: 5px; margin-top: 2px; font: var(--type-label); color: var(--text-2); }

</style>
