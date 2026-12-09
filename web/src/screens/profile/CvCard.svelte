<script lang="ts">
  // One quiet "Career" row in KBTU's group: the CV and the suggested people behind it, in the app's pull-down menu
  import Briefcase from '@lucide/svelte/icons/briefcase-business';
  import FileText from '@lucide/svelte/icons/file-text';
  import UsersRound from '@lucide/svelte/icons/users-round';
  import { onDestroy, untrack } from 'svelte';
  import { cw } from '../../lib/i18n/cv';
  import { open } from '../../lib/state/ui.svelte';
  import { count } from '../../lib/stats';
  import type { Me } from '../../lib/api';
  import Row from '../../ui/Row.svelte';
  import CvPeople from './CvPeople.svelte';
  import CvSheet from './CvSheet.svelte';
  import { cvDrafts } from './cvDraft.svelte';

  let { me }: { me: Me } = $props();
  const owner = untrack(() => me.id);
  const draft = $derived(cvDrafts.current?.owner === owner ? cvDrafts.current.draft : null);
  onDestroy(() => { if (cvDrafts.current?.owner === owner) cvDrafts.current = null; });
</script>

<Row icon={Briefcase} title={cw('career')} subtitle={`${cw('resume')} · ${cw('suggestedPeople')}`}
  menu={[
    { label: cw(draft ? 'continue' : 'build'), icon: FileText,
      onselect: () => { count('do.cv'); open(CvSheet, { owner, initial: draft, onupdate: (next) => (cvDrafts.current = { owner, draft: next }) }, undefined, 'cv'); } },
    { label: cw('suggestedPeople'), icon: UsersRound, onselect: () => open(CvPeople, { owner }, undefined, 'cv-people') },
  ]} />
