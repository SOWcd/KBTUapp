<script lang="ts">
  // The help desk's queue of questions (its granted people only, server appeals.queue): open, overdue, closed; an
  // anonymous one never says who. Loaded with the app, fresh on open.
  import { onMount } from 'svelte';
  import Inbox from '@lucide/svelte/icons/inbox';
  import MessageCircleQuestion from '@lucide/svelte/icons/message-circle-question-mark';
  import type { Appeal } from '../../lib/api';
  import { data } from '../../lib/state/data.svelte';
  import { loadHelpq } from '../../lib/state/lists';
  import { sheets } from '../../lib/state/sheets';
  import type { Overlay } from '../../lib/state/ui.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { haptic } from '../../lib/tg';
  import Sheet from '../../ui/Sheet.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Segmented from '../../ui/Segmented.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import { statusOf, lineOf, headOf } from './Appeals.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  type F = 'open' | 'overdue' | 'closed';
  let f = $state<F>('open');
  onMount(() => void loadHelpq());
  const late = (a: Appeal) => a.overdue && a.status !== 'closed';
  const q = $derived(data.helpq);
  const shown = $derived((q?.items ?? []).filter((a) => (f === 'closed' ? a.status === 'closed' : f === 'overdue' ? late(a) : a.status !== 'closed')));
</script>

<Sheet {overlay} title={t('ask.queue')} icon={MessageCircleQuestion} full>
  <div class="page">
    <Segmented bind:value={f} items={(['open', 'overdue', 'closed'] as F[]).map((v) => ({ value: v, label: t(`apl.f.${v}`) }))} />
    {#if shown.length}
      <Group footnote={t('ask.note')}>
        {#each shown as a (a.id)}
          <Row dense title={headOf(a)} subtitle={`${statusOf(a)} · ${a.anon ? t('apl.anonAuthor') : a.author ?? ''} · ${lineOf(a)}`}
            accessory="chevron" onclick={() => { haptic.tap(); sheets.helpAppeal(a.id); }} />
        {/each}
      </Group>
    {:else if q}
      <EmptyState icon={Inbox} title={t('ask.empty')} inline />
    {/if}
  </div>
</Sheet>

<style>
  .page { display: flex; flex-direction: column; gap: var(--s-4); }
</style>
