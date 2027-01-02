<script lang="ts">
  // Applying to a club's recruitment round: a minute. Under the club's mark the form is all there is: departments in
  // order of wish (tap order = priority; one or none: nothing to pick) and the club's own questions (a department's
  // only once it's picked); what the club knows already (KBTU sign-in, Telegram) is one line over Send. The draft
  // stays on the phone as it's typed (Telegram may close the app mid-answer). Sent, the form gives way to where it
  // stands, its parts folding in place (ui/fold): a track of steps (application, screening, the audition when the club holds one, results), the club's own
  // "what's next", the interview's time. Opened from the club's sheet, the Join page, a shared card or the bot (rc_<club>).
  import { onMount } from 'svelte';
  import { fade } from 'svelte/transition';
  import Check from '@lucide/svelte/icons/check';
  import { api, ApiErr, type Id, type Org, type RoundSlot } from '../../lib/api';
  import { clubDm } from '../../lib/clubdm';
  import { useDraft } from '../../lib/draft';
  import { session } from '../../lib/state/session.svelte';
  import { close, say, type Overlay } from '../../lib/state/ui.svelte';
  import { askDm } from '../../lib/state/going';
  import { data, loadAfisha } from '../../lib/state/data.svelte';
  import { readState } from '../../lib/state/readState.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { placeOf, t } from '../../lib/i18n/index.svelte';
  import { cw } from '../../lib/i18n/club';
  import { dayMonth, time, slotTime, nowTs } from '../../lib/time';
  import { haptic, openLink } from '../../lib/tg';
  import { count } from '../../lib/stats';
  import { burst } from '../../ui/burst';
  import { calm, fold } from '../../ui/fold';
  import Sheet from '../../ui/Sheet.svelte';
  import ClipboardPen from '@lucide/svelte/icons/clipboard-pen';
  import Button from '../../ui/Button.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Answers, { missing } from './Answers.svelte';
  import Chip from '../../ui/Chip.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import OrgLogo from '../../ui/OrgLogo.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';
  import TelegramMark from '../../ui/TelegramMark.svelte';
  import { askMarks } from '../../lib/marks';

  let { overlay, org, source = 'club' }: { overlay: Overlay; org: Id; source?: string } = $props();

  let fetchedOrg = $state<Org | null>(null); // opened from the bot before the list is in
  const club = $derived(data.orgs.find((o) => o.id === org) ?? fetchedOrg);
  const { state: round, load } = readState(() => api.round(org));
  const r = $derived(round.value);
  let picks = $state<Id[]>([]);
  let answers = $state<Record<string, string | string[]>>({});
  let sent = $state(false);
  // a sent application shows where it stands; its form opens again only on "Change"
  let editing = $state(false), saved = $state(''), busy = $state(false), tried = $state(false);
  let leaving = false, asking = false;
  const draft = useDraft<{ picks: Id[]; answers: Record<string, string | string[]> }>(() => r ? `kb-round-${r.id}` : null);

  async function loadRound() {
    await load();
    if (round.status !== 'ready') return;
    const x = r;
    if (!x) return;
    if (x.mine) {
      picks = x.mine.departments.filter((id) => x.departments.some((dept) => dept.tagId === id)).slice(0, x.picks);
      if (x.departments.length === 1) picks = [x.departments[0].tagId];
      answers = { ...x.mine.answers }; sent = true; saved = snap; return;
    }
    const d = draft.read();
    if (Array.isArray(d?.picks) && d.answers && typeof d.answers === 'object') {
      picks = d.picks.filter((id) => x.departments.some((dept) => dept.tagId === id)).slice(0, x.picks); // the club may have lowered it since
      answers = d.answers;
    }
    if (x.departments.length === 1) picks = [x.departments[0].tagId]; // one department: nothing to pick
  }
  onMount(() => {
    void loadRound();
    api.org(org).then((x) => (fetchedOrg = x)).catch(() => {});
  });
  const hasDraft = $derived(!!r && ((r.departments.length > 1 && picks.length > 0) || Object.values(answers).some((a) => Array.isArray(a) ? a.length > 0 : !!a.trim())));
  $effect(() => { if (r && !sent) draft.track(hasDraft ? { picks, answers } : null); });

  function pick(id: Id) {
    haptic.select();
    if (picks.includes(id)) picks = picks.filter((x) => x !== id);
    else if (r && picks.length < r.picks) picks = [...picks, id];
    else if (r && r.picks === 1) picks = [id];
    else say(cw('cast.pickMax', { n: r?.picks ?? 1 }), 'raising_hands_3d_default');
  }
  const shown = $derived((r?.questions ?? []).filter((q) => q.tagId == null || picks.includes(q.tagId)));
  const payload = () => Object.fromEntries(shown.map((q) => [String(q.id), answers[q.id] ?? '']));
  // what the club would get, as the server keeps it (no empty answers, no unpicked department's)
  const snap = $derived(JSON.stringify({ picks, answers: Object.fromEntries(Object.entries(payload())
    .map(([k, a]) => [k, Array.isArray(a) ? a : a.trim()] as const).filter(([, a]) => a.length)) }));
  const ready = $derived((picks.length > 0 || (r?.departments.length ?? 0) <= 1) && !shown.some((q) => missing(q, answers)));

  async function send() {
    tried = true;
    if (!r || !ready) { haptic.error(); return; }
    busy = true;
    const sentAt = draft.stamp();
    const sending = snap; // what's typed while it goes isn't saved yet
    try {
      round.value = await api.applyRound(r.id, { departments: picks, answers: payload(), source });
      if (!sent) count('do.casting');
      draft.discard(sentAt);
      const first = !sent;
      sent = true; editing = false; saved = sending;
      haptic.ok();
      if (first) { burst(); setTimeout(() => void askMarks().then(() => askDm(undefined, false, 'join')), 1300); }
      say(first ? cw('cast.sent') : cw('cast.saved'), 'party_popper_3d');
      void loadAfisha(); // the club's "applied" mark
    } catch (x) {
      haptic.error();
      say(x instanceof ApiErr && x.code === 'closed' ? t('cast.closed') : x instanceof ApiErr && x.message === 'member' ? t('join.already', { club: club?.name ?? '' }) : t('common.error'), 'warning_3d');
    } finally { busy = false; }
  }
  // the interview (invited after screening): the times with room, mine on top; another time any time before it starts
  let slots = $state<RoundSlot[]>([]);
  let picking = $state(false);
  const slotLocked = $derived(r?.mine?.canBook === false || !!r?.mine?.slot && r.mine.slot.startsAt <= nowTs());
  $effect(() => { if (r?.mine?.invited) api.roundSlots(r.id).then((x) => (slots = x)).catch(() => {}); });
  // the times by day, and a day's by place, in time order: which place goes with which time
  const group = (list: RoundSlot[], key: (s: RoundSlot) => string) => {
    const by: Record<string, RoundSlot[]> = {};
    for (const s of list) (by[key(s)] ??= []).push(s);
    return Object.entries(by);
  };
  const byPlace = (list: RoundSlot[]) => group(list, (s) => placeOf(s.place));
  const days = $derived(group(slots, (s) => dayMonth(s.startsAt)));
  async function take(s: RoundSlot | null) {
    if (!r || slotLocked) return;
    try {
      slots = await api.bookSlot(r.id, s?.id ?? null);
      const m = slots.find((x) => x.mine);
      if (r.mine) r.mine.slot = m ? { id: m.id, startsAt: m.startsAt, minutes: m.minutes, place: m.place } : null;
      picking = false; haptic.ok();
      if (m) say(cw('cast.ivBooked', { when: dayMonth(m.startsAt) + ', ' + slotTime(m) }), 'spiral_calendar_3d');
    } catch (x) { haptic.error(); say(x instanceof ApiErr && x.code === 'full' ? cw('cast.ivFull') : t('common.error'), 'warning_3d');
      api.roundSlots(r.id).then((y) => (slots = y)).catch(() => {}); }
  }
  // no time fits: "Message the club" (its President's DM, lib/clubdm), its @username asked at the tap: a block since takes it away
  function nothingFits() {
    api.org(org).then((x) => { if (x.contact) openLink(clubDm(x.contact, x, session.me?.memberships ?? [])); else say(cw('cast.ivWrite'), 'raising_hands_3d_default'); },
      () => say(t('common.error'), 'warning_3d'));
  }

  function cancelEdit() {
    try { const d = JSON.parse(saved); picks = d.picks; answers = { ...d.answers }; } catch { /* never */ }
    editing = false; tried = false;
  }
  const changed = () => !leaving && overlay.byUser === true && (sent ? editing && snap !== saved : hasDraft);
  async function askLeave() {
    if (asking) return;
    asking = true;
    try { if (await sheets.ask({ title: t('ed.leaveAsk'), text: t('ed.leaveText'), ok: t('ed.leaveGo'), cancel: t('common.cancel'), danger: true })) { draft.discard(); leaving = true; close(overlay.id); } }
    finally { asking = false; }
  }

  async function withdraw() {
    if (!r || !(await sheets.ask({ title: t('join.withdrawAsk'), text: cw('cast.withdrawText'), ok: t('join.withdraw'), cancel: t('join.keep'), danger: true }))) return;
    try { await api.withdrawRound(r.id); draft.discard(); haptic.soft(); void loadAfisha(); close(overlay.id); }
    catch { say(t('common.error'), 'warning_3d'); }
  }
</script>

<Sheet {overlay} icon={ClipboardPen} tall title={cw('cast.title')} hold={changed} onhold={askLeave}>
  {#if round.status === 'error'}
    <EmptyState onretry={loadRound} />
  {:else if round.status === 'loading'}
    <Skeleton />
  {:else if !r || (!r.open && !r.mine)}
    <EmptyState icon={ClipboardPen} title={t('cast.closed')} />
  {:else}
    {@const final = r.mine?.stage === 'yes' || r.mine?.stage === 'no'}
    {@const steps = [[cw('cast.stepSent'), sent], [cw('cast.stepReview'), !!r.mine?.invited || final], ...(r.interviews ? [[cw('cast.stepAudition'), final]] : []),
      [r.resultsBy ? cw('cast.stepResultsBy', { when: dayMonth(r.resultsBy) }) : cw('cast.stepResults'), final]] as [string, boolean][]}
    <header class="who">{#if club}<OrgLogo org={club} size={48} />{/if}
      <div><h2 class="t-h2">{r.title}</h2><p class="t-foot">{club?.name} · {cw('cast.until', { when: dayMonth(r.closesAt) + ', ' + time(r.closesAt) })}</p></div></header>
    <div class="body">
    <!-- sent: the steps as one track, done as they pass, and the word on where it stands; the club's own "what's next"
         in the same card (before sending it stands alone) -->
    {#if sent || r.nextText}
      <div class="card" transition:fold>
        {#if sent}<ol class="steps" transition:fold>{#each steps as [label, done] (label)}<li class={{ done }}><i>{#if done}<Check size={13} strokeWidth={3} />{/if}</i>{label}</li>{/each}</ol>{/if}
        {#if r.nextText}<p class="t-body selectable">{r.nextText}</p>{/if}
        {#if r.mine?.stage === 'yes'}<p class="t-callout">{cw('cast.youreIn')}</p>{:else if r.mine?.stage === 'no'}<p class="t-callout">{r.declineText || cw('cast.declinePh')}</p>{:else if sent && !final}<p class="t-foot">{cw('cast.botTells')}</p>{/if}
      </div>
    {/if}
    {#if r.mine?.invited}
      <!-- the interview: the time to pick, or mine -->
      {#if r.mine.slot && (!picking || slotLocked)}
        <Group caption={cw('cast.ivTitle')}>
          <Row title="{dayMonth(r.mine.slot.startsAt)}, {slotTime(r.mine.slot)}" subtitle={placeOf(r.mine.slot.place)} />
          {#if !slotLocked}<Row tone="action" title={cw('cast.ivChange')} onclick={() => (picking = true)} />{/if}
        </Group>
      {:else if !slotLocked}
        <Group caption={cw('cast.ivTitle')} footnote={days.length ? cw('cast.ivPick') : cw('cast.ivNone')}>
          {#each days as [day, list] (day)}
            <!-- each time under its own place: the bot's "the place changed" lands here for one who hasn't picked a time -->
            <div class="kb-row ivday"><span class="dl">{day}</span>
              {#each byPlace(list) as [at, ss] (at)}
                <span class="pl">{at}</span>
                <div class="chips">{#each ss as s (s.id)}<Chip selected={!!s.mine} onclick={() => take(s)}>{slotTime(s)}{s.capacity > 1 && s.capacity < 500 ? ' · ' + cw('cast.ivLeft', { n: s.left }) : ''}</Chip>{/each}</div>
              {/each}</div>
          {/each}
          <Row tone="action" title={cw('cast.ivNothing')} onclick={nothingFits} />
          {#if r.mine.slot}<Row tone="action" title={cw('cast.ivDrop')} onclick={() => take(null)} />{/if}
        </Group>
      {/if}
    {/if}
    {#if !sent || editing}
    <!-- (never folded: a whole form's height, laid out anew each frame, is late frames on a slow phone) -->
    <fieldset disabled={!r.open} in:fade={{ duration: calm() ? 0 : 200 }}>
    {#if r.departments.length > 1}
    <div>
      <Group caption={r.picks > 1 ? cw('cast.picksMany', { n: r.picks }) : cw('cast.picksOne')}>
        {#each r.departments as d (d.tagId)}
          {@const n = picks.indexOf(d.tagId)}
          <Row title={d.name} subtitle={d.about || undefined} accessory="check" checked={n >= 0} onclick={() => pick(d.tagId)}>
            <!-- the department's colour, and the wish's place when there are several -->
            {#snippet lead()}<span class={['mark', { on: n >= 0 }]} style="--c:{d.color}">{#if n >= 0 && r!.picks > 1}{n + 1}{/if}</span>{/snippet}
          </Row>
        {/each}
      </Group>
      {#if tried && !picks.length}<p class="err">{cw('cast.pickOne')}</p>{/if}
    </div>
    {/if}
    <Answers questions={shown} bind:answers {tried} />
    </fieldset>
    {/if}
    {#if sent && r.open && !editing && !final}<div transition:fold><Button kind="plain" size="s" onclick={withdraw}>{t('join.withdraw')}</Button></div>{/if}
    </div>
  {/if}
  {#snippet footer()}
    {#if r?.open && !sent}
      <p class="t-foot shares">{cw('cast.shares')}</p>
      <Button kind="primary" size="l" full loading={busy} onclick={send}>{cw('cast.send')}</Button>
    {:else if r?.open && editing}
      <div class="btns">
        <Button kind="neutral" size="l" onclick={cancelEdit}>{t('common.cancel')}</Button>
        <Button kind="primary" size="l" full loading={busy} disabled={snap === saved} onclick={send}>{cw('cast.save')}</Button>
      </div>
    {:else if r?.mine?.stage === 'yes' && r.groupLink}
      <!-- accepted: the club's group, one tap (the bot only says it's here) -->
      {@const link = r.groupLink}
      <Button kind="primary" size="l" full onclick={() => { haptic.tap(); openLink(link); }}>{#snippet icon()}<TelegramMark size={20} />{/snippet}{cw('cast.joinGroup')}</Button>
    {:else if r?.open && r.mine?.stage === 'sent'}
      <Button kind="secondary" size="l" full onclick={() => { haptic.select(); editing = true; }}>{cw('cast.change')}</Button>
    {/if}
  {/snippet}
</Sheet>
<style>
  .who { display: flex; align-items: center; gap: var(--s-3); min-width: 0; }
  .shares { margin: 0 var(--s-4) var(--s-2); text-align: center; }
  /* the space between its parts is each part's own margin, not a gap: a part that folds in or away takes its space with it */
  .body { display: flex; flex-direction: column; margin-top: var(--s-4); }
  .body > :global(:not(:last-child)) { margin-bottom: var(--gap-group); }
  fieldset { display: flex; flex-direction: column; gap: var(--gap-group); min-width: 0; margin: 0; padding: 0; border: 0; }
  .card { display: flex; flex-direction: column; padding: var(--s-4); border-radius: var(--r-l); background: var(--surface); box-shadow: var(--card-rim, var(--shadow-card)); }
  .card > :not(:last-child) { margin-bottom: var(--s-3); }
  .card p { white-space: pre-line; overflow-wrap: anywhere; }
  /* the track: a dot per step joined by a hairline, filled in the text's ink once passed (no colour: it is no alarm) */
  .steps { display: flex; margin: 0 calc(-1 * var(--s-2)); padding: 0; list-style: none; }
  .steps li { position: relative; flex: 1; min-width: 0; display: flex; flex-direction: column; align-items: center; gap: 6px; text-align: center; font: 600 var(--fs-micro)/1.2 var(--font-text); color: var(--text-3); }
  .steps li.done { color: var(--text); }
  .steps i { position: relative; z-index: 1; display: grid; place-items: center; width: 22px; height: 22px; border-radius: var(--r-full); background: var(--surface-3); color: var(--bg); }
  .steps .done i { background: var(--text); }
  .steps li + li::before { content: ''; position: absolute; top: 10px; right: 50%; width: 100%; height: 2px; background: var(--surface-3); }
  .steps li.done + li.done::before { background: var(--text); }
  /* a day's free times: a plain row of the group (kb-row draws the line above the next row) */
  .ivday { position: relative; display: flex; flex-direction: column; gap: var(--s-2); padding: var(--s-3) var(--s-4); }
  .ivday + .ivday::before { content: ''; position: absolute; top: 0; left: var(--s-4); right: 0; height: 0.5px; background: var(--separator); }
  .dl { font: 600 var(--fs-body)/1.3 var(--font-text); }
  .pl { margin-bottom: calc(-1 * var(--s-2)); font: 450 var(--fs-sub)/1.3 var(--font-text); color: var(--text-2); }
  .chips { display: flex; flex-wrap: wrap; gap: var(--s-2); padding-block: var(--s-1); }
  .mark { width: 28px; height: 28px; border-radius: 50%; display: flex; align-items: center; justify-content: center;
    box-shadow: inset 0 0 0 2px var(--c); font: 700 var(--fs-body)/1 var(--font-text); color: var(--on-accent); }
  .mark.on { background: var(--c); box-shadow: none; }
  .err { margin-top: 6px; padding: 0 var(--s-4); font: 450 var(--fs-sub)/1.35 var(--font-text); color: var(--danger-text); }
</style>
