<script lang="ts">
  // The spring builder, look A: the week is the screen. A board of the week on top (ui of its own: Board), under it
  // the weeks that fit as a tape of small boards to flip through, then the subjects, each under the number its
  // blocks wear. What is kept is ink: the main, the spare. No week fits: the board draws the two classes that collide.
  // shared: a week a friend sent (its streams by id, no name), shown before anything of mine is shown or stored.
  import { untrack } from 'svelte';
  import CalendarDays from '@lucide/svelte/icons/calendar-days';
  import { open, say, type Overlay } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { Builder, clash, classes, dayTs, hours, lineOf, type Source } from '../../lib/spring/look.svelte';
  import { shareArg } from '../../lib/spring/live';
  import { loadSchedule } from '../../lib/state/data.svelte';
  import { telegramAppLink } from '../../lib/links';
  import type { SpringOption } from '../../lib/spring/types';
  import { dayMonth, weekday, weekdayShort } from '../../lib/time';
  import { haptic, tgShare } from '../../lib/tg';
  import { t } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/spring';
  import Pane from '../../ui/Pane.svelte';
  import Card from '../../ui/Card.svelte';
  import Section from '../../ui/Section.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Button from '../../ui/Button.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';
  import Board from './Board.svelte';
  import Consent from './Consent.svelte';
  import Pick from './Pick.svelte';
  import Groups from './Groups.svelte';

  let { overlay, source, shared }: { overlay: Overlay; source: Source; shared?: () => Promise<SpringOption[]> } = $props();
  const b = untrack(() => new Builder(source));
  let friend = $state<SpringOption[] | undefined>();
  // a friend's week on its way: the skeleton holds, my own first screen never flashes before it
  let waiting = $state(untrack(() => !!shared));
  untrack(() => {
    if (!shared) return;
    void b.ready.then(async () => {
      if (!b.term) return; // closed: the screen says so, no "gone" over it
      const o = await shared();
      friend = o.length ? o : undefined;
      if (!o.length) b.say('friendGone');
    }).catch((e) => b.say(lineOf(e))).finally(() => (waiting = false));
  });
  // a course the catalogue lacks still has its name on the stream itself
  const fTitle = (code: string) => b.catalogue.find((c) => c.code === code)?.title ?? friend?.find((o) => o.code === code)?.subject ?? code;
  let shown = $state<number[]>([]), busy = $state(false);

  const sets = $derived(b.found?.sets ?? []);
  // the tape: what is kept first, then the rest as they were found
  const tape = $derived([
    ...(b.main.length ? [{ set: b.main, tag: sw('main') }] : []),
    ...(b.spare.length ? [{ set: b.spare, tag: sw('spare') }] : []),
    ...sets.filter((s) => !b.is(s, 'main') && !b.is(s, 'spare')).map((set, i) => ({ set, tag: String(i + 1) })),
  ]);
  const at = $derived(tape.findIndex((x) => x.set.length === shown.length && x.set.every((id) => shown.includes(id))));
  $effect(() => { if (at < 0 && (tape.length || shown.length)) shown = tape[0]?.set ?? []; });
  $effect(() => { if (b.note) untrack(() => { haptic.error(); say(sw(b.note!.key), 'warning_3d'); }); });
  // a main that lacks a subject (its streams still too many to search) is not saved: nothing to apply or send yet
  const ready = $derived(b.whole(b.main).length > 0);
  const link = $derived(ready ? shareArg(b.main) : null);

  const span = $derived(hours([...b.subjects.flatMap((c) => b.options[c] ?? []), ...(friend ?? [])].flatMap((o) => o.meetings)));
  const no = (code: string) => b.subjects.indexOf(code) + 1;
  const when = (o: SpringOption) => o.meetings.map((m) => `${weekdayShort(dayTs(m.weekday))} ${m.begins}`).join(', ');
  const line = (set: number[]) => {
    const x = b.traits(set);
    return [sw('days', undefined, x.days), `${x.first}–${x.last}`, x.free.length ? sw('free', { d: weekday(dayTs(x.free[0])) }) : x.gaps ? sw('gaps', undefined, x.gaps) : sw('noGaps')].join(' · ');
  };
  // why no week fits: the pairs that never do, else every pair that can collide
  const pairs = $derived(b.found?.status === 'no_set' ? b.found.conflicts.filter((c, _, all) => c.unavoidable || !all.some((x) => x.unavoidable)) : []);
  // and the collision itself, for the board: the first two streams of the first pair that meet at one time
  const crash = $derived.by(() => {
    const [x, y] = (pairs[0]?.subjects ?? []).map((c) => b.used(c));
    for (const oa of x ?? []) for (const ob of y ?? []) { const cs = classes([oa, ob], b.title); if (cs.some((c) => cs.some((o) => clash(c, o)))) return cs; }
    return [];
  });
  const holes = $derived([...new Set([...b.holes(b.main), ...b.holes(b.spare)])]);
  const head = $derived(!shown.length ? (pairs.length ? sw('none') : '') : b.is(shown, 'main') ? sw('main') : b.is(shown, 'spare') ? sw('spare') : sw('of', { i: at + 1, n: tape.length }));
  const fromDay = $derived(b.from ? dayMonth(Date.parse(`${b.from}T12:00:00Z`) / 1000) : '');

  function keep(kind: 'main' | 'spare') { haptic.ok(); b.keep(kind, shown); }
  async function apply() {
    busy = true;
    try {
      if (await b.apply(() => sheets.ask({ title: sw('applyAsk'), text: sw('applyText'), ok: sw('applyOk'), cancel: t('common.cancel') }))) {
        haptic.ok(); say(sw('applied'), 'party_popper_3d'); void loadSchedule(true);
      }
    } finally { busy = false; }
  }
  function send() { haptic.tap(); if (link) tgShare(telegramAppLink(`sp_${link}`), sw('sendText')); }
  async function start() {
    if (b.status !== 'ready') { b.say('failed'); return; } // my own plan did not load: nothing would be saved
    const codes = [...new Set(friend!.map((o) => o.code))];
    friend = undefined;
    for (const c of codes) await b.addSubject(c);
    if (codes.some((c) => !b.subjects.includes(c)) && b.subjects.length >= 8) b.say('max');
  }
</script>

<Pane {overlay} title={sw('cap')} icon={CalendarDays}>
  <div class="spring">
    {#if friend}
      {@const codes = [...new Set(friend.map((o) => o.code))]}
      <Card>
        <p class="head"><b class="fs-row">{sw('friendWeek')}</b></p>
        <Board week={classes(friend, fTitle)} {span} ink no={(c) => codes.indexOf(c) + 1} label={sw('friendWeek')} />
      </Card>
      <Group>
        {#each friend as o (o.id)}
          <Row dense title={fTitle(o.code)} subtitle="{sw('group', { g: o.group })} · {when(o)}">{#snippet lead()}<span class="no fs-cap num">{codes.indexOf(o.code) + 1}</span>{/snippet}</Row>
        {/each}
      </Group>
      <div class="acts">
        <Button kind="primary" size="l" full onclick={start}>{sw('start')}</Button>
        <p class="t-foot c">{sw('startNote')}</p>
      </div>
    {:else if b.status === 'loading' || waiting}
      <Card><Skeleton kind="lines" n={7} /></Card>
      <Skeleton kind="rows" n={4} />
    {:else if b.status === 'failed'}
      <EmptyState onretry={() => b.load()} />
    {:else if b.status === 'closed'}
      <EmptyState icon={CalendarDays} text={sw('closed')} />
    {:else if !b.agreed}
      <Consent onagree={() => { haptic.ok(); b.agree(); }} />
    {:else}
      <Card>
        {#if head}<p class="head"><b class="fs-row">{head}</b>{#if b.week(shown).length}<span class="fs-sub num">{line(shown)}</span>{/if}</p>{/if}
        <Board week={shown.length ? b.week(shown) : crash} {span} {no} ink={b.is(shown, 'main') || b.is(shown, 'spare')} label={head || sw('cap')} />
      </Card>

      {#if !b.subjects.length}
        <EmptyState text={sw('empty')} />
        <Button kind="primary" size="l" full onclick={() => open(Pick, { b })}>{sw('add')}</Button>
      {:else}
        {#each holes as code (code)}<p class="say bad fs-sub" role="status">{sw('gone', { a: b.title(code) })}</p>{/each}
        {#each b.many as code (code)}<p class="say fs-sub" role="status">{sw('many', { a: b.title(code) })}</p>{/each}
        {#if b.found?.status === 'limit'}<p class="say fs-sub" role="status">{sw('limit')}</p>{/if}
        {#if b.found?.missing.length || pairs.length}
          <Group footnote={sw('fix')}>
            {#each b.found?.missing ?? [] as code (code)}<Row dense title={sw(b.unticked(code) ? 'allOff' : 'missing', { a: b.title(code) })} accessory="chevron" onclick={() => open(Groups, { b, code })} />{/each}
            {#each pairs as p (p.subjects.join())}
              <Row dense title={sw(p.unavoidable && !p.subjects.some(b.unticked) ? 'always' : 'some', { a: b.title(p.subjects[0]), b: b.title(p.subjects[1]) })} accessory="chevron" onclick={() => open(Groups, { b, code: p.subjects.find(b.unticked) ?? p.subjects[0] })} />
            {/each}
          </Group>
        {/if}

        {#if tape.length > 1}
          <Section title={sw('fit')} count={tape.length}>
            <div class="tape" role="group" aria-label={sw('fit')}>
              {#each tape as x, i (x.set.join())}
                <button class="tile" class:on={i === at} aria-pressed={i === at} aria-label="{x.tag}: {line(x.set)}" onclick={() => { haptic.select(); shown = x.set; }}>
                  <Board small week={b.week(x.set)} {span} ink={i === at} />
                  <span class="fs-micro num">{x.tag}</span>
                </button>
              {/each}
            </div>
            {#if b.found && !b.found.complete}<p class="t-foot first">{sw('first', { n: sets.length })}</p>{/if}
          </Section>
        {/if}

        {#if shown.length}
          <div class="acts">
            {#if b.is(shown, 'main')}
              {#if b.applied}<p class="t-foot c" role="status">{sw('applied')}</p>
              {:else if b.from}<p class="t-foot c">{sw('from', { date: fromDay })}</p>
              {:else if ready}<Button kind="primary" size="l" full loading={busy} onclick={apply}>{sw('apply')}</Button>{/if}
              {#if link}<Button kind={b.applied || b.from ? 'primary' : 'secondary'} size="l" full onclick={send}>{sw('send')}</Button>{/if}
              {#if ready && !b.spare.length}<p class="t-foot c">{sw('spareHint')}</p>{/if}
            {:else}
              <Button kind="primary" size="l" full onclick={() => keep('main')}>{sw('keepMain')}</Button>
              {#if !b.is(shown, 'spare')}<Button kind="secondary" size="l" full onclick={() => keep('spare')}>{sw('keepSpare')}</Button>{/if}
            {/if}
          </div>
        {/if}

        <Group caption={sw('subjects')}>
          {#each b.subjects as code, i (code)}
            {@const o = b.options[code]?.find((x) => shown.includes(x.id))}
            <Row dense title={b.title(code)} subtitle={o ? `${sw('group', { g: o.group })} · ${when(o)}` : b.options[code]?.length ? sw('nGroups', undefined, b.options[code].length) : sw('noGroups')}
              accessory="chevron" onclick={() => open(Groups, { b, code })}>{#snippet lead()}<span class="no fs-cap num">{i + 1}</span>{/snippet}</Row>
          {/each}
          {#if b.subjects.length < 8}<Row tone="add" title={sw('add')} onclick={() => open(Pick, { b })} />{/if}
        </Group>
      {/if}
    {/if}
  </div>
</Pane>

<style>
  /* a computer's window: a column a week reads in, not a stretched one */
  .spring { display: flex; flex-direction: column; gap: var(--gap-group); width: 100%; max-width: 40rem; margin-inline: auto; }
  .head { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: var(--s-1) var(--s-3); margin: 0 0 var(--s-4); }
  .head b { font-weight: 700; }
  .head span { color: var(--text-2); }
  .no { display: grid; place-items: center; width: 24px; height: 24px; border-radius: var(--r-full); background: var(--fill-2); }
  .say { position: relative; margin: 0 var(--s-1); padding-left: var(--s-4); color: var(--text-2); }
  .say::before { content: ''; position: absolute; left: 0; top: 0.5em; width: 6px; height: 6px; border-radius: var(--r-full); background: var(--warning); }
  .say.bad { color: var(--danger-text); }
  .say.bad::before { background: var(--danger); }
  .tape { display: flex; gap: var(--s-2); margin-inline: calc(-1 * var(--gutter)); padding: var(--s-1) var(--gutter); overflow-x: auto; scrollbar-width: none; overscroll-behavior-x: contain; }
  .tape::-webkit-scrollbar { display: none; }
  .tile { flex: none; display: flex; flex-direction: column; align-items: center; gap: var(--s-2); width: 76px; min-height: var(--ctl-m); padding: var(--s-3) var(--s-3) var(--s-2); border-radius: var(--r-m);
    background: var(--surface); color: var(--text-2); transition: transform var(--t-spring) var(--ease-bounce); }
  .tile:active { transform: scale(0.96); transition-duration: var(--t-press); }
  .tile.on { color: var(--text); box-shadow: inset 0 0 0 2px var(--text); }
  .first { margin: var(--s-2) var(--s-1) 0; }
  .acts { display: flex; flex-direction: column; gap: var(--s-2); }
  .c { margin: var(--s-1) var(--s-4); text-align: center; }
</style>
