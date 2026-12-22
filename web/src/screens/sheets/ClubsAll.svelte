<script lang="ts">
  // Every club, from the Clubs tab's short looks (screens/afisha/Clubs.svelte): the tab's own directory with its search
  // and filter, handed over as a snippet (its state and styles stay the tab's, which lies under this sheet)
  import type { Snippet } from 'svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import type { Overlay } from '../../lib/state/ui.svelte';
  import ClubsIcon from '../../ui/ClubsIcon.svelte';
  import Sheet from '../../ui/Sheet.svelte';

  let { overlay, body }: { overlay: Overlay; body: Snippet } = $props();
</script>

<Sheet {overlay} tall icon={ClubsIcon} title={t('clubs.allClubs')}>{@render body()}</Sheet>
