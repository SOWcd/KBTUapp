<script lang="ts">
  import type { ChessTheme } from '../../lib/api/chess';

  let { theme }: { theme: ChessTheme } = $props();
</script>

<span class="swatch" data-chess-theme={theme} aria-hidden="true"></span>

<style>
  .swatch {
    display: block; width: 36px; height: 32px; flex: none; border-radius: var(--r-xs);
    border: 1px solid var(--chess-frame);
    background: repeating-conic-gradient(var(--chess-light) 0 25%, var(--chess-dark) 0 50%) 0 0 / 16px 16px;
  }
</style>
