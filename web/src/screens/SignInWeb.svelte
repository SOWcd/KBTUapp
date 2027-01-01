<script lang="ts">
  // Sign in with KBTU App: the one consent screen for every site (server logic/oidc.py), GPA Quest's first door too.
  // Whose account, exactly what the site gets, one tap even after a yes; never a return by itself.
  import { onMount } from 'svelte';
  import AppWindow from '@lucide/svelte/icons/app-window';
  import Bell from '@lucide/svelte/icons/bell';
  import Gamepad2 from '@lucide/svelte/icons/gamepad-2';
  import Globe from '@lucide/svelte/icons/globe';
  import IdCard from '@lucide/svelte/icons/id-card';
  import ShieldCheck from '@lucide/svelte/icons/shield-check';
  import Users from '@lucide/svelte/icons/users';
  import { api } from '../lib/api';
  import { bootOut } from '../lib/boot';
  import type { SigninAccount } from '../lib/gpaquestWeb';
  import { t } from '../lib/i18n/index.svelte';
  import { recovery } from '../lib/state/recovery';
  import Button from '../ui/Button.svelte';
  import KbtuMark from '../ui/KbtuMark.svelte';

  type Site = { id: string; name: string; icon?: string; privacy?: string; terms?: string; profile?: boolean };
  // approve and cancel leave the page themselves (to the site's verified address); approve never rejects
  let { app, account, approve, cancel }: { app: Site; account: SigninAccount; approve: () => Promise<void>; cancel: () => void } = $props();
  // GPA Quest keeps the words its players said yes to (server gpaquest.CONSENT); every other site the same si.* words
  const gq = $derived(app.id === 'gpaquest');
  const facts = $derived(gq ? [[Globe, t('gq.siSite')], [IdCard, t('gq.siGets')], [Users, t('gq.siSeen')], [Bell, t('gq.siNotify')]] as const
    : [[Globe, t('si.site', { app: app.name })], [IdCard, t(app.profile ? 'si.gets' : 'si.getsNumber')], [ShieldCheck, t('si.nothing')]] as const);
  const nbsp = (s: string) => s.replace(/(GPA|KBTU) /g, '$1\u00a0');
  let busy = $state<'approve' | 'switch' | null>(null);
  let failed = $state(false);

  onMount(() => {
    bootOut();
    // A history restore can hold the name of someone who signed out while this page was away.
    const restore = (e: PageTransitionEvent) => { if (e.persisted) location.reload(); };
    addEventListener('pageshow', restore);
    return () => removeEventListener('pageshow', restore);
  });

  async function yes() {
    if (busy) return;
    busy = 'approve';
    await approve();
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
  <section class="question" aria-labelledby="si-title">
    <div class="marks" aria-hidden="true">
      <KbtuMark size={32} /><span>×</span>
      {#if app.icon}<img src={app.icon} alt="" width="32" height="32">{:else if gq}<Gamepad2 size={32} />{:else}<AppWindow size={32} />{/if}
    </div>
    <h1 class="fs-t1" id="si-title">{nbsp(gq ? t('gq.siTitle') : t('si.title', { app: app.name }))}</h1>
    <div class="identity">
      <p class="account fs-body" dir="auto">{t('gq.browserAccount', { name: account.name })}</p>
      <Button kind="plain" size="s" disabled={busy === 'approve'} loading={busy === 'switch'} onclick={switchAccount}>
        {t('gq.browserSwitch')}
      </Button>
    </div>
    {#if !account.agreed}
      <ul class="facts fs-sub">
        {#each facts as [Icon, text] (text)}
          <li><Icon size={18} aria-hidden="true" /><span>{text}</span></li>
        {/each}
      </ul>
      {#if app.privacy || app.terms}
        <p class="links fs-sub">
          {#if app.privacy}<a href={app.privacy} target="_blank" rel="noreferrer">{t(gq ? 'gq.siPrivacy' : 'si.privacy')}</a>{/if}
          {#if app.terms}<a href={app.terms} target="_blank" rel="noreferrer">{t(gq ? 'gq.siRules' : 'si.terms')}</a>{/if}
        </p>
      {/if}
    {/if}
    <div class="actions">
      <Button size="l" full loading={busy === 'approve'} disabled={busy === 'switch'} onclick={yes}>
        {account.agreed ? (gq ? t('gq.browserContinue') : t('si.continue', { app: app.name })) : t(gq ? 'gq.siOk' : 'si.ok')}
      </Button>
      <Button kind="plain" full disabled={busy !== null} onclick={cancel}>
        {t(gq ? 'gq.siGuest' : 'common.cancel')}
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
  .marks img { border-radius: var(--r-s); object-fit: cover; }
  .identity { justify-content: space-between; gap: 0 var(--s-3); }
  .account { font-weight: 600; overflow-wrap: anywhere; }
  .facts { display: grid; gap: var(--s-2); list-style: none; margin: 0; padding: 0; }
  .facts li { display: grid; grid-template-columns: auto 1fr; gap: var(--s-3); align-items: start; }
  .links a { color: inherit; text-underline-offset: .2em; }
  .actions { display: grid; gap: var(--s-1); }
  h1, p { margin: 0; }
</style>
