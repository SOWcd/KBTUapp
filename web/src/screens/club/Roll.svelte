<script lang="ts">
  import { telegramAppLink } from '../../lib/links';
  // The roll call (server roll.py): the one way to mark who came. Opening it IS the start: a session runs
  // and its rotating QR is on this phone (each read of the board renews the code's lease, the screen kept awake).
  // Under the QR, one board: came N of M / absent / off the list. The list is pasted (or a CSV / Excel file read here);
  // a tap marks an absent row by hand, a tap on someone off the list then on a row puts them on it.
  // `org`: the club's own; `event`: named and first listed by that event; `session`: one already running (the capsule).
  // `embed`: inside the event's Check-in (CheckIn.svelte), no page of its own; `way` 'scan': this phone's camera in the
  // code's place, reading a student's badge (their profile's QR) onto the same board (server checkin.badge).
  import { onMount, untrack } from 'svelte';
  import { ApiErr, type Id, type RollBoard, type RollOther, type RollRow } from '../../lib/api';
  import { unreachable } from '../../lib/api/errors';
  import { call } from '../../lib/api/client';
  import { overlays, say, type Overlay } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { loadMe, session as me } from '../../lib/state/session.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/staff';
  import { haptic, scanQr, closeScanner } from '../../lib/tg';
  import QrCam from '../../ui/QrCam.svelte';
  import { native } from '../../lib/native';
  import ScanLine from '@lucide/svelte/icons/scan-line';
  import { dayMonth, nowTs, time } from '../../lib/time';
  import { keepAwake } from '../../lib/wake';
  import { QR_TONE } from '../../lib/awards';
  import { readSheet, SheetError } from '../../lib/sheet';
  import Undo2 from '@lucide/svelte/icons/undo-2';
  import Unlink from '@lucide/svelte/icons/unlink';
  import IconButton from '../../ui/IconButton.svelte';
  import '../../lib/qrnow'; // the code in the first frame (lib/qr.svelte.ts)
  import Pane from '../../ui/Pane.svelte';
  import Qr from '../../ui/Qr.svelte';
  import KbtuMark from '../../ui/KbtuMark.svelte';
  import Button from '../../ui/Button.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Tag from '../../ui/Tag.svelte';
  import Field from '../../ui/Field.svelte';
  import Notice from '../../ui/Notice.svelte';
  import Segmented from '../../ui/Segmented.svelte';
  import SearchField from '../../ui/SearchField.svelte';
  import ScanQrCode from '@lucide/svelte/icons/scan-qr-code';
  import CircleCheck from '@lucide/svelte/icons/circle-check';
  import Circle from '@lucide/svelte/icons/circle';
  import CircleDashed from '@lucide/svelte/icons/circle-dashed';
  import ListPlus from '@lucide/svelte/icons/list-plus';
  import Send from '@lucide/svelte/icons/send';
  import Square from '@lucide/svelte/icons/square';
  import WifiOff from '@lucide/svelte/icons/wifi-off';
  import UserSearch from '@lucide/svelte/icons/user-search';

  // its own calls (not in lib/api's table: that is in the start chunk, this screen is a lazy one). The board, or an action
  // answered with the board: list {text} (DELETE clears it), hand {row, on}, link {user, row}, finish; csv: the table to my chat
  const roll = (id: Id, op = '', body?: object, method = op ? 'POST' : 'GET') => call<RollBoard>(method, `/roll/${id}${op && '/' + op}`, body);
  const rollStart = (o: { org?: Id | null; event?: Id | null; title?: string }) => call<RollBoard>('POST', '/roll', o);

  let { overlay, org, event, session, embed = false, way = 'qr' }: { overlay: Overlay; org?: Id; event?: Id; session?: Id; embed?: boolean; way?: 'qr' | 'scan' } = $props();

  type Tab = 'came' | 'absent' | 'other';
  let sure = $state.raw<RollBoard | null>(null); // the server's last board
  let ops = $state.raw<{ key: string; put: (x: RollBoard) => RollBoard }[]>([]); // the taps still on their way, each as it changes a board
  const b = $derived(ops.reduce<RollBoard | null>((x, o) => x && o.put(x), sure)); // a refused tap leaves nothing of itself, whatever was tapped beside it
  let note = $state('');        // why there is no board (not mine, too many open): said in its place
  let offline = $state(false);  // the last read failed: said, and tried again
  let tab = $state<Tab>('came');
  let find = $state('');
  let linking = $state<RollOther | null>(null); // someone off the list picked: the next tap on an absent row is theirs
  let editing = $state(false), text = $state(''), busy = $state<'' | 'list' | 'csv' | 'finish' | 'start'>('');
  let input = $state<HTMLInputElement>();

  const live = $derived(!!b?.started && !b.ended);
  const came = $derived(b?.rows.filter((r) => r.how) ?? []);
  const absent = $derived(b?.rows.filter((r) => !r.how) ?? []);
  const listed = $derived(!!b?.rows.length);
  const n = $derived(listed ? came.length : b?.other.length ?? 0);
  // (at an event, someone on no row may be one the door refused: never under a check)
  const last = $derived([...came.filter((r) => r.how === 'scan'), ...(b?.event ? [] : b?.other ?? [])].reduce<{ name: string; at: number } | null>((a, r) => (r.at && (!a || r.at > a.at) ? { name: r.name, at: r.at } : a), null));
  const shown = $derived.by(() => {
    const q = find.trim().toLowerCase(), all = !listed ? b?.other ?? [] : tab === 'came' ? [...came].sort((x, y) => (y.at ?? 0) - (x.at ?? 0)) : tab === 'absent' ? absent : b!.other;
    return q ? all.filter((r) => r.name.toLowerCase().includes(q) || r.note?.toLowerCase().includes(q)) : all;
  });
  const total = $derived(!listed ? b?.other.length ?? 0 : tab === 'came' ? came.length : tab === 'absent' ? absent.length : b!.other.length);

  // ---- the board, read while it shows the QR; an action's answer is the board too (epoch: moved as anything is asked or an
  // action is answered; an answer is the whole board only if nothing moved it meanwhile, or it may lack a later tap)
  let timer: ReturnType<typeof setTimeout> | undefined, dead: ReturnType<typeof setTimeout> | undefined, epoch = 0, gone = false;
  const covered = $derived([...overlays].reverse().find((o) => !o.closing)?.id !== overlay.id); // the full-screen QR renews the lease itself
  const marks = (x: RollBoard) => x.rows.filter((r) => r.how).length + x.other.length;
  function got(r: RollBoard, sent: number) {
    if (gone) return;
    if (b && marks(r) > marks(b)) haptic.soft();
    offline = false; sure = r; plan();
    // no read got through for the code's lease (server ROLL_LEASE, counted from the asking: an answer may come late): every scan of it is refused now, so it goes
    clearTimeout(dead); dead = setTimeout(() => { if (sure?.param) { sure = { ...sure, param: null }; offline = true; } }, sent + 60_000 - Date.now());
  }
  function plan() {
    clearTimeout(timer);
    if (!gone && b?.started && !b.ended && !covered && !document.hidden) timer = setTimeout(read, 3000);
  }
  function read() {
    if (!b) return;
    const at = ++epoch, sent = Date.now();
    roll(b.session).then((r) => { if (at === epoch) got(r, sent); }, (e) => { if (at === epoch) failed(e); });
  }
  function failed(e: unknown) {
    if (e instanceof ApiErr && (e.code === 'forbidden' || e.code === 'not_found')) { sure = null; note = sw('roll.notYours'); void loadMe(true); return; }
    offline = true; plan(); // a blip of the network: said (the code can't renew meanwhile), tried again
  }
  async function begin(fresh = false) {
    busy = 'start'; note = '';
    const at = ++epoch, sent = Date.now();
    try {
      const r = await (session && !fresh ? roll(session) : rollStart({ org: b?.org ?? org, event: b?.event ?? event, title: sw('roll.name', { date: dayMonth(nowTs()) }) }));
      if (at !== epoch) return;
      if (fresh) { tab = 'came'; linking = null; haptic.ok(); }
      got(r, sent); void loadMe(true); // the capsule
    } catch (e) {
      haptic.error();
      note = e instanceof ApiErr && e.code === 'forbidden' ? sw('roll.notYours') : e instanceof ApiErr && e.code === 'rate_limited' ? sw('scr.tooMany') : t(unreachable(e) ? 'common.offline' : 'common.error');
    } finally { busy = ''; }
  }
  // back on top, or the phone unlocked: a fresh code at once (its lease may have run out meanwhile)
  $effect(() => { if (!covered) untrack(() => { if (b) read(); }); else clearTimeout(timer); });
  $effect(() => { if (live && !covered) return keepAwake(); });
  onMount(() => {
    void begin();
    const seen = () => { if (!document.hidden && b) read(); };
    document.addEventListener('visibilitychange', seen);
    return () => { gone = true; clearTimeout(timer); clearTimeout(dead); document.removeEventListener('visibilitychange', seen); };
  });

  /** an action: what it will look like at once, then the server's board; refused: that tap alone goes, and said why */
  const writing = $derived(ops.length);
  const asked = $derived(ops.map((o) => o.key)); // the rows on their way: their check is grey until the server's yes
  async function act(put: (x: RollBoard) => RollBoard, send: () => Promise<RollBoard>, why?: (e: unknown) => string | undefined, key = ''): Promise<boolean> {
    const op = { key, put }, sent = Date.now(), at = ++epoch;
    clearTimeout(timer); ops = [...ops, op];
    try {
      const r = await send();
      if (at === epoch++) got(r, sent);
      else if (sure && !gone) { // crossed with another: this tap alone goes on the board, its row as the server has it; the last one in reads it all
        const mine = r.rows.find((x) => x.key === key);
        sure = put(sure);
        if (mine) sure = { ...sure, rows: patch(sure, key, mine) };
        if (ops.length === 1) read();
      }
      return true;
    }
    catch (e) { haptic.error(); say(why?.(e) ?? t('common.error'), 'warning_3d'); plan(); return false; }
    finally { ops = ops.filter((o) => o !== op); }
  }
  // the server's no to a row (roll.refuse): in already, a receipt nobody looked at, no seat, the door not open yet
  const refused = (e: unknown) => { switch (e instanceof ApiErr ? e.message : '') {
    case 'already': return sw('scr.already');
    case 'taken': return sw('roll.taken');
    case 'flagged': return sw('scr.flagged');
    case 'no_seat': return t('scan.cancelled');
    case 'not_open': return t('scan.notOpen');
    case 'over': return t('scan.closed');
  } };
  const patch = (x: RollBoard, key: string, to: Partial<RollRow>): RollRow[] => x.rows.map((r) => (r.key === key ? { ...r, ...to } : r));

  async function hand(r: RollRow, on: boolean) {
    haptic.tap();
    const id = b!.session, at = nowTs();
    // at: the mark this Undo is of; taken back and made again by another helper since, it stays
    const save = act((x) => ({ ...x, rows: patch(x, r.key, { how: on ? 'hand' : null, at: on ? at : null }) }), () => roll(id, 'hand', on ? { row: r.key, on } : { row: r.key, on, at: r.at }), refused, r.key);
    if (await save && on) {
      const mine = b?.rows.find((x) => x.key === r.key) ?? r;
      haptic.ok(); say(sw('roll.handed', { name: r.name }), 'sparkles_3d', () => void undoRow(mine, 'hand'));
    }
  }
  function link(o: RollOther, r: RollRow) {
    haptic.tap(); linking = null; tab = 'came';
    const id = b!.session;
    void act((x) => ({ ...x, rows: patch(x, r.key, { how: 'scan', at: o.at, user: o.user }), other: x.other.filter((y) => y.user !== o.user) }),
      () => roll(id, 'link', { user: o.user, row: r.key }), refused, r.key).then((ok) => { if (ok) haptic.ok(); });
  }
  function unlink(r: RollRow) {
    haptic.tap();
    const id = b!.session, user = r.user!, at = r.at ?? nowTs();
    return act((x) => ({ ...x, rows: patch(x, r.key, { how: null, at: null, user: null }), other: [{ user, name: r.name, note: null, at, student: true }, ...x.other.filter((y) => y.user !== user)] }),
      () => roll(id, 'link', { user, row: null, was: r.key }), refused);
  }
  let undoing = $state<string | null>(null);
  async function undoRow(r: RollRow, how: RollRow['how']) {
    if (!how || writing || busy || !b?.rows.some((x) => x.key === r.key && x.how === how && x.user === r.user)) return;
    undoing = r.key;
    try { if (how === 'hand') await hand(r, false); else await unlink(r); }
    finally { undoing = null; }
  }
  function tapped(r: RollRow | RollOther) {
    if (undoing !== null) return;
    if ('key' in r) { if (linking) link(linking, r); else void hand(r, true); }
    else if (absent.length) { haptic.tap(); linking = r; tab = 'absent'; find = ''; }
  }

  // ---- the list: pasted, or a file read here into the same lines
  async function picked() {
    const f = input?.files?.[0];
    if (input) input.value = '';
    if (!f) return;
    try { text = (await readSheet(f)).map((r) => r.join('; ')).join('\n'); haptic.ok(); }
    catch (e) { haptic.error(); say(t(e instanceof SheetError && e.message === 'big' ? 'gl.err.big' : e instanceof SheetError && e.message === 'xls' ? 'gl.err.xls' : 'gl.err.read'), 'warning_3d'); }
  }
  async function addList() {
    if (busy || undoing !== null || !b) return;
    busy = 'list'; clearTimeout(timer);
    const sent = Date.now(), at = ++epoch;
    try { const r = await roll(b.session, 'list', { text }), alone = at === epoch++; if (alone) got(r, sent); else read(); text = ''; editing = false; tab = 'absent'; haptic.ok(); }
    catch (e) {
      haptic.error(); plan();
      const m = e instanceof ApiErr ? e.message : '';
      say(m === 'too_many' || m === 'too_big' ? sw('roll.listMany') : m === 'no_rows' ? sw('roll.listEmpty') : t('common.error'), 'warning_3d');
    } finally { busy = ''; }
  }
  async function clearList() {
    if (!b || !(await sheets.ask({ title: sw('roll.clear') + '?', text: sw('roll.clearText'), ok: sw('roll.clear'), cancel: t('common.cancel'), danger: true })) || undoing !== null) return;
    const id = b.session;
    linking = null;
    void act((x) => ({ ...x, rows: [], other: [...x.rows.filter((r) => r.how === 'scan' && r.user).map((r) => ({ user: r.user!, name: r.name, note: null, at: r.at!, student: true })), ...x.other] }), () => roll(id, 'list', undefined, 'DELETE'));
  }
  async function csv() {
    if (busy || !b) return;
    busy = 'csv'; haptic.tap();
    try { await roll(b.session, 'csv'); haptic.ok(); say(t('att.sent'), 'party_popper_3d'); }
    catch (e) { haptic.error(); say(e instanceof ApiErr && e.message === 'no_dm' ? t('att.noDm') : t('common.error'), 'warning_3d'); }
    finally { busy = ''; }
  }
  async function finish() {
    if (busy || !b || !(await sheets.ask({ title: sw('roll.finishAsk'), text: sw('roll.finishText'), ok: sw('roll.finish'), cancel: t('common.cancel'), danger: true }))) return;
    busy = 'finish'; clearTimeout(timer);
    const sent = Date.now(), at = ++epoch;
    try {
      const r = await roll(b.session, 'finish'), alone = at === epoch++;
      if (alone) got(r, sent); else { if (sure) sure = { ...sure, ended: r.ended, param: null }; read(); } // crossed with a tap: over, but its rows may lack that tap
      haptic.ok(); linking = null;
      if (me.me?.checkin?.session === r.session) me.me.checkin = null; // the capsule lets go at once
      void loadMe(true);
    } catch { haptic.error(); say(t('common.error'), 'warning_3d'); plan(); }
    finally { busy = ''; }
  }
  const full = () => { haptic.tap(); sheets.sessionQr(b!.session); };

  // ---- a badge read by this phone (way 'scan'): our camera, Telegram's popup when it is refused; the server checks it all
  const BADGE = /\bu_\d+_[A-Z2-7]{10}\b/;
  // (the iPhone app's own scanner from the start: a web view's camera asks again and again)
  let cam = $state<'off' | 'on' | 'failed'>('mediaDevices' in navigator && !native.has('scan') ? 'off' : 'failed'), reading = $state(false);
  function badge(text: string): boolean {
    if (reading || !b || !BADGE.test(text)) return false;
    reading = true;
    call<{ person: string; done: boolean }>('POST', `/screens/${b.session}/badge`, { qr: text }).then((r) => {
      if (!r.done) { haptic.error(); say(t('ci.hNo'), 'warning_3d'); return; }
      haptic.ok(); say(sw('scr.marked', { name: r.person }), 'sparkles_3d'); read();
    }, (e) => { haptic.error(); say(sw(e instanceof ApiErr ? (e.message === 'already' ? 'scr.already' : e.message === 'flagged' ? 'scr.flagged' : e.code === 'closed' ? 'scr.closed' : e.code === 'not_found' ? 'scan.notFound' : 'common.error') : 'common.error'), 'warning_3d'); })
      .finally(() => (reading = false));
    return true;
  }
  const popup = () => { haptic.tap(); if (!scanQr(sw('scr.byHandAim'), badge)) say(t('give.phone'), 'pleading_face_3d'); };
  $effect(() => { if (way === 'scan') return closeScanner; });
  const tabs = $derived([{ value: 'came' as Tab, label: `${sw('roll.came')} ${came.length}` }, { value: 'absent' as Tab, label: `${sw('roll.absent')} ${absent.length}` },
    { value: 'other' as Tab, label: `${sw('roll.other')} ${b?.other.length ?? 0}` }]);
</script>

{#snippet page()}
  <div class="pg" class:embed>
    {#if note}
      <div class="hero"><p class="lead">{note}</p>
        {#if note !== sw('roll.notYours')}<Button kind="secondary" size="m" loading={busy === 'start'} onclick={() => begin()}>{t('common.retry')}</Button>{/if}</div>
    {:else}
      <section class="stage">
        <header class="head">
          <h2 class="ttl clamp-2">{b?.title ?? ' '}</h2>
          {#if b}<Tag tone={live ? 'success' : 'neutral'}>{live ? sw('roll.live') : `${sw('roll.ended')} · ${dayMonth(b.ended ?? b.started ?? nowTs())}`}</Tag>{/if}
        </header>
        {#if way === 'scan' && live}
          {#if cam !== 'failed'}
            <div class="cam">
              <QrCam bind:live={cam} paused={reading || covered} onscan={(v) => void badge(v)} />
              {#if cam === 'off'}<span class="wait"><ScanLine size={36} /></span>{/if}
              <span class="aim"></span>
            </div>
          {:else}<Button kind="primary" size="l" full onclick={popup}>{#snippet icon()}<ScanLine size={20} />{/snippet}{t('scan.open')}</Button>{/if}
          <p class="hint">{sw('scr.byHandAim')}</p>
        {:else if !b || live}
          <button class="plate" class:wait={!b?.param} onclick={full} disabled={!b?.param} aria-label={sw('roll.big')}>
            {#if b?.param}<Qr text={telegramAppLink(b.param)} tone={QR_TONE}><span class="appmark"><KbtuMark /></span></Qr>{/if}
          </button>
          <p class="hint">{b?.shut ? t(b.shut === 'over' ? 'scan.closed' : 'scan.notOpen') : sw('roll.hint')}</p>
        {/if}
        <div class="score" aria-live="polite">
          {#key n}<span class="n">{n}</span>{/key}
          <span class="of">{listed ? sw('roll.of', { m: b!.rows.length }) : sw('roll.scanned')}</span>
        </div>
        {#if listed}<i class="bar" aria-hidden="true"><b style:transform="scaleX({came.length / b!.rows.length})"></b></i>{/if}
        {#if last && live}<p class="last"><CircleCheck size={15} strokeWidth={2.4} />{last.name} · {time(last.at)}</p>{/if}
      </section>

      {#if offline}<Notice tone="warning" icon={WifiOff} text={sw('roll.offline')} />{/if}

      {#if b}
        {#if listed}<Segmented items={tabs} bind:value={tab} label={sw('roll.title')} onchange={() => { find = ''; if (tab !== 'absent') linking = null; }} />{/if}
        {#if linking}<Notice tone="accent" icon={UserSearch} title={sw('roll.who', { name: linking.name })} text={sw('roll.whoText')} action={{ label: t('common.cancel'), onclick: () => { linking = null; tab = 'other'; } }} />{/if}
        {#if total > 12}<SearchField bind:value={find} placeholder={t('web.search')} />{/if}
        {#if shown.length}
          <div class="people"><Group>
            {#each shown as r ('key' in r ? r.key : `u${r.user}`)}
              {@const row = 'key' in r ? r : null}
              <Row dense title={r.name} subtitle={(row ? r.note : r.note ?? (!(r as RollOther).student ? sw('roll.guest') : null)) ?? undefined}
                value={row && !row.how ? undefined : row?.how === 'hand' ? sw('roll.byHand') : r.at ? time(r.at) : undefined}
                trailing={row?.how && row.how !== 'door' ? undo : undefined} disabled={undoing !== null} onclick={row && !row.how || !row && absent.length ? () => tapped(r) : undefined}>
                {#snippet lead()}<span class="st" class:ok={!!row?.how && !asked.includes(row.key)}>{#if row?.how}<CircleCheck size={22} />{:else if row}<Circle size={22} />{:else}<CircleDashed size={22} />{/if}</span>{/snippet}
              </Row>
              {#snippet undo()}
                {#if row}<IconButton kind="plain" size="s" disabled={writing > 0}
                  icon={row.how === 'hand' ? Undo2 : Unlink} label={sw(row.how === 'hand' ? 'roll.unhand' : 'roll.unlink')}
                  onclick={() => undoRow(row, row.how)} />{/if}
              {/snippet}
            {/each}
          </Group></div>
        {:else}
          <p class="none">{find ? t('clubs.nothing') : !listed ? sw('roll.noneYet') : tab === 'came' ? sw('roll.noneYet') : tab === 'absent' ? sw('roll.allCame') : sw('roll.noOther')}</p>
        {/if}

        <Group footnote={editing ? sw('roll.listNote') : listed ? undefined : sw('roll.needList')}>
          <Row icon={ListPlus} title={sw('roll.list')} value={listed ? String(b.rows.length) : undefined} accessory="disclosure" open={editing} onclick={() => { haptic.tap(); editing = !editing; }} />
        </Group>
        {#if editing}
          <div class="edit">
            <Field label={sw('roll.list')} bind:value={text} placeholder={sw('roll.listPh')} multiline rows={4} maxlength={200000} />
            <div class="two">
              <Button kind="primary" size="m" loading={busy === 'list'} disabled={!text.trim()} onclick={addList}>{sw('roll.add')}</Button>
              <Button kind="secondary" size="m" onclick={() => input?.click()}>{sw('roll.file')}</Button>
            </div>
            <input bind:this={input} type="file" hidden onchange={picked} accept=".xlsx,.csv,.txt,text/csv,text/plain,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" />
            {#if listed}<Group><Row tone="destructive" title={sw('roll.clear')} onclick={clearList} /></Group>{/if}
          </div>
        {/if}

        <Group><Row icon={Send} title={sw('roll.csv')} disabled={busy === 'csv'} onclick={csv} /></Group>
        {#if live}<Group><Row tone="destructive" icon={Square} title={sw('roll.finish')} disabled={busy === 'finish'} onclick={finish} /></Group>
        {:else}<Button kind="secondary" size="l" full loading={busy === 'start'} onclick={() => begin(true)}>{sw('roll.again')}</Button>{/if}
      {/if}
    {/if}
  </div>
{/snippet}
{#if embed}{@render page()}{:else}<Pane {overlay} title={sw('roll.title')} icon={ScanQrCode}>{@render page()}</Pane>{/if}

<style>
  .pg { display: flex; flex-direction: column; gap: var(--gap-group); padding-bottom: calc(var(--s-6) + env(safe-area-inset-bottom)); }
  .hero { display: flex; flex-direction: column; align-items: center; gap: var(--s-4); text-align: center; padding: 14vh var(--s-2) var(--s-4); }
  .lead { margin: 0; max-width: 30ch; color: var(--text-2); font: var(--type-row); }
  /* the stage: one card, the code its only bright thing; the count right under it, where the eye already is */
  .stage { display: flex; flex-direction: column; align-items: center; gap: var(--s-3); padding: var(--card-pad); border-radius: var(--r-group); background: var(--surface); }
  .head { align-self: stretch; display: flex; align-items: flex-start; justify-content: space-between; gap: var(--s-3); min-height: 28px; }
  .ttl { margin: 0; min-width: 0; overflow-wrap: anywhere; font: var(--type-heading); letter-spacing: var(--track-heading); }
  .plate { position: relative; display: block; width: min(100%, 264px); aspect-ratio: 1; padding: var(--s-3); border: 0; border-radius: var(--r-m); background: white; color: black;
    box-shadow: 0 0 0 0.5px var(--line); transition: transform 0.2s cubic-bezier(.2, .9, .25, 1.1); }
  .plate:active { transform: scale(0.98); }
  .plate.wait { background: var(--fill); box-shadow: none; animation: breathe 1.4s ease-in-out infinite alternate; }
  .embed { padding-bottom: 0; }
  /* the badge camera: the code's own square, so the board under it stays where it was */
  .cam { position: relative; width: min(100%, 264px); aspect-ratio: 1; border-radius: var(--r-m); overflow: hidden; background: black; }
  .cam .wait { position: absolute; inset: 0; display: grid; place-items: center; color: white; opacity: 0.5; }
  .aim { position: absolute; inset: 16%; border: 2px solid white; border-radius: var(--r-l); opacity: 0.75; pointer-events: none; }
  .hint { margin: 0; max-width: 32ch; text-align: center; color: var(--text-3); font: var(--type-sub); }
  .score { display: flex; align-items: baseline; gap: var(--s-2); margin-top: var(--s-1); }
  .n { display: inline-block; font: 800 var(--fs-title)/1 var(--font-display); letter-spacing: -0.03em; font-variant-numeric: tabular-nums; animation: pop 0.36s cubic-bezier(.2, .9, .25, 1.2); }
  .of { color: var(--text-3); font: var(--type-row); }
  .bar { align-self: stretch; height: 4px; border-radius: var(--r-full); background: var(--fill); overflow: hidden; }
  .bar b { display: block; height: 100%; border-radius: var(--r-full); background: var(--success); transform-origin: left; transition: transform 0.5s cubic-bezier(.32, .72, 0, 1); }
  .last { display: flex; align-items: center; gap: var(--s-1); margin: 0; color: var(--success-text, var(--success)); font: var(--type-label); line-height: 1.3; }
  .st { display: grid; place-items: center; width: 24px; height: 24px; color: var(--text-3); }
  .st.ok { color: var(--success-text, var(--success)); }
  .none { margin: 0; padding: var(--s-4) var(--s-2); text-align: center; color: var(--text-3); font: var(--type-body); }
  .edit { display: flex; flex-direction: column; gap: var(--s-3); margin-top: calc(var(--s-3) - var(--gap-group)); }
  .two { display: grid; grid-template-columns: 1fr auto; gap: var(--s-2); }
  @keyframes pop { from { transform: scale(0.86); opacity: 0.4; } }
  @keyframes breathe { from { opacity: 0.55; } to { opacity: 1; } }
  @media (prefers-reduced-motion: reduce) { .n, .plate.wait { animation: none; } .bar b, .plate { transition: none; } }
</style>
