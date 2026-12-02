<script lang="ts">
  import FileText from '@lucide/svelte/icons/file-text';
  import UsersRound from '@lucide/svelte/icons/users-round';
  import { onDestroy, untrack } from 'svelte';
  import { cw } from '../../lib/i18n/cv';
  import { open } from '../../lib/state/ui.svelte';
  import { count } from '../../lib/stats';
  import type { Me } from '../../lib/api';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import CvPeople from './CvPeople.svelte';
  import CvSheet from './CvSheet.svelte';
  import { cvDrafts } from './cvDraft.svelte';

  let { me }: { me: Me } = $props();
  const owner = untrack(() => me.id);
  const draft = $derived(cvDrafts.current?.owner === owner ? cvDrafts.current.draft : null);
  onDestroy(() => { if (cvDrafts.current?.owner === owner) cvDrafts.current = null; });
</script>

<Group>
  <Row icon={FileText} title={cw(draft ? 'continue' : 'build')} subtitle={cw('profileSub')} accessory="chevron"
    onclick={() => { count('do.cv'); open(CvSheet, { owner, initial: draft, onupdate: (next) => (cvDrafts.current = { owner, draft: next }) }, undefined, 'cv'); }} />
  <Row icon={UsersRound} title={cw('suggestedPeople')} subtitle={cw('careerTrack')} accessory="chevron"
    onclick={() => open(CvPeople, { owner }, undefined, 'cv-people')} />
</Group>
