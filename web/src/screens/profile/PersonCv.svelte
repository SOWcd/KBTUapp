<script lang="ts">
  import FileText from '@lucide/svelte/icons/file-text';
  import { onDestroy } from 'svelte';
  import { ApiErr, type Id, type SharedCv } from '../../lib/api';
  import { requestCv } from '../../lib/api/friendCv';
  import { cw } from '../../lib/i18n/cv';
  import { t } from '../../lib/i18n/index.svelte';
  import { session } from '../../lib/state/session.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';
  import CvContents from './CvContents.svelte';

  let { sender, owner }: { sender: Id; owner: Id } = $props();
  let expanded = $state(false);
  let cv = $state.raw<SharedCv>();
  let error = $state<'unavailable' | 'retry'>();
  let read = 0;
  onDestroy(() => { read++; });

  async function toggle() {
    expanded = !expanded;
    cv = undefined;
    error = undefined;
    const current = ++read;
    if (!expanded) return;
    const active = () => current === read && session.me?.id === owner && !!session.me.student;
    try {
      const document = await requestCv(sender);
      if (active()) cv = document;
    } catch (e) {
      if (active()) error = e instanceof ApiErr && e.code === 'not_found' ? 'unavailable' : 'retry';
    }
  }
</script>

<svelte:document onvisibilitychange={() => { if (document.hidden && expanded) void toggle(); }} />

<div class="resume">
  <Group>
    <Row icon={FileText} title={cw('resume')} accessory="disclosure" open={expanded} onclick={toggle} />
  </Group>
  {#if expanded}
    {#if cv}
      <CvContents document={cv} />
    {:else if error}
      <p class="fs-sub dim status" role="status">{error === 'unavailable' ? cw('unavailableCv') : t('common.error')}</p>
    {:else}
      <Skeleton kind="rows" n={2} />
    {/if}
  {/if}
</div>

<style>
  .resume { display: grid; gap: var(--s-3); }
  .status { padding-inline: var(--s-4); }
</style>
