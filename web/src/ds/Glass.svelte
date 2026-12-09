<script lang="ts">
  // The one glass recipe (DESIGN.md §6): a layer behind a floating control's content. The host is position: relative
  // (or fixed), isolation: isolate, and sets the radius; the glass takes it.
  let { thick = false }: { thick?: boolean } = $props();
</script>

<span class="gl" class:thick aria-hidden="true"></span>

<style>
  .gl {
    position: absolute; inset: 0; z-index: calc(var(--z-base) - 1); border-radius: inherit; pointer-events: none;
    background: var(--glass-thin-bg);
    -webkit-backdrop-filter: var(--glass-filter); backdrop-filter: var(--glass-filter);
    border: var(--hairline) solid var(--glass-border);
    box-shadow: var(--glass-highlight), var(--shadow-float);
  }
  .thick { background: var(--glass-thick-bg); }
</style>
