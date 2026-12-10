<script lang="ts">
  import Button from './Button.svelte';
  import Icon, { type IconName } from './Icon.svelte';

  let { icon, title, text, action, onaction }: { icon: IconName; title: string; text?: string; action?: string; onaction?: () => void } = $props();
</script>

<div class="empty">
  <span class="ico"><Icon name={icon} size="xl" /></span>
  <h3>{title}</h3>
  {#if text}<p>{text}</p>{/if}
  {#if action}<span class="cta"><Button onclick={onaction}>{action}</Button></span>{/if}
</div>

<style>
  .empty { display: flex; flex-direction: column; align-items: center; text-align: center; gap: var(--space-2); padding: var(--space-8) var(--gutter); }
  .ico { color: var(--color-text-3); margin-bottom: var(--space-2); }
  h3 { margin: 0; font: var(--type-headline); color: var(--color-text-1); text-wrap: balance; }
  p { margin: 0; max-width: var(--menu-max-w); /* 280, the spec's width for this text */ font: var(--type-callout); color: var(--color-text-2); }
  .cta { margin-top: var(--space-4); }
</style>
