<script lang="ts">
  import Award from '@lucide/svelte/icons/award';
  // Admin → Awards (pushed from the right; one award is one row, never one button per variant): each
  // award a plain row with its real medal and how many hold it; a row opens the award's
  // page (its variant, Scan, Link, the links, who has it). A person's awards are given from the person (Admin's search →
  // a person).
  import { staffOnly } from '../../lib/state/staffGate.svelte';
  import { api } from '../../lib/api';
  import { CATALOG, manualMedal, manualTitle } from '../../lib/awards';
  import { session } from '../../lib/state/session.svelte';
  import { open, type Overlay } from '../../lib/state/ui.svelte';
  import { t, tn } from '../../lib/i18n/index.svelte';
  import { haptic } from '../../lib/tg';
  import Pane from '../../ui/Pane.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Medal from '../../ui/Medal.svelte';
  import AwardPane from './AwardPane.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  staffOnly(() => overlay);
  const list = $derived(CATALOG.filter((a) => !a.creator || !!session.me?.founder));
  let counts = $state<Record<string, number>>({});
  const load = () => api.awardCounts().then((c) => (counts = c)).catch(() => {});
  void load();
</script>

<Pane {overlay} icon={Award} title={t('aw.title')}>
  <!-- one award, one row: its real medal, its name, how many hold it -->
  <Group>
    {#each list as a (a.code)}
      <Row title={manualTitle(a)} value={counts[a.code] != null ? tn('aw.n', counts[a.code]) : undefined} accessory="chevron"
        onclick={() => { haptic.tap(); open(AwardPane, { award: a, onchange: load }); }}>
        {#snippet lead()}<Medal a={manualMedal(a.code, a.emoji)} size={40} />{/snippet}
      </Row>
    {/each}
  </Group>
</Pane>
