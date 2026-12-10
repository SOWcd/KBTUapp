<script lang="ts">
  import Briefcase from '@lucide/svelte/icons/briefcase-business';
  import UsersRound from '@lucide/svelte/icons/users-round';
  import { onMount, untrack } from 'svelte';
  import { call } from '../../lib/api/client';
  import type { CareerPeople } from '../../lib/api/types';
  import { cw } from '../../lib/i18n/cv';
  import { cvProgramLabel } from '../../lib/i18n/cvPrograms';
  import { t } from '../../lib/i18n/index.svelte';
  import { schoolShort } from '../../lib/short';
  import { session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { close, open, overlays, say, type Overlay } from '../../lib/state/ui.svelte';
  import { haptic } from '../../lib/tg';
  import { count } from '../../lib/stats';
  import Avatar from '../../ui/Avatar.svelte';
  import Chip from '../../ui/Chip.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Sheet from '../../ui/Sheet.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';
  import CvCareerPicker from './CvCareerPicker.svelte';

  let { overlay, owner }: { overlay: Overlay; owner: number } = $props();
  let result = $state.raw<CareerPeople | null>(null);
  let error = $state(false);
  let working = $state(false);
  let filter = $state.raw<string[]>([]);
  let generation = 0;
  let viewed = false;
  const student = $derived(session.me?.id === owner ? session.me.student : null);
  const filters = $derived(filter.filter((track) => result?.selected.includes(track)));
  const people = $derived(result?.people.filter((entry) => !filters.length || entry.matches.some((track) => filters.includes(track))) ?? []);
  // The server sends schoolmates (no shared programme) after the matches; a filter hides them.
  const matched = $derived(people.filter((entry) => entry.matches.length));
  const schoolmates = $derived(people.filter((entry) => !entry.matches.length));

  $effect(() => {
    if (!student) { close(overlay.id); return; }
    const top = [...overlays].reverse().find((entry) => !entry.closing);
    if (viewed && top?.id === overlay.id) {
      viewed = false;
      untrack(() => void read());
    }
  });
  onMount(() => { count('do.cvpeople'); void read(); return () => { generation++; }; });

  async function read() {
    const started = ++generation;
    error = false;
    const next = await call<CareerPeople>('GET', '/me/career-people').catch(() => null);
    if (started !== generation || !student || overlay.closing) return;
    result = next;
    error = !next;
  }

  async function change(selected: string[]) {
    const current = result;
    if (!student || !current || working || overlay.closing) return false;
    const started = ++generation;
    working = true;
    if (!selected.length) result = { ...current, people: [] };
    try {
      const next = await call<CareerPeople>('PUT', '/me/career-people', { selected, consent: current.consent });
      if (started !== generation || !student || overlay.closing) return false;
      result = next;
      filter = [];
      return true;
    } catch {
      if (student && !overlay.closing) say(t('common.error'), 'warning_3d');
      return false;
    } finally {
      working = false;
    }
  }

  function choose() {
    if (!result?.eligible || working) return;
    open(CvCareerPicker, { owner, tracks: result.tracks, initial: result.selected, active: result.active && result.current, onsave: change },
      undefined, 'cv-career-picker');
  }

  function person(id: number) {
    viewed = true;
    sheets.person(id);
  }

  function toggle(track: string) {
    haptic.select();
    filter = filters.includes(track) ? filters.filter((item) => item !== track) : [...filters, track];
  }

  function details(candidate: CareerPeople['people'][number]) {
    const matches = filters.length ? candidate.matches.filter((track) => filters.includes(track)) : candidate.matches;
    const labels = matches.slice(0, 2).map(cvProgramLabel);
    if (matches.length > 2) labels.push(`+${matches.length - 2}`);
    return [...labels, schoolShort(candidate.school), candidate.course ? t('person.course', { n: candidate.course }) : '']
      .filter(Boolean).join(' · ');
  }
</script>

{#snippet suggestion(candidate: CareerPeople['people'][number])}
  <Row title={candidate.person.name} subtitle={details(candidate)} accessory="chevron" onclick={() => person(candidate.person.id)}>
    {#snippet lead()}<Avatar person={candidate.person} size={40} tappable={false} />{/snippet}
  </Row>
{/snippet}

<Sheet {overlay} title={cw('title')} heading={cw('suggestedPeople')} icon={UsersRound} tall>
  {#if student}
    <div class="suggestions">
      {#if result?.active}
        <Group>
          <Row icon={Briefcase} title={cw('careerTrack')} value={String(result.selected.length)} whole accessory="chevron"
            disabled={!result.eligible || working} onclick={choose} />
        </Group>
        {#if result.eligible}
          {#if result.selected.length > 1}
            <div class="filters">
              <Chip selected={!filters.length} onclick={() => { haptic.select(); filter = []; }}>{cw('allPeople')}</Chip>
              {#each result.selected as track (track)}
                <Chip selected={filters.includes(track)} onclick={() => toggle(track)}>{cvProgramLabel(track)}</Chip>
              {/each}
            </div>
          {/if}
          <Group>
            {#each matched as candidate (candidate.person.id)}
              {@render suggestion(candidate)}
            {:else}
              <EmptyState inline text={cw('peopleEmpty')} />
            {/each}
          </Group>
          {#if schoolmates.length}
            <Group caption={cw('fromYourSchool')}>
              {#each schoolmates as candidate (candidate.person.id)}
                {@render suggestion(candidate)}
              {/each}
            </Group>
          {/if}
        {:else}
          <p class="fs-body dim">{cw('peopleUnavailable')}</p>
        {/if}
      {:else if result?.eligible}
        <EmptyState icon={UsersRound} title={cw('careerPeople')} text={cw('peopleAbout')} action={{ label: cw('chooseTrack'), onclick: choose }} />
      {:else if result}
        <EmptyState icon={UsersRound} text={cw('peopleUnavailable')} />
      {:else if error}
        <EmptyState onretry={() => void read()} />
      {:else}
        <Skeleton kind="rows" n={3} />
      {/if}
      {#if result?.hasPreference}
        <Group>
          <Row title={cw('peopleOff')} tone="destructive" disabled={working} onclick={() => void change([])} />
        </Group>
      {/if}
    </div>
  {/if}
</Sheet>

<style>
  .suggestions { display: grid; gap: var(--s-4); }
  .filters { display: flex; gap: var(--s-2); padding-block: var(--s-1); overflow-x: auto; scrollbar-width: none; }
</style>
