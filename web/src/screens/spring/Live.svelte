<script lang="ts">
  // The spring builder on the server (lib/spring/live.ts). ids: a friend's link (startapp=sp_<ids>): the week it
  // carries, read from the public streams, shown before anything of mine is asked or stored.
  import { untrack } from 'svelte';
  import type { Overlay } from '../../lib/state/ui.svelte';
  import { idsOf, live } from '../../lib/spring/live';
  import Spring from './Spring.svelte';

  let { overlay, ids = '' }: { overlay: Overlay; ids?: string } = $props();
  const source = live();
  const friend = untrack(() => idsOf(ids));
</script>

<Spring {overlay} {source} shared={friend.length ? () => source.byIds(friend) : undefined} />
