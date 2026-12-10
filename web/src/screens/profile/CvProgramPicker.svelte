<script lang="ts">
  import GraduationCap from '@lucide/svelte/icons/graduation-cap';
  import { cw } from '../../lib/i18n/cv';
  import { cvProgramGroups, cvProgramName } from '../../lib/i18n/cvPrograms';
  import { session } from '../../lib/state/session.svelte';
  import { close, type Overlay } from '../../lib/state/ui.svelte';
  import { haptic } from '../../lib/tg';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import SearchField from '../../ui/SearchField.svelte';
  import Sheet from '../../ui/Sheet.svelte';

  let { overlay, owner, selected, preferred, onpick }: {
    overlay: Overlay; owner: number; selected?: string; preferred?: string; onpick: (id: string) => void;
  } = $props();
  let query = $state('');
  const mine = $derived(session.me?.id === owner && !!session.me.student);
  const key = $derived(query.trim().toLowerCase());
  const groups = $derived(cvProgramGroups.map((group) => ({
    ...group,
    programs: group.programs.filter(([, kk, ru, en]) => [group.school, kk, ru, en].some((value) => value.toLowerCase().includes(key))),
  })).filter((group) => group.programs.length).sort((a, b) => Number(b.id === preferred) - Number(a.id === preferred)));

  $effect(() => { if (!mine) close(overlay.id); });

  function pick(id: string) {
    if (!mine || overlay.closing) return;
    haptic.select();
    onpick(id);
    close(overlay.id);
  }
</script>

<Sheet {overlay} title={cw('title')} heading={cw('kbtuPrograms')} icon={GraduationCap} tall>
  {#if mine}
    <div class="catalogue">
      <SearchField bind:value={query} placeholder={cw('searchProgram')} />
      {#each groups as group (group.id)}
        <Group caption={group.school}>
          {#each group.programs as [id] (id)}
            <Row title={cvProgramName(id) ?? ''} accessory="check" checked={selected === id} onclick={() => pick(id)} />
          {/each}
        </Group>
      {:else}
        <EmptyState inline title={cw('noPrograms')} />
      {/each}
    </div>
  {/if}
</Sheet>

<style>
  .catalogue { display: grid; gap: var(--s-4); }
</style>
