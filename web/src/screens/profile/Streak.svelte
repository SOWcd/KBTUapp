<script lang="ts">
  // The weeks-in-a-row flame (a student's idea, Nov 27): the current run of weeks with a check-in, the number big
  // by a flame; on my Profile my friends' flames beside mine (the Friends page's rows carry them: no request of its own).
  // The flame opens the Streak medal; the right half (my friends' faces, a cup with none lit) opens the streak board (StreakSheet).
  // Nothing shows at zero: an empty flame reads as a reproach.
  import type { Achievement, FriendRow } from '../../lib/api';
  import { t, tn } from '../../lib/i18n/index.svelte';
  import { achItem } from '../../lib/awards';
  import { sheets } from '../../lib/state/sheets';
  import { haptic } from '../../lib/tg';
  import { count } from '../../lib/stats';
  import { onMount } from 'svelte';
  import Trophy from '@lucide/svelte/icons/trophy';
  import { loadBoard } from '../../lib/state/data.svelte';
  import Avatar from '../../ui/Avatar.svelte';
  import Emoji from '../../ui/Emoji.svelte';

  let { a, mine = false, friends = [] }: { a: Achievement; mine?: boolean; friends?: FriendRow[] } = $props();
  const now = $derived(a.now ?? 0);
  // the medal's tier (0..4) counts only while the run is alive
  const tier = $derived(now ? Math.min(a.level ?? 0, a.levels.length) : 0);
  // the longest runs first, three at most: the card stays one line on a 320 px phone
  const lit = $derived(friends.filter((f) => (f.streak ?? 0) > 0).sort((x, y) => y.streak! - x.streak!).slice(0, 3));
  // my own flame drawn, by its tier, once a mount (the counters: which tiers people reach, and who taps it)
  // and the board read ahead, so its sheet opens full
  onMount(() => { if (mine && (now > 0 || lit.length)) { count(`streak.t${tier as 0 | 1 | 2 | 3 | 4}`); void loadBoard(true); } });
</script>

{#if now > 0 || lit.length}
  <!-- two taps: my flame opens the medal, my friends' faces their list (StreakSheet) -->
  <div class="streak surface" data-away>
    <button class="me" class:off={!now} onclick={() => { haptic.tap(); if (mine) count('streak.tap'); sheets.award(achItem(a), mine); }}
      aria-label={`${t('ach.streak.name')}: ${now} ${tn('streak.weeks', now)}`}>
      <span class="fl" aria-hidden="true"><Emoji name="fire_3d" size={30} /></span>
      <b class="n num">{now}</b>
      <span class="tx">
        <span class="lb">{tn('streak.weeks', now)}</span>
        <!-- the medal's ladder (2, 4, 8, 16 weeks): the tier reads without relying on colour -->
        <span class="pips" aria-hidden="true">{#each a.levels as _, i (i)}<i class:on={i < tier}></i>{/each}</span>
      </span>
    </button>
    {#if lit.length || mine}
      <button class="fr" onclick={() => { haptic.tap(); sheets.streaks(); }} aria-label={lit.length ? `${t('streak.friends')}: ${lit.map((f) => f.streak).join(', ')}` : t('streak.board')}>
        {#each lit as f (f.person.id)}
          <span class="f"><Avatar person={f.person} size={28} tappable={false} /> <i class="num">{f.streak}</i></span>
        {/each}
        {#if !lit.length}<span class="cup"><Trophy size={20} strokeWidth={2} /></span>{/if}
      </button>
    {/if}
  </div>
{/if}

<style>
  /* one ink: the flame is the only warm thing on the card, the medal's tier reads by its marks */
  .streak { display: flex; align-items: stretch; justify-content: space-between; width: 100%; white-space: nowrap; }
  /* each half answers its own tap; the padding is theirs, so every point of the card is one of the two */
  .me:active, .fr:active { transform: scale(0.96); }

  .me { flex: 1; display: flex; align-items: center; gap: var(--s-2); min-width: 0; padding: var(--s-3) 6px var(--s-3) 14px; text-align: left; }
  .fl { display: flex; flex: none; animation: sway 4.6s ease-in-out infinite; transform-origin: 50% 90%; }
  .off .fl { animation: none; opacity: 0.45; filter: grayscale(1); }
  .n { flex: none; font: 800 var(--fs-t1)/1 var(--font-display); letter-spacing: -0.03em; }
  .tx { display: flex; flex-direction: column; gap: 5px; min-width: 0; }
  .lb { overflow: hidden; text-overflow: ellipsis; font: 600 var(--fs-sub)/1.2 var(--font-text); color: var(--text-2); }
  .pips { display: flex; gap: 3px; }
  .pips i { width: 8px; height: 3px; border-radius: var(--r-full); background: var(--fill-2); }
  .pips i.on { background: var(--text); }

  .fr { display: flex; align-items: center; gap: 10px; flex-shrink: 0; padding: var(--s-3) 14px var(--s-3) 6px; }
  .cup { display: flex; justify-content: center; min-width: 24px; color: var(--text-2); }
  .f { position: relative; display: flex; }
  .f i { position: absolute; right: -6px; bottom: -4px; display: flex; align-items: center; justify-content: center; min-width: 18px; height: fit-content; min-height: 18px; padding: 2px 5px;
    border-radius: var(--r-full); background: var(--surface-3); color: var(--text); font: 700 var(--fs-micro)/1 var(--font-text); font-style: normal;
    box-shadow: 0 0 0 2px var(--surface-solid); }

  @keyframes sway { 0%, 100% { transform: none; } 50% { transform: scale(1.03) rotate(-1.5deg); } }
  @media (prefers-reduced-motion: reduce) { .fl { animation: none; } }
  :global(html.lowfx) .fl { animation: none; }
</style>
