<script lang="ts">
  // The phone's layout numbers (lib/entranceReadout.ts) to read and copy: on the sign-in screen (five taps on the emblem)
  // and in Settings > About (five taps on the app's name). The person sends them on; nothing leaves the phone by itself.
  import { t } from '../lib/i18n/index.svelte';
  import Button from './Button.svelte';

  let { text }: { text: string } = $props();
  let copied = $state(false);
  let field: HTMLTextAreaElement;
  async function copy() {
    try { await navigator.clipboard.writeText(text); copied = true; }
    catch { field.focus({ preventScroll: true }); field.select(); field.setSelectionRange(0, field.value.length); }
  }
</script>

<aside class="layout-readout" aria-label={t('web.layoutReadout')}>
  <label class="fs-cap" for="layout-readout">{t('web.layoutReadout')}</label>
  <textarea id="layout-readout" readonly value={text} bind:this={field} spellcheck="false"></textarea>
  <Button kind="secondary" onclick={copy}>{t(copied ? 'web.layoutCopied' : 'web.layoutCopy')}</Button>
</aside>

<style>
  .layout-readout { display: flex; flex-direction: column; gap: var(--s-2); padding: var(--s-3); border-radius: var(--r-l);
    background: var(--surface-solid); color: var(--text); border: 1px solid var(--line-2); }
  textarea { width: 100%; height: min(32vh, 240px); resize: none; font: var(--type-cap);
    overflow: auto; -webkit-touch-callout: default; }
</style>
