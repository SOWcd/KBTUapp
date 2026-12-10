<script lang="ts">
  import GraduationCap from '@lucide/svelte/icons/graduation-cap';
  import { untrack } from 'svelte';
  import { cvProgramLabel } from '../../lib/i18n/cvPrograms';
  import { t } from '../../lib/i18n/index.svelte';
  import { cw } from '../../lib/i18n/cv';
  import { session } from '../../lib/state/session.svelte';
  import { close, type Overlay } from '../../lib/state/ui.svelte';
  import { haptic } from '../../lib/tg';
  import Button from '../../ui/Button.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Sheet from '../../ui/Sheet.svelte';

  let { overlay, owner, school, programmes, initial, ondone }: {
    overlay: Overlay; owner: number; school: string; programmes: string[]; initial: string[]; ondone: (selected: string[]) => void;
  } = $props();
  let selected = $state.raw(untrack(() => [...initial]));
  const mine = $derived(session.me?.id === owner && !!session.me.student);
  $effect(() => { if (!mine) close(overlay.id); });

  function toggle(id: string) {
    haptic.select();
    selected = selected.includes(id) ? selected.filter((item) => item !== id) : [...selected, id];
  }

  function done() {
    if (!mine || overlay.closing) return;
    ondone(selected);
    close(overlay.id);
  }
</script>

<Sheet {overlay} title={cw('title')} heading={school} icon={GraduationCap} tall>
  {#if mine}
    <Group>
      {#each programmes as id (id)}
        <Row title={cvProgramLabel(id)} accessory="check" checked={selected.includes(id)} onclick={() => toggle(id)} />
      {/each}
    </Group>
  {/if}
  {#snippet footer()}
    <Button kind="primary" size="l" full disabled={!mine || (!initial.length && !selected.length)} onclick={done}>{t('me.done')}</Button>
  {/snippet}
</Sheet>
