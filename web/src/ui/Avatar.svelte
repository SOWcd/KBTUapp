<script lang="ts">
  // Avatar: the person's own photo or Telegram's (never the portal photo). Tapping it opens the universal profile card.
  import Founder from './Founder.svelte';
  import { sheets } from '../lib/state/sheets';
  import { prefetchPerson } from '../lib/state/data.svelte';
  import { touchAhead } from '../lib/touch';
  import { haptic } from '../lib/tg';

  type P = { birthdayToday?: boolean; id?: number; name: string; avatar?: string | null; founder?: boolean; mark?: 'idea' | null };
  let { person, size = 40, tappable = true, ring = false, eager = false }: { person: P; size?: number; tappable?: boolean; ring?: boolean; eager?: boolean } = $props();

  const initials = $derived(person.name.split(/\s+/).map((w) => w[0] ?? '').join('').slice(0, 2).toUpperCase());
  // one tonal ramp (tokens.css --av-1..5): people stay apart by a step of slate, never by a loud hue
  const tone = $derived(`var(--av-${(person.id ?? person.name.length) % 5 + 1})`);
  let broken = $state(false);
  const can = $derived(tappable && person.id != null);

  function tap(e: MouseEvent) {
    if (!can) return;
    e.stopPropagation();
    haptic.tap();
    sheets.person(person.id!);
  }
</script>

{#snippet face()}
  {#if person.avatar && !broken}
    <!-- the person's tone under the photo while it loads (his own profile showed a white square first) -->
    <img draggable="false" src={person.avatar} alt="" width={size} height={size} decoding={eager ? 'sync' : 'async'} loading={eager || size >= 64 ? 'eager' : 'lazy'} style="background:{tone}"
      onerror={() => (broken = true)} />
  {:else}
    <!-- the initials stand in for the photo, a picture of the person (its img is alt=""), not a label: drawn by CSS so
         a button's name stays the person's name (axe's label-in-name, issue 362) -->
    <span class="ini" style="background:{tone};font-size:{Math.round(size * 0.38)}px" data-ini={initials} aria-hidden="true"></span>
  {/if}
  {#if (person.founder || person.mark === 'idea') && size >= 28}<span class="seal"><Founder size={Math.max(14, Math.round(size * 0.36))} idea={!person.founder} /></span>{/if}
{/snippet}

{#if can}
  <button class="av" class:ring class:is-birthday={person.birthdayToday === true} style="width:{size}px;height:{size}px" onclick={tap} onpointerdown={(ev) => touchAhead(ev, () => prefetchPerson(person.id!))} aria-label={person.name}>{@render face()}</button>
{:else}
  <span class="av" class:ring class:is-birthday={person.birthdayToday === true} style="width:{size}px;height:{size}px">{@render face()}</span>
{/if}

<style>
  .av { position: relative; display: inline-flex; flex: none; border-radius: 50%; }
  .av img, .ini { width: 100%; height: 100%; border-radius: 50%; object-fit: cover; background: var(--surface-2); }
  .ini { display: flex; align-items: center; justify-content: center; color: var(--av-ink); font-weight: 600; letter-spacing: -0.02em; }
  .ini::before { content: attr(data-ini); }
  .ring { box-shadow: 0 0 0 2px var(--bg), 0 0 0 3.5px var(--accent); }
  .seal { position: absolute; right: -3px; bottom: -3px; }
  button.av { transition: transform var(--t-fast) var(--ease); }
  button.av:active { transform: scale(0.94); }
</style>
