<script lang="ts">
  // Alias (and its silent twin, Crocodile: the same round, the word shown by gestures): one phone passed around, no
  // server. Teams take turns; in a turn one player explains the words on the screen and the team's guesses count until
  // the clock runs out (the word on screen then is nobody's). The first team alone at the top with the goal reached,
  // once every team has had its turn, wins (lib/games/alias.ts). The look is Spy's: the orb with the game's mark, solid
  // cards, the actions as glass islands.
  // ponytail: the game lives in this sheet only, a close (Back) ends it; keep it in localStorage if people lose rounds
  import { onDestroy } from 'svelte';
  import Speech from '@lucide/svelte/icons/speech';
  import Users from '@lucide/svelte/icons/users';
  import Smartphone from '@lucide/svelte/icons/smartphone';
  import Minus from '@lucide/svelte/icons/minus';
  import Plus from '@lucide/svelte/icons/plus';
  import { i18n } from '../../lib/i18n/index.svelte';
  import { aw } from '../../lib/i18n/alias';
  import { ALIAS_WORDS } from '../../lib/i18n/aliasWords';
  import { shuffled, winner } from '../../lib/games/alias';
  import { haptic } from '../../lib/tg';
  import type { Overlay } from '../../lib/state/ui.svelte';
  import Sheet from '../../ui/Sheet.svelte';
  import Orb from '../../ui/Orb.svelte';
  import Button from '../../ui/Button.svelte';
  import Segmented from '../../ui/Segmented.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  let phase = $state<'setup' | 'ready' | 'play' | 'end'>('setup');
  let mode = $state<'alias' | 'croc'>('alias'), teams = $state(2), secs = $state(60), goal = $state(30);
  let scores = $state<number[]>([]), turn = $state(0), got = $state(0), last = $state<{ team: number; n: number } | null>(null), won = $state(0);
  let word = $state(''), left = $state(0);
  let deck: string[] = [], deadline = 0, timer: ReturnType<typeof setInterval> | undefined;

  const modes = $derived<{ value: 'alias' | 'croc'; label: string }[]>([{ value: 'alias', label: aw('modeAlias') }, { value: 'croc', label: aw('modeCroc') }]);
  const team = (i: number) => aw('team', { n: i + 1 });
  const mmss = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
  function draw() { if (!deck.length) deck = shuffled(ALIAS_WORDS[i18n.lang].split(',')); word = deck.pop()!; }

  function begin() { scores = Array(teams).fill(0); turn = 0; last = null; phase = 'ready'; haptic.ok(); }
  function go() {
    clearInterval(timer); // a double tap must not leave a second interval running
    got = 0; left = secs; deadline = Date.now() + secs * 1000; draw(); phase = 'play'; haptic.ok();
    timer = setInterval(() => { left = Math.max(0, Math.ceil((deadline - Date.now()) / 1000)); if (!left) stop(); }, 250);
  }
  function stop() {
    clearInterval(timer);
    scores[turn] += got; last = { team: turn, n: got };
    const w = winner(scores, turn, goal);
    if (w == null) { turn = (turn + 1) % teams; phase = 'ready'; } else { won = w; phase = 'end'; }
    haptic.error(); // the long buzz: time is up
  }
  function next(hit: boolean) { if (hit) { got++; haptic.ok(); } else haptic.select(); draw(); }
  onDestroy(() => clearInterval(timer));
</script>

{#snippet stepper(label: string, value: string, down: (() => void) | null, up: (() => void) | null)}
  <div class="set">
    <b>{label}</b>
    <span class="step" role="group" aria-label={label}>
      <Button kind="gray" size="s" round label={aw('less')} disabled={!down} onclick={() => down?.()}>{#snippet icon()}<Minus size={18} />{/snippet}</Button>
      <b class="num" aria-live="polite">{value}</b>
      <Button kind="gray" size="s" round label={aw('more')} disabled={!up} onclick={() => up?.()}>{#snippet icon()}<Plus size={18} />{/snippet}</Button>
    </span>
  </div>
{/snippet}

<!-- every team's score, a thin line to the goal under each; the team whose turn it is in full ink -->
{#snippet table(at: number)}
  <section class="card">
    <h3 class="hd"><span>{aw('scores')}</span><span class="n num">{aw('pts', { n: goal })}</span></h3>
    <ul class="rows">
      {#each scores as s, i (i)}
        <li class:at={i === at}><span>{team(i)}</span><b class="num">{s}</b><i class="line" aria-hidden="true"><i style:transform="scaleX({Math.min(1, s / goal)})"></i></i></li>
      {/each}
    </ul>
  </section>
{/snippet}

<Sheet {overlay} full title={aw(mode === 'croc' ? 'modeCroc' : 'title')} icon={Speech}>
  {#if phase === 'setup'}
    <div class="home stagger">
      <div class="orb"><Orb size={148}><span class="om"><Speech size={60} strokeWidth={1.8} /></span></Orb></div>
      <p class="pitch">{aw(mode === 'croc' ? 'aboutCroc' : 'about')}</p>
      <ul class="facts">
        <li><Users size={15} />{aw('f.players')}</li>
        <li><Smartphone size={15} />{aw('f.phone')}</li>
      </ul>
      <section class="card">
        <div class="pick"><Segmented label={aw('mode')} bind:value={mode} items={modes} /></div>
        {@render stepper(aw('teams'), String(teams), teams > 2 ? () => teams-- : null, teams < 4 ? () => teams++ : null)}
        {@render stepper(aw('round'), aw('sec', { n: secs }), secs > 30 ? () => (secs -= 15) : null, secs < 120 ? () => (secs += 15) : null)}
        {@render stepper(aw('goal'), aw('pts', { n: goal }), goal > 10 ? () => (goal -= 10) : null, goal < 60 ? () => (goal += 10) : null)}
      </section>
    </div>
  {:else if phase === 'ready'}
    <div class="phase stagger">
      <header class="who">
        <p class="cap">{aw(mode === 'croc' ? 'passCroc' : 'pass')}</p>
        <h2>{team(turn)}</h2>
        {#if last}<p class="lead">{team(last.team)}: +{last.n}</p>{/if}
      </header>
      {@render table(turn)}
    </div>
  {:else if phase === 'play'}
    <div class="phase">
      <header class="clock" class:low={left <= 10}>
        <h2 class="cap">{team(turn)}</h2>
        <p class="cn num" role="timer" aria-label={aw('left', { time: mmss(left) })}>{mmss(left)}</p>
        <span class="bar" aria-hidden="true"><i style:transform="scaleX({left / secs})"></i></span>
      </header>
      {#key word}<p class="word card" aria-live="polite">{word}</p>{/key}
      <p class="lead">{aw('count', { n: got })}</p>
    </div>
  {:else}
    <div class="phase stagger">
      <header class="who">
        <div class="orb"><Orb size={120} tone="success"><span class="om"><Speech size={48} strokeWidth={1.8} /></span></Orb></div>
        <h2>{aw('won', { team: team(won) })}</h2>
      </header>
      {@render table(won)}
    </div>
  {/if}
  {#snippet footer()}
    {#if phase === 'play'}
      <div class="dock">
        <Button kind="glass" size="l" onclick={() => next(false)}>{aw('skip')}</Button>
        <div class="island glass glass-pill"><Button size="l" full lit onclick={() => next(true)}>{aw('got')}</Button></div>
      </div>
    {:else}
      <div class="dock"><div class="island glass glass-pill">
        <Button size="l" full lit onclick={phase === 'ready' ? go : begin}>{aw(phase === 'setup' ? 'start' : phase === 'ready' ? 'go' : 'again')}</Button>
      </div></div>
    {/if}
  {/snippet}
</Sheet>

<style>
  .home, .phase { display: flex; flex-direction: column; gap: var(--s-4); padding-bottom: var(--s-4); text-align: center; }
  .orb { display: grid; place-items: center; margin: var(--s-3) 0 var(--s-2); }
  .om { display: flex; color: white; opacity: 0.94; }
  h2, h3, p, ul { margin: 0; }
  ul { padding: 0; list-style: none; }
  .pitch { font: 600 var(--fs-row)/1.4 var(--font-text); letter-spacing: var(--track-row); color: var(--text); text-wrap: balance; }
  .lead { font: var(--type-body); color: var(--text-2); }
  .cap { font: 600 var(--fs-micro)/1.2 var(--font-text); letter-spacing: 0.09em; text-transform: uppercase; color: var(--text-3); }
  .facts { display: flex; flex-wrap: wrap; justify-content: center; gap: var(--s-2) var(--s-4); margin-bottom: var(--s-3); }
  .facts li { display: inline-flex; align-items: center; gap: 6px; font: var(--type-sub); color: var(--text-3); }
  .card { border-radius: var(--r-group); background: var(--surface); box-shadow: var(--card-rim); overflow: hidden; text-align: left; }
  .hd { display: flex; align-items: baseline; justify-content: space-between; gap: var(--s-3); padding: var(--s-4) var(--card-pad) var(--s-3);
    font: 600 var(--fs-row)/1.2 var(--font-text); letter-spacing: var(--track-row); }
  .hd .n { font: var(--type-body); color: var(--text-3); }

  .pick { padding: var(--s-4) var(--s-4) var(--s-3); }
  .set { display: flex; align-items: center; justify-content: space-between; gap: var(--s-3); min-height: var(--row-h2); padding: var(--s-2) var(--s-3) var(--s-2) var(--card-pad);
    box-shadow: inset 0 0.5px 0 var(--separator); }
  .set > b { font: var(--type-row); }
  .step { flex: none; display: inline-flex; align-items: center; gap: var(--s-1); }
  .step b { min-width: 4.6em; text-align: center; font: 600 var(--fs-body)/1 var(--font-text); }

  .who { display: flex; flex-direction: column; align-items: center; gap: var(--s-2); padding-top: var(--s-5); }
  .who h2 { font: 700 var(--fs-title)/1.1 var(--font-display); letter-spacing: var(--track-title); text-wrap: balance; }
  .rows li { position: relative; display: flex; align-items: baseline; justify-content: space-between; gap: var(--s-3); padding: var(--s-3) var(--card-pad) var(--s-4);
    font: var(--type-row); color: var(--text-2); }
  .rows li.at { color: var(--text); }
  .rows b { font: 700 var(--fs-row)/1 var(--font-display); }
  .line { position: absolute; left: var(--card-pad); right: var(--card-pad); bottom: var(--s-2); height: 3px; border-radius: var(--r-full); background: var(--fill-2); overflow: hidden; }
  .line i { display: block; height: 100%; border-radius: inherit; background: currentColor; transform-origin: left; transition: transform var(--t-slow) var(--ease); }

  .clock { display: flex; flex-direction: column; align-items: center; gap: var(--s-1); padding-top: var(--s-2); }
  .cn { font: 700 calc(var(--fs-title) * 2)/1 var(--font-display); letter-spacing: -0.045em; transition: color var(--t-base) var(--ease); }
  .low .cn { color: var(--danger-text); }
  .bar { width: 132px; height: 3px; margin-top: var(--s-2); border-radius: var(--r-full); background: var(--fill-2); overflow: hidden; }
  .bar i { display: block; height: 100%; border-radius: inherit; background: var(--text); transform-origin: left; transition: transform 250ms linear; }
  .low .bar i { background: var(--danger); }
  /* the word: the one thing on the screen, read at arm's length */
  .word { display: grid; place-items: center; min-height: 220px; padding: var(--s-6) var(--card-pad); text-align: center; overflow-wrap: anywhere;
    font: 700 var(--fs-title)/1.15 var(--font-display); letter-spacing: var(--track-title); animation: in var(--t-base) var(--ease) backwards; }
  @keyframes in { from { opacity: 0; transform: scale(0.96); } }
  @media (prefers-reduced-motion: reduce) { .word { animation: none; } }

  .dock { display: flex; align-items: center; gap: var(--s-2); }
  .dock .island { flex: 1; min-width: 0; }
  .dock > :global(.btn) { flex: none; }
</style>
