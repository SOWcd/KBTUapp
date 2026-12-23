<script lang="ts">
  // The one glass recipe (DESIGN.md §6): a layer behind a floating control's content.
  // The host sets position: relative (or fixed), isolation: isolate and the radius; the glass inherits it.
  // `thick` = G3 (sheet, menu): near-opaque, uniform faint rim.
  // Default (thin) = G1/G2 (islands, top controls): translucent, bright lit-edge rim, inner depth.
  let { thick = false }: { thick?: boolean } = $props();
</script>

<span class="gl" class:thick aria-hidden="true"></span>

<style>
  .gl {
    position: absolute; inset: 0; z-index: calc(var(--z-base) - 1); border-radius: inherit; pointer-events: none;
    background: var(--glass-thin-bg);
    -webkit-backdrop-filter: var(--glass-filter); backdrop-filter: var(--glass-filter);
    box-shadow: var(--glass-highlight), var(--glass-inner), var(--shadow-float);
  }
  /* the rim: a gradient ring brighter at the lit edge, using the proven mask-composite hollow technique
     (ui/base.css .glass::after does the same). padding = rim width; mask cuts the content-box hole */
  .gl::after {
    content: ''; position: absolute; inset: 0; border-radius: inherit; pointer-events: none;
    padding: var(--hairline);
    background: var(--glass-rim);
    -webkit-mask: var(--glass-rim-mask);
    -webkit-mask-composite: xor;
    mask: var(--glass-rim-mask);
    mask-composite: exclude;
  }
  .thick {
    background: var(--glass-thick-bg);
    box-shadow: var(--glass-highlight), var(--shadow-float);
  }
  /* thick glass: uniform faint rim instead of the gradient */
  .thick::after { background: var(--glass-border); }
</style>
