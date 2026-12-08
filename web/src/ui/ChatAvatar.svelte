<script lang="ts">
  // A Telegram chat's avatar with the mark of what it is (an org's chats on its page and in Studio): its own
  // picture, or its letters on its step of the avatar ramp; a topics group is a squircle, as Telegram draws it.
  import type { Chat } from '../lib/api';
  import ChatKind from './ChatKind.svelte';
  import { initials } from './OrgLogo.svelte';

  let { title, photo, kind, size = 44 }: { title: string; photo: string | null; kind: Chat['kind']; size?: number } = $props();
  const tint = $derived(`var(--av-${[...title].reduce((h, c) => h + c.charCodeAt(0), 0) % 5 + 1})`);
</script>

<span class="ca" class:sq={kind === 'forum'} style="--s:{size}px" style:background={photo ? null : tint}>
  {#if photo}<img draggable="false" src={photo} alt="" loading="lazy" decoding="async" />{:else}<em>{initials(title)}</em>{/if}
  <span class="kind"><ChatKind {kind} size={Math.round(size * 0.4)} /></span>
</span>

<style>
  .ca { position: relative; flex: none; width: var(--s); height: var(--s); border-radius: 50%; display: grid; place-items: center; color: var(--av-ink); background: var(--surface-2); }
  .ca.sq { border-radius: 30%; }
  .ca img { width: 100%; height: 100%; border-radius: inherit; object-fit: cover; }
  .ca em { font: 800 calc(var(--s) * 0.34)/1 var(--font-display); font-style: normal; letter-spacing: -0.02em; }
  .kind { position: absolute; right: -3px; bottom: -3px; display: flex; border-radius: 50%; box-shadow: 0 0 0 2px var(--bg-raised); }
  .sq .kind { border-radius: 32%; }
</style>
