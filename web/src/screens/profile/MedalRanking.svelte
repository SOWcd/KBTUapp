<script lang="ts">
  import { onMount } from 'svelte';
  import Trophy from '@lucide/svelte/icons/trophy';
  import { t, tn } from '../../lib/i18n/index.svelte';
  import { loadMedalRanking, medalRanking } from '../../lib/state/medalRanking.svelte';
  import { session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import type { Overlay } from '../../lib/state/ui.svelte';
  import Avatar from '../../ui/Avatar.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Sheet from '../../ui/Sheet.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  const own = $derived(medalRanking.owner === session.me?.id);
  const ranking = $derived(own ? medalRanking.rows : null);
  onMount(() => { void loadMedalRanking(true); });
</script>

<Sheet {overlay} tall icon={Trophy} title={t('awp.ranking')}>
  {#if own && medalRanking.failed}
    <Group><Row title={t('common.retry')} subtitle={t('common.error')} onclick={() => {
      medalRanking.failed = false;
      void loadMedalRanking();
    }} /></Group>
  {:else if !ranking}
    <Skeleton kind="rows" n={8} />
  {:else}
    <Group footnote={t('awp.rankingNote')}>
      {#each ranking as row, i (row.person.id)}
        <Row title={row.person.name} subtitle={t('streak.place', { n: i + 1 })}
          value={tn('awp.rankingLevels', row.levels)} accessory="chevron" onclick={() => sheets.person(row.person.id)}>
          {#snippet lead()}<Avatar person={row.person} size={36} tappable={false} />{/snippet}
        </Row>
      {:else}
        <Row title={t('awp.rankingEmpty')} />
      {/each}
    </Group>
  {/if}
</Sheet>
