<script lang="ts">
  import GraduationCap from '@lucide/svelte/icons/graduation-cap';
  import { untrack } from 'svelte';
  import { cw } from '../../lib/i18n/cv';
  import { cvProgramLabel } from '../../lib/i18n/cvPrograms';
  import { t } from '../../lib/i18n/index.svelte';
  import { session } from '../../lib/state/session.svelte';
  import { close, open, type Overlay } from '../../lib/state/ui.svelte';
  import { haptic } from '../../lib/tg';
  import Button from '../../ui/Button.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Sheet from '../../ui/Sheet.svelte';
  import CvCareerSchool from './CvCareerSchool.svelte';
  import { careerSchools } from './cv';

  let { overlay, owner, tracks, initial, active, onsave }: {
    overlay: Overlay; owner: number; tracks: string[]; initial: string[]; active: boolean;
    onsave: (selected: string[]) => Promise<boolean>;
  } = $props();
  let selected = $state.raw(untrack(() => [...initial]));
  let adding = $state(false);
  let working = $state(false);
  const schools = $derived(careerSchools(tracks, selected, session.me?.student?.school));
  const home = $derived(schools.find((school) => school.home));
  // The school list only when the profile has no known school, or to add another one.
  const choosingSchool = $derived(adding || (!selected.length && !home));
  const mine = $derived(session.me?.id === owner && !!session.me.student);
  $effect(() => { if (!mine) close(overlay.id); });

  async function save() {
    if (!mine || !selected.length || working || overlay.closing) return;
    working = true;
    try {
      if (await onsave(selected)) close(overlay.id);
    } finally {
      working = false;
    }
  }

  function toggle(id: string) {
    haptic.select();
    selected = selected.includes(id) ? selected.filter((item) => item !== id) : [...selected, id];
  }

  function choose(school: (typeof schools)[number]) {
    open(CvCareerSchool, {
      owner, school: school.name, programmes: school.programmes, initial: school.picked,
      ondone: (next) => {
        if (!mine || overlay.closing) return;
        selected = [...selected.filter((id) => !school.programmes.includes(id)), ...next];
        adding = false;
      },
    }, undefined, school.id);
  }
</script>

<Sheet {overlay} title={cw('title')} heading={cw(choosingSchool ? 'chooseSchool' : 'careerTrack')} icon={GraduationCap} tall
  hold={() => !!overlay.byUser && adding && (!!selected.length || !!home)} onhold={() => (adding = false)}>
  {#if mine}
    <div class="directions">
      {#if choosingSchool}
        <Group>
          {#each schools as school (school.id)}
            <Row title={school.name} accessory="chevron" value={school.picked.length ? String(school.picked.length) : undefined} whole
              onclick={() => choose(school)} />
          {/each}
        </Group>
      {:else}
        {#if home}
          <Group caption={home.name}>
            {#each home.programmes as id (id)}
              <Row title={cvProgramLabel(id)} accessory="check" checked={selected.includes(id)} onclick={() => toggle(id)} />
            {/each}
          </Group>
        {/if}
        <Group>
          {#each schools.filter((school) => school.picked.length && !school.home) as school (school.id)}
            <Row title={school.name} subtitle={school.picked.map(cvProgramLabel).join(' · ')} accessory="chevron" onclick={() => choose(school)} />
          {/each}
          <Row title={cw('addSchool')} tone="add" onclick={() => (adding = true)} />
        </Group>
      {/if}
      {#if !choosingSchool && !active}<p class="fs-body dim">{cw('peopleConsent')}</p>{/if}
    </div>
  {/if}
  {#snippet footer()}
    {#if !choosingSchool}
      <Button kind="primary" size="l" full loading={working} disabled={!mine || !selected.length} onclick={save}>
        {active ? t('me.done') : cw('peopleOn')}
      </Button>
    {/if}
  {/snippet}
</Sheet>

<style>
  .directions { display: grid; gap: var(--s-3); }
</style>
