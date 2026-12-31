<script lang="ts">
  // The builder's first screen: its own consent, said before anything is stored (the server takes it with the first
  // write). Four plain lines and one button: the lines are the whole of it.
  import Button from '../../ui/Button.svelte';
  import { sw } from '../../lib/i18n/spring';

  let { onagree }: { onagree: () => void } = $props();
</script>

<section class="consent" aria-labelledby="spring-consent">
  <h2 id="spring-consent" class="fs-sec">{sw('cHead')}</h2>
  <ul>
    <li>{sw('c1')}</li>
    <li>{sw('c2')}</li>
    <li>{sw('c3')}</li>
    <li>{sw('c4')}</li>
  </ul>
  <Button kind="primary" size="l" full onclick={onagree}>{sw('cOk')}</Button>
</section>

<style>
  .consent { display: flex; flex-direction: column; gap: var(--s-3); }
  h2 { margin: 0 var(--s-1); }
  ul { margin: 0 0 var(--s-2); padding: 0; list-style: none; display: flex; flex-direction: column; gap: var(--s-3); }
  li { position: relative; padding-left: var(--s-6); font: var(--type-body); letter-spacing: var(--track-body); color: var(--text-2); }
  li::before { content: ''; position: absolute; left: var(--s-2); top: 0.55em; width: 6px; height: 6px; border-radius: var(--r-full); background: var(--text-3); }
</style>
