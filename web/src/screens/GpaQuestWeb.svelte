<script lang="ts">
  import { onMount } from 'svelte';
  import Bell from '@lucide/svelte/icons/bell';
  import Gamepad2 from '@lucide/svelte/icons/gamepad-2';
  import Globe from '@lucide/svelte/icons/globe';
  import IdCard from '@lucide/svelte/icons/id-card';
  import Users from '@lucide/svelte/icons/users';
  import { api } from '../lib/api';
  import { bootOut } from '../lib/boot';
  import { GQ_ORIGIN, gameReturn, type GameRequest } from '../lib/gpaquestWeb';
  import { t } from '../lib/i18n/index.svelte';
  import { recovery } from '../lib/state/recovery';
  import Button from '../ui/Button.svelte';
  import KbtuMark from '../ui/KbtuMark.svelte';

  type Account = Awaited<ReturnType<typeof api.gqBrowser>>;
  let { game, account }: { game: GameRequest; account: Account } = $props();
  const facts = [[Globe, 'gq.siSite'], [IdCard, 'gq.siGets'], [Users, 'gq.siSeen'], [Bell, 'gq.siNotify']] as const;
  let busy = $state<'approve' | 'switch' | null>(null);
  let failed = $state(false);

  onMount(() => {
    bootOut();
    // A history restore can hold the name of someone who signed out while this page was away.
    const restore = (e: PageTransitionEvent) => { if (e.persisted) location.reload(); };
    addEventListener('pageshow', restore);
    return () => removeEventListener('pageshow', restore);
  });

  async function approve() {
    if (busy) return;
    busy = 'approve';
    try {
      const result = await api.gqApprove(game, account);
      gameReturn(game.state, result);
    } catch {
      gameReturn(game.state, { error: 'unavailable' });
    }
  }

  async function switchAccount() {
    if (busy) return;
    busy = 'switch';
    failed = false;
    try {
      // Register the existing recovery scope so sign-out clears this browser's saved account data.
      recovery.last();
      await api.webLogout();
      location.reload();
    } catch {
      busy = null;
      failed = true;
    }
  }
</script>

<main class="scroll page">
  <section class="question" aria-labelledby="gq-web-title">
    <div class="marks" aria-hidden="true"><KbtuMark size={32} /><span>×</span><Gamepad2 size={32} /></div>
    <h1 class="fs-t1" id="gq-web-title">{t('gq.siTitle').replace(/(GPA|KBTU) /g, '$1\u00a0')}</h1>
    <div class="identity">
      <p class="account fs-body" dir="auto">{t('gq.browserAccount', { name: account.name })}</p>
      <Button kind="plain" size="s" disabled={busy === 'approve'} loading={busy === 'switch'} onclick={switchAccount}>
        {t('gq.browserSwitch')}
      </Button>
    </div>
    {#if !account.agreed}
      <ul class="facts fs-sub">
        {#each facts as [Icon, key] (key)}
          <li><Icon size={18} aria-hidden="true" /><span>{t(key)}</span></li>
        {/each}
      </ul>
      <p class="links fs-sub">
        <a href={`${GQ_ORIGIN}/privacy/`} target="_blank" rel="noreferrer">{t('gq.siPrivacy')}</a>
        <a href={`${GQ_ORIGIN}/pravila/`} target="_blank" rel="noreferrer">{t('gq.siRules')}</a>
      </p>
    {/if}
    <div class="actions">
      <Button size="l" full loading={busy === 'approve'} disabled={busy === 'switch'} onclick={approve}>
        {t(account.agreed ? 'gq.browserContinue' : 'gq.siOk')}
      </Button>
      <Button kind="plain" full disabled={busy !== null} onclick={() => gameReturn(game.state, { error: 'denied' })}>
        {t('gq.siGuest')}
      </Button>
      {#if failed}<p class="fs-sub" role="alert">{t('common.error')}</p>{/if}
    </div>
  </section>
</main>

<style>
  .page { position: absolute; inset: 0; display: grid; padding: max(var(--safe-top), var(--s-4)) var(--s-4) max(var(--safe-bottom), var(--s-4)); }
  .question { width: min(100%, 26rem); margin: auto; display: grid; gap: var(--s-3); }
  .marks, .links, .identity { display: flex; align-items: center; gap: var(--s-4); flex-wrap: wrap; }
  .marks, .facts { color: var(--text-2); }
  .identity { justify-content: space-between; gap: 0 var(--s-3); }
  .account { font-weight: 600; overflow-wrap: anywhere; }
  .facts { display: grid; gap: var(--s-2); list-style: none; margin: 0; padding: 0; }
  .facts li { display: grid; grid-template-columns: auto 1fr; gap: var(--s-3); align-items: start; }
  .links a { color: inherit; text-underline-offset: .2em; }
  .actions { display: grid; gap: var(--s-1); }
  h1, p { margin: 0; }
</style>
