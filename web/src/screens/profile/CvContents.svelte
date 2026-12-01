<script lang="ts">
  import type { SharedCv } from '../../lib/api';
  import { cw } from '../../lib/i18n/cv';
  import Group from '../../ui/Group.svelte';

  let { document }: { document: SharedCv } = $props();
</script>

<div class="contents selectable">
  <Group>
    <div class="summary">
      <h3 class="fs-t3">{document.name}</h3>
      {#if document.headline}<p class="fs-body">{document.headline}</p>{/if}
      {#if document.contacts}<p class="fs-sub dim">{document.contacts}</p>{/if}
    </div>
  </Group>
  {#each document.sections as section (section.key)}
    <Group>
      <h3 class="fs-t3 heading">{cw(section.key)}</h3>
      {#each section.items as item (item)}
        <div class="item">
          <p class="fs-row item-title">{item.title}</p>
          {#if item.sub}<p class="fs-sub dim">{item.sub}</p>{/if}
          {#if item.description}<p class="fs-sub notes">{item.description}</p>{/if}
        </div>
      {/each}
    </Group>
  {/each}
</div>

<style>
  .contents { display: grid; gap: var(--s-3); overflow-wrap: anywhere; }
  .summary { display: grid; gap: var(--s-1); padding: var(--s-4); }
  .heading { padding: var(--s-4) var(--s-4) 0; }
  .item { display: grid; gap: var(--s-1); margin-inline: var(--s-4); padding-block: var(--s-3); }
  .item + .item { border-top: 1px solid var(--separator); }
  .item-title { font-weight: 600; }
  .notes { white-space: pre-wrap; }
</style>
