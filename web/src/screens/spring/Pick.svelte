<script lang="ts">
  // Naming the subjects: a search over the catalogue (a name or a code); a tap takes a subject or gives it back.
  // Eight at most, as the server keeps.
  import BookOpen from '@lucide/svelte/icons/book-open';
  import type { Overlay } from '../../lib/state/ui.svelte';
  import type { Builder } from '../../lib/spring/look.svelte';
  import { hit } from '../../lib/search';
  import { haptic } from '../../lib/tg';
  import { sw } from '../../lib/i18n/spring';
  import Sheet from '../../ui/Sheet.svelte';
  import SearchField from '../../ui/SearchField.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';

  let { overlay, b }: { overlay: Overlay; b: Builder } = $props();
  let q = $state('');
  const list = $derived(q.trim() ? b.source.catalogue.filter((c) => hit(q, [c.title, c.code])) : b.source.catalogue);
  const full = $derived(b.subjects.length >= 8);
  function tap(code: string) {
    haptic.select();
    void (b.subjects.includes(code) ? b.dropSubject(code) : b.addSubject(code));
  }
</script>

<Sheet {overlay} tall title={sw('capSubjects')} icon={BookOpen}>
  <div class="col">
    <SearchField bind:value={q} placeholder={sw('find')} />
    {#if list.length}
      <Group footnote={full ? sw('max') : undefined}>
        {#each list as c (c.code)}
          {@const on = b.subjects.includes(c.code)}
          <Row dense title={c.title} subtitle={c.code} accessory="check" checked={on} disabled={full && !on} onclick={() => tap(c.code)} />
        {/each}
      </Group>
    {:else}
      <EmptyState text={sw('nothing')} />
    {/if}
  </div>
</Sheet>

<style>
  .col { display: flex; flex-direction: column; gap: var(--s-4); }
</style>
