<script lang="ts">
  // The app's one search over whatever tab I am on, where the web bar isn't (Telegram on a phone: KRI's long press away from Today);
  // the Afisha's global results (screens/afisha/Everything) in a sheet. Back closes it and the tab stays where it was.
  import { onMount } from 'svelte';
  import SearchIcon from '@lucide/svelte/icons/search';
  import { close, ui, type Overlay } from '../../lib/state/ui.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { data } from '../../lib/state/data.svelte';
  import Sheet from '../../ui/Sheet.svelte';
  import SearchBar from '../../ds/SearchBar.svelte';
  import Everything from '../afisha/Everything.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  let q = $state(''), box = $state<HTMLElement>();
  // shortcut: the upcoming events the app holds (the Afisha's own search adds last month's ended ones); share List's list if missed
  const events = $derived(data.events.filter((e) => e.status !== 'cancelled'));
  // a result that lives in a tab (a forum post) switches to it: the sheet steps aside
  const tab = ui.tab;
  $effect(() => { if (ui.tab !== tab) close(overlay.id); });
  // mounted inside the opening tap (openers `search` flushes): the focus there brings iOS's keyboard
  onMount(() => box?.querySelector('input')?.focus({ preventScroll: true }));
</script>

<Sheet {overlay} icon={SearchIcon} tall title={t('web.search')}>
  <div class="ds find" data-theme={document.documentElement.dataset.theme} bind:this={box}><SearchBar bind:value={q} placeholder={t('list.search')} label={t('list.search')} clearLabel={t('common.clear')} /></div>
  {#if q.trim()}<Everything {q} {events} />{/if}
</Sheet>

<style>
  .find { margin-bottom: var(--s-4); }
</style>
