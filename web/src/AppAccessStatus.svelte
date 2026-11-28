<svelte:options runes={true} />

<script lang="ts">
  import Ban from '@lucide/svelte/icons/ban';
  import { t } from './lib/i18n/index.svelte';
  import { session } from './lib/state/session.svelte';
  import { openLink } from './lib/tg';
</script>

{#if session.revoked}
  <div class="banned" role="alert"><p>{t('common.error')}</p></div>
{/if}
{#if session.banned}
  <div class="banned" role="alertdialog" aria-labelledby="ban-t">
    <span class="bico"><Ban size={34} /></span>
    <h2 id="ban-t" class="t-h2">{t('ban.title')}</h2>
    {#if session.banned.reason}<p class="t-callout">{t('ban.reason', { reason: session.banned.reason })}</p>{/if}
    {#if session.banned.contact}<button class="bapp" onclick={() => openLink('https://t.me/' + session.banned!.contact)}>{t('ban.appeal')}</button>{/if}
    <p class="t-foot">{t('ban.data')}</p>
  </div>
{/if}

<style>
  .banned { position: absolute; inset: 0; z-index: 10000; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 12px;
    padding: 24px; text-align: center; background: var(--glow), var(--bg); }
  .bico { width: 72px; height: 72px; border-radius: 50%; display: grid; place-items: center; background: color-mix(in srgb, var(--danger) 16%, transparent); color: var(--danger-text); }
  .banned p { max-width: 320px; color: var(--text-2); overflow-wrap: anywhere; }
  .bapp { margin-top: 8px; height: 44px; padding: 0 20px; border-radius: var(--r-full); background: var(--surface-2); font: 650 15px/1 var(--font-text); }
</style>
