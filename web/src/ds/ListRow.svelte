<script lang="ts">
  import type { Snippet } from 'svelte';
  import Avatar from './Avatar.svelte';
  import Cover from './Cover.svelte';
  import Icon, { type IconName } from './Icon.svelte';

  // One row (DESIGN.md §10.9). Pressable when it has href/onclick; with `toggle` the whole row is the Switch.
  let { title, subtitle, icon, avatar, thumb, value, chevron = false, toggle = $bindable(), inline = false, danger = false, disabled = false, href, onclick, trailing }: {
    title: string; subtitle?: string; icon?: IconName; avatar?: { name: string; src?: string }; thumb?: { src?: string; alt: string; monogram?: string };
    value?: string; chevron?: boolean; toggle?: boolean; inline?: boolean; danger?: boolean; disabled?: boolean; href?: string; onclick?: (e: MouseEvent) => void; trailing?: Snippet;
  } = $props();
  const lead = $derived(icon ? 'icon' : avatar ? 'avatar' : thumb ? 'thumb' : 'none');
</script>

{#snippet body()}
  {#if icon}<span class="lead"><Icon name={icon} /></span>
  {:else if avatar}<Avatar name={avatar.name} src={avatar.src} size="m" />
  {:else if thumb}<span class="thumb"><Cover src={thumb.src} alt={thumb.alt} monogram={thumb.monogram} ratio="compact" round="xs" /></span>{/if}
  <span class="mid">
    <span class="title">{title}</span>
    {#if subtitle}<span class="sub">{subtitle}</span>{/if}
  </span>
  {#if value}<span class="value">{value}</span>{/if}
  {@render trailing?.()}
  {#if toggle !== undefined}
    <input type="checkbox" role="switch" class="tgl" bind:checked={toggle} {disabled} />
  {/if}
  {#if chevron}<span class="chv"><Icon name="chevron-right" size="s" /></span>{/if}
{/snippet}

{#if toggle !== undefined}
  <label class="row lead-{lead}" class:tall={!!subtitle} class:inline class:danger class:disabled>{@render body()}</label>
{:else if href && !disabled}
  <a class="row tap lead-{lead}" class:tall={!!subtitle} class:danger {href}>{@render body()}</a>
{:else if onclick}
  <button type="button" class="row tap lead-{lead}" class:tall={!!subtitle} class:danger {disabled} {onclick}>{@render body()}</button>
{:else}
  <div class="row lead-{lead}" class:tall={!!subtitle} class:danger>{@render body()}</div>
{/if}

<style>
  .row {
    --inset: var(--space-4);
    position: relative; display: flex; align-items: center; gap: var(--space-3); width: 100%; min-height: var(--row-h); padding: var(--space-2) var(--space-4);
    margin: 0; border: 0; background: transparent; color: var(--color-text-1); text-align: start; text-decoration: none; font: var(--type-body);
    -webkit-tap-highlight-color: transparent; transition: background-color var(--dur-instant) var(--ease-standard);
  }
  .tall { min-height: var(--row-h-lg); }
  .inline { display: inline-flex; width: auto; min-height: var(--size-hit); padding: 0; gap: var(--space-2); font: var(--type-caption); }
  .inline .mid { flex: none; }
  .lead-icon { --inset: calc(var(--space-4) + var(--icon-l) + var(--space-3)); }
  .lead-avatar { --inset: calc(var(--space-4) + var(--avatar-m) + var(--space-3)); }
  .lead-thumb { --inset: calc(var(--space-4) + var(--thumb) + var(--space-3)); }
  .tap, label.row { cursor: pointer; }
  .tap:active, label.row:active { background: var(--color-fill-1); }
  .tap:focus-visible { outline: none; box-shadow: var(--focus-ring); }
  .disabled, .row:disabled { opacity: var(--disabled-opacity); pointer-events: none; }
  /* the hairline, inset to the text, between rows of a group */
  :global(.ds-group) > .row:not(:last-child)::after { content: ''; position: absolute; left: var(--inset); right: 0; bottom: 0; border-bottom: var(--hairline) solid var(--color-separator); }
  .lead { display: inline-flex; color: var(--color-text-2); }
  .thumb { width: var(--thumb); flex: none; }
  .mid { display: flex; flex-direction: column; flex: 1; min-width: 0; }
  .title { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .danger .title { color: var(--color-danger); }
  .sub { font: var(--type-callout); color: var(--color-text-2); display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
  .value { font: var(--type-callout); color: var(--color-text-2); white-space: nowrap; font-variant-numeric: tabular-nums; }
  .chv { display: inline-flex; color: var(--color-text-3); }
  .tgl {
    position: relative; flex: none; width: var(--switch-w); height: var(--switch-h); margin: 0; border-radius: var(--radius-full);
    background: var(--color-fill-3); -webkit-appearance: none; appearance: none; cursor: pointer; transition: background-color var(--dur-fast) var(--ease-standard);
  }
  .tgl::after {
    content: ''; position: absolute; top: var(--space-0-5); left: var(--space-0-5); width: calc(var(--switch-h) - var(--space-1)); aspect-ratio: 1;
    border-radius: var(--radius-full); background: var(--color-segment-thumb); box-shadow: var(--shadow-thumb);
    transition: transform var(--dur-fast) var(--ease-standard);
  }
  .tgl:checked { background: var(--color-accent); }
  .tgl:checked::after { background: var(--color-on-accent); transform: translateX(calc(var(--switch-w) - var(--switch-h))); }
  .tgl:focus-visible { outline: none; box-shadow: var(--focus-ring); }
</style>
