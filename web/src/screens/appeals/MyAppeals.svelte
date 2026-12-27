<script lang="ts">
  // The appeals I sent to the Student Government while it took them: read or deleted (MyAppeal), no new ones. Shown to
  // their author alone, until the last one is deleted or expires (server logic/appeals.py forget).
  import { onMount, untrack } from 'svelte';
  import Megaphone from '@lucide/svelte/icons/megaphone';
  import { data } from '../../lib/state/data.svelte';
  import { loadAppeals } from '../../lib/state/lists';
  import { sheets } from '../../lib/state/sheets';
  import { close, type Overlay } from '../../lib/state/ui.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { haptic } from '../../lib/tg';
  import Sheet from '../../ui/Sheet.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import { headOf, lineOf, statusOf } from './Appeals.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  onMount(() => void loadAppeals());
  $effect(() => { if (data.appeals?.length === 0) untrack(() => close(overlay.id, false)); });
</script>

<Sheet {overlay} title={t('apl.mine')} icon={Megaphone} tall>
  {#if data.appeals?.length}
    <Group>
      {#each data.appeals as a (a.id)}
        <Row dense title={headOf(a)} subtitle={`${statusOf(a)} · ${lineOf(a)}`} accessory="chevron"
          onclick={() => { haptic.tap(); sheets.myAppeal(a.id); }} />
      {/each}
    </Group>
  {/if}
</Sheet>
