<script lang="ts">
  import Check from '@lucide/svelte/icons/check';
  import type { Id, Room } from '../../lib/api';
  import { gw } from '../../lib/i18n/games';
  import { SPY_ART, SPY_LOCATIONS, spyPlace, type SpyLocation } from '../../lib/games/spy';
  import Avatar from '../../ui/Avatar.svelte';

  let { room: r, secs, shown, hold, pick, mySure, vote, guess }: {
    room: Room;
    secs: number;
    shown: boolean;
    hold: (on: boolean) => void;
    pick: Id | null;
    mySure: boolean;
    vote: (id: Id) => void;
    guess: (location: SpyLocation) => void;
  } = $props();

  const who = (id: Id | null | undefined) => r.players.find((p) => p.id === id);
  const left = $derived(Math.ceil(secs));
  const span = $derived(r.phase === 'play' ? r.minutes * 60 : r.phase === 'vote' ? 60 : 30);
  const remaining = $derived(`${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`);
</script>

<!-- the reader's print, drawn here: ridges arching over a core, each broken where a real one would be -->
{#snippet print(size: number)}
  <svg width={size} height={size} viewBox="0 0 64 64" fill="none" stroke="currentColor" stroke-width="3.4" stroke-linecap="round" aria-hidden="true">
    <path d="M9 41V31a23 23 0 0 1 36.5-18.6M51 20.5A23 23 0 0 1 55 31v7" />
    <path d="M17 49V31a15 15 0 0 1 9-13.7M33 16a15 15 0 0 1 14 15v15" />
    <path d="M25 54V31a7 7 0 0 1 14 0v4M39 43v9" />
    <path d="M32 31v15M32 53v3" />
    <path d="M9 48v3M47 53v2M55 45v3" />
  </svg>
{/snippet}

<!-- the phase's clock: the server's seconds, a hairline running out with them, red for the last ten -->
{#snippet time(title: string)}
  <header class="clock" class:low={left <= 10}>
    <h2 class="ct">{title}</h2>
    <p class="cn num" role="timer" aria-label={gw('spy.left', { time: remaining })}>{remaining}</p>
    <span class="bar" aria-hidden="true"><i style:transform="scaleX({Math.min(1, secs / span)})"></i></span>
  </header>
{/snippet}

<!-- the role: a reader's plate with a print on its pad; the words are in the page only while a finger (or a key) holds
     the pad, written on the plate itself, and look the same whatever they say. small: a strip, for the vote -->
{#snippet secret(r: Room, small = false)}
  <button class="env" class:small class:open={shown} aria-label={gw('spy.hold')} data-nohaptic
    onpointerdown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); hold(true); }} onpointerup={() => hold(false)} onpointercancel={() => hold(false)}
    onkeydown={(e) => { if (e.key === ' ' || e.key === 'Enter') hold(true); }} onkeyup={() => hold(false)} onblur={() => hold(false)}
    oncontextmenu={(e) => e.preventDefault()}>
    <span class="rings"></span>
    <span class="pad">{@render print(small ? 28 : 58)}</span>
    <span class="how">{#if small}<span class="cap">{gw('spy.role')}</span>{/if}<b>{gw('spy.hold')}</b></span>
    {#if shown}
      <span class="letter">
        <span class="cap">{gw(r.role === 'spy' ? 'spy.role' : 'spy.placeCap')}</span>
        <b class="big">{r.role === 'spy' ? gw('spy.youSpy') : spyPlace(r.location ?? '')}</b>
        {#if !small}<span class="hint">{gw(r.role === 'spy' ? 'spy.spyHint' : 'spy.localHint')}</span>{/if}
      </span>
    {/if}
  </button>
{/snippet}

<!-- the places, one list in two columns, the same on every phone: a tap asks "name it?" whoever taps (see guess) -->
{#snippet places(can: boolean)}
  <section class="places card">
    <h3 class="hd"><span>{gw('spy.places')}</span><span class="n num">{SPY_LOCATIONS.length}</span></h3>
    <div class="grid">
      {#each SPY_LOCATIONS as l (l)}
        <button class="pl" disabled={!can} onclick={() => guess(l)}><span class="em" aria-hidden="true">{SPY_ART[l]}</span><span class="nm">{spyPlace(l)}</span></button>
      {/each}
    </div>
  </section>
{/snippet}

{#if r.phase === 'play'}
  {@const first = who(r.first)}
  {@render time(gw('spy.minutes'))}
  {@render secret(r)}
  {#if first}<p class="first"><Avatar person={first} size={24} tappable={false} /><span>{gw('spy.first', { name: first.name })}</span></p>{/if}
  {@render places(true)}
{:else if r.phase === 'vote'}
  {@const mine = pick ?? r.myVote}
  {@render time(gw('spy.vote'))}
  <section class="ballot">
    <div class="card cands">
      {#each r.players.filter((p) => p.id !== r.me) as p (p.id)}
        <button class="cand" class:on={mine === p.id} aria-pressed={mine === p.id} disabled={mySure} data-nohaptic onclick={() => vote(p.id)}>
          <Avatar person={p} size={40} tappable={false} />
          <span class="cw"><b>{p.name}</b>{#if r.voted?.includes(p.id)}<span class="did"><Check size={14} strokeWidth={3} />{gw('spy.hasVoted')}</span>{/if}</span>
          <i class="radio"><Check size={15} strokeWidth={3} /></i>
        </button>
      {/each}
    </div>
    <p class="hint rule">{gw('spy.voteHint')}</p>
    <p class="sum"><b>{mine != null ? gw(mySure ? 'spy.confirmed' : 'spy.myVote', { name: who(mine)?.name ?? '' }) : ''}</b><span>{gw('spy.voted', { n: r.voted?.length ?? 0, total: r.players.length })}</span></p>
  </section>
  {@render secret(r, true)}
{:else if r.phase === 'guess'}
  {@const spy = who(r.accused)}
  {@render time(gw('spy.guess'))}
  <div class="caught card" class:me={r.accused === r.me}>
    {#if spy}<Avatar person={spy} size={48} tappable={false} />{/if}
    <p>{r.accused === r.me ? gw('spy.caughtMe') : gw('spy.caught', { name: spy?.name ?? '' })}</p>
  </div>
  {@render places(r.accused === r.me)}
{/if}

<style>
  h2, h3, p { margin: 0; }
  .cap { font: 600 var(--fs-micro)/1.2 var(--font-text); letter-spacing: 0.09em; text-transform: uppercase; color: var(--text-3); }
  .hint { font: var(--type-sub); color: var(--text-3); text-wrap: balance; }
  /* content sits on solid cards, each with its own head: the title left, its count right */
  .card { border-radius: var(--r-group); background: var(--surface); box-shadow: var(--card-rim); overflow: hidden; }
  .hd { display: flex; align-items: baseline; justify-content: space-between; gap: var(--s-3); padding: var(--s-4) var(--card-pad) var(--s-3);
    font: 600 var(--fs-row)/1.2 var(--font-text); letter-spacing: var(--track-row); }
  .hd .n { font: var(--type-body); color: var(--text-3); }
  .em { font-size: var(--fs-t3); line-height: 1; font-style: normal; }

  .clock { display: flex; flex-direction: column; align-items: center; gap: var(--s-1); padding-top: var(--s-2); }
  .ct { font: 600 var(--fs-micro)/1.2 var(--font-text); letter-spacing: 0.09em; text-transform: uppercase; color: var(--text-3); }
  .cn { font: 700 calc(var(--fs-title) * 2)/1 var(--font-display); letter-spacing: -0.045em; transition: color var(--t-base) var(--ease); }
  .bar { width: 132px; height: 3px; margin-top: var(--s-2); border-radius: var(--r-full); background: var(--fill-2); overflow: hidden; }
  .bar i { display: block; height: 100%; border-radius: inherit; background: var(--text); transform-origin: left; transition: transform 250ms linear; }
  .low .cn { color: var(--danger-text); }
  .low .bar i { background: var(--danger); }

  /* the reader: a plate with rings running out from a pad that holds a print. Held, the pad goes and the words stand
     on the plate itself. One look for every role */
  .env { position: relative; display: block; flex: none; width: 100%; height: 244px; border-radius: var(--r-xl); overflow: hidden;
    background: var(--surface); box-shadow: var(--card-rim); color: var(--text); text-align: center;
    touch-action: none; user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; transition: transform var(--t-spring) var(--ease-bounce); }
  .env.open { transform: scale(0.975); }
  .rings { position: absolute; inset: 0; --at: circle at 50% 104px; transition: opacity var(--t-base) var(--ease);
    background: repeating-radial-gradient(var(--at), transparent 0, transparent 17px, var(--fill-2) 18px, var(--fill-2) 19px, transparent 20px);
    -webkit-mask-image: radial-gradient(var(--at), black 46px, transparent 190px); mask-image: radial-gradient(var(--at), black 46px, transparent 190px); }
  .pad { position: absolute; left: 50%; top: 56px; display: grid; place-items: center; width: 96px; height: 96px; margin-left: -48px; border-radius: 50%;
    background: var(--text); color: var(--bg); box-shadow: 0 0 0 6px var(--surface-solid), 0 0 0 7px var(--line-2), var(--elev-2);
    transition: transform var(--t-spring) var(--ease-bounce), opacity var(--t-fast) var(--ease); }
  .pad::after { content: ''; position: absolute; inset: 0; border-radius: inherit; box-shadow: 0 0 0 1.5px var(--text); opacity: 0; animation: ring 2.6s var(--ease) infinite; }
  .how { position: absolute; left: var(--s-4); right: var(--s-4); bottom: var(--s-6); display: flex; flex-direction: column; gap: var(--s-1); transition: opacity var(--t-fast) var(--ease); }
  .how b { font: 600 var(--fs-sub)/1.3 var(--font-text); color: var(--text-2); }
  .open .pad { transform: scale(0.72); opacity: 0; }
  .open .how { opacity: 0; }
  .open .rings { opacity: 0.4; }
  .letter { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: var(--s-2); padding: var(--s-5);
    animation: letter var(--t-slow) var(--ease) both; }
  .letter .big { font: 700 var(--fs-title)/1.08 var(--font-display); letter-spacing: -0.03em; text-wrap: balance; overflow-wrap: anywhere; }
  .letter .hint { max-width: 26em; margin-top: var(--s-1); color: var(--text-2); }
  /* the strip: the pad and the words in a row, no rings */
  .env.small { height: 72px; border-radius: var(--r-group); }
  .small .rings { display: none; }
  .small .pad { left: var(--s-3); top: 50%; width: 48px; height: 48px; margin: -24px 0 0; box-shadow: none; }
  .small.open .pad { transform: scale(0.9); opacity: 1; }
  .small .how, .small .letter { left: 76px; right: var(--s-4); top: 0; bottom: 0; justify-content: center; align-items: flex-start; gap: 3px; padding: 0; text-align: left; }
  .small .letter { animation-name: rise; }
  .small .letter .big { font: 700 var(--fs-t3)/1.15 var(--font-display); letter-spacing: var(--track-heading); }

  .first { display: flex; align-items: center; justify-content: center; gap: var(--s-2); font: var(--type-sub); color: var(--text-2); }

  /* the places: rows in two columns, hairlines between */
  .grid { display: grid; grid-template-columns: 1fr 1fr; }
  .pl { display: flex; align-items: center; gap: var(--s-3); min-width: 0; min-height: var(--row-h); padding: var(--s-2) var(--s-2) var(--s-2) var(--s-4);
    box-shadow: inset 0 0.5px 0 var(--separator); color: var(--text); text-align: left; transition: background-color var(--t-fast) var(--ease), opacity var(--t-base) var(--ease); }
  .pl:nth-child(odd) { box-shadow: inset 0 0.5px 0 var(--separator), inset -0.5px 0 0 var(--separator); }
  .pl:enabled:active { background: var(--fill); }
  .pl:disabled { cursor: default; opacity: 0.6; }
  .nm { min-width: 0; font: 600 var(--fs-sub)/1.2 var(--font-text); overflow-wrap: anywhere; }

  .ballot { display: flex; flex-direction: column; gap: var(--s-3); }
  .rule { margin: 0 var(--s-4); text-align: center; }
  .cand { display: flex; align-items: center; gap: var(--s-3); width: 100%; min-height: var(--row-h2); padding: var(--s-2) var(--s-4) var(--s-2) var(--s-3);
    color: var(--text); text-align: left; transition: background-color var(--t-fast) var(--ease); }
  .cand + .cand { box-shadow: inset 0 0.5px 0 var(--separator); }
  .cand:enabled:active { background: var(--fill); }
  .cw { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .cw b { font: 600 var(--fs-row)/1.25 var(--font-text); letter-spacing: var(--track-row); overflow-wrap: anywhere; }
  .did { display: inline-flex; align-items: center; gap: var(--s-1); font: 600 var(--fs-sub)/1.2 var(--font-text); color: var(--success-text); animation: rise var(--t-base) var(--ease) both; }
  .cand:disabled { cursor: default; }
  .cand:disabled:not(.on) > :global(*) { opacity: 0.5; }
  .cand.on { background: var(--fill); }
  .radio { flex: none; display: grid; place-items: center; width: 26px; height: 26px; border-radius: 50%; box-shadow: inset 0 0 0 1.5px var(--line-2); color: transparent;
    transition: background-color var(--t-fast) var(--ease), transform var(--t-spring) var(--ease-bounce); }
  .on .radio { background: var(--text); box-shadow: none; color: var(--bg); transform: scale(1.08); }
  .sum { display: flex; flex-direction: column; align-items: center; gap: var(--s-1); min-height: 2.9em; text-align: center; font: var(--type-sub); color: var(--text-3); }
  .sum b { font: 600 var(--fs-body)/1.3 var(--font-text); color: var(--text); text-wrap: balance; }

  .caught { display: flex; align-items: center; gap: var(--s-3); padding: var(--s-4); font: 600 var(--fs-row)/1.3 var(--font-text); letter-spacing: var(--track-row); text-wrap: balance; }
  .caught.me { color: var(--danger-text); }

  @keyframes ring { 0% { opacity: 0.5; transform: scale(1); } 70%, 100% { opacity: 0; transform: scale(1.42); } }
  @keyframes rise { from { opacity: 0; transform: translateY(4px); } }
  @keyframes letter { from { opacity: 0; transform: translateY(14px) scale(0.96); } }
  @media (prefers-reduced-motion: reduce) {
    .pad::after, .letter, .did { animation: none; }
  }
  :global(html.lowfx) .pad::after { animation: none; }
</style>
