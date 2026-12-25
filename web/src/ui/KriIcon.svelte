<script module lang="ts">
  // The assistant's mark, wherever it stands for KRI (the corner button, the capsule, "Ask KRI" rows, its badge, its
  // face in a thread): a drop-in for a Lucide icon. Today's is the sparkle; a device with the ?kri= switch (lib/ux.ts)
  // shows one of three looks, their drawing a lazy chunk so the start carries none of it.
  // shortcut: a link switch; once he picks, the winner is drawn here and the sparkle, the other two and the switch go.
  import type { Component } from 'svelte';
  import Sparkles from '@lucide/svelte/icons/sparkles';
  import { kriIcon } from '../lib/ux';

  let Looks = $state<Component<{ look: '1' | '2' | '3'; size?: number; strokeWidth?: number }>>();
  if (kriIcon) void import('./KriLooks.svelte').then((m) => { Looks = m.default; }).catch(() => {});
</script>

<script lang="ts">
  let { size = 24, strokeWidth = 2 }: { size?: number; strokeWidth?: number } = $props();
</script>

{#if !kriIcon}<Sparkles {size} {strokeWidth} />
{:else if Looks}<Looks look={kriIcon} {size} {strokeWidth} />
{:else}<svg width={size} height={size} aria-hidden="true"></svg>{/if}
