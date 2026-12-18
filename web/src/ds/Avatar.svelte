<script lang="ts">
  // A person or a club (DESIGN.md §10.13): the photo, or initials on surface-3; never a colour
  let { name, src, size = 'm', status = false }: { name: string; src?: string; size?: 'xs' | 's' | 'm' | 'l'; status?: boolean } = $props();
  const initials = $derived(name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase());
</script>

<span class="av {size}">
  {#if src}<img {src} alt={name} decoding="async" />{:else}<span class="ini" role="img" aria-label={name}>{initials}</span>{/if}
  {#if status}<span class="dot" aria-hidden="true"></span>{/if}
</span>

<style>
  .av { position: relative; display: inline-block; flex: none; }
  .av::after { content: ''; position: absolute; inset: 0; border-radius: var(--radius-full); border: var(--hairline) solid var(--color-separator); pointer-events: none; }
  img, .ini { display: grid; place-items: center; width: 100%; height: 100%; border-radius: var(--radius-full); object-fit: cover; background: var(--color-surface-3); color: var(--color-text-2); }
  .xs { width: var(--avatar-xs); height: var(--avatar-xs); font: var(--type-micro); }
  .s { width: var(--avatar-s); height: var(--avatar-s); font: var(--type-caption-strong); }
  .m { width: var(--avatar-m); height: var(--avatar-m); font: var(--type-callout-strong); }
  .l { width: var(--avatar-l); height: var(--avatar-l); font: var(--type-title-2); }
  .dot { position: absolute; z-index: var(--z-base); right: 0; bottom: 0; width: var(--dot-status); height: var(--dot-status); border-radius: var(--radius-full);
    background: var(--color-success); outline: calc(var(--hairline) * 2) solid var(--color-bg); }
</style>
