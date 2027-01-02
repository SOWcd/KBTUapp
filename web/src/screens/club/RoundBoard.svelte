<script lang="ts">
  import { fold } from '../../ui/fold';
  // The casting team's board for the live round: applications by stage (new, maybe, next, taken, no),
  // a department filter, "review one by one" (the next new one after each verdict). An application opens in place:
  // the profile, the picks in order, the answers, what only the app knows (the club's events they came to, friends in
  // the club, an earlier try, in the app since), the team's votes with who; my verdict with stars and a note; the
  // decision: into a department, or no. The results go out in parts while the round goes on (each one told once; the
  // button counts the new ones); "Finish" ends it once the intake is closed; "Share" passes the round on as our bot's card.
  import Star from '@lucide/svelte/icons/star';
  import Share from '@lucide/svelte/icons/share';
  import Pencil from '@lucide/svelte/icons/pencil';
  import TelegramMark from '../../ui/TelegramMark.svelte';
  import { api, ApiErr, type AppStage, type Id, type Round, type RoundApp, type RoundSlot } from '../../lib/api';
  import X from '@lucide/svelte/icons/x';
  import Check from '@lucide/svelte/icons/check';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Field from '../../ui/Field.svelte';
  import DateField from '../../ui/DateField.svelte';
  import Chip from '../../ui/Chip.svelte';
  import Tag from '../../ui/Tag.svelte';
  import Notice from '../../ui/Notice.svelte';
  import Segmented from '../../ui/Segmented.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';
  import CalendarClock from '@lucide/svelte/icons/calendar-clock';
  import { dateInput, nowTs } from '../../lib/time';
  import { placeOf } from '../../lib/i18n/index.svelte';
  import { cw, cwn } from '../../lib/i18n/club';
  import { sw } from '../../lib/i18n/staff';
  import { close, say, type Overlay } from '../../lib/state/ui.svelte';
  import { phrase } from '../../lib/state/data.svelte';
  import { studioChanged } from '../../lib/state/data.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t } from '../../lib/i18n/index.svelte';
  import { dayMonth, time, slotTime } from '../../lib/time';
  import { haptic, openLink, shareCard } from '../../lib/tg';
  import { burst } from '../../ui/burst';
  import Sheet from '../../ui/Sheet.svelte';
  import Kanban from '@lucide/svelte/icons/kanban';
  import Button from '../../ui/Button.svelte';
  import Avatar from '../../ui/Avatar.svelte';
  import { schoolShort } from '../../lib/short';
  import { noteLine } from '../../lib/marks';

  let { overlay, org }: { overlay: Overlay; org: Id } = $props();

  let r = $state<Round | null>(null);
  let apps = $state<RoundApp[]>([]);
  let status = $state<'loading' | 'ready' | 'error'>('loading'); // the first read: placeholders, then Retry if it failed
  async function load() {
    status = 'loading';
    try {
      const x = await api.round(org);
      apps = x ? await api.roundApps(x.id) : [];
      r = x; status = 'ready';
    } catch { status = 'error'; if (r) say(t('common.error'), 'warning_3d'); }
  }
  $effect(() => { void load(); });

  const STAGES: AppStage[] = ['new', 'maybe', 'next', 'yes', 'no'];
  let stage = $state<AppStage>('new');
  let dep = $state<Id | null>(null);
  const shown = $derived(apps.filter((a) => a.stage === stage && (dep == null || a.departments.includes(dep))));
  const count = (s: AppStage) => apps.filter((a) => a.stage === s && (dep == null || a.departments.includes(dep))).length;
  const depName = (id: Id | null) => r?.departments.find((d) => d.tagId === id)?.name ?? '';
  const depColor = (id: Id) => r?.departments.find((d) => d.tagId === id)?.color ?? 'var(--accent)';
  const qText = (id: string) => r?.questions.find((q) => String(q.id) === id)?.text ?? '';
  const starsOf = (a: RoundApp) => { const s = a.votes.filter((x) => x.stars).map((x) => x.stars!); return s.length ? s.reduce((p, c) => p + c, 0) / s.length : null; };

  // one application open in place; review mode walks the new ones
  let cur = $state<RoundApp | null>(null);
  let walking = $state(false);
  let stars = $state<number | null>(null), note = $state('');
  function openApp(a: RoundApp) {
    cur = a;
    const mine = a.votes.find((x) => x.mine);
    stars = mine?.stars ?? null; note = mine?.note ?? '';
  }
  function review() {
    const next = apps.find((a) => a.stage === 'new' && (dep == null || a.departments.includes(dep)));
    if (!next) { say(cw('cast.allSeen'), 'partying_face_3d'); walking = false; cur = null; return; }
    walking = true; openApp(next);
  }
  // one verdict at a time: a second tap must not land on the next applicant review mode opens
  let busy = $state(false);
  async function vote(verdict: 'no' | 'maybe' | 'next') {
    if (!cur || busy) return;
    const a = cur;
    busy = true;
    try {
      const res = await api.voteApp(a.id, { verdict, stars, note });
      a.stage = res.stage;
      const mine = a.votes.find((x) => x.mine);
      if (mine) Object.assign(mine, { verdict, stars, note }); else a.votes.push({ by: cw('cast.me'), mine: true, verdict, stars, note });
      // invited meanwhile, the interview ahead: the vote is kept but moves nobody; the card stays, its Decision can
      if (res.stage === 'next' && verdict !== 'next') { a.invited = true; haptic.warn(); return; }
      haptic.select();
      if (walking) review(); else cur = null;
    } catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
    finally { busy = false; }
  }
  async function decide(s: AppStage, tagId: Id | null = null) {
    if (!cur || busy) return;
    const a = cur;
    busy = true;
    try {
      const res = await api.decideApp(a.id, { stage: s, tagId });
      a.stage = res.stage; a.takenTag = res.takenTag;
      haptic.ok();
      if (walking) review(); else cur = null; // review mode goes on to the next new one, as a vote does
    } catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
    finally { busy = false; }
  }

  async function closeIntake() {
    if (!r || !(await sheets.ask({ title: cw('cast.closeAsk'), text: cw('cast.closeText'), ok: cw('cast.closeGo'), cancel: t('common.cancel') }))) return;
    try { r = await api.updateRound(r.id, { close: true }); haptic.ok(); studioChanged(); } catch { say(t('common.error'), 'warning_3d'); }
  }
  // the decided ones not told yet: what "Send the results · n" sends; the undecided wait for a later send
  const fresh = $derived(apps.filter((a) => !a.sent && (a.stage === 'yes' || a.stage === 'no')));
  const waiting = $derived(apps.filter((a) => !a.sent && a.stage !== 'yes' && a.stage !== 'no').length);
  async function sendResults() {
    if (!r || !fresh.length) return;
    const yes = fresh.filter((a) => a.stage === 'yes').length, no = fresh.length - yes;
    const text = cw('cast.sendText', { yes, no }) + (waiting ? ' ' + cw('cast.sendLater', { n: waiting }) : '');
    if (!(await sheets.ask({ title: cw('cast.sendAsk'), text, ok: cw('cast.sendGo'), cancel: t('common.cancel') }))) return;
    const going = [...fresh];
    for (const a of going) a.sent = true;  // optimistic: the count goes to zero at once
    haptic.ok(); burst(); say(cw('cast.sentDone', { n: yes }), 'party_popper_3d');
    try { await api.sendRound(r.id, false); studioChanged(); }
    catch { for (const a of going) a.sent = false; haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
  async function finish() {
    if (!r || busy) return;
    busy = true;
    // whoever applied since the board opened: finishing declines them too, so the question must count them
    try { apps = await api.roundApps(r.id); } catch { haptic.error(); say(t('common.error'), 'warning_3d'); return; } finally { busy = false; }
    const yes = fresh.filter((a) => a.stage === 'yes').length, no = fresh.length - yes;
    const text = fresh.length ? cw('cast.finishUnsent', { yes, no: no + waiting }) : waiting ? cw('cast.finishText', { n: waiting }) : cw('cast.finishNone');
    if (!(await sheets.ask({ title: cw('cast.finishAsk'), text, ok: cw('cast.finishGo'), cancel: t('common.cancel'), danger: waiting > 0 }))) return;
    try {
      await api.sendRound(r.id, true);
      haptic.ok(); say(cw('cast.finished'), 'party_popper_3d');
      studioChanged(); close(overlay.id);
    } catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
  // the stages row scrolls at 375/320: a fade on the side with more
  let fade = $state({ l: false, r: false });
  const edges = (el: HTMLElement) => { fade = { l: el.scrollLeft > 2, r: el.scrollLeft + el.clientWidth < el.scrollWidth - 2 }; };
  function stagesRow(el: HTMLElement) { edges(el); const ro = new ResizeObserver(() => edges(el)); ro.observe(el); return () => ro.disconnect(); }

  // interviews: the slots by day with who booked them, adding a day's slots, inviting the shortlisted, who came
  let view = $state<'apps' | 'iv'>('apps');
  let slots = $state<RoundSlot[]>([]);
  let slotsState = $state<'loading' | 'ready' | 'error'>('loading');
  const loadSlots = () => { if (r) api.roundSlots(r.id).then((x) => { slots = x; slotsState = 'ready'; }).catch(() => { if (slotsState !== 'ready') slotsState = 'error'; }); };
  $effect(() => { if (view === 'iv' && r) loadSlots(); });
  const ivDays = $derived.by(() => {
    const by = new Map<string, RoundSlot[]>();
    for (const s of slots) { const k = dayMonth(s.startsAt); by.set(k, [...(by.get(k) ?? []), s]); }
    return [...by.entries()];
  });
  const toInvite = $derived(apps.filter((a) => a.stage === 'next' && !a.invited).length);
  let adding = $state(false);
  let addingBusy = $state(false);
  let nf = $state({ date: dateInput(nowTs() + 2 * 86400), from: '15:00', to: '18:00', minutes: 20, capacity: 1, place: '' });
  async function addDay() {
    if (!r || addingBusy) return;
    addingBusy = true;
    // 0 minutes: an open window, one slot for the whole from..to and everyone at once
    const mins = (hm: string) => +hm.slice(0, 2) * 60 + +hm.slice(3, 5);
    const body = nf.minutes ? nf : { ...nf, minutes: mins(nf.to) - mins(nf.from), capacity: 500 };
    try { slots = await api.addSlots(r.id, body); adding = false; haptic.ok(); say(phrase('say.slotsAdded'), 'spiral_calendar_3d'); }
    catch { haptic.error(); say(cw('cast.ivBad'), 'pleading_face_3d'); }
    finally { addingBusy = false; }
  }
  async function dropSlot(s: RoundSlot) {
    try { slots = await api.dropSlot(s.id); haptic.soft(); } catch { say(cw('cast.ivBooked2'), 'pleading_face_3d'); }
  }
  // the venue moved: an upcoming slot's place, edited in place; the server tells the shortlisted it concerns once.
  // One save at a time: a rollback never restores another save's draft, an older answer never lands over a newer one
  let placing = $state<Id | null>(null), placeDraft = $state(''), saving = $state(false);
  const ahead = (s: RoundSlot) => s.startsAt + s.minutes * 60 > nowTs();
  function editPlace(s: RoundSlot) {
    if (saving) return;
    if (placing === s.id) { placing = null; return; }
    placing = s.id; placeDraft = s.place;
  }
  async function savePlace(s: RoundSlot) {
    const place = placeDraft.trim().replace(/\s+/g, ' '), was = s.place;
    if (saving) return;
    placing = null;
    if (!place || place === was) return;
    s.place = place; // optimistic: the row shows it at once
    saving = true;
    try {
      const res = await api.slotPlace(s.id, place);
      slots = res.slots; haptic.ok();
      say(cw(res.notice === 'sent' ? 'cast.placeSent' : res.notice === 'limit' ? 'cast.placeLimit' : 'cast.placeSaved'), 'spiral_calendar_3d');
    } catch (x) {
      s.place = was; haptic.error();
      const code = x instanceof ApiErr ? x.code : '';
      say(cw(code === 'bad_input' ? 'cast.placeBad' : code === 'rate_limited' ? 'cast.placeMany' : 'common.error'), 'pleading_face_3d');
    } finally { saving = false; }
  }
  // at the venue: everyone shortlisted without a result hears "come over" to this window from the bot, once each.
  // Optimistic: the button says how many at once and goes dim; a failure puts it back
  async function callSlot(s: RoundSlot) {
    const c = s.call;
    if (!c?.left || c.opensAt || !(await sheets.ask({ title: cw('cast.callAsk'), text: cw('cast.callText', { n: c.left }), ok: cw('cast.call'), cancel: t('common.cancel') }))) return;
    s.call = { ...c, waiting: c.waiting + c.left, tried: c.tried + c.left, left: 0 };
    try {
      const res = await api.callSlot(s.id);
      slots = res.slots; haptic.ok(); say(cw('cast.callQueued', { n: res.queued }), 'party_popper_3d');
      setTimeout(loadSlots, 8000); // "Called" counts what Telegram took: the bot sends within seconds
    } catch { s.call = c; haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
  async function inviteAll() {
    if (!r) return;
    try {
      const res = await api.inviteRound(r.id);
      for (const a of apps) if (a.stage === 'next') a.invited = true;
      loadSlots(); // the windows' "call" counts take the newly invited
      haptic.ok(); say(cw('cast.ivInvited', { n: res.invited }), 'party_popper_3d');
    } catch (x) { haptic.error(); say(x instanceof ApiErr && x.message === 'no_slots' ? cw('cast.ivNoSlots') : t('common.error'), 'warning_3d'); }
  }
  async function showed(appId: Id, came: boolean | null) {
    try {
      await api.markShowed(appId, came);
      for (const s of slots) for (const p of s.people ?? []) if (p.appId === appId) p.showed = came;
      const a = apps.find((x) => x.id === appId); if (a) a.showed = came;
      haptic.select(); loadSlots(); // who came is no longer called
    } catch { say(t('common.error'), 'warning_3d'); }
  }

  function share() {
    haptic.tap();
    shareCard({ kind: 'rc', id: String(org) })
      .then((sent) => { if (sent) say(cw('cast.shared'), 'party_popper_3d'); })
      .catch(() => { haptic.error(); say(t('common.error'), 'warning_3d'); });
  }
</script>

<!-- one Back (AGENTS.md): Telegram's Back leaves an application for the list, then closes the board -->
<Sheet {overlay} icon={Kanban} full title={cw('cast.board')} heading={r?.title ?? cw('cast.board')} hold={() => cur != null} onhold={() => { cur = null; walking = false; }}>
  <div class="stack">
  {#if !r}
    {#if status === 'error'}<EmptyState onretry={load} />{:else if status === 'loading'}<Skeleton n={4} />{/if}
  {:else if cur}
    {@const a = cur}
    <div class="who">
      <Avatar person={a.person} size={56} />
      <span class="tx"><b>{a.fullName}</b>
        <i>{[a.course ? t('person.course', { n: a.course }) : '', schoolShort(a.school)].filter(Boolean).join(' · ')}</i>
        <i>{[a.email, a.username ? '@' + a.username : ''].filter(Boolean).join(' · ')}</i></span>
    </div>
    {#if a.username}<span class="lone"><Button kind="tinted" size="s" onclick={() => openLink('https://t.me/' + a.username)}>{#snippet icon()}<TelegramMark size={16} />{/snippet}{cw('cast.write')}</Button></span>{/if}

    {#if a.invited}
      <Notice tone="accent" icon={CalendarClock} text={a.slot ? `${dayMonth(a.slot.startsAt)}, ${slotTime(a.slot)} · ${placeOf(a.slot.place)}` : cw('cast.ivNoTime')}>
        {#if a.slot}<div class="wrap">
          <Chip selected={a.showed === true} onclick={() => showed(a.id, a.showed === true ? null : true)}>{cw('cast.ivCame')}</Chip>
          <Chip selected={a.showed === false} onclick={() => showed(a.id, a.showed === false ? null : false)}>{cw('cast.ivMissed')}</Chip>
        </div>{/if}
      </Notice>
    {/if}
    {#if a.sent}<Notice tone="accent" icon={Check} text={cw('cast.told') + ' · ' + (a.stage === 'yes' ? (a.takenTag ? cw('cast.takeInto', { name: depName(a.takenTag) }) : cw('cast.take')) : cw('cast.v.no'))} />{/if}
    <div class="wrap">{#each a.departments as id, i (id)}<Tag><i class="dot" style:--c={depColor(id)}></i>{a.departments.length > 1 ? i + 1 + '. ' : ''}{depName(id)}</Tag>{/each}</div>

    <div class="facts">
      <span>{a.came ? cwn('cast.came', a.came) + (a.lastEvent ? ' · ' + a.lastEvent : '') : cw('cast.cameNone')}</span>
      {#if a.friends}<span>{cwn('cast.friends', a.friends)}</span>{/if}
      {#if a.before}<span>{cw('cast.before')}</span>{/if}
      <span>{cw('cast.since', { when: dayMonth(a.since) })}</span>
      {#each a.notes ?? [] as n (n.org)}<span>{noteLine(n)}</span>{/each}<!-- what their other clubs note (lib/marks.ts) -->
    </div>

    {#each Object.entries(a.answers) as [qid, ans] (qid)}
      <div class="ans"><span class="lbl">{qText(qid)}</span><p class="selectable">{Array.isArray(ans) ? ans.join(', ') : ans}</p></div>
    {/each}

    {#if a.votes.length}
      <Group caption={cw('cast.votes')}>
        {#each a.votes as x, i (i)}
          <Row dense title={x.by} subtitle={[cw(`cast.v.${x.verdict}`), x.stars ? '★'.repeat(x.stars) : '', x.note].filter(Boolean).join(' · ')} />
        {/each}
      </Group>
    {/if}

    {#if !a.sent}
    <h3 class="cap">{cw('cast.myVote')}</h3>
    <!-- engine: a star rating (five taps, the chosen ones filled) -->
    <div class="stars" role="group" aria-label={cw('cast.myVote')}>{#each [1, 2, 3, 4, 5] as n (n)}<button class:on={(stars ?? 0) >= n} aria-pressed={stars === n} onclick={() => (stars = stars === n ? null : n)} aria-label={String(n)}><Star size={24} /></button>{/each}</div>
    <Field label={cw('memo.note')} multiline rows={2} maxlength={500} bind:value={note} placeholder={cw('cast.notePh')} />
    <div class="btns">
      <Button kind="gray" destructive full disabled={busy} onclick={() => vote('no')}>{cw('cast.v.no')}</Button>
      <Button kind="gray" full disabled={busy} onclick={() => vote('maybe')}>{cw('cast.v.maybe')}</Button>
    </div>
    <Button kind="tinted" full disabled={busy} onclick={() => vote('next')}>{cw('cast.v.next')}</Button>

    <h3 class="cap">{cw('cast.decision')}</h3>
    <div class="wrap">
      {#each r.departments as d (d.tagId)}
        <Chip selected={a.stage === 'yes' && a.takenTag === d.tagId} onclick={() => decide('yes', d.tagId)}><i class="dot" style:--c={d.color}></i>{cw('cast.takeInto', { name: d.name })}</Chip>
      {:else}
        <!-- no departments: into the club -->
        <Chip selected={a.stage === 'yes'} onclick={() => decide('yes')}>{cw('cast.take')}</Chip>
      {/each}
      <Chip selected={a.stage === 'no'} onclick={() => decide('no')}>{cw('cast.v.no')}</Chip>
    </div>
    {/if}
  {:else}
    <p class="hint">{r.open ? cw('cast.until', { when: dayMonth(r.closesAt) + ', ' + time(r.closesAt) }) : cw('cast.intakeClosed')} · {cwn('cast.apps', apps.length)}</p>
    {#if apps.length}
      <!-- the funnel: applied, invited, came, taken -->
      <p class="hint">{cw('cast.funnel', { apps: apps.length, invited: apps.filter((a) => a.invited).length, came: apps.filter((a) => a.showed).length, yes: apps.filter((a) => a.stage === 'yes').length })}</p>
    {/if}
    <div class="wrap">
      <Button kind="gray" size="s" onclick={share}>{#snippet icon()}<Share size={16} />{/snippet}{cw('cast.share')}</Button>
      <Button kind="gray" size="s" onclick={() => sheets.roundSetup(org, r, () => void load())}>{#snippet icon()}<Pencil size={16} />{/snippet}{cw('cast.edit')}</Button>
    </div>
    <Segmented items={[{ value: 'apps', label: cw('cast.viewApps') }, { value: 'iv', label: cw('cast.viewIv') }]} bind:value={view} label={cw('cast.board')} />

    {#if view === 'iv'}
      {#if toInvite}<Button kind="primary" size="m" full onclick={inviteAll}>{cw('cast.ivInviteGo', { n: toInvite })}</Button>{/if}
      <span class="lone"><Button kind="plain" size="s" onclick={() => (adding = !adding)}>{adding ? t('common.cancel') : cw('cast.ivAdd')}</Button></span>
      {#if adding}
        <div class="stack" transition:fold>
          <DateField label={sw('ed.date')} bind:value={nf.date} />
          <div class="two">
            <DateField label={sw('ed.start')} type="time" bind:value={nf.from} />
            <DateField label={sw('ed.end')} type="time" bind:value={nf.to} />
          </div>
          <span class="lbl">{cw('cast.ivLen')}</span>
          <Segmented items={[...[15, 20, 30, 45].map((m) => ({ value: m, label: String(m) })), { value: 0, label: cw('cast.ivOpen') }]} bind:value={nf.minutes} label={cw('cast.ivLen')} />
          {#if nf.minutes}
            <span class="lbl">{cw('cast.ivCap')}</span>
            <Segmented items={[1, 3, 5, 10].map((n) => ({ value: n, label: String(n) }))} bind:value={nf.capacity} label={cw('cast.ivCap')} />
          {/if}
          <Field label={cw('memo.where')} bind:value={nf.place} maxlength={120} placeholder={cw('cast.ivPlacePh')} />
          <Button kind="secondary" size="m" full loading={addingBusy} onclick={addDay}>{cw('cast.ivAddGo')}</Button>
        </div>
      {/if}
      {#each ivDays as [day, list] (day)}
        <Group caption={day}>
          {#each list as s (s.id)}
            {@const people = s.people ?? []}
            <Row title={slotTime(s)} subtitle={placeOf(s.place) + (s.capacity > 1 && s.capacity < 500 ? ' · ' + cw('cast.ivLeft', { n: s.left }) : '')} value={people.length ? '' : cw('cast.ivFree')} whole>
              {#snippet trailing()}<span class="ends">
                {#if ahead(s)}<IconButton icon={Pencil} kind="plain" size="s" label={cw('cast.placeEdit')} disabled={saving} onclick={() => editPlace(s)} />{/if}
                {#if !people.length}<IconButton icon={X} kind="plain" size="s" label={cw('memo.drop')} onclick={() => dropSlot(s)} />{/if}
              </span>{/snippet}
            </Row>
            {#if s.call && (s.call.left || s.call.tried)}
              <div class="stack edit">
                <Button kind="secondary" size="m" full disabled={!s.call.left || !!s.call.opensAt} onclick={() => callSlot(s)}>
                  {s.call.opensAt ? cw('cast.callSoon', { time: time(s.call.opensAt) }) : s.call.left ? cw('cast.callGo', { n: s.call.left }) : s.call.waiting ? cw('cast.callSending') : cw('cast.callDone', { n: s.call.told })}</Button>
              </div>
            {/if}
            {#if placing === s.id}
              <div class="stack edit" transition:fold>
                <Field label={cw('memo.where')} bind:value={placeDraft} maxlength={120} />
                <Button kind="secondary" size="m" full disabled={saving} onclick={() => savePlace(s)}>{t('common.save')}</Button>
              </div>
            {/if}
            {#each people as p (p.appId)}
              <Row dense title={p.fullName} value={p.showed === true ? cw('cast.ivCame') : p.showed === false ? cw('cast.ivMissed') : ''} invalid={p.showed === false} accessory="chevron"
                onclick={() => { const a = apps.find((x) => x.id === p.appId); if (a) openApp(a); }}>
                {#snippet lead()}<span class="mark" class:came={p.showed === true}>{#if p.showed === true}<Check size={18} strokeWidth={2.4} />{/if}</span>{/snippet}
              </Row>
            {/each}
          {/each}
        </Group>
      {:else}
        {#if slotsState === 'ready'}<EmptyState inline text={cw('cast.ivEmpty')} />
        {:else if slotsState === 'error'}<EmptyState onretry={loadSlots} />
        {:else}<Skeleton n={2} />{/if}
      {/each}
    {:else}

    {#if r.departments.length > 1}
      <div class="chips">
        <Chip selected={dep == null} onclick={() => (dep = null)}>{cw('cast.allDeps')}</Chip>
        {#each r.departments as d (d.tagId)}
          {@const n = apps.filter((a) => a.stage === 'yes' && a.takenTag === d.tagId).length}
          <Chip selected={dep === d.tagId} icon={d.places && n >= d.places ? Check : undefined} onclick={() => (dep = d.tagId)}><i class="dot" style:--c={d.color}></i>{d.name}{n || d.places ? ` · ${n}${d.places ? '/' + d.places : ''}` : ''}</Chip>
        {/each}
      </div>
    {/if}
    <div class="chips stages" class:fl={fade.l} class:fr={fade.r} {@attach stagesRow} onscroll={(e) => edges(e.currentTarget)}>
      {#each STAGES as s (s)}<Chip selected={stage === s} onclick={(e) => { stage = s; (e.currentTarget as HTMLElement).scrollIntoView({ inline: 'nearest', block: 'nearest', behavior: 'smooth' }); }}>{cw(`cast.s.${s}`)}{count(s) ? ' · ' + count(s) : ''}</Chip>{/each}
    </div>

    {#if stage === 'new' && count('new')}<Button kind="primary" size="m" full onclick={review}>{cw('cast.reviewGo', { n: count('new') })}</Button>{/if}
    {#if shown.length}
      <Group>
        {#each shown as a (a.id)}
          {@const st = starsOf(a)}
          <Row dense title={a.fullName} subtitle={(a.stage === 'yes' && a.takenTag ? '→ ' + depName(a.takenTag) : a.departments.map(depName).join(', ')) + (st ? ' · ★ ' + st.toFixed(1) : '')}
            value={a.votes.length ? String(a.votes.length) : ''} accessory="chevron" onclick={() => openApp(a)}>
            {#snippet lead()}<Avatar person={a.person} size={40} tappable={false} />{/snippet}
          </Row>
        {/each}
      </Group>
    {:else}
      <EmptyState inline text={cw('cast.none')} />
    {/if}
    {/if}
  {/if}
  </div>

  {#snippet footer()}
    {#if r && !cur}
      {#if r.open}<Button kind="plain" full onclick={closeIntake}>{cw('cast.closeGo')}</Button>
      {:else}<Button kind="plain" full onclick={finish}>{cw('cast.finishGo')}</Button>{/if}
      <Button kind="primary" size="l" full disabled={!fresh.length} onclick={sendResults}>{fresh.length ? cw('cast.sendN', { n: fresh.length }) : cw('cast.sendGo')}</Button>
    {/if}
  {/snippet}
</Sheet>

<style>
  .stack { display: flex; flex-direction: column; gap: var(--s-3); }
  .hint { margin: 0 var(--s-4); font: 450 var(--fs-sub)/1.4 var(--font-text); color: var(--text-3); }
  .lone { align-self: flex-start; }
  /* a heading in Group's caption style, over what isn't a list */
  .cap { margin: var(--s-3) var(--s-1) 0; font: 700 var(--fs-t3)/1.2 var(--font-display); letter-spacing: -0.016em; }
  .stack > :global(section) { margin-top: var(--s-3); }
  .lbl { margin: 0 var(--s-4) -6px; font: 450 var(--fs-sub)/1.2 var(--font-text); color: var(--text-3); }
  .wrap { display: flex; flex-wrap: wrap; gap: var(--s-2); padding-block: var(--s-1); }
  .btns { display: flex; gap: var(--s-2); }
  .dot { flex: none; width: 8px; height: 8px; border-radius: 50%; background: var(--c); }
  /* the chips' rows scroll sideways (4 px of block padding keeps their 44 px hit areas) */
  .chips { display: flex; gap: var(--s-2); overflow-x: auto; scrollbar-width: none; padding-block: var(--s-1); max-width: 100%; }
  /* the stages wrap, never scroll: "Accepted" sat past the edge and a Vice couldn't find who she took */
  .chips.stages { flex-wrap: wrap; overflow-x: visible; }
  .stages.fr { mask-image: linear-gradient(90deg, black calc(100% - 28px), transparent); }
  .stages.fl { mask-image: linear-gradient(90deg, transparent, black 28px); }
  .stages.fl.fr { mask-image: linear-gradient(90deg, transparent, black 28px, black calc(100% - 28px), transparent); }
  .mark { width: 24px; display: grid; place-items: center; }
  .mark.came { color: var(--success-text); }
  .who { display: flex; align-items: center; gap: var(--s-3); }
  .tx { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; }
  .tx b { font: 700 var(--fs-t3)/1.2 var(--font-display); letter-spacing: -0.016em; }
  .tx i { font: 450 var(--fs-sub)/1.3 var(--font-text); font-style: normal; color: var(--text-2); }
  .facts { display: flex; flex-wrap: wrap; gap: 6px var(--s-3); font: 450 var(--fs-sub)/1.3 var(--font-text); color: var(--text-2); }
  .ans { display: flex; flex-direction: column; gap: 10px; }
  .ans p { margin: 0 var(--s-1); font: 450 var(--fs-body)/1.45 var(--font-text); white-space: pre-wrap; }
  .stars { display: flex; gap: var(--s-1); }
  .stars button { position: relative; display: grid; place-items: center; width: var(--tap); height: var(--tap); color: var(--text-3); }
  .stars button.on { color: var(--warning); }
  .stars button.on :global(svg) { fill: currentColor; }
  .stars button:active { transform: scale(0.9); }
  .ends { display: flex; }
  .edit { padding: var(--s-2) var(--s-4) var(--s-3); }
  .two { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--s-2); }
  .chips::-webkit-scrollbar { display: none; }
</style>
