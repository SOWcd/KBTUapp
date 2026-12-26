<script lang="ts">
  // The streak board (owner, Nov 30: "who is the coolest overall"): the streak card's right half opens it. Everyone: the
  // app's first 50 by current weeks in a row (the server's ranking, read when my card was drawn: no wait here), the
  // first three on a podium, my own place pinned under the list. Friends: my friends and me, as before (the Friends
  // page's rows carry each flame and record, my card carries mine). A row opens that person.
  import { onMount } from 'svelte';
  import Flame from '@lucide/svelte/icons/flame';
  import Sheet from '../../ui/Sheet.svelte';
  import Avatar from '../../ui/Avatar.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Emoji from '../../ui/Emoji.svelte';
  import Segmented from '../../ui/Segmented.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';
  import type { PersonRef } from '../../lib/api';
  import type { Overlay } from '../../lib/state/ui.svelte';
  import { data } from '../../lib/state/data.svelte';
  import { loadBoard } from '../../lib/state/lists';
  import { session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t, tn } from '../../lib/i18n/index.svelte';
  import { screenful } from '../../lib/screenful.svelte';
  import { haptic } from '../../lib/tg';

  let { overlay }: { overlay: Overlay } = $props();
  let tab = $state<'all' | 'friends'>('all');
  onMount(() => void loadBoard(true)); // a fresh ranking behind what is shown

  type Line = { person: PersonRef; n: number; best: number; me: boolean };
  const card = $derived(data.myCard);
  const mine = $derived(card?.awards.achievements.find((a) => a.code === 'streak'));
  const myNow = $derived(mine?.now ?? 0);
  const myBest = $derived(Math.max(mine?.count ?? 0, myNow));
  const friends = $derived.by(() => {
    const all: Line[] = (data.friends?.friends ?? []).map((f) => ({ person: f.person, n: f.streak ?? 0, best: f.best ?? 0, me: false }));
    if (card) all.push({ person: card, n: myNow, best: myBest, me: true });
    // the longest run first; a tie: the longer record, me first among equals, then by name
    return all.sort((x, y) => y.n - x.n || y.best - x.best || +y.me - +x.me || x.person.name.localeCompare(y.person.name));
  });
  const draw = screenful(() => friends.length); // hundreds of friends: a screenful with the sheet, the rest after it paints

  const board = $derived(data.board);
  // the podium's columns: second, first, third (each stands where its number says, however many there are)
  const podium = $derived((board?.top ?? []).slice(0, 3).map((r, i) => ({ ...r, col: [2, 1, 3][i] })));
  const rest = $derived((board?.top ?? []).slice(3));
  const open = (id: number) => { haptic.tap(); sheets.person(id); };
  const says = (r: { person: PersonRef; now: number; best: number; place: number }) =>
    `${t('streak.place', { n: r.place })}: ${r.person.name}, ${r.now} ${tn('streak.weeks', r.now)}, ${t('streak.best', { n: r.best })}`;
</script>

{#snippet flame(n: number, me = false)}
  <span class="n" class:me class:off={!n}><span class="e"><Emoji name="fire_3d" size={18} /></span><b class="num">{n}</b></span>
{/snippet}

<Sheet {overlay} tall icon={Flame} title={t('streak.board')}>
  <div class="tabs"><Segmented bind:value={tab} label={t('streak.board')} items={[{ value: 'all', label: t('streak.all') }, { value: 'friends', label: t('page.friends') }]} /></div>
  {#if tab === 'friends'}
    <Group>
      {#each friends.slice(0, draw.n) as r (r.person.id)}
        <Row dense title={r.person.name} subtitle={[r.me ? t('fr.isMe') : '', r.best ? t('streak.best', { n: r.best }) : ''].filter(Boolean).join(' · ') || undefined}
          accessory="chevron" onclick={() => sheets.person(r.person.id)}>
          {#snippet lead()}<Avatar person={r.person} size={36} tappable={false} />{/snippet}
          {#snippet detail()}{@render flame(r.n, r.me)}{/snippet}
        </Row>
      {/each}
    </Group>
  {:else if !board}
    <Skeleton kind="rows" n={8} />
  {:else if !board.top.length}
    <p class="none">{t('streak.empty')}</p>
  {:else}
    <!-- the first three: a face, a name, the flame, the record, each on its step (equals stand on equal steps) -->
    <div class="podium surface">
      {#each podium as r (r.person.id)}
        <button class="p" class:first={r.place === 1} class:second={r.place === 2} style:grid-column={r.col} onclick={() => open(r.person.id)} aria-label={says(r)}>
          <Avatar person={r.person} size={r.place === 1 ? 72 : 56} tappable={false} />
          <span class="nm">{r.person.name}</span>
          {@render flame(r.now, r.person.id === session.me?.id)}
          <span class="rec">{t('streak.best', { n: r.best })}</span>
          <span class="step" aria-hidden="true"><i class="num">{r.place}</i></span>
        </button>
      {/each}
    </div>
    {#if rest.length}
      <div class="rest"><Group>
        {#each rest as r (r.person.id)}
          <Row dense title={r.person.name} subtitle={t('streak.best', { n: r.best })} onclick={() => sheets.person(r.person.id)}>
            {#snippet lead()}<span class="who"><i class="pl num">{r.place}</i><Avatar person={r.person} size={36} tappable={false} /></span>{/snippet}
            {#snippet detail()}{@render flame(r.now, r.person.id === session.me?.id)}{/snippet}
          </Row>
        {/each}
      </Group></div>
    {/if}
  {/if}
  {#snippet footer()}
    <!-- my own place, an island under the list; with no place, why, in a line (hidden: the line opens the switch) -->
    {#if tab === 'all' && board && card}
      {#if board.me}
        <div class="mine glass glass-pill" role="group" aria-label={says({ person: card, now: myNow, best: myBest, place: board.me.place })}>
          <i class="pl num">{board.me.place}</i>
          <Avatar person={card} size={32} tappable={false} />
          <span class="tx"><b>{t('fr.isMe')}</b><span>{t('streak.best', { n: myBest })}</span></span>
          {@render flame(myNow, true)}
        </div>
      {:else if session.me?.settings.showBoard === false}
        <button class="mine why glass glass-pill" onclick={() => { haptic.tap(); sheets.settings('privacy'); }}>{t('streak.hidden')}</button>
      {:else if !myNow}
        <div class="mine why glass glass-pill">{t('streak.noRun')}</div>
      {/if}
    {/if}
  {/snippet}
</Sheet>

<style>
  .tabs { margin-bottom: var(--s-4); }
  .none { padding: var(--s-8) var(--s-4); text-align: center; font: var(--type-body); color: var(--text-2); }

  /* the flame chip: one for every row, the podium and my island; mine in the accent */
  .n { display: inline-flex; align-items: center; gap: 4px; padding: 4px 9px 4px 7px; border-radius: var(--r-full); background: var(--fill-2); }
  .n b { font: 700 var(--fs-sub)/1 var(--font-text); }
  .n.me { background: var(--accent-soft); color: var(--accent-text); }
  .e { display: flex; }
  .n.off .e { filter: grayscale(1); opacity: 0.45; }

  /* the podium: one solid card, three columns standing on its bottom edge; a step is a quiet fill with a lit rim, in one ink
     (no medal colours), its height the place; one row whatever the columns' order */
  .podium { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); align-items: end; gap: var(--s-2); padding: var(--s-5) var(--s-3) 0; overflow: hidden; }
  .p { grid-row: 1; display: flex; flex-direction: column; align-items: center; gap: 6px; min-width: 0; }
  .p:active { transform: scale(0.97); }
  .nm { max-width: 100%; margin-top: 2px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font: 600 var(--fs-sub)/1.2 var(--font-text); }
  .first .nm { font-size: var(--fs-body); }
  .rec { font: var(--type-micro); color: var(--text-3); white-space: nowrap; }
  .step { position: relative; display: flex; justify-content: center; align-self: stretch; height: 34px; margin-top: var(--s-1); padding-top: var(--s-2);
    border-radius: var(--r-m) var(--r-m) 0 0; background: linear-gradient(var(--fill-2), var(--fill)); }
  .second .step { height: 52px; }
  .first .step { height: 72px; }
  /* its rim, lit from the top left as on every glass piece */
  .step::after { content: ''; position: absolute; inset: 0; padding: 1px 1px 0; border-radius: inherit; pointer-events: none;
    background: radial-gradient(ellipse 70% 120% at 24% 0%, var(--lens-rim), transparent 72%);
    -webkit-mask: linear-gradient(black 0 0) content-box, linear-gradient(black 0 0);
    mask: linear-gradient(black 0 0) content-box, linear-gradient(black 0 0);
    -webkit-mask-composite: xor;
    mask-composite: exclude; }
  .step i { font: 800 var(--fs-t3)/1 var(--font-display); font-style: normal; letter-spacing: -0.03em; color: var(--text-2); }
  .first .step i { font-size: var(--fs-t1); color: var(--text); }

  .rest { margin-top: var(--s-3); }
  .who { display: flex; align-items: center; gap: var(--s-2); }
  .pl { min-width: 22px; text-align: center; font: 700 var(--fs-sub)/1 var(--font-text); font-style: normal; color: var(--text-3); }

  /* my place: a glass capsule floating over the list's end (the sheet's footer is islands, never a bar) */
  .mine { display: flex; align-items: center; gap: var(--s-2); width: fit-content; max-width: 100%; min-height: var(--ctl-l); margin-inline: auto;
    padding: 6px var(--s-3) 6px var(--s-3); border-radius: var(--r-full); }
  .mine .pl { color: var(--text); font-size: var(--fs-body); }
  .tx { display: flex; flex-direction: column; gap: 2px; min-width: 0; margin-right: var(--s-2); }
  .tx b { font: 600 var(--fs-sub)/1.2 var(--font-text); }
  .tx span { font: var(--type-micro); color: var(--text-2); white-space: nowrap; }
  .why { padding: var(--s-2) var(--s-4); text-align: center; font: 600 var(--fs-sub)/1.3 var(--font-text); color: var(--text-2); text-wrap: balance; }
</style>
