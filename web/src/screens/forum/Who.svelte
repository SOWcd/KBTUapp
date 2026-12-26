<script lang="ts">
  // An author's face: a signed one's photo (a tap opens their profile), a name alone as initials, a mask for an
  // anonymous one, a club's mark for a club's own words (a tap opens the club). A mask is the same for every anonymous author: nothing here tells one from another.
  import VenetianMask from '@lucide/svelte/icons/venetian-mask';
  import Avatar from '../../ui/Avatar.svelte';
  import OrgLogo from '../../ui/OrgLogo.svelte';
  import type { OrgRef } from '../../lib/api';
  import { sheets } from '../../lib/state/sheets';
  import { haptic } from '../../lib/tg';

  let { org = null, person = null, name = '', size = 36, tappable = true }: { org?: OrgRef | null; person?: { id?: number; name: string; avatar?: string | null } | null; name?: string; size?: number; tappable?: boolean } = $props();
</script>

{#if org}
  <button class="club" aria-label={org.name} onclick={() => { haptic.tap(); sheets.club(org.id); }}><OrgLogo {org} {size} /></button>
{:else if person}
  <Avatar {person} {size} {tappable} />
{:else if name}
  <Avatar person={{ name, avatar: null }} {size} tappable={false} />
{:else}
  <span class="mask" style:width="{size}px" style:height="{size}px" aria-hidden="true"><VenetianMask size={Math.round(size * 0.52)} strokeWidth={1.8} /></span>
{/if}

<style>
  .club { flex: none; align-self: flex-start; display: block; padding: 0; border: 0; border-radius: 31%; background: none; }
  .mask { flex: none; display: grid; place-items: center; border-radius: var(--r-full); background: var(--fill); color: var(--text-2); }
</style>
