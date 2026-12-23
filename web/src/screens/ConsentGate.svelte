<script lang="ts">
  // Ask each signed-in account to accept the current policy and terms. Later keeps the app open; what needs the policy asks again (server: 403 consent).
  import { cubicInOut } from 'svelte/easing';
  import ShieldCheck from '@lucide/svelte/icons/shield-check';
  import ArrowUpRight from '@lucide/svelte/icons/arrow-up-right';
  import Button from '../ui/Button.svelte';
  import Group from '../ui/Group.svelte';
  import Row from '../ui/Row.svelte';
  import { glass } from '../ui/glass';
  import { burst } from '../ui/burst';
  import { api } from '../lib/api';
  import { say } from '../lib/state/ui.svelte';
  import { session } from '../lib/state/session.svelte';
  import { t, i18n } from '../lib/i18n/index.svelte';
  import { haptic, openLink } from '../lib/tg';

  // still: it stands there at once (under the splash, or in place of the note that the check waits); else it rises.
  // ongone: its exit has ended, the app is free
  let { still = false, oncancel, ongone }: { still?: boolean; oncancel?: () => void; ongone?: () => void } = $props();
  let busy = $state(false), done = $state(false), seal: HTMLElement;
  const lines = $derived(t('consent.text').split('\n'));

  // One solid sheet that always leaves upward, off a page already drawn. The whole screen moves, never fades: WebKit drops a backdrop-filter under a fading parent, so
  // the glass button switched on or off at once (owner, Nov 2).
  function slide(_: Element, { to }: { to: number }) {
    const now = still && to > 0;
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return { duration: now ? 0 : 120, css: (t: number) => `opacity: ${t}` };
    return { duration: now ? 0 : 480, easing: cubicInOut, css: (_t: number, u: number) => `transform: translateY(${u * to}%)` };
  }

  async function agree() {
    if (busy) return;
    busy = true;
    try {
      const me = await api.consent(session.policy);
      // the accept as a moment: the seal turns green with a burst, then the gate lifts off the app
      done = true; haptic.ok();
      const r = seal.getBoundingClientRect();
      burst(false, { x: r.left + r.width / 2, y: r.top + r.height / 2 }, 'sparkles_3d');
      setTimeout(() => {
        if (!session.revoked && !session.banned && session.me?.id === me.id) session.me = me;
      }, 600);
    } catch { haptic.error(); say(t('common.error'), 'warning_3d'); busy = false; }
  }
</script>

<div class="gate" class:done role="dialog" aria-modal="true" aria-labelledby="cg-t"
     in:slide|global={{ to: 100 }} out:slide|global={{ to: -100 }} onoutroend={ongone} onintrostart={() => { busy = done = false; }}>
  <span class="blob b1"></span><span class="blob b2"></span><span class="blob b3"></span>
  <div class="body">
    <div class="hero">
      <span class="halo"></span><span class="ring"></span>
      <span class="seal glass" bind:this={seal} use:glass><ShieldCheck size={40} strokeWidth={1.6} /></span>
    </div>
    <h1 id="cg-t" class="t-h1">{t('consent.title')}</h1>
    <!-- the text's lines as Settings' rows with their soft mark -->
    <div class="grp">
      <Group>
        {#each lines as text, i (i)}
          <Row title={text}>{#snippet lead()}<span class="tile"><ShieldCheck size={18} strokeWidth={2} /></span>{/snippet}</Row>
        {/each}
      </Group>
    </div>
    <span class="lnk">
      <Button kind="plain" size="m" onclick={() => openLink(`${location.origin}/privacy?lang=${i18n.lang}`)}>{t('set.policy')}<ArrowUpRight size={16} /></Button>
      <Button kind="plain" size="m" onclick={() => openLink(`${location.origin}/terms?lang=${i18n.lang}`)}>{t('login.terms')}<ArrowUpRight size={16} /></Button>
    </span>
  </div>
  <!-- a button, not a panel: its own width, centred, the list fading out above it -->
  <div class="foot">
    <Button kind="glass" size="l" loading={busy} onclick={agree}>{t('consent.ok')}</Button>
    {#if oncancel}<Button kind="plain" size="m" onclick={oncancel}>{t('consent.later')}</Button><p class="t-foot later">{t('consent.laterNote')}</p>{/if}
  </div>
</div>

<style>
  .later { margin: 0; max-width: 280px; text-align: center; text-wrap: balance; color: var(--text-3); }
  .gate { position: absolute; inset: 0; z-index: calc(var(--z-sheet) + 8); /* over every bar and sheet, under a toast */ display: flex; flex-direction: column; overflow: hidden;
    padding: var(--page-top) 20px 0; background: var(--bg); }

  /* a living ground: three soft lights drifting slowly behind the glass */
  .blob { position: absolute; width: 70vw; height: 70vw; border-radius: 50%; filter: blur(60px); opacity: 0.55; pointer-events: none; animation: drift 18s ease-in-out infinite alternate; }
  .b1 { top: -18vw; left: -20vw; background: rgba(59, 107, 255, 0.55); }
  .b2 { top: 30%; right: -30vw; background: rgba(124, 77, 255, 0.45); animation-duration: 23s; animation-delay: -6s; }
  .b3 { bottom: -25vw; left: 5vw; background: rgba(53, 208, 255, 0.3); animation-duration: 27s; animation-delay: -12s; }
  :global(html[data-theme='light']) .blob { opacity: 0.3; }
  @keyframes drift { to { transform: translate(12vw, 8vh) scale(1.15); } }
  .body { position: relative; flex: 1; min-height: 0; overflow-y: auto; scrollbar-width: none; display: flex; flex-direction: column; align-items: center; gap: 18px; padding: 40px 0 calc(var(--safe-bottom) + 176px); }
  /* the list runs to the screen's edge under the button: a bottom padding on .gate cut it off in a hard band */
  .body::-webkit-scrollbar { display: none; }
  /* centred while it fits, scrolled from the top when it doesn't (a short phone): justify-content would cut the top off */
  .body > :first-child { margin-top: auto; }
  .body > :last-child { margin-bottom: auto; }
  .hero { position: relative; width: 96px; height: 96px; display: grid; place-items: center; margin-bottom: 4px; }
  .seal { position: relative; width: 96px; height: 96px; border-radius: var(--r-full); display: grid; place-items: center; color: var(--accent-text); }
  /* a slow turning light behind the seal, its colours the app's blue and violet */
  .halo { position: absolute; inset: -34px; border-radius: 50%; filter: blur(18px); opacity: 0.8; pointer-events: none;
    background: conic-gradient(from 0deg, rgba(59, 107, 255, 0.9), rgba(124, 77, 255, 0.85), rgba(53, 208, 255, 0.7), rgba(255, 107, 214, 0.55), rgba(59, 107, 255, 0.9));
    -webkit-mask: radial-gradient(closest-side, transparent 52%, black 60%, transparent 100%); mask: radial-gradient(closest-side, transparent 52%, black 60%, transparent 100%);
    animation: turn 9s linear infinite; }
  @keyframes turn { to { transform: rotate(1turn); } }
  .done .halo { filter: blur(22px) hue-rotate(-90deg); }
  .seal { transition: color 0.3s, transform 0.4s cubic-bezier(0.34, 1.56, 0.64, 1); }
  .done .seal { color: var(--success-text); transform: scale(1.12); }
  .ring { position: absolute; inset: 0; border-radius: var(--r-full); border: 1.5px solid var(--accent); opacity: 0; animation: pulse 2.8s ease-out infinite; }
  @keyframes pulse { 0% { transform: scale(1); opacity: 0.55; } 100% { transform: scale(1.7); opacity: 0; } }
  h1 { text-align: center; text-wrap: balance; }

  .grp { width: 100%; }
  .grp :global(.lead) { align-self: flex-start; padding-top: 10px; } /* the mark on the first line of a long one */
  .tile { background: var(--accent-soft); color: var(--accent-text); flex: none; width: 30px; height: 30px; border-radius: var(--r-xs); display: grid; place-items: center; }
  .lnk { display: flex; flex-wrap: wrap; justify-content: center; column-gap: var(--s-4); } /* one under the other where both don't fit: cut words can't be read before agreeing */
  .lnk :global(.lbl) { display: inline-flex; align-items: center; gap: 4px; }

  /* the button floats over the list, no band of its own behind it: the list scrolls under it */
  .foot { position: absolute; left: 0; right: 0; bottom: calc(var(--safe-bottom) + 16px); display: flex; flex-direction: column; align-items: center; gap: 6px; pointer-events: none; }
  .foot :global(.btn) { min-width: 220px; pointer-events: auto; } /* the app's glass button as it is (ui/Button glass) */
  :global(html.lowfx) .ring, :global(html.lowfx) .halo { animation: none; }
  :global(html.lowfx) .blob { animation: none; filter: none; opacity: 0.12; }
  @media (prefers-reduced-motion: reduce) { .blob, .ring, .halo { animation: none; } }
  /* a short phone: the links stand above the button, not under it */
  @media (max-height: 640px) { .body { gap: 10px; padding-top: 0; } .hero, .seal { width: 56px; height: 56px; } .seal :global(svg) { width: 26px; } .halo, .ring { display: none; } }
</style>
