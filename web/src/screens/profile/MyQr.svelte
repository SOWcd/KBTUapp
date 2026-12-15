<script lang="ts">
  // The code on the back of the lanyard lifts into a pass. Its white plate stays above the light.
  import type { PersonCard } from '../../lib/api';
  import { hero, QR_LOOK, lookOf, STRAP, banded, clubLook, lookVars } from '../../lib/awards';
  import SowerArt from '../../ui/SowerArt.svelte';
  import { close, type Overlay } from '../../lib/state/ui.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { haptic, onIos, openLink, tg } from '../../lib/tg';
  import { session } from '../../lib/state/session.svelte';
  import Wallet from '@lucide/svelte/icons/wallet';
  import { glass } from '../../ui/glass';
  import { spring } from '../../ui/turn';
  import { passMotion, press, release } from '../../ui/pass.svelte';
  import Qr from '../../ui/Qr.svelte';
  import '../../lib/qrnow'; // its code in the first frame (lib/qr.svelte.ts)
  import Avatar from '../../ui/Avatar.svelte';
  import Frame from '../../ui/Frame.svelte';
  import Founder from '../../ui/Founder.svelte';
  import LookMark from '../../ui/LookMark.svelte';
  import LanyardBand from '../../ui/LanyardBand.svelte';
  import LanyardHolo from '../../ui/LanyardHolo.svelte';
  import '../../ui/lanyard.css';
  import QrCode from '@lucide/svelte/icons/qr-code';

  // from: the code on my badge's back that was tapped; this one grows out of it and goes back into it
  let { overlay, link, p, from = null }: { overlay: Overlay; link: string; p: PersonCard; from?: Element | null } = $props();
  // this QR as an Apple Wallet pass, for every event's door (server/kbtu/wallet.py): where Wallet is (an iPhone, a Mac).
  // The link opens in the browser, which hands the signed file to Wallet's own Add sheet
  const wallet = $derived(onIos || tg.platform === 'macos' ? session.me?.wallet : undefined);
  // ponytail: our own black pill, not Apple's "Add to Apple Wallet" artwork; swap in the official badge (developer.apple.com/wallet/add-to-apple-wallet-guidelines) with the certificate
  const h = $derived(hero(p));
  const look = $derived(lookOf(p)); // the class and the strap's word
  // The capsule takes the same dark surround as the pass in both themes.
  $effect(() => { overlay.title = t('me.qr'); overlay.icon = QrCode; overlay.theme = 'dark'; });

  let wrap: HTMLDivElement;
  let scrim: HTMLDivElement;
  let plate: HTMLDivElement;
  let stage: HTMLDivElement, glint: HTMLElement, details: HTMLDivElement;
  function flight(closing: boolean): Animation[] {
    const source = from?.isConnected ? from.getBoundingClientRect() : null;
    const target = plate.getBoundingClientRect(), bounds = stage.getBoundingClientRect();
    const anchored = source && source.width > 0 && target.width > 0;
    const cx = target.left + target.width / 2, cy = target.top + target.height / 2;
    const dx = anchored ? source.left + source.width / 2 - cx : 0;
    const dy = anchored ? source.top + source.height / 2 - cy : 36;
    const scale = anchored ? source.width / target.width : 0.88;
    const hand = dx > 0 ? -1 : 1;
    stage.style.transformOrigin = `${cx - bounds.left}px ${cy - bounds.top}px`;
    // One spring drives the lift and the turn. Both end face-on when the plate reaches its seat.
    const path = spring(0.76, 32).map(progress => {
      const left = 1 - progress, lift = Math.sin(Math.PI * progress);
      const x = dx * left, y = dy * left - 14 * lift;
      return {
        transform: `translate(${x}px, ${y}px) perspective(900px) translateZ(${48 * lift}px) rotateX(${-13 * lift}deg) rotateY(${hand * 32 * lift}deg) scale(${1 + (scale - 1) * left})`,
        opacity: Math.min(1, progress * 5),
      };
    });
    // Every track shares the same clock so Back can reverse before the controls have appeared.
    const timing: KeyframeAnimationOptions = { duration: closing ? 290 : 540, direction: closing ? 'reverse' : 'normal', fill: closing ? 'forwards' : 'backwards' };
    return [
      stage.animate(path, timing),
      glint.animate([
        { transform: 'translateX(-62%)', opacity: 0 },
        { opacity: 0.8, offset: 0.35 },
        { transform: 'translateX(4%)', opacity: 0, offset: 0.78 },
        { transform: 'translateX(4%)', opacity: 0 },
      ], timing),
      scrim.animate([{ opacity: 0 }, { opacity: 1, offset: 0.65 }, { opacity: 1 }], timing),
      details.animate([{ opacity: 0 }, { opacity: 0, offset: 0.45 }, { opacity: 1 }], timing),
    ];
  }
  passMotion(() => overlay, () => ({ wrap, scrim }), flight);
</script>

<div class="scrim" bind:this={scrim} onclick={() => close(overlay.id)} role="presentation"></div>
<div class="wrap" bind:this={wrap}>
  <div class="page">
  <div class="stage {look}" bind:this={stage} class:club={!!clubLook(look)} style={lookVars(look)}>
    <!-- the card and its clip tilt as one (the clip hung still above the slot) -->
    <div class="card" use:glass role="group" aria-label={t('me.qr')}
         onpointerdown={press} onpointerup={release} onpointercancel={release} onpointerleave={release}>
    <div class="pass" class:banded={banded(look)}>
      {#if banded(look)}<LanyardBand {look} />{:else if look === 'sower'}<SowerArt />{/if}
      <span class="slot" aria-hidden="true"></span>
      <div class="who">
        <span class="ph"><Avatar person={h.person} size={46} tappable={false} /><Frame id={h.frame} /></span>
        <span class="tx">
          <b class="nm">{h.name}{#if h.status}<Founder size={17} />{/if}</b>
          <span class="role">{h.title}</span>
        </span>
      </div>
      <div class="plate" bind:this={plate}>
        <Qr text={link} tone={QR_LOOK[look]}><LookMark {look} /></Qr>
      </div>
      <span class="foot"><LanyardHolo {look} no={h.no} /></span>
      <i class="lan-glint" bind:this={glint} aria-hidden="true"></i>
    </div>
    <div class="strap lan-strap" aria-hidden="true"><span>{STRAP[look]}</span></div>
    <div class="lan-clip" aria-hidden="true"></div>
    </div>
  </div>
  <div class="details" bind:this={details}>
    <p class="hint">{t('me.qrHint')}</p>
    {#if wallet}<button class="pill wallet" onclick={() => { haptic.tap(); openLink(wallet, true); }}><Wallet size={18} strokeWidth={2.2} />{t('me.wallet')}</button>{/if}
  </div>
  </div>
</div>

<style>
  .scrim {
    position: absolute; inset: 0; z-index: var(--z-sheet);
    background: rgba(8, 8, 8, 0.96);
  }
  .wrap { position: absolute; inset: 0; z-index: var(--z-sheet); pointer-events: none; display: flex; flex-direction: column; padding-bottom: var(--safe-bottom); }
  /* the content scrolls in a box that ends above the home bar: a long text or a short phone never puts a
     button under it; no fade at its end (it ate the hint's last line on a short phone, Nov 2). Taps on its empty space still reach the scrim (closes) */
  .page { flex: 1; min-height: 0; overflow-x: hidden; overflow-y: auto; scrollbar-width: none; pointer-events: none; display: flex; flex-direction: column; align-items: center;
    gap: 14px; padding: calc(max(var(--top), var(--head-bottom)) + 8px) 20px 20px; /* below the capsule even where Telegram reports no header */ }
  .page::-webkit-scrollbar { display: none; }
  .page > :global(*) { pointer-events: auto; }
  .page > :global(:first-child) { margin-top: auto; }
  .page > :global(:last-child) { margin-bottom: auto; }
  .details { display: grid; justify-items: center; gap: 14px; }
  .stage { perspective: 900px; display: flex; flex-direction: column; align-items: center; padding-top: 46px; }
  /* the strap and clip as on the badge (Hero.svelte) */
  /* the strap tilts with the card too, out from under the capsule */
  .strap { position: absolute; z-index: 1; top: -46px; left: 50%; margin-left: -13px; width: 26px; height: 46px; display: flex; justify-content: center; align-items: center; padding-bottom: 7px; overflow: hidden;
    background: linear-gradient(90deg, #1B36A0, #3B6BFF 50%, #1B36A0); box-shadow: 0 2px 6px rgba(0, 0, 0, 0.25); }
  .strap span { writing-mode: vertical-rl; transform: rotate(180deg); font: 800 7.5px/26px var(--font-text); letter-spacing: 0.22em; color: rgba(255, 255, 255, 0.8); white-space: nowrap; }

  /* the badge's own material, seen from the back */
  .pass {
    position: relative; overflow: hidden; width: min(330px, calc(100vw - 40px), max(220px, calc(100dvh - 480px))); padding: 26px 0 16px; /* a band makes it taller: a short phone narrows it so the two-line hint under it stays in sight */ border-radius: 26px; color: #fff;
    background: radial-gradient(110% 70% at 0% 0%, rgba(124, 77, 255, 0.6), transparent 55%), linear-gradient(160deg, #2A4FD6, #121A3D 70%);
    box-shadow: 0 34px 60px -22px rgba(0, 0, 0, 0.75), 0 10px 24px -12px rgba(0, 0, 0, 0.45), inset 0 1px 0 rgba(255, 255, 255, 0.28);
  }
  .card { position: relative; touch-action: manipulation; transition: transform 160ms ease-out;
    transform: rotateX(calc(var(--gy, 0) * -7deg + var(--py, 0) * 5deg)) rotateY(calc(var(--gx, 0) * 9deg - var(--px, 0) * 5deg)) scale(var(--ps, 1)); }
  /* slid by transform on its own layer, not repainted with the pass on every tilt frame (Hero's .badge::after: same math) */
  .pass::after { content: ''; position: absolute; top: 0; bottom: 0; left: 0; width: 260%; pointer-events: none;
    background: linear-gradient(115deg, transparent 32%, rgba(255, 255, 255, 0.12) 46%, transparent 60%);
    transform: translateX(calc(-30.769% - var(--gx, 0) * 27.692%)); will-change: transform; }
  .slot { position: absolute; z-index: 1; top: 9px; left: 50%; width: 46px; height: 8px; margin-left: -23px; border-radius: 4px;
    background: rgba(5, 8, 20, 0.55); box-shadow: inset 0 1px 2px rgba(0, 0, 0, 0.7), 0 1px 0 rgba(255, 255, 255, 0.16); }

  .who { position: relative; display: flex; align-items: center; gap: 12px; margin: 0 18px; }
  .banded { padding-top: 0; width: min(330px, calc(100vw - 40px), max(220px, calc(100dvh - 520px))); } /* the art band on top (LanyardBand): ~90 px taller, so it narrows sooner and the hint under it stays in sight; not so soon that a big phone gets a thin card;
     never under 220 px (an SE-sized phone made it thinner than its name and number): the page scrolls instead */
  /* the 220 px floor: on a short phone (SE, 320x568) the card went thinner than its name and number; the page scrolls instead */
  .banded .who { margin-top: 14px; }
  .foot { display: block; margin: 14px 18px 0; }
  .ph { position: relative; flex: none; padding: 2px; border-radius: 15px; background: rgba(255, 255, 255, 0.16); }
  .banded .ph, .studex .ph { background: #fff; }
  .ph :global(.av), .ph :global(.av img), .ph :global(.ini) { border-radius: 13px; }
  .tx { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
  .nm { display: flex; align-items: center; gap: 6px; font: 780 19px/1.15 var(--font-display); letter-spacing: -0.02em; }
  .role { font: 760 var(--fs-tab)/1.25 var(--font-text); letter-spacing: 0.13em; text-transform: uppercase; color: var(--role, #A9C0FF); }

  .plate { position: relative; z-index: 5; margin: 14px 18px 0; padding: 16px; border-radius: 22px; background: #fff;
    box-shadow: 0 16px 30px -18px rgba(0, 0, 0, 0.6), inset 0 0 0 1px rgba(10, 15, 36, 0.05); }

  /* CyberSport's QR in a neon frame */
  .cybersportkbtu .plate { box-shadow: 0 0 0 1.5px rgb(240, 124, 255), 0 0 0 5px rgba(232, 90, 255, 0.16), 0 0 26px rgba(214, 58, 240, 0.6), 0 16px 30px -18px rgba(0, 0, 0, 0.6); }
  /* each look's body and strap below its band (LanyardBand), as on the badge (Hero.svelte) */
  .cheer { --role: #FFC83D; }
  .cheer .pass { background: linear-gradient(180deg, rgb(24, 26, 52) 124px, rgb(9, 10, 20)); } /* from the band's last colour where it ends: no seam */
  .cheer .strap { background: linear-gradient(90deg, rgb(20, 22, 44), rgb(46, 50, 88) 50%, rgb(20, 22, 44)); box-shadow: inset 1px 0 0 rgba(232, 192, 98, 0.45), inset -1px 0 0 rgba(232, 192, 98, 0.45), 0 2px 6px rgba(0, 0, 0, 0.25); }
  .cheer .strap span { color: rgb(255, 200, 61); }
  .knights { --role: rgb(232, 196, 120); }
  .knights .pass { background: linear-gradient(180deg, rgb(11, 29, 68) 124px, rgb(5, 14, 36)); }
  .knights .strap { background: linear-gradient(90deg, rgb(11, 29, 68), rgb(30, 74, 158) 50%, rgb(11, 29, 68)); box-shadow: inset 1px 0 0 rgba(232, 196, 120, 0.6), inset -1px 0 0 rgba(232, 196, 120, 0.6), 0 2px 6px rgba(0, 0, 0, 0.25); }
  .knights .strap span { letter-spacing: 0.12em; color: rgb(232, 196, 120); } /* seven letters on the short strap */
  .moments { --role: #F4D9BE; }
  /* below the band the look's texture goes on: Moments' film grain and a warm leak, Faces' club lights */
  .moments .pass { background: radial-gradient(60% 40% at 100% 70%, rgba(255, 150, 80, 0.16), transparent 70%), linear-gradient(180deg, #3A2419, #160D09); }
  .moments .pass::before { content: ''; position: absolute; inset: 0; pointer-events: none; opacity: 0.12; mix-blend-mode: overlay;
    background: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='120' height='120'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='2' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='120' height='120' filter='url(%23n)'/%3E%3C/svg%3E"); }
  .moments .strap { background: repeating-linear-gradient(180deg, transparent 0 3px, rgba(233, 210, 186, 0.8) 3px 6px, transparent 6px 8px) 3px 0 / 3px 100% no-repeat, repeating-linear-gradient(180deg, transparent 0 3px, rgba(233, 210, 186, 0.8) 3px 6px, transparent 6px 8px) calc(100% - 3px) 0 / 3px 100% no-repeat, rgb(27, 19, 16); }
  .moments .strap span { color: rgb(242, 179, 92); letter-spacing: 0.12em; }
  .faces { --role: #FF9BD6; }
  .faces .pass { background: radial-gradient(circle at 8% 62%, rgba(255, 79, 154, 0.3) 0 4px, transparent 9px), radial-gradient(circle at 93% 48%, rgba(110, 123, 255, 0.3) 0 3px, transparent 8px),
    radial-gradient(circle at 90% 90%, rgba(255, 164, 61, 0.28) 0 5px, transparent 10px), radial-gradient(80% 50% at 50% 100%, rgba(200, 64, 255, 0.22), transparent 70%), linear-gradient(180deg, #0E0C14, #050408); }
  .faces .strap { background: linear-gradient(90deg, rgba(0, 0, 0, 0.3), transparent 35% 65%, rgba(0, 0, 0, 0.3)), linear-gradient(180deg, #6E7BFF, #C04BFF 55%, #FF4F9A); } /* shaded round like the others */
  .faces .strap span { color: #fff; }
  .studex { --role: rgba(255, 255, 255, 0.92); }
  .studex .pass { background: linear-gradient(180deg, #13295C, #081633); }
  .studex .strap { background: linear-gradient(90deg, #A9271E, #CF3428 50%, #A9271E); }
  /* SOWER: as on the card (Hero): black, a white stitch on the strap */
  .sower { --role: rgb(245, 245, 247); }
  .sower .pass { background: rgb(10, 10, 11); }
  .sower .ph { background: rgba(255, 255, 255, 0.12); }
  .sower .strap { background: linear-gradient(rgba(255, 255, 255, 0.5), rgba(255, 255, 255, 0.5)) 3px 0 / 1px 100% no-repeat, linear-gradient(90deg, rgb(17, 17, 17), rgb(29, 29, 31) 45%, rgb(29, 29, 31) 55%, rgb(12, 12, 12)); }
  .sower .strap span { color: rgb(161, 161, 166); letter-spacing: 0.28em; }
  /* the template's clubs (CLUB_LOOKS as CSS variables, Hero's): the body goes on from the band's last colour, no seam */
  .club .pass { background: linear-gradient(180deg, var(--c2) 124px, var(--c3)); color: var(--ink); }
  .club .strap { background: linear-gradient(90deg, var(--s1), var(--s2) 50%, var(--s1)); }
  .club .strap span { color: var(--s3); letter-spacing: var(--sl); font-size: var(--sf); font-weight: var(--sfw); line-height: var(--slh); white-space: pre; text-align: center; }
  /* CyberSport's strap edged in neon, a faint angular hatch, the letters glowing */
  .cybersportkbtu .strap { background: repeating-linear-gradient(135deg, rgba(240, 124, 255, 0.09) 0 1.5px, transparent 1.5px 5px), linear-gradient(90deg, var(--s1), var(--s2) 50%, var(--s1));
    box-shadow: inset 1px 0 0 rgba(240, 124, 255, 0.75), inset -1px 0 0 rgba(240, 124, 255, 0.75), 0 0 8px rgba(214, 58, 240, 0.35); }
  .cybersportkbtu .strap span { text-shadow: 0 0 4px rgba(240, 124, 255, 0.7); }
  /* Dice and Destiny's strap stitched along both edges in old gold */
  .diceanddestinykbtu .strap { box-shadow: inset 1.5px 0 0 rgba(30, 4, 4, 0.5), inset -1.5px 0 0 rgba(30, 4, 4, 0.5), inset 2.5px 0 0 rgba(201, 161, 90, 0.7), inset -2.5px 0 0 rgba(201, 161, 90, 0.7); }
  /* The Bay Harbor Society's strap: black webbing in a fine twill, a soft sheen down its middle, stitched in blood red
     along both edges */
  .thebayharborsociety .strap { background: repeating-linear-gradient(180deg, rgba(179, 18, 30, 0.95) 0 2px, transparent 2px 4px) 2.5px 0 / 0.8px 100% no-repeat,
      repeating-linear-gradient(180deg, rgba(179, 18, 30, 0.95) 0 2px, transparent 2px 4px) calc(100% - 2.5px) 0 / 0.8px 100% no-repeat,
      repeating-linear-gradient(45deg, rgba(0, 0, 0, 0.35) 0 0.7px, transparent 0.7px 2px), repeating-linear-gradient(-45deg, rgba(255, 255, 255, 0.03) 0 0.7px, transparent 0.7px 2px),
      linear-gradient(90deg, var(--s1), var(--s2) 30%, rgb(44, 44, 48) 50%, var(--s2) 70%, var(--s1));
    box-shadow: inset 1px 0 0 rgba(0, 0, 0, 0.7), inset -1px 0 0 rgba(0, 0, 0, 0.7), 0 2px 6px rgba(0, 0, 0, 0.35); }
  .club .ph { background: var(--ring); }

  .hint { max-width: 300px; text-align: center; font: 550 var(--fs-sub)/1.35 var(--font-text); color: rgba(255, 255, 255, 0.66); }
  .pill { position: relative; height: 44px; padding: 0 24px; border-radius: var(--r-full); color: #fff; font: 650 var(--fs-body)/1 var(--font-text); background-color: rgba(255, 255, 255, 0.1); }
  .pill:active { transform: scale(0.96); }
  /* Wallet's own look: black, a hairline that keeps its edge on the dark scrim */
  .wallet { display: flex; align-items: center; gap: 8px; background-color: black; box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.3); transition: transform var(--t-fast) var(--ease); }
  @media (prefers-reduced-motion: reduce) {
    .card, .wallet:active { transform: none; transition: none; }
    .pass::after { display: none; }
  }
  :global(html.lowfx) .card { transform: none; transition: none; }
</style>
