<script lang="ts">
  // A subject's card: its name and codes, "Looking for study partners" (my one switch, an optional note under it), and
  // who else chose to be listed: face, name, year, school, their note; "Study together" sends the find-people offer they
  // accept in the bot (then each gets the other's Telegram: "Write"). Nobody here is shown for merely taking the
  // subject. Every tap answers at once and comes back on a refusal; the name shows before the people come.
  // On top its reviews: forum posts on the subject (anonymous by default), the most useful first, a heart each; writing
  // one opens the Forum's composer with the subject as its topic and its questions in taps (forum/ReviewAsk).
  import BookOpen from '@lucide/svelte/icons/book-open';
  import Heart from '@lucide/svelte/icons/heart';
  import Flag from '@lucide/svelte/icons/flag';
  import { ApiErr, api, type ChannelFeedPost, type Id, type SubjectCard, type SubjectPerson } from '../../lib/api';
  import { compose } from '../forum/Write.svelte';
  import { session, asStudent, areaOn } from '../../lib/state/session.svelte';
  import { nickName } from '../../lib/i18n/nicks';
  import { ago } from '../../lib/time';
  import { say, type Overlay } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { subj, subjectCard, keepCard } from '../../lib/state/subjects.svelte';
  import { i18n, t, tn } from '../../lib/i18n/index.svelte';
  import { nameOf } from '../../lib/subjects';
  import { reviewParts } from '../../lib/reviewParts';
  import { schoolShort } from '../../lib/short';
  import { dayMonth } from '../../lib/time';
  import { haptic, openLink } from '../../lib/tg';
  import Sheet from '../../ui/Sheet.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Field from '../../ui/Field.svelte';
  import Button from '../../ui/Button.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import Avatar from '../../ui/Avatar.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';

  let { overlay, id }: { overlay: Overlay; id: string } = $props();
  let card = $state<SubjectCard | null>(null), note = $state(''), saving = $state(false);
  let withdrawing = $state<Record<Id, boolean>>({});
  const sending: Partial<Record<Id, ReturnType<typeof api.subjectOffer>>> = {};
  const base = $derived(card ?? subj.all?.subjects.find((s) => s.id === id) ?? null);
  const mine = $derived(card?.mine ?? null);
  const set = (c: SubjectCard) => { card = c; keepCard(c); note = c.mine?.note ?? ''; };
  $effect(() => {
    void subj.changed[id];
    let active = true;
    subjectCard(id).then((c) => {
      if (!active) return;
      if (card?.id === c.id) { card.reviews = c.reviews; keepCard(card); }
      else set(c);
    }, () => { if (active) say(t('common.error'), 'pleading_face_3d'); });
    return () => { active = false; };
  });

  function fail(e: unknown) {
    if (e instanceof ApiErr && e.code === 'forbidden') return; // the policy's gate asks in place (api client)
    haptic.error();
    say(t(e instanceof ApiErr && e.message === 'link' ? 'sj.linkErr' : e instanceof ApiErr && e.message === 'subjects' ? 'sj.many' : e instanceof ApiErr && e.message === 'restricted' ? 'sj.restricted' : 'common.error'), 'pleading_face_3d');
  }
  // a review: the composer (a confirmed student, as the Forum's); a successful send invalidates this card
  function review() {
    haptic.tap();
    const go = () => { compose({ anon: true, topic: `sj:${id}`, prefix: base ? `\u{1f4da} ${base.names.ru || Object.values(base.names)[0]}\n\n` : undefined }); };  // this subject's own draft, never the forum's
    if (!session.me?.student) asStudent(go);
    else if (session.me.student.manual) sheets.login();
    else go();
  }
  async function heart(r: ChannelFeedPost) {
    haptic.tap();
    const was = { hearts: r.hearts, hearted: r.hearted };
    r.hearted = !was.hearted; r.hearts += r.hearted ? 1 : -1;  // at once; the server's count after
    try { Object.assign(r, await api.setChannelHeart(r.id, r.hearted)); } catch (e) { Object.assign(r, was); fail(e); }
  }
  // my mark in the list's "mine" too
  function listed(on: boolean) { if (subj.all) subj.all.mine = on ? [...new Set([...subj.all.mine, id])] : subj.all.mine.filter((x) => x !== id); }

  async function toggle(on: boolean) {
    if (!card) return;
    const before = card;
    haptic.tap();
    card = { ...card, mine: on ? { note: '', status: 'live', why: null, until: 0 } : null };
    if (!on) note = '';
    listed(on);
    try { if (on) set(await api.joinSubject(id, '')); else { await api.leaveSubject(id); keepCard(card); } }
    catch (e) { card = before; note = before.mine?.note ?? ''; listed(!on); fail(e); }
  }
  async function save() {
    saving = true;
    try { set(await api.joinSubject(id, note.trim())); haptic.ok(); } catch (e) { fail(e); } finally { saving = false; }
  }
  async function refreshPerson(ask: Id) {
    const fresh = (await api.subject(id)).people.filter((p) => p.ask === ask);
    if (card) {
      card.people = card.people.flatMap((p) => p.ask === ask ? fresh : [p]);
      keepCard(card);
    }
  }
  const currentPerson = (p: SubjectPerson) => card?.people.find((row) => row.ask === p.ask) ?? p;
  async function offer(p: SubjectPerson) {
    if (sending[p.ask] || withdrawing[p.ask]) return;
    haptic.tap();
    p.offered = 'pending';
    const request = api.subjectOffer(p.ask);
    sending[p.ask] = request;
    try {
      const sent = await request;
      if (withdrawing[p.ask]) return;
      if (sent.status !== 'pending') { await refreshPerson(p.ask); return; }
      Object.assign(currentPerson(p), { offered: 'pending', offerId: sent.id });
      haptic.ok();
      say(t('sj.sentSay'), 'raising_hands_3d_default');
      if (card) keepCard(card);
    } catch (e) {
      if (!withdrawing[p.ask]) { currentPerson(p).offered = null; fail(e); }
    } finally { delete sending[p.ask]; }
  }
  async function withdraw(p: SubjectPerson) {
    if (withdrawing[p.ask]) return;
    haptic.tap();
    withdrawing[p.ask] = true;
    p.offered = null;
    let cid = p.offerId;
    try {
      const sent = await sending[p.ask];
      if (sent && sent.status !== 'pending') { await refreshPerson(p.ask); return; }
      cid = sent?.id ?? cid;
      if (cid == null) { await refreshPerson(p.ask); return; }
      await api.withdrawSubjectOffer(cid);
      Object.assign(currentPerson(p), { offered: null, offerId: null });
      if (card) keepCard(card);
    } catch (e) {
      Object.assign(currentPerson(p), { offered: cid == null ? null : 'pending', offerId: cid });
      if (e instanceof ApiErr && e.code === 'not_found') await refreshPerson(p.ask).catch(() => {});
      else fail(e);
    } finally { delete withdrawing[p.ask]; }
  }
  const status = $derived(mine?.status === 'held' ? t('sj.held') : mine?.status === 'hidden' ? t('sj.hidden') : card?.restricted ? t('sj.restricted') : null);
</script>

<Sheet {overlay} title={t('sj.title')} tall heading={base ? nameOf(base, i18n.lang) : t('sj.title')} icon={BookOpen}>
  <div class="col">
    <!-- the codes, credits and school: one quiet line -->
    {#if base}<p class="codes num">{[base.codes.join(' · '), base.credits ? tn('sj.credits', base.credits) : '', schoolShort(base.school)].filter(Boolean).join(' · ')}</p>{/if}

    <Group caption={t('rv.door')}>
      {#each card?.reviews ?? [] as r (r.id)}
        {@const said = reviewParts(r.body)}
        <div class="rv">
          {#if said.answers.length}
            <dl class="ra">{#each said.answers as [q, a], i (i)}<dt>{q}</dt><dd class:who={q === t('rq.teacher')}>{a}</dd>{/each}</dl>
          {/if}
          {#if said.words}<p class="rt">{said.words}</p>{/if}
          <span class="rm">
            <span class="meta ellipsis">{r.person?.name ?? nickName(r.nick) ?? r.sign} · {ago(r.at)}{r.status === 'held' ? ` · ${t('fc.human')}` : ''}</span>
            {#if r.status === 'live' && r.msg}
              <button class="heart" aria-pressed={r.hearted} aria-label="{t('fc.appHearts')}: {r.hearts}" onclick={() => heart(r)}>
                <Heart size={16} fill={r.hearted ? 'currentColor' : 'none'} aria-hidden="true" />{#if r.hearts}<span aria-hidden="true">{r.hearts}</span>{/if}
              </button>
            {/if}
          </span>
        </div>
      {:else}
        {#if card}<EmptyState inline text={t('rv.none')} />{/if}
      {/each}
      {#if session.channel && areaOn('forum')}<Row tone="add" title={t('rv.write')} onclick={review} />{/if}
    </Group>

    <Group footnote={status ?? (mine?.until ? t('sj.listNote', { when: dayMonth(mine.until) }) : t('sj.listOff'))}>
      <Row title={t('sj.listMe')} accessory="switch" checked={!!mine} disabled={!card || (!mine && !!card.restricted)} onchange={toggle} />
    </Group>
    {#if mine && mine.status !== 'hidden'}
      <div class="note">
        <Field label={t('sj.note')} bind:value={note} placeholder={t('sj.notePh')} maxlength={140} multiline rows={2} />
        {#if note.trim() !== (mine.note ?? '')}<Button kind="tinted" size="s" loading={saving} onclick={save}>{t('sj.save')}</Button>{/if}
      </div>
    {/if}

    {#if card}
      <Group caption={t('sj.people')}>
        {#each card.people as p (p.ask)}
          <div class="p">
            <Avatar person={p.person} size={40} />
            <span class="tx">
              <b class="ellipsis">{p.name}</b>
              <span class="meta ellipsis">{[p.course ? t('fo.course', { n: p.course }) : '', schoolShort(p.school)].filter(Boolean).join(' · ')}</span>
            </span>
            <IconButton kind="plain" size="s" icon={Flag} label={t('cm.report')} onclick={() => sheets.report('ask', p.ask, p.note ?? p.name)} />
            <!-- their note, then the one way to them: under the name, the whole width (a 320 px phone keeps the name) -->
            {#if p.note}<p class="nt">{p.note}</p>{/if}
            <span class="act">
              {#if p.telegram}<Button kind="tinted" size="s" onclick={() => openLink(p.telegram!)}>{t('sj.write')}</Button>
              {:else if p.offered === 'pending'}<Button kind="gray" size="s" disabled={!!withdrawing[p.ask]} onclick={() => withdraw(p)}>{t('sj.unoffer')}</Button>
              {:else if p.offered}<span class="sent">{t('sj.sent')}</span>
              {:else}<Button kind="tinted" size="s" disabled={!!withdrawing[p.ask]} onclick={() => offer(p)}>{t('sj.together')}</Button>{/if}
            </span>
          </div>
        {:else}
          <EmptyState inline text={t('sj.none')} />
        {/each}
      </Group>
    {/if}
  </div>
</Sheet>

<style>
  .col { display: flex; flex-direction: column; gap: var(--gap-group); padding-bottom: var(--s-6); }
  .codes { margin: calc(var(--s-2) * -1) var(--s-1) 0; font: 450 var(--fs-sub)/1.3 var(--font-text); color: var(--text-3); }
  .note { display: flex; flex-direction: column; align-items: flex-end; gap: var(--s-2); margin-top: calc(var(--gap-group) / -2); }
  .note > :global(*:first-child) { align-self: stretch; }
  .p { position: relative; display: grid; grid-template-columns: 40px minmax(0, 1fr) auto; align-items: center; column-gap: var(--s-3); padding: var(--s-3) var(--s-2) var(--s-3) var(--s-4); }
  .p + .p::before { content: ''; position: absolute; top: 0; left: calc(var(--s-4) + 40px + var(--s-3)); right: 0; height: 0.5px; background: var(--separator); }
  .tx { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .tx b { font: 600 var(--fs-body)/1.25 var(--font-text); color: var(--text); }
  .meta { font: 450 var(--fs-sub)/1.3 var(--font-text); color: var(--text-3); }
  .nt { grid-column: 2 / -1; margin: var(--s-1) var(--s-2) 0 0; font: 450 var(--fs-sub)/1.35 var(--font-text); color: var(--text-2); overflow-wrap: anywhere; }
  .act { grid-column: 2 / -1; display: flex; margin-top: var(--s-2); }
  .sent { font: 500 var(--fs-sub)/1 var(--font-text); color: var(--text-3); }
  .rv { position: relative; display: flex; flex-direction: column; gap: var(--s-2); padding: var(--s-3) var(--s-4); }
  .rv + .rv::before { content: ''; position: absolute; top: 0; left: var(--s-4); right: 0; height: 0.5px; background: var(--separator); }
  /* the answers in two columns, the same ones under each other from review to review: compared at a glance */
  .ra { display: grid; grid-template-columns: fit-content(45%) minmax(0, 1fr); align-items: baseline; gap: var(--s-1) var(--s-4); margin: 0; overflow-wrap: anywhere; }
  .ra dt { font: var(--type-sub); color: var(--text-3); }
  .ra dd { margin: 0; font: var(--type-body); color: var(--text); }
  .ra .who { font-weight: 600; }
  .rt { font: 450 var(--fs-body)/1.4 var(--font-text); color: var(--text); white-space: pre-line; overflow-wrap: anywhere; }
  .rm { display: flex; align-items: center; justify-content: space-between; gap: var(--s-2); min-height: 28px; }
  .heart { position: relative; display: inline-flex; align-items: center; gap: 5px; padding: 0 var(--s-3); min-height: 32px; border-radius: var(--r-full);
    background: var(--fill); color: var(--text-2); font: 600 var(--fs-cap)/1.2 var(--font-text); font-variant-numeric: tabular-nums; }
  .heart[aria-pressed='true'] { color: var(--danger-text); }
  .heart::before { content: ''; position: absolute; inset: -6px -2px; } /* a 44 px tap target round the small chip */
</style>
