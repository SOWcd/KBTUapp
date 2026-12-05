<script lang="ts">
  // Mafia: the roles dealt from one phone passed around, no server. Each player holds the plate to see their own role
  // (nothing on the plate tells one role from another until it is held), then passes the phone on; the last hand is
  // the host's, who alone sees every role, marks who is out and is told when a side has won (lib/games/mafia.ts).
  // The night and the day are played aloud, as at any table. The look is Spy's: the orb, solid cards, glass islands.
  // ponytail: the game lives in this sheet only, a close (Back) ends it; keep it in localStorage if tables lose games
  import VenetianMask from '@lucide/svelte/icons/venetian-mask';
  import Users from '@lucide/svelte/icons/users';
  import Smartphone from '@lucide/svelte/icons/smartphone';
  import Minus from '@lucide/svelte/icons/minus';
  import Plus from '@lucide/svelte/icons/plus';
  import { mw } from '../../lib/i18n/mafia';
  import { deal, MAFIA_PLAYERS, maxMafia, verdict, type MafiaRole } from '../../lib/games/mafia';
  import { t } from '../../lib/i18n/index.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { haptic } from '../../lib/tg';
  import type { Overlay } from '../../lib/state/ui.svelte';
  import Sheet from '../../ui/Sheet.svelte';
  import Orb from '../../ui/Orb.svelte';
  import Button from '../../ui/Button.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  let phase = $state<'setup' | 'deal' | 'gate' | 'host'>('setup');
  let n = $state(6), mafia = $state(2), doctor = $state(true), detective = $state(true);
  let roles = $state<MafiaRole[]>([]), out = $state<boolean[]>([]), at = $state(0), shown = $state(false), seen = $state(false);

  const cap = $derived(maxMafia(n));
  const end = $derived(phase === 'host' ? verdict(roles, out) : null);
  const left = $derived({ m: roles.filter((r, i) => r === 'mafia' && !out[i]).length, c: roles.filter((r, i) => r !== 'mafia' && !out[i]).length });
  function players(d: number) { n += d; mafia = Math.min(mafia, maxMafia(n)); }
  function start() { roles = deal(n, mafia, doctor, detective); out = Array(n).fill(false); at = 0; seen = shown = false; phase = 'deal'; haptic.ok(); }
  function next() { shown = seen = false; if (at + 1 < n) at++; else phase = 'gate'; }
  // a game still running is asked about first: one stray tap must not clear the host's table
  async function again() { if (end || await sheets.ask({ title: mw('again'), text: mw('againAsk'), ok: mw('again'), cancel: t('common.cancel') })) phase = 'setup'; }
  const hold = (on: boolean) => { if (on !== shown) { shown = on; if (on) { seen = true; haptic.soft(); } } };
</script>

{#snippet stepper(label: string, value: number, down: (() => void) | null, up: (() => void) | null)}
  <div class="set">
    <b>{label}</b>
    <span class="step" role="group" aria-label={label}>
      <Button kind="gray" size="s" round label={mw('less')} disabled={!down} onclick={() => down?.()}>{#snippet icon()}<Minus size={18} />{/snippet}</Button>
      <b class="num" aria-live="polite">{value}</b>
      <Button kind="gray" size="s" round label={mw('more')} disabled={!up} onclick={() => up?.()}>{#snippet icon()}<Plus size={18} />{/snippet}</Button>
    </span>
  </div>
{/snippet}

<Sheet {overlay} full title={mw('title')} icon={VenetianMask}>
  {#if phase === 'setup'}
    <div class="home stagger">
      <div class="orb"><Orb size={148}><span class="om"><VenetianMask size={62} strokeWidth={1.8} /></span></Orb></div>
      <p class="pitch">{mw('about')}</p>
      <ul class="facts">
        <li><Users size={15} />{mw('f.players')}</li>
        <li><Smartphone size={15} />{mw('f.phone')}</li>
      </ul>
      <section class="card">
        {@render stepper(mw('players'), n, n > MAFIA_PLAYERS[0] ? () => players(-1) : null, n < MAFIA_PLAYERS[1] ? () => players(1) : null)}
        {@render stepper(mw('mafia'), mafia, mafia > 1 ? () => mafia-- : null, mafia < cap ? () => mafia++ : null)}
      </section>
      <Group>
        <Row title={mw('doctor')} accessory="switch" checked={doctor} onchange={(on) => (doctor = on)} />
        <Row title={mw('detective')} accessory="switch" checked={detective} onchange={(on) => (detective = on)} />
      </Group>
    </div>
  {:else if phase === 'deal'}
    {@const role = roles[at]}
    <div class="phase">
      <header class="who">
        <p class="cap num">{mw('of', { n: at + 1, total: n })}</p>
        <h2>{mw('player', { n: at + 1 })}</h2>
      </header>
      <!-- the plate: the same for every role until a finger (or a key) holds it -->
      {#key at}
        <button class="plate card" class:open={shown} aria-label={mw('hold')} data-nohaptic
          onpointerdown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); hold(true); }} onpointerup={() => hold(false)} onpointercancel={() => hold(false)}
          onkeydown={(e) => { if (e.key === ' ' || e.key === 'Enter') hold(true); }} onkeyup={() => hold(false)} onblur={() => hold(false)}
          oncontextmenu={(e) => e.preventDefault()}>
          {#if shown}
            <span class="cap">{mw('role')}</span>
            <b class="big">{mw(role)}</b>
            <span class="lead">{mw(`hint.${role}`)}</span>
          {:else}
            <span class="pad"><VenetianMask size={44} strokeWidth={1.6} /></span>
            <b>{mw('hold')}</b>
          {/if}
        </button>
      {/key}
      <p class="lead" class:quiet={!seen}>{mw('pass')}</p>
    </div>
  {:else if phase === 'gate'}
    <div class="phase stagger">
      <header class="who gate">
        <div class="orb"><Orb size={120}><span class="om"><VenetianMask size={50} strokeWidth={1.8} /></span></Orb></div>
        <h2>{mw('toHost')}</h2>
        <p class="lead">{mw('hostOnly')}</p>
      </header>
    </div>
  {:else}
    <div class="phase stagger">
      <header class="who">
        <p class="cap">{mw('host')}</p>
        <h2>{end ? mw(`win.${end}`) : mw('alive', left)}</h2>
        <p class="lead">{mw(end ? 'alive' : 'tapOut', left)}</p>
      </header>
      <section class="card">
        <ul class="rows">
          {#each roles as r, i (i)}
            <li><button class:out={out[i]} aria-pressed={out[i]} onclick={() => (out[i] = !out[i])}>
              <span class="no num">{i + 1}</span>
              <span class="nm"><b>{mw('player', { n: i + 1 })}</b>{#if out[i]}<i>{mw('out')}</i>{/if}</span>
              <span class="rl" class:m={r === 'mafia'}>{mw(r)}</span>
            </button></li>
          {/each}
        </ul>
      </section>
      <p class="lead small">{mw('night')}</p>
    </div>
  {/if}
  {#snippet footer()}
    <div class="dock"><div class="island glass glass-pill">
      {#if phase === 'setup'}<Button size="l" full lit onclick={start}>{mw('deal')}</Button>
      {:else if phase === 'deal'}<Button size="l" full lit disabled={!seen} onclick={next}>{mw('next')}</Button>
      {:else if phase === 'gate'}<Button size="l" full lit onclick={() => (phase = 'host')}>{mw('open')}</Button>
      {:else}<Button size="l" full lit={!!end} kind={end ? 'primary' : 'gray'} onclick={again}>{mw('again')}</Button>{/if}
    </div></div>
  {/snippet}
</Sheet>

<style>
  .home, .phase { display: flex; flex-direction: column; gap: var(--s-4); padding-bottom: var(--s-4); text-align: center; }
  .orb { display: grid; place-items: center; margin: var(--s-3) 0 var(--s-2); }
  .om { display: flex; color: white; opacity: 0.94; }
  h2, p, ul { margin: 0; }
  ul { padding: 0; list-style: none; }
  .pitch { font: 600 var(--fs-row)/1.4 var(--font-text); letter-spacing: var(--track-row); color: var(--text); text-wrap: balance; }
  .lead { font: var(--type-body); color: var(--text-2); text-wrap: balance; transition: opacity var(--t-base) var(--ease); }
  .lead.quiet { opacity: 0; }
  .lead.small { font: var(--type-sub); color: var(--text-3); }
  .cap { font: 600 var(--fs-micro)/1.2 var(--font-text); letter-spacing: 0.09em; text-transform: uppercase; color: var(--text-3); }
  .facts { display: flex; flex-wrap: wrap; justify-content: center; gap: var(--s-2) var(--s-4); margin-bottom: var(--s-3); }
  .facts li { display: inline-flex; align-items: center; gap: 6px; font: var(--type-sub); color: var(--text-3); }
  .card { border-radius: var(--r-group); background: var(--surface); box-shadow: var(--card-rim); overflow: hidden; text-align: left; }

  .set { display: flex; align-items: center; justify-content: space-between; gap: var(--s-3); min-height: var(--row-h2); padding: var(--s-2) var(--s-3) var(--s-2) var(--card-pad); }
  .set + .set { box-shadow: inset 0 0.5px 0 var(--separator); }
  .set > b { font: var(--type-row); }
  .step { flex: none; display: inline-flex; align-items: center; gap: var(--s-1); }
  .step b { min-width: 2.4em; text-align: center; font: 600 var(--fs-body)/1 var(--font-text); }

  .who { display: flex; flex-direction: column; align-items: center; gap: var(--s-2); padding-top: var(--s-5); }
  .who.gate { padding-top: var(--s-8); }
  .who h2 { font: 700 var(--fs-title)/1.1 var(--font-display); letter-spacing: var(--track-title); text-wrap: balance; }

  /* the plate: a calm card whose words come only under a finger */
  .plate { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: var(--s-3); width: 100%; min-height: 244px; padding: var(--s-6) var(--card-pad);
    border-radius: var(--r-xl); color: var(--text); text-align: center; font: 600 var(--fs-body)/1.3 var(--font-text);
    touch-action: none; user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; transition: transform var(--t-base) var(--ease); }
  .plate.open { transform: scale(0.975); }
  .pad { display: grid; place-items: center; width: 96px; height: 96px; border-radius: 50%; background: var(--text); color: var(--bg); }
  .big { font: 700 var(--fs-title)/1.1 var(--font-display); letter-spacing: var(--track-title); }

  /* the host's table: a number, the player, their role; out is dimmed and struck */
  .rows li + li { box-shadow: inset 0 0.5px 0 var(--separator); }
  .rows button { display: flex; align-items: center; gap: var(--s-3); width: 100%; min-height: var(--row-h2); padding: var(--s-2) var(--card-pad); color: var(--text); text-align: left;
    transition: opacity var(--t-base) var(--ease); }
  .rows button.out { opacity: 0.45; }
  .no { flex: none; display: grid; place-items: center; width: 32px; height: 32px; border-radius: 50%; background: var(--fill); font: 700 var(--fs-sub)/1 var(--font-display); }
  .nm { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .nm b { font: var(--type-row); }
  .out .nm b { text-decoration: line-through; }
  .nm i { font: var(--type-sub); font-style: normal; color: var(--text-2); }
  .rl { flex: none; font: 600 var(--fs-body)/1.2 var(--font-text); color: var(--text-2); }
  .rl.m { color: var(--danger-text); }

  .dock { display: flex; align-items: center; gap: var(--s-2); }
  .dock .island { flex: 1; min-width: 0; }
</style>
