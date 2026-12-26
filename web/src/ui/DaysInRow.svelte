<script lang="ts">
  // Days in a row in the Forum under one's own name (server fchannel_streak), beside that name; never by a mask's nick.
  // The app's own 3D fire and a number, no taller than the line it stands in.
  import Emoji from './Emoji.svelte';
  import { tn } from '../lib/i18n/index.svelte';
  let { n }: { n: number } = $props();
</script>

<span class="days" role="img" aria-label={tn('fc.streak', n)}><Emoji name="fire_3d" size={14} />{n}</span>

<style>
  .days { flex: none; display: inline-flex; align-items: baseline; gap: 2px; font: 600 var(--fs-sub)/1.3 var(--font-text); letter-spacing: 0; font-variant-numeric: tabular-nums; color: var(--text-2); }
  .days > :global(*) { align-self: center; } /* the number, not the picture, sits on the name's baseline */
</style>
