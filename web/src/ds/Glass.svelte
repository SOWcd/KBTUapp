<script lang="ts">
  // The one glass recipe (DESIGN.md §6): a layer behind a floating control's content.
  // The host sets position: relative (or fixed), isolation: isolate and the radius; the glass inherits it.
  // `thick` = G3 (sheet, menu): near-opaque, uniform faint rim.
  // Default (thin) = G1/G2 (islands, top controls): translucent, bright top highlight, inner depth.
  let { thick = false }: { thick?: boolean } = $props();
</script>

<span class="gl" class:thick aria-hidden="true"></span>

<style>
  .gl {
    position: absolute; inset: 0; z-index: calc(var(--z-base) - 1); border-radius: inherit; pointer-events: none;
    background: var(--glass-thin-bg);
    -webkit-backdrop-filter: var(--glass-filter); backdrop-filter: var(--glass-filter);
    border: var(--hairline) solid var(--glass-border);
    box-shadow: var(--glass-highlight), var(--glass-inner), var(--shadow-float);
  }
  .thick {
    background: var(--glass-thick-bg);
    box-shadow: var(--glass-highlight), var(--shadow-float);
  }
</style>
