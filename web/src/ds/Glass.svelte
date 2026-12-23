<script lang="ts">
  // The app's one glass (ui/base.css .glass, ui/tokens.css --glass-*) as a layer behind a floating control's content,
  // for a host that draws its own ::before/::after. The host is positioned and isolated and sets the radius.
</script>

<span class="gl glass glass-pill" aria-hidden="true"></span>

<style>
  .gl { position: absolute; inset: 0; z-index: calc(var(--z-base) - 1); border-radius: inherit; pointer-events: none; }
</style>
