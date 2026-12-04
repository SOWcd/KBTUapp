<script lang="ts">
  // A brand's mark in KbtuMark's place and box: a branded build resolves every KbtuMark import to this file
  // (vite.config.ts `branded`), so KBTU's build never carries it and KbtuMark stays as its pictures were made from.
  let { size = 38 }: { size?: number } = $props();
</script>

<svg viewBox="0 0 28 24" width={size} height={Math.round((size * 24) / 28)} aria-hidden="true"><path fill="currentColor" d={__BRAND__?.mark} /></svg>
