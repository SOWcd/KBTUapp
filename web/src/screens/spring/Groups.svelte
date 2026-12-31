<script lang="ts">
  // A subject's streams (look A): each a small week of its own beside its classes in words (day, time, kind, room) and
  // who it is from, the university or a student. A tick keeps a stream in the weeks; its flag says it is wrong. Under
  // them: a stream that is missing, the subject's card in the Forum (where the app has one), and the subject given back.
  import Users from '@lucide/svelte/icons/users';
  import Check from '@lucide/svelte/icons/check';
  import BadgeCheck from '@lucide/svelte/icons/badge-check';
  import Flag from '@lucide/svelte/icons/flag';
  import { close, open, say, type Overlay } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { classes, dayTs, hours, lineOf, type Builder } from '../../lib/spring/look.svelte';
  import { loadSubjects, subj, subjReady } from '../../lib/state/subjects.svelte';
  import type { SpringOption } from '../../lib/spring/types';
  import { weekdayShort } from '../../lib/time';
  import { haptic } from '../../lib/tg';
  import { t, tn } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/spring';
  import Sheet from '../../ui/Sheet.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Board from './Board.svelte';
  import AddGroup from './AddGroup.svelte';

  let { overlay, b, code }: { overlay: Overlay; b: Builder; code: string } = $props();
  const list = $derived(b.options[code] ?? []);
  const span = $derived(hours(list.flatMap((o) => o.meetings)));
  if (subjReady()) void loadSubjects();
  const card = $derived(subjReady() ? subj.all?.subjects.find((s) => s.codes.some((c) => c.toUpperCase() === code)) : undefined);
  const reviews = $derived(card ? subj.all?.reviews?.[card.id] ?? 0 : 0);
  async function wrong(o: SpringOption) {
    if (!(await sheets.ask({ title: sw('wrongAsk'), text: sw('wrongText'), ok: sw('wrongOk'), cancel: t('common.cancel') }))) return;
    try { await b.wrong(o.id); say(sw('wrongDone')); } catch (e) { b.say(lineOf(e)); }
  }
  function drop() { close(overlay.id); void b.dropSubject(code); }
</script>

<Sheet {overlay} tall title={sw('capGroups')} heading={b.title(code)} icon={Users}>
  <div class="col">
    {#if list.length}
      <div>
        <ul class="list">
          {#each list as o (o.id)}
            {@const on = !b.off.includes(o.id)}
            <li class:off={!on}>
              <button class="pick" role="checkbox" aria-checked={on} onclick={() => { haptic.select(); void b.toggle(o.id); }}>
                <span class="mini"><Board small week={classes([o], b.title)} {span} ink={on} /></span>
                <span class="txt">
                  <span class="name"><b class="fs-body">{sw('group', { g: o.group })}</b><span class="by fs-cap">{#if o.official}<BadgeCheck size={14} />{/if}{sw(o.official ? 'uni' : 'stu')}</span></span>
                  {#each o.meetings as m (m.weekday + m.begins)}
                    <span class="when fs-sub num">{weekdayShort(dayTs(m.weekday))} {m.begins}–{m.ends} · {t(`list.kind.${m.kind}Long`)}{m.room ? ` · ${m.room}` : ''}</span>
                  {/each}
                </span>
                <span class="tick" aria-hidden="true">{#if on}<Check size={16} strokeWidth={3} />{/if}</span>
              </button>
              <IconButton icon={Flag} label="{sw('group', { g: o.group })}: {sw('wrong')}" kind="plain" size="s" onclick={() => wrong(o)} />
            </li>
          {/each}
        </ul>
        <p class="t-foot note">{sw('useNote')}</p>
      </div>
    {:else}
      <EmptyState text={sw('noGroups')} />
    {/if}
    <Group><Row tone="add" title={sw('addGroup')} onclick={() => open(AddGroup, { b, code })} /></Group>
    {#if card}<Group><Row title={sw('forum')} value={reviews ? tn('rv.n', reviews) : undefined} accessory="chevron" onclick={() => sheets.subject(card.id)} /></Group>{/if}
    <Group><Row tone="action" title={sw('drop')} onclick={drop} /></Group>
  </div>
</Sheet>

<style>
  .col { display: flex; flex-direction: column; gap: var(--gap-group); }
  .list { margin: 0; padding: 0; list-style: none; border-radius: var(--r-group); background: var(--surface); overflow: hidden; }
  li { position: relative; display: flex; align-items: center; padding-right: var(--s-2); }
  li + li::before { content: ''; position: absolute; top: 0; left: 76px; right: 0; height: 0.5px; background: var(--separator); }
  .pick { flex: 1; min-width: 0; display: flex; align-items: center; gap: var(--s-3); padding: var(--s-3) var(--s-2) var(--s-3) var(--s-4); text-align: left; color: var(--text); }
  .mini { flex: none; width: 48px; }
  .txt { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .name { display: flex; flex-wrap: wrap; align-items: center; gap: 2px var(--s-2); }
  .name b { font-weight: 600; }
  .by { display: inline-flex; align-items: center; gap: var(--s-1); color: var(--text-2); }
  .when { color: var(--text-2); }
  .tick { flex: none; display: grid; place-items: center; width: 24px; height: 24px; border-radius: var(--r-full); box-shadow: inset 0 0 0 1.5px var(--text-3); color: var(--bg); }
  [aria-checked='true'] .tick { background: var(--text); box-shadow: none; }
  .off .txt { color: var(--text-2); }
  .note { margin: var(--s-2) var(--s-4) 0; }
</style>
