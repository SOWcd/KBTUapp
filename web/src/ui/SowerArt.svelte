<script lang="ts" module>
  // Three looks for the owner to pick from, all black and white: `seed` (grains thrown across the card), `orbit` (a
  // glass sphere of grains), `horizon` (a dark planet's lit edge). A tap on SOWER's swatch while it is worn (LookPage)
  // steps to the next one; ?sower=<look> sets one.
  // shortcut: the pick lives on this device only (everyone else sees the default), until he picks; then the other two go
  const LOOKS = ['orbit', 'seed', 'horizon'] as const; // the first is everyone's
  const KEY = 'kbtu.sower';
  function read(): string | null {
    if (typeof location === 'undefined') return null;
    const asked = new URLSearchParams(location.search).get('sower');
    try {
      if (asked === null) return localStorage.getItem(KEY);
      localStorage.setItem(KEY, asked);
    } catch { /* blocked: the link alone */ }
    return asked;
  }
  const at = (v: string | null) => Math.max(0, LOOKS.indexOf(v as (typeof LOOKS)[number]));
  const pick = $state({ i: at(read()) });
  export function nextSower() {
    pick.i = (pick.i + 1) % LOOKS.length;
    try { localStorage.setItem(KEY, LOOKS[pick.i]); } catch { /* blocked: until the app is closed */ }
  }
</script>

<script lang="ts">
  // The creator's own lanyard: a black card, white light, nothing else. Its particles are small SVGs of grains
  // (tools/sower-dots.mjs) used as masks, each depth on its own layer: the phone's tilt (--gx/--gy, `glass` on the
  // card) slides the depths against each other and a slow drift keeps them alive. Only transforms move: no blur, no
  // filter, no canvas.
  // `wide`: the profile's card and its back; else the full-screen badge (MyQr), which is taller.
  let { wide = false }: { wide?: boolean } = $props();
  const look = $derived(LOOKS[pick.i]);
</script>

<div class="sa {look}" class:wide aria-hidden="true">
  {#if look === 'orbit'}
    <i class="p far"><i class="m"></i></i>
    <i class="p ball"><i class="globe"><i class="g gfar"></i><i class="g gnear"></i></i></i>
  {:else if look === 'horizon'}
    <i class="p far"><i class="m"></i></i>
    <i class="p land"><i class="limb"><i class="glint"></i></i></i>
  {:else}
    <i class="p far"><i class="m"></i></i><i class="p mid"><i class="m"></i></i><i class="p near"><i class="m"></i></i>
  {/if}
</div>

<style>
  .sa { position: absolute; inset: 0; overflow: hidden; border-radius: inherit; pointer-events: none;
    background: radial-gradient(120% 100% at 88% 0%, rgb(32, 32, 34), transparent 58%), rgb(5, 5, 6);
    box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.09), inset 0 1px 0 rgba(255, 255, 255, 0.22); }
  .sa i { position: absolute; display: block; }
  /* a depth: slid by the tilt, --k px at full tilt; 6% wider than the card so its edge never shows */
  .p { inset: -6%; transform: translate3d(calc(var(--gx, 0) * var(--k) * 1px), calc(var(--gy, 0) * var(--k) * 1px), 0); will-change: transform; }
  .far { --k: 4; } .mid { --k: 9; } .near { --k: 18; } .ball { --k: 10; } .land { --k: 7; }
  /* the grains: white through the SVG's dots */
  .m { inset: 0; background: white; -webkit-mask: center / 100% 100% no-repeat; mask: center / 100% 100% no-repeat;
    animation: drift 26s ease-in-out infinite alternate; animation-play-state: var(--sheet-loop, running); }
  .far .m { -webkit-mask-image: url('../assets/sower/far.svg'); mask-image: url('../assets/sower/far.svg'); }
  .mid .m { -webkit-mask-image: url('../assets/sower/mid.svg'); mask-image: url('../assets/sower/mid.svg'); animation-duration: 19s; animation-direction: alternate-reverse; }
  .near .m { -webkit-mask-image: url('../assets/sower/near.svg'); mask-image: url('../assets/sower/near.svg'); animation-name: drift-near; animation-duration: 13s; }
  /* behind a sphere or a planet the dust is only a sky: fainter */
  .orbit .far, .horizon .far { opacity: 0.55; }

  /* orbit: a glass ball at the card's right, half behind the medallion; its near and far grains turn against each other */
  .globe { right: 1%; top: 50%; width: 58%; aspect-ratio: 1; margin-top: -29%; overflow: hidden; border-radius: 50%;
    background: radial-gradient(circle at 36% 30%, rgba(255, 255, 255, 0.14), rgba(255, 255, 255, 0.03) 46%, transparent 70%); }
  .sa:not(.wide) .globe { right: -22%; top: 4%; width: 84%; margin-top: 0; }
  .g { inset: 0; border-radius: 50%; background: white; -webkit-mask: center / 100% 100% no-repeat; mask: center / 100% 100% no-repeat;
    animation: turn 90s linear infinite; animation-play-state: var(--sheet-loop, running); }
  .gnear { -webkit-mask-image: url('../assets/sower/globe-near.svg'); mask-image: url('../assets/sower/globe-near.svg'); }
  .gfar { -webkit-mask-image: url('../assets/sower/globe-far.svg'); mask-image: url('../assets/sower/globe-far.svg'); animation-duration: 140s; animation-direction: reverse; }
  /* the glass: a window light up left, a thin rim, the light gathered at its foot */
  .globe::after { content: ''; position: absolute; inset: 0; border-radius: 50%;
    background: radial-gradient(ellipse 46% 30% at 36% 15%, rgba(255, 255, 255, 0.2), transparent 70%);
    box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.16), inset 0 -22px 30px -20px rgba(255, 255, 255, 0.3); }

  /* horizon: a black planet filling the card's right, the light behind it wrapping its edge; a glint runs the edge */
  .limb { left: 66%; top: 50%; width: 120%; aspect-ratio: 1; margin-top: -60%; border-radius: 50%; background: black;
    box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.5), inset 14px 0 26px -14px rgba(255, 255, 255, 0.4), -4px 0 28px -6px rgba(255, 255, 255, 0.32), 0 0 70px rgba(255, 255, 255, 0.1); }
  .sa:not(.wide) .limb { left: 50%; top: 0; width: 220%; margin-top: 62%; margin-left: -110%; } /* the taller badge: the planet rises from its foot */
  .glint { inset: -1px; border-radius: 50%; background: conic-gradient(transparent 0 68%, rgba(255, 255, 255, 0.95) 80%, transparent 80.6%);
    -webkit-mask: radial-gradient(closest-side, transparent calc(100% - 3px), black calc(100% - 2px)); mask: radial-gradient(closest-side, transparent calc(100% - 3px), black calc(100% - 2px));
    animation: turn 26s linear infinite; animation-play-state: var(--sheet-loop, running); }

  @keyframes drift { from { transform: translate3d(-1.4%, 0.9%, 0); } to { transform: translate3d(1.4%, -0.9%, 0); } }
  @keyframes drift-near { from { transform: translate3d(1.8%, 1.2%, 0) scale(1); } to { transform: translate3d(-1.8%, -1.2%, 0) scale(1.05); } }
  @keyframes turn { to { transform: rotate(360deg); } }
  /* power saving: nothing moves without end; less motion asked: nothing moves at all */
  :global(html.lowfx) .sa i { animation: none; }
  @media (prefers-reduced-motion: reduce) { .sa i { animation: none; } }
</style>
