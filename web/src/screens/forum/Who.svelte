<script lang="ts">
  // An author's face: a signed one's photo (a tap opens their profile), a name alone as initials, a mask for an
  // anonymous one. A mask is the same for every anonymous author: nothing here tells one from another.
  import VenetianMask from '@lucide/svelte/icons/venetian-mask';
  import Avatar from '../../ui/Avatar.svelte';

  let { person = null, name = '', size = 36, tappable = true }: { person?: { id?: number; name: string; avatar?: string | null } | null; name?: string; size?: number; tappable?: boolean } = $props();
</script>

{#if person}
  <Avatar {person} {size} {tappable} />
{:else if name}
  <Avatar person={{ name, avatar: null }} {size} tappable={false} />
{:else}
  <span class="mask" style:width="{size}px" style:height="{size}px" aria-hidden="true"><VenetianMask size={Math.round(size * 0.52)} strokeWidth={1.8} /></span>
{/if}

<style>
  .mask { flex: none; display: grid; place-items: center; border-radius: var(--r-full); background: var(--fill); color: var(--text-2); }
</style>
