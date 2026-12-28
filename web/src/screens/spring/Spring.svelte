<script lang="ts">
  // The spring builder, look B: weeks in words. Two slips on top, the main (ink) and the spare; then the subjects; then
  // every week that fits as a card to compare by reading: what it is like (a free day, how many days, the gaps) and
  // each day's first and last bell. A card opens the week day by day (Week), where it is kept. No week fits: the
  // pairs that collide, and when. shared: a week a friend sent, seen before anything of mine is asked or stored.
  import { untrack } from 'svelte';
  import CalendarDays from '@lucide/svelte/icons/calendar-days';
  import { open, say, type Overlay } from '../../lib/state/ui.svelte';
  import { Builder, clash, classes, dayTs, type Class, type Source } from '../../lib/spring/look.svelte';
  import type { SpringOption } from '../../lib/spring/types';
  import { weekday, weekdayShort } from '../../lib/time';
  import { haptic } from '../../lib/tg';
  import { sw } from '../../lib/i18n/spring';
  import Pane from '../../ui/Pane.svelte';
  import Section from '../../ui/Section.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Tag from '../../ui/Tag.svelte';
  import Button from '../../ui/Button.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';
  import Consent from './Consent.svelte';
  import Pick from './Pick.svelte';
  import Groups from './Groups.svelte';
  import Week from './Week.svelte';
  import Days from './Days.svelte';

  type Shared = { by: string; options: SpringOption[] };
  let { overlay, source, shared, onsend }: { overlay: Overlay; source: Source; shared?: Shared; onsend?: () => void } = $props();
  const b = untrack(() => new Builder(source));
  let friend = $state(untrack(() => shared));
  $effect(() => { if (b.failed) { haptic.error(); say(sw('failed'), 'warning_3d'); } });

  const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
  /** a week in two lines: what stands out, then the rest */
  const about = (week: Class[]) => {
    const on = [...new Set(week.map((c) => c.weekday))], free = [1, 2, 3, 4, 5].filter((d) => !on.includes(d));
    const first = week.reduce((m, c) => (c.begins < m ? c.begins : m), '23:59'), last = week.reduce((m, c) => (c.ends > m ? c.ends : m), '00:00');
    const days = sw('days', undefined, on.length);
    return { head: cap(free.length ? sw('free', { d: weekday(dayTs(free[0])) }) : days), sub: [free.length ? days : '', `${first}–${last}`].filter(Boolean).join(' · ') };
  };
  const sets = $derived((b.found?.sets ?? []).filter((s) => !b.is(s, 'main') && !b.is(s, 'spare')));
  // one word on the card that is the best at something, when the weeks differ in it
  const best = $derived.by(() => {
    const t = sets.map((s) => b.traits(s)), tags = new Map<number, string>();
    const mark = (key: 'fewDays' | 'late' | 'early', all: number[], max = false) => {
      const top = max ? Math.max(...all) : Math.min(...all), i = all.indexOf(top);
      if (all.some((v) => v !== top) && !tags.has(i)) tags.set(i, sw(key));
    };
    const clock = (hm: string) => Number(hm.replace(':', ''));
    if (t.length > 1) { mark('fewDays', t.map((x) => x.days)); mark('late', t.map((x) => clock(x.first)), true); mark('early', t.map((x) => clock(x.last))); }
    return tags;
  });
  // why no week fits: the pairs that never do, else every pair that can collide; and when they collide
  const pairs = $derived((b.found?.status === 'no_set' ? b.found.conflicts.filter((c, _, all) => c.unavoidable || !all.some((x) => x.unavoidable)) : []).map((p) => {
    const cs = classes(p.subjects.flatMap((c) => b.used(c)), b.title);
    const at = [...new Set(cs.filter((c) => c.code === p.subjects[0] && cs.some((o) => o.code === p.subjects[1] && clash(c, o))).map((c) => `${weekdayShort(dayTs(c.weekday))} ${c.begins}`))];
    return { ...p, at: at.join(', ') };
  }));
  const holes = $derived([...new Set([...b.holes(b.main), ...b.holes(b.spare)])]);
  const inUse = (code: string) => { const all = b.options[code]?.length ?? 0, used = b.used(code).length; return !all ? sw('noGroups') : used === all ? sw('nGroups', undefined, all) : sw('of', { i: used, n: all }); };
  const see = (set: number[], name: string) => { haptic.tap(); open(Week, { b, set, name, onsend }); };

  async function start() {
    const codes = [...new Set(friend!.options.map((o) => o.code))];
    friend = undefined;
    for (const c of codes) await b.addSubject(c);
  }
</script>

{#snippet slip(kind: 'main' | 'spare')}
  {@const set = b[kind]}
  {#if set.length}
    {@const a = about(b.week(set))}
    <button class="slip" class:ink={kind === 'main'} onclick={() => see(set, sw(kind))}>
      <span class="fs-cap what">{sw(kind)}</span>
      <b class="fs-body">{a.head}</b>
      <span class="fs-sub num">{a.sub}</span>
    </button>
  {:else}
    <div class="slip none"><span class="fs-cap what">{sw(kind)}</span><span class="fs-sub">{sw(kind === 'main' ? 'noMain' : 'noSpare')}</span></div>
  {/if}
{/snippet}

<Pane {overlay} title={sw('cap')} icon={CalendarDays}>
  <div class="spring">
    {#if friend}
      {@const week = classes(friend.options, b.title)}
      {@const a = about(week)}
      <div class="from">
        <h2 class="fs-sec">{sw('sharedBy', { name: friend.by })}</h2>
        <p class="fs-body">{a.head} · {a.sub}</p>
      </div>
      <Days {week} />
      <div class="acts">
        <Button kind="primary" size="l" full onclick={start}>{sw('start')}</Button>
        <p class="t-foot c">{sw('startNote')}</p>
      </div>
    {:else if b.status === 'loading'}
      <Skeleton kind="rows" n={3} />
      <Skeleton kind="cards" n={2} />
    {:else if b.status === 'failed'}
      <EmptyState onretry={() => b.load()} />
    {:else if !b.agreed}
      <Consent onagree={() => { haptic.ok(); b.agree(); }} />
    {:else if !b.subjects.length}
      <EmptyState text={sw('empty')} />
      <Button kind="primary" size="l" full onclick={() => open(Pick, { b })}>{sw('add')}</Button>
    {:else}
      <div>
        <div class="slips">{@render slip('main')}{@render slip('spare')}</div>
        {#if b.main.length && !b.spare.length}<p class="t-foot hint">{sw('spareHint')}</p>{/if}
      </div>
      {#each holes as code (code)}<p class="say bad fs-sub" role="status">{sw('gone', { a: b.title(code) })}</p>{/each}
      {#each b.many as code (code)}<p class="say fs-sub" role="status">{sw('many', { a: b.title(code) })}</p>{/each}
      {#if b.found?.status === 'limit'}<p class="say fs-sub" role="status">{sw('limit')}</p>{/if}

      <Group caption={sw('subjects')}>
        {#each b.subjects as code (code)}
          <Row dense title={b.title(code)} subtitle={inUse(code)} accessory="chevron" onclick={() => open(Groups, { b, code })} />
        {/each}
        {#if b.subjects.length < 8}<Row tone="add" title={sw('add')} onclick={() => open(Pick, { b })} />{/if}
      </Group>

      {#if b.found?.missing.length || pairs.length}
        <Group caption={sw('none')} footnote={sw('fix')}>
          {#each b.found?.missing ?? [] as code (code)}<Row dense title={sw('missing', { a: b.title(code) })} accessory="chevron" onclick={() => open(Groups, { b, code })} />{/each}
          {#each pairs as p (p.subjects.join())}
            <Row dense title={sw(p.unavoidable ? 'always' : 'some', { a: b.title(p.subjects[0]), b: b.title(p.subjects[1]) })} subtitle={p.at} accessory="chevron" onclick={() => open(Groups, { b, code: p.subjects[0] })} />
          {/each}
        </Group>
      {:else if sets.length}
        <Section title={sw('fit')} count={sets.length}>
          <ul class="weeks">
            {#each sets as set, i (set.join())}
              {@const week = b.week(set)}
              {@const a = about(week)}
              <li>
                <button class="wk" onclick={() => see(set, sw('of', { i: i + 1, n: sets.length }))}>
                  <span class="top"><span class="ttl"><b class="fs-row">{a.head}</b><span class="fs-sub num">{a.sub}</span></span>{#if best.get(i)}<Tag>{best.get(i)}</Tag>{/if}</span>
                  <span class="grid fs-sub num">
                    {#each [1, 2, 3, 4, 5, 6] as wd (wd)}
                      {@const day = week.filter((c) => c.weekday === wd)}
                      <span class="d" class:free={!day.length}><span class="wd">{weekdayShort(dayTs(wd))}</span>{day.length ? `${day[0].begins}–${day.reduce((m, c) => (c.ends > m ? c.ends : m), '')}` : '—'}</span>
                    {/each}
                  </span>
                </button>
              </li>
            {/each}
          </ul>
          {#if b.found && !b.found.complete}<p class="t-foot first">{sw('first', { n: b.found.sets.length })}</p>{/if}
        </Section>
      {/if}
    {/if}
  </div>
</Pane>

<style>
  /* a computer's window: a column a week reads in, not a stretched one */
  .spring { display: flex; flex-direction: column; gap: var(--gap-group); width: 100%; max-width: 40rem; margin-inline: auto; }
  .slips { display: grid; grid-template-columns: 1fr 1fr; gap: var(--s-3); }
  .slip { display: flex; flex-direction: column; gap: var(--s-1); min-width: 0; min-height: 96px; padding: var(--s-4); border-radius: var(--r-l); background: var(--surface); box-shadow: var(--card-rim);
    text-align: left; color: var(--text); transition: transform var(--t-spring) var(--ease-bounce); }
  button.slip:active { transform: scale(0.97); transition-duration: var(--t-press); }
  .slip b { font-weight: 700; overflow-wrap: break-word; }
  .slip .what, .slip .fs-sub { color: var(--text-2); }
  .slip.ink { background: var(--text); color: var(--bg); box-shadow: none; }
  .slip.ink .what, .slip.ink .fs-sub { color: inherit; opacity: 0.72; }
  .slip.none { background: none; box-shadow: inset 0 0 0 1px var(--line-2); }
  .hint { margin: var(--s-2) var(--s-1) 0; }
  .say { position: relative; margin: 0 var(--s-1); padding-left: var(--s-4); color: var(--text-2); }
  .say::before { content: ''; position: absolute; left: 0; top: 0.5em; width: 6px; height: 6px; border-radius: var(--r-full); background: var(--warning); }
  .say.bad { color: var(--danger-text); }
  .say.bad::before { background: var(--danger); }
  .weeks { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: var(--s-3); }
  .wk { display: flex; flex-direction: column; gap: var(--s-3); width: 100%; padding: var(--card-pad); border-radius: var(--r-l); background: var(--surface); box-shadow: var(--card-rim);
    text-align: left; color: var(--text); transition: transform var(--t-spring) var(--ease-bounce); }
  .wk:active { transform: scale(0.98); transition-duration: var(--t-press); }
  .top { display: flex; align-items: flex-start; justify-content: space-between; gap: var(--s-2); }
  .ttl { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
  .ttl b { font-weight: 700; }
  .ttl span { color: var(--text-2); }
  .grid { display: grid; grid-auto-flow: column; grid-template-rows: repeat(3, auto); grid-template-columns: 1fr 1fr; gap: var(--s-1) var(--s-3); }
  .d { display: flex; gap: var(--s-2); }
  .wd { width: 2.2em; color: var(--text-2); }
  .free { color: var(--text-3); }
  .first { margin: var(--s-2) var(--s-1) 0; }
  .from h2 { margin: 0 var(--s-1) var(--s-1); }
  .from p { margin: 0 var(--s-1); color: var(--text-2); }
  .acts { display: flex; flex-direction: column; gap: var(--s-2); }
  .c { margin: var(--s-1) var(--s-4); text-align: center; }
</style>
