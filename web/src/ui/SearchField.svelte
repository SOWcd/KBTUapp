<script lang="ts">
  // The one search box (v1): a capsule on --fill, 44 high, the magnifier 18, a clear button once something's typed.
  //   value (bindable), placeholder
  import Search from '@lucide/svelte/icons/search';
  import X from '@lucide/svelte/icons/x';
  import { t } from '../lib/i18n/index.svelte';

  let { value = $bindable(''), placeholder }: { value?: string; placeholder: string } = $props();
</script>

<label class="search">
  <Search size={18} strokeWidth={2} />
  <input bind:value {placeholder} aria-label={placeholder} type="search" enterkeyhint="search" autocomplete="off" />
  {#if value}<button onclick={() => (value = '')} aria-label={t('common.clear')}><X size={16} strokeWidth={2.2} /></button>{/if}
</label>

<style>
  .search { display: flex; align-items: center; gap: var(--s-2); height: fit-content; min-height: var(--ctl-m); padding: 4px var(--s-3) 4px 14px; border-radius: var(--r-full);
    background: var(--fill); color: var(--text-3); }
  input { flex: 1; min-width: 0; font: 450 var(--fs-row)/1 var(--font-text); letter-spacing: -0.012em; color: var(--text); }
  input::placeholder { color: var(--text-3); }
  input::-webkit-search-cancel-button { display: none; }
  button { position: relative; display: flex; color: var(--text-3); padding: 4px; }
  button::after { content: ''; position: absolute; inset: -10px; } /* a 44 px target around the small cross */
</style>
