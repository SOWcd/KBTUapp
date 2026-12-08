<script lang="ts">
  import Languages from '@lucide/svelte/icons/languages';
  import { cw, cvLanguageName, matchingCvLanguages } from '../../lib/i18n/cv';
  import { session } from '../../lib/state/session.svelte';
  import { close, type Overlay } from '../../lib/state/ui.svelte';
  import { haptic } from '../../lib/tg';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import SearchField from '../../ui/SearchField.svelte';
  import Sheet from '../../ui/Sheet.svelte';

  let { overlay, owner, selected, used, onpick }: {
    overlay: Overlay; owner: number; selected: string; used: readonly string[]; onpick: (code: string) => void;
  } = $props();
  let query = $state('');
  const choices = $derived(matchingCvLanguages(query));
  const mine = $derived(session.me?.id === owner && !!session.me.student);
  $effect(() => { if (!mine) close(overlay.id); });

  function pick(code: string) {
    if (!mine || overlay.closing || used.includes(code)) return;
    haptic.select();
    onpick(code);
    close(overlay.id);
  }
</script>

<Sheet {overlay} title={cw('title')} heading={cw('allLanguages')} icon={Languages} tall>
  {#if mine}
    <div class="choices">
      <SearchField bind:value={query} placeholder={cw('searchLanguage')} />
      {#if choices.length}
        <Group>
          {#each choices as code (code)}
            <Row title={cvLanguageName(code)} accessory="check" checked={selected === code} disabled={used.includes(code)} onclick={() => pick(code)} />
          {/each}
        </Group>
      {:else}
        <p class="fs-body dim" role="status">{cw('noLanguages')}</p>
      {/if}
    </div>
  {/if}
</Sheet>

<style>
  .choices { display: grid; gap: var(--s-3); }
</style>
