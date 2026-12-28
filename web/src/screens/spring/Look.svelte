<script lang="ts">
  // The look's harness (startapp=sl_<state>): the builder's real screen on invented data (lib/spring/fake.ts), for
  // pictures and films. Stores nothing and asks the server nothing; linked from nowhere.
  import type { Overlay } from '../../lib/state/ui.svelte';
  import { fake, SHARED } from '../../lib/spring/fake';
  import Spring from './Spring.svelte';

  let { overlay, preset }: { overlay: Overlay; preset: string } = $props();
</script>

<Spring {overlay} source={fake(preset === 'friend' ? 'new' : preset)} shared={preset === 'friend' ? SHARED : undefined} />
