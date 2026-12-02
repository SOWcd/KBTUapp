<script lang="ts">
  import type { Color, PieceSymbol } from 'chess.js';

  let { type, color }: { type: PieceSymbol; color: Color } = $props();
  const art = import.meta.glob('../../assets/chess/*.svg', { eager: true, query: '?url&inline', import: 'default' }) as Record<string, string>;
  const src = $derived(art[`../../assets/chess/${color}${type}.svg`]);
</script>

<img {src} alt="" draggable="false" />

<style>
  img { display: block; width: 100%; height: 100%; object-fit: contain; pointer-events: none; }
</style>
