<script lang="ts">
  // A subject's groups (look B): in words, the university's first, then the ones students added, each class on its own
  // line (day, time, kind, room). A tick keeps a group in the weeks; the flag says it is wrong. Under them: a group
  // that is missing, what the Forum says on the subject, and the subject itself given back.
  import Users from '@lucide/svelte/icons/users';
  import Check from '@lucide/svelte/icons/check';
  import Flag from '@lucide/svelte/icons/flag';
  import { close, open, say, type Overlay } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { dayTs, type Builder } from '../../lib/spring/look.svelte';
  import type { SpringOption } from '../../lib/spring/types';
  import { weekdayShort } from '../../lib/time';
  import { haptic } from '../../lib/tg';
  import { t } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/spring';
  import Sheet from '../../ui/Sheet.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import AddGroup from './AddGroup.svelte';

  let { overlay, b, code }: { overlay: Overlay; b: Builder; code: string } = $props();
  const list = $derived(b.options[code] ?? []);
  const parts = $derived([{ by: sw('uni'), list: list.filter((o) => o.official) }, { by: sw('stu'), list: list.filter((o) => !o.official) }].filter((p) => p.list.length));
  const said = $derived(b.source.says?.(code));
  async function wrong(o: SpringOption) {
    if (!(await sheets.ask({ title: sw('wrongAsk'), text: sw('wrongText'), ok: sw('wrongOk'), cancel: t('common.cancel') }))) return;
    try { await b.wrong(o.id); say(sw('wrongDone')); } catch { b.failed++; }
  }
  function drop() { close(overlay.id); void b.dropSubject(code); }
</script>

<Sheet {overlay} tall title={sw('capGroups')} heading={b.title(code)} icon={Users}>
  <div class="col">
    {#each parts as p, n (p.by)}
      <section>
        <h3 class="fs-t3">{p.by}</h3>
        <ul class="list">
          {#each p.list as o (o.id)}
            {@const on = !b.off.includes(o.id)}
            <li class:off={!on}>
              <button class="pick" role="checkbox" aria-checked={on} onclick={() => { haptic.select(); void b.toggle(o.id); }}>
                <span class="tick" aria-hidden="true">{#if on}<Check size={16} strokeWidth={3} />{/if}</span>
                <span class="txt">
                  <b class="fs-body">{sw('group', { g: o.group })}</b>
                  {#each o.meetings as m (m.weekday + m.begins)}
                    <span class="when fs-sub num"><span class="wd">{weekdayShort(dayTs(m.weekday))}</span><span>{m.begins}–{m.ends}</span><span class="kind">{t(`list.kind.${m.kind}Long`)}{m.room ? ` · ${m.room}` : ''}</span></span>
                  {/each}
                </span>
              </button>
              <IconButton icon={Flag} label="{sw('group', { g: o.group })}: {sw('wrong')}" kind="plain" size="s" onclick={() => wrong(o)} />
            </li>
          {/each}
        </ul>
        {#if n === parts.length - 1}<p class="t-foot note">{sw('useNote')}</p>{/if}
      </section>
    {:else}
      <EmptyState text={sw('noGroups')} />
    {/each}
    <Group><Row tone="add" title={sw('addGroup')} onclick={() => open(AddGroup, { b, code })} /></Group>
    <Group caption={sw('forum')}>
      <Row title={sw('reviews')} subtitle={said} accessory="chevron" />
      <Row title={sw('ask')} accessory="chevron" />
    </Group>
    <Group><Row tone="action" title={sw('drop')} onclick={drop} /></Group>
  </div>
</Sheet>

<style>
  .col { display: flex; flex-direction: column; gap: var(--gap-group); }
  h3 { margin: 0 var(--s-1) var(--s-3); }
  .list { margin: 0; padding: 0; list-style: none; border-radius: var(--r-group); background: var(--surface); overflow: hidden; }
  li { position: relative; display: flex; align-items: center; padding-right: var(--s-2); }
  li + li::before { content: ''; position: absolute; top: 0; left: 52px; right: 0; height: 0.5px; background: var(--separator); }
  .pick { flex: 1; min-width: 0; display: flex; align-items: flex-start; gap: var(--s-3); padding: var(--s-3) var(--s-2) var(--s-3) var(--s-4); text-align: left; color: var(--text); }
  .txt { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .txt b { font-weight: 600; }
  .when { display: flex; flex-wrap: wrap; gap: 0 var(--s-2); color: var(--text-2); }
  .wd { width: 2.2em; }
  .tick { flex: none; display: grid; place-items: center; width: 24px; height: 24px; border-radius: var(--r-full); box-shadow: inset 0 0 0 1.5px var(--text-3); color: var(--bg); }
  [aria-checked='true'] .tick { background: var(--text); box-shadow: none; }
  .off .txt { color: var(--text-2); }
  .note { margin: var(--s-2) var(--s-4) 0; }
</style>
