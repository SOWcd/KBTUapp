<script lang="ts">
  // The final component's shape while it loads (DESIGN.md §10.16): a text line (width as a share), a circle, a thumb, a cover
  let { shape = 'line', width = '100%', label }: { shape?: 'line' | 'title' | 'avatar' | 'thumb' | 'cover' | 'hero'; width?: string; label?: string } = $props();
</script>

<span class="sk {shape}" style:--w={width} role={label ? 'status' : undefined} aria-label={label} aria-hidden={label ? undefined : 'true'}></span>

<style>
  .sk { position: relative; display: block; overflow: hidden; background: var(--color-fill-1); }
  .sk::after { content: ''; position: absolute; inset: 0; background: var(--shimmer-gradient); background-size: 200% 100%; animation: sweep var(--shimmer-dur) linear infinite; }
  @keyframes sweep { from { background-position: 100% 0; } to { background-position: -100% 0; } }
  /* a text line: the type's own height, so a skeleton paragraph is the paragraph's height */
  .line, .title { width: var(--w); border-radius: var(--radius-xs); }
  .line { height: calc(var(--space-4) + var(--space-0-5)); margin: var(--space-1) 0; }
  .title { height: calc(var(--space-6) + var(--space-0-5)); margin: var(--space-1) 0; }
  .avatar { width: var(--avatar-m); height: var(--avatar-m); border-radius: var(--radius-full); flex: none; }
  .thumb { width: var(--thumb); height: var(--thumb); border-radius: var(--radius-xs); flex: none; }
  .cover { width: 100%; aspect-ratio: var(--ratio-wide); border-radius: var(--radius-lg); }
  .hero { width: 100%; aspect-ratio: var(--ratio-hero); border-radius: var(--radius-lg); }
</style>
