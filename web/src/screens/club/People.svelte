<script lang="ts">
  // The event's guests by team, including the organizers' list of people without the app. Taps mark at once with
  // Undo; rows stay until the next tab switch. Only hand marks can be undone.
  import UsersRound from '@lucide/svelte/icons/users-round';
  import Circle from '@lucide/svelte/icons/circle';
  import CircleCheck from '@lucide/svelte/icons/circle-check';
  import { menu } from '../../ui/menu';
  import Undo2 from '@lucide/svelte/icons/undo-2';
  import { SvelteMap } from 'svelte/reactivity';
  import { api, ApiErr, type Id, type ListGuest } from '../../lib/api';
  import { say, type Overlay } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { errorText, eventById } from '../../lib/state/data.svelte';
  import { readState } from '../../lib/state/readState.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { hit } from '../../lib/search';
  import { time, nowTs } from '../../lib/time';
  import { haptic } from '../../lib/tg';
  import Sheet from '../../ui/Sheet.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import SearchField from '../../ui/SearchField.svelte';
  import Segmented from '../../ui/Segmented.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';
  import Tag from '../../ui/Tag.svelte';
  import Field from '../../ui/Field.svelte';
  import Button from '../../ui/Button.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import UserPlus from '@lucide/svelte/icons/user-plus';
  import { checkinMessages } from './checkinMessages';
  import SortChip from '../../ui/SortChip.svelte';
  import { sorted, byName, usual, type Order } from '../../lib/sort.svelte';
  import { screenful } from '../../lib/screenful.svelte';

  let { overlay, id, onchange }: { overlay: Overlay; id: Id; onchange?: () => void } = $props();

  const { state: guestsRead, load: loadGuests } = readState(() => api.door(id));
  // the organizers' list of buyers not in the app (and people with no student ID): ticked by name
  const { state: pendingRead, load: loadPending } = readState<ListGuest[]>(async () => (await api.doorPending(id)).list ?? []);
  const pend = $derived(pendingRead.value ?? []);
  const load = () => {
    void loadPending();
    void loadGuests();
  };
  $effect(load);

  // one shape for both lists: a pending row of the organizers' list (pend) or a guest going (uid)
  type Item = { key: string; uid?: Id; pend?: string; name: string; group: string; at: number | null; manual: boolean; app: boolean; adult?: boolean | null; walk?: boolean };
  const items = $derived.by<Item[]>(() => [
    ...pend.map((x) => ({ key: `p:${x.key}`, pend: x.key, name: x.name, group: x.team || t('mk.guestsGroup'), at: x.came ? x.at ?? nowTs() : null, manual: !x.theirs, app: false, adult: x.adult, walk: !!x.walkIn })),
    ...(guestsRead.value ?? []).map((d) => ({ key: `g${d.person.id}`, uid: d.person.id, name: d.person.realName, group: d.team || t('mk.guestsGroup'),
      at: d.checkedInAt, manual: d.manual, app: true, adult: d.adult })), // adult: an age_check event's door mark
  ]);
  let tab = $state<'not' | 'came'>('not');
  // Sort within groups; arrival order only in «Came», so a row ticked in «Not came» stays under the thumb.
  const ORDERS: Order<Item>[] = [usual(), byName((x) => x.name), { id: 'came', label: 'sort.came', by: (x) => (tab === 'came' ? x.at : null), desc: true }];
  const reads = [guestsRead, pendingRead];
  const failed = $derived(reads.some((read) => read.status === 'error'));
  const loading = $derived(reads.some((read) => read.status === 'loading'));
  // rows marked or unmarked in this tab stay in it until the next switch
  let stay = $state<string[]>([]);
  let q = $state('');
  const want = (x: { name: string; group?: string }) => !q.trim() || hit(q, [x.name, x.group]); // a department's name finds its people
  // the groups in the list's order, each counted over all its people (search and tab only pick the rows shown)
  const groups = $derived.by(() => {
    const by = new Map<string, { all: number; came: number; rows: Item[] }>();
    for (const x of items) {
      const g = by.get(x.group) ?? by.set(x.group, { all: 0, came: 0, rows: [] }).get(x.group)!;
      g.all++;
      if (x.at) g.came++;
      if (((tab === 'came') === !!x.at || stay.includes(x.key)) && want(x)) g.rows.push(x);
    }
    for (const g of by.values()) g.rows = sorted('door', ORDERS, g.rows);
    return [...by].filter(([, g]) => g.rows.length);
  });
  // a big club's door: a screenful with the sheet, the rest after it paints; each group draws its share in the list's order
  const draw = screenful(() => groups.reduce((n, [, g]) => n + g.rows.length, 0));
  const drawn = $derived.by(() => { let left = draw.n; return groups.map(([, g]) => { const k = Math.min(left, g.rows.length); left -= k; return k; }); });

  const err = (e: unknown) => { haptic.error(); say(e instanceof ApiErr && e.code === 'closed' ? t('mk.closed') : errorText(e), 'warning_3d'); };
  // another helper let them in first: said instead of «Marked», or a second person walks in on the name
  const twice = (at: number) => { haptic.error(); say(t('scan.already', { time: time(at) }), 'warning_3d'); };
  const guest = (x: Item) => x.pend ? pend.find((y) => y.key === x.pend) : guestsRead.value?.find((y) => y.person.id === x.uid);
  const marking = new SvelteMap<string, Promise<void>>();
  function mark(x: Item, came = true) {
    if (marking.has(x.key)) return;
    const save = writeMark(x, came).finally(() => marking.delete(x.key));
    marking.set(x.key, save);
  }
  // the row moves under the finger at once, its check still grey; the green one, the buzz and the toast are the server's yes
  async function writeMark(x: Item, came: boolean, admit = false) {
    if (came) haptic.tap();
    if (!stay.includes(x.key)) stay.push(x.key);
    const was = { at: x.at, manual: x.manual };
    set(x, came ? nowTs() : null, came); // at once; back if the server says no
    const marked = () => { haptic.ok(); say(t('mk.marked', { name: x.name.split(' ').slice(0, 2).join(' ') }), 'sparkles_3d', async () => {
      await marking.get(x.key);
      const current = items.find((row) => row.key === x.key);
      if (current?.at && current.manual) mark(current, false);
    }, undefined, true); };
    try {
      if (x.pend) {
        const { already, at } = await api.tickPending(id, x.pend, came, undefined, came ? undefined : was.at);
        if (came) { const p = pend.find((y) => y.key === x.pend); if (p) Object.assign(p, { came: true, ...(at ? { at } : {}) }); } // the server's time: Undo names this mark by it
        if (already) { set(x, already, true); const p = guest(x) as ListGuest | undefined; if (p) p.theirs = true; twice(already); }
        else if (came) marked();
      }
      else if (!came) await api.undoCheckin(id, x.uid!, was.at); // not a pending row: a guest going, uid set
      else {
        const r = await api.checkinPerson(id, x.uid!, admit);
        if (r.result === 'flagged' || r.result === 'ask_org') { // a receipt nobody checked: nothing recorded (server organizing._held)
          set(x, was.at, was.manual);
          if (r.result === 'ask_org') { haptic.error(); say(t('mk.askOrg'), 'warning_3d'); }
          else if (!admit && await sheets.ask({ title: t('mk.admitAsk'), ok: t('mk.admit'), cancel: t('common.cancel') })) await writeMark(x, true, true);
          return;
        }
        if (!('at' in r)) { set(x, was.at, was.manual); haptic.error(); say(t(checkinMessages[r.result]), 'warning_3d'); return; }
        set(x, r.at, r.result === 'ok');
        if (r.result === 'already') twice(r.at); else marked();
      }
      if (!came && !x.pend) { haptic.soft(); say(t('door.undone'), 'waving_hand_3d_default', undefined, undefined, true); }
      onchange?.();
    } catch (e) { set(x, was.at, was.manual); err(e); }
  }
  // the list a row came from, changed in place (the derived items follow)
  function set(x: Item, at: number | null, manual: boolean) {
    const row = guest(x);
    if (row) Object.assign(row, x.pend ? { came: at != null, at } : { checkedInAt: at, manual });
  }
  // an 18+ door: the guest's age right where they are ticked (the door saw the ID card)
  const ages = $derived(!!eventById(id)?.ageCheck);
  const ageItems = (x: Item) => (ages ? [
    { label: t('age.adult'), checked: x.adult === true, onselect: () => void setAge(x, true) },
    { label: t('age.minor'), checked: x.adult === false, onselect: () => void setAge(x, false) },
  ] : []);
  async function setAge(x: Item, adult: boolean) {
    const was = x.adult;
    const put = (a: boolean | null | undefined) => { const row = guest(x); if (row) row.adult = a ?? null; };
    put(adult); haptic.ok();
    await marking.get(x.key); // their check-in first: an age is only of someone who is in
    const now = items.find((row) => row.key === x.key);
    if (!now?.at || !x.at && !now.manual) return put(was); // not in, or in already as I tapped (twice): the ID I saw is another person's
    try { if (x.pend) await api.tickPending(id, x.pend, null, adult); else await api.markAge(id, x.uid!, adult); }
    catch (e) { put(was); err(e); }
  }
  function checkIn(x: Item, ev: MouseEvent) {
    const choices = ageItems(x);
    void mark(x);
    if (choices.length) menu(ev.currentTarget as Element, choices);
  }
  const sub = (x: Item) => (x.at ? [time(x.at), x.walk ? t('gl.walkTag') : x.manual && t('mk.byHand')] : [!x.app && t('mk.noApp')]).filter(Boolean).join(' · ') || undefined;

  // «Add a guest» (server guests.walk_in): someone not on the organizers' list, let in now; on the list at once,
  // the server's key in place of the made-up one when it answers, gone again if it says no
  let adding = $state(false);
  let newName = $state('');
  let newTeam = $state('');
  let newAge = $state<'adult' | 'minor' | ''>('');
  const canAdd = $derived(newName.trim().length > 1 && (!ages || !!newAge));
  async function addGuest() {
    if (!canAdd) return;
    const name = newName.trim().split(/\s+/).join(' '), team = newTeam.trim() || undefined, adult = ages ? newAge === 'adult' : undefined;
    const temp = `new${nowTs()}${pend.length}`;
    (pendingRead.value ??= []).push({ key: temp, name, team: team ?? null, adult: adult ?? null, came: true, at: nowTs(), walkIn: true });
    stay.push(`p:${temp}`);
    marking.set(`p:${temp}`, Promise.resolve()); haptic.tap();
    newName = ''; newTeam = ''; newAge = ''; adding = false;
    try {
      const r = await api.walkIn(id, name, team, adult);
      const p = pend.find((y) => y.key === temp);
      if (p) Object.assign(p, { key: r.key, at: r.at, adult: r.adult, team: r.team ?? null });
      stay.push(`p:${r.key}`);
      haptic.ok(); say(t('mk.marked', { name }), 'sparkles_3d');
      onchange?.();
    } catch (e) { pendingRead.value = pend.filter((y) => y.key !== temp); err(e); }
    finally { marking.delete(`p:${temp}`); }
  }
</script>

<Sheet {overlay} icon={UsersRound} full title={t('mk.people')}>
  <div class="col">
    <SearchField bind:value={q} placeholder={t('door.search')} />
    {#if eventById(id)?.guestList}
      <Group>
        <Row icon={UserPlus} tone="add" title={t('gl.walkIn')} accessory="disclosure" open={adding} onclick={() => { haptic.tap(); adding = !adding; }} />
      </Group>
      {#if adding}
        <form class="add" onsubmit={(ev) => { ev.preventDefault(); void addGuest(); }}>
          <Field label={t('gl.col.name')} bind:value={newName} maxlength={120} autocomplete="off" enterkeyhint="next" />
          <Field label={t('gl.walkTeam')} bind:value={newTeam} maxlength={80} autocomplete="off" enterkeyhint="done" />
          {#if ages}<!-- asked, never preset: the door looks at the ID card first -->
            <div class="btns">{#each ['adult', 'minor'] as const as a (a)}
              <Button kind={newAge === a ? 'primary' : 'secondary'} size="m" full onclick={() => { haptic.tap(); newAge = a; }}>{t(a === 'adult' ? 'age.adult' : 'age.minor')}</Button>
            {/each}</div>
          {/if}
          <Button kind="primary" size="l" full type="submit" disabled={!canAdd}>{t('gl.walkGo')}</Button>
        </form>
      {/if}
    {/if}
    <Segmented items={[{ value: 'not', label: t('mk.notCame') }, { value: 'came', label: t('mk.came') }]}
      bind:value={tab} onchange={() => { haptic.tap(); stay = []; }} />
    {#if failed}<EmptyState onretry={load} />{:else if loading}<Skeleton />{/if}
    {#if groups.length}
      {#if items.length > 1}<SortChip list="door" orders={ORDERS} />{/if}
      {#each groups as [name, g], i (name)}{#if drawn[i]}
        <Group caption={name} note={t('mk.ofN', { n: g.came, m: g.all })}>
          {@const rest = g.rows.filter((x) => !x.at)}
          {#if rest.length > 1 && name !== t('mk.guestsGroup')}
            <Row dense title={t('mk.markTeam', { n: rest.length })} accessory="chevron" onclick={() => { for (const x of rest) void mark(x); }} />
          {/if}
          {#each g.rows.slice(0, drawn[i]) as x (x.key)}
            {@const undo = { label: t('mk.unmark'), icon: Undo2, destructive: true, disabled: marking.has(x.key), onselect: () => void mark(x, false) }}
            <Row dense title={x.name} subtitle={sub(x)} menu={x.at && ages ? [...ageItems(x), ...(x.manual ? [undo] : [])] : undefined}
              onclick={x.at ? undefined : (ev) => checkIn(x, ev)} trailing={x.at && x.manual && !ages ? undoButton : undefined}>
              {#snippet detail()}{#if x.adult != null}<span class="tg"><Tag tone={x.adult ? 'neutral' : 'warning'}>{t(x.adult ? 'age.adult' : 'age.u18')}</Tag></span>{/if}<span class="ck" class:on={!!x.at && !marking.has(x.key)}>{#if x.at}<CircleCheck size={24} />{:else}<Circle size={24} />{/if}</span>{/snippet}
            </Row>
            {#snippet undoButton()}<IconButton size="s" kind="plain" icon={Undo2} label={undo.label} menu={[undo]} />{/snippet}
          {/each}
        </Group>
      {/if}{/each}
    {:else if !loading && !failed}<EmptyState inline text={t('mk.none')} />{/if}
  </div>
</Sheet>

<style>
  .ck { display: flex; margin-left: auto; color: var(--text-3); }
  .tg { margin-left: auto; }
  .tg + .ck { margin-left: var(--s-2); }
  .ck.on { color: var(--accent); }
  .col { display: flex; flex-direction: column; gap: var(--s-3); margin-top: var(--s-1); }
  .add { display: flex; flex-direction: column; gap: var(--s-3); }
</style>
