<script lang="ts">
  // My birthday card (server logic/bday.py). No date yet: the finished card as it will look, and the day and month to
  // give, no year; saving is the consent (its sentence right over the button), "No, thanks" is final. With a date: my
  // card with its signatures, then two more separate yeses, friends and each chat, all off until I turn them on; a chat
  // I run; and everything deleted in one go.
  import Cake from '@lucide/svelte/icons/cake';
  import GraduationCap from '@lucide/svelte/icons/graduation-cap';
  import UserRound from '@lucide/svelte/icons/user-round';
  import UsersRound from '@lucide/svelte/icons/users-round';
  import { ApiErr, type BdayChat, type BdayMine, type BdayRun, type BdaySign } from '../../lib/api';
  import { bdayApi } from '../../lib/api/bday';
  import { isoDate, maskDate } from '../../lib/birthday';
  import { bw, type BdayWord } from '../../lib/i18n/bday';
  import { t } from '../../lib/i18n/index.svelte';
  import { session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { close, say, type Overlay } from '../../lib/state/ui.svelte';
  import { haptic } from '../../lib/tg';
  import { dayMonth, dayRange } from '../../lib/time';
  import Button from '../../ui/Button.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Field from '../../ui/Field.svelte';
  import { calm } from '../../ui/fold';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Sheet from '../../ui/Sheet.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';
  import SignedCard from './SignedCard.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  let m = $state<BdayMine | null>(null);
  let failed = $state(false), edit = $state(false), busy = $state(false);
  let text = $state(''), tgDate = $state<string | null>(null);
  let runs = $state<BdayRun[] | null>(null), running = $state(false);
  const LEAP = '2000'; // Feb 29 is a birthday too
  const name = $derived(session.me?.student?.firstName ?? '');
  const example = $derived<(BdaySign & { icon: typeof Cake })[]>([{ name: bw('byFriend'), photo: null, wish: 1, icon: UserRound }, { name: bw('byGroup'), photo: null, wish: 2, icon: GraduationCap },
    { name: bw('byClub'), photo: null, wish: 5, icon: UsersRound }]);
  const iso = $derived(isoDate(`${text}.${LEAP}`));
  let agree = $state<HTMLElement>();
  // a whole date: the sentence and its button come into sight together
  $effect(() => { if (iso) agree?.scrollIntoView({ block: 'nearest', behavior: calm() ? 'auto' : 'smooth' }); });
  const said = (md: string) => dayRange(`${LEAP}-${md}`, `${LEAP}-${md}`);

  function take(r: BdayMine) {
    m = r;
    if (session.me?.bday) session.me.bday.offer = r.offer;
  }
  function load() {
    failed = false;
    bdayApi.bday().then((r) => { take(r); if (!r.date) askTelegram(); }, () => (failed = true));
  }
  $effect(load);
  // the date I show in Telegram: only offered, never filled in by itself
  const askTelegram = () => void bdayApi.bdayTelegram().then((r) => (tgDate = r.date), () => {});

  async function save() {
    if (!iso || busy) return;
    busy = true;
    try { take(await bdayApi.saveBday(iso.slice(5))); edit = false; text = ''; haptic.ok(); }
    catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
    finally { busy = false; }
  }
  async function refuse() {
    close(overlay.id);
    if (session.me?.bday) session.me.bday.offer = false;
    try { await bdayApi.refuseBday(); say(bw('noDone'), 'waving_hand_3d_default'); }
    catch { if (session.me?.bday) session.me.bday.offer = true; say(t('common.error'), 'warning_3d'); }
  }
  async function forget() {
    if (!(await sheets.ask({ title: bw('forgetAsk'), text: bw('forgetText'), ok: t('pd.del'), cancel: t('common.cancel'), danger: true }))) return;
    try { await bdayApi.forgetBday(); }
    catch { haptic.error(); say(t('common.error'), 'warning_3d'); return; }
    haptic.warn();
    if (session.me?.bday) session.me.bday.today = false;
    say(bw('forgot'), 'waving_hand_3d_default');
    close(overlay.id);
  }

  // The switches move at once and are sent one after another; the last answer is the truth, a refusal reads it again.
  let last = 0, line: Promise<unknown> = Promise.resolve();
  function put(change: (x: BdayMine) => void, send: () => Promise<BdayMine>) {
    if (!m) return;
    const mine = ++last;
    change(m);
    haptic.select();
    line = line.then(send).then((r) => { if (mine === last) take(r); }).catch(async (e) => {
      haptic.error();
      const why = e instanceof ApiErr ? e.message : '';
      say(why === 'notin' ? bw('notIn') : why === 'changed' ? bw('changed') : t('common.error'), 'warning_3d');
      await bdayApi.bday().then((r) => { if (mine === last) take(r); }, () => { m = null; failed = true; });
    });
  }
  const friends = (on: boolean) => put((x) => (x.friends = on), () => bdayApi.bdayFriends(on));
  const unsign = (card: number) => put((x) => (x.signed = x.signed.filter((s) => s.card !== card)), () => bdayApi.signBday(card, null).then(bdayApi.bday));
  const chat = (c: BdayChat, on: boolean) => put((x) => {
    for (const o of x.chats) if (o.id === c.id || (on && o.big === c.big)) o.yes = on && o.id === c.id; // one small, one big
  }, () => bdayApi.bdayChat(c.id, on, c.big));

  async function openRuns() {
    running = true;
    try { runs = await bdayApi.bdayRuns(); }
    catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
    finally { running = false; }
  }
  async function run(c: BdayRun, on: boolean) {
    c.on = on;
    haptic.select();
    try {
      await bdayApi.runBday(c.id, on);
      const at = last; // the chat joins or leaves my list above, unless a switch there moved meanwhile
      void bdayApi.bday().then((r) => { if (at === last) take(r); }, () => {});
    }
    catch (e) {
      c.on = !on;
      haptic.error();
      say(e instanceof ApiErr && e.message === 'rights' ? bw('rights') : t('common.error'), 'warning_3d');
    }
  }
</script>

<Sheet {overlay} icon={Cake} title={t('cap.bday')} heading={bw('title')} tall>
  {#if failed}<EmptyState onretry={load} />
  {:else if !m}<Skeleton n={4} />
  {:else}
    <div class="bd">
      {#if !m.date || edit}
        {#if !edit}
          <p class="t-body">{bw('pitch')}</p>
          <SignedCard {name} signs={example} />
        {/if}
        <Field label={bw('date')} bind:value={() => text, (v) => (text = maskDate(v).slice(0, 5))} placeholder={bw('mask')} inputmode="numeric" autocomplete="off" enterkeyhint="done"
          error={text.length === 5 && !iso ? bw('noDate') : undefined} />
        {#if tgDate && iso?.slice(5) !== tgDate}
          {@const d = tgDate}
          <Button kind="secondary" size="m" full onclick={() => { haptic.tap(); text = d.split('-').reverse().join('.'); }}>{bw('fromTg', { date: said(d) })}</Button>
        {/if}
        <!-- in the flow, not the sheet's floating footer: that lay over the sentence it asks a yes to -->
        <div class="agree" bind:this={agree}>
          <p class="t-foot">{bw('consent')}</p>
          <div class="acts">
            <Button kind="primary" size="l" full disabled={!iso} loading={busy} onclick={save}>{t('birthday.save')}</Button>
            {#if edit}<Button kind="plain" size="m" full onclick={() => { haptic.tap(); edit = false; }}>{t('common.cancel')}</Button>
            {:else if m.offer}<Button kind="plain" size="m" full onclick={refuse}>{bw('no')}</Button>{/if}
          </div>
        </div>
      {:else}
        {#if m.card}
          <SignedCard {name} signs={m.card.signs} note={dayMonth(m.card.day * 86400)} />
        {/if}
        <Group footnote={bw(m.later ? 'later' : 'wait')}>
          <Row title={bw('date')} value={said(m.date)} accessory="chevron" onclick={() => { haptic.tap(); text = ''; edit = true; askTelegram(); }} />
        </Group>
        <Group caption={bw('who')} footnote={bw('friendsNote')}>
          <Row title={bw('friends')} accessory="switch" checked={m.friends} onchange={friends} />
        </Group>
        <Group caption={bw('chats')} footnote={m.chats.length ? bw('chatsNote') : undefined}>
          {#each m.chats as c (c.id)}
            <Row title={c.title} subtitle={bw(c.grew && !c.yes ? 'grew' : c.big ? 'big' : 'small')} accessory="switch" checked={c.yes} onchange={(on) => chat(c, on)} />
          {:else}<EmptyState inline text={bw('noChats')} />{/each}
        </Group>
        {#if runs}
          <Group caption={bw('runCap')} footnote={runs.length ? bw('runNote') : undefined}>
            {#each runs as c (c.id)}<Row title={c.title} accessory="switch" checked={c.on} onchange={(on) => run(c, on)} />
            {:else}<EmptyState inline text={bw('runNone')} />{/each}
          </Group>
        {/if}
        <Group>
          {#if !runs}<Row title={bw('run')} accessory="chevron" disabled={running} onclick={openRuns} />{/if}
          <Row title={bw('forget')} tone="destructive" onclick={forget} />
        </Group>
      {/if}
      {#if m.signed.length && !edit}
        <Group caption={bw('signed')}>
          {#each m.signed as s (s.card)}
            <Row dense title={s.name} subtitle={bw(`w${s.wish}` as BdayWord)}>
              {#snippet trailing()}<Button kind="secondary" size="s" onclick={() => unsign(s.card)}>{bw('takeBack')}</Button>{/snippet}
            </Row>
          {/each}
        </Group>
      {/if}
    </div>
  {/if}
</Sheet>

<style>
  .bd { display: flex; flex-direction: column; gap: var(--gap-group); }
  .agree { display: grid; gap: var(--s-3); }
  .acts { display: grid; gap: var(--s-1); }
</style>
