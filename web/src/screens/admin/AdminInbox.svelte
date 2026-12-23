<script lang="ts" module>
  let doneOpen = $state(false); // the Done list stays as he left it, opening to opening
  let draftsOpen = $state(false); // the channels' drafts too
</script>

<script lang="ts">
  // Admin → "To decide": everything waiting for the staff in one list, one request (server logic/inbox.py,
  // loaded with the app, again as Admin opens): what's already hidden first (a person waits; a red edge says so), then
  // the oldest. A card says what it is, has one main action and one other; the rest is behind its ⋯. A decision answers
  // at once and leaves a slim line in its place with Undo (no "are you sure" for what can be undone); someone else's
  // decision first says who. Nothing waiting: one quiet line. Below, "Done": who did what lately, the Undo there too.
  import { untrack, type Snippet } from 'svelte';
  import Ellipsis from '@lucide/svelte/icons/ellipsis';
  import ExternalLink from '@lucide/svelte/icons/external-link';
  import MessageCircle from '@lucide/svelte/icons/message-circle';
  import CircleCheck from '@lucide/svelte/icons/circle-check';
  import { api, ApiErr, staffEvents, type AutoEvent, type ChannelModPost, type DoneRow, type InboxItem, type ReportItem, type TgcRule } from '../../lib/api';
  import { data, loadAfisha, loadInbox } from '../../lib/state/data.svelte';
  import { adminOrgs, loadAdminOrgs, refreshAdminOrgs } from '../../lib/state/adminOrgs.svelte';
  import { loadChannel } from '../../lib/state/channel.svelte';
  import { loadMe, session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { say } from '../../lib/state/ui.svelte';
  import { t, tn, type Key } from '../../lib/i18n/index.svelte';
  import { sw, swn, type StaffKey } from '../../lib/i18n/staff';
  import { haptic, openLink } from '../../lib/tg';
  import { ago, relDay, time } from '../../lib/time';
  import { withNick, roleName } from '../../lib/perms';
  import { nameOf, schoolShort } from '../../lib/short';
  import ChevronDown from '@lucide/svelte/icons/chevron-down';
  import ArrowUpRight from '@lucide/svelte/icons/arrow-up-right';
  import type { MenuItem } from '../../ui/menu';
  import { fold } from '../../ui/fold';
  import Button from '../../ui/Button.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import Avatar from '../../ui/Avatar.svelte';
  import OrgLogo from '../../ui/OrgLogo.svelte';
  import Poster from '../../ui/Poster.svelte';
  import Eye from '@lucide/svelte/icons/eye';
  import ChatAvatar from '../../ui/ChatAvatar.svelte';
  import Section from '../../ui/Section.svelte';
  import { noWayBack } from './asks';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Tag from '../../ui/Tag.svelte';
  import Field from '../../ui/Field.svelte';
  import ForumWho, { whyLine } from './ForumWho.svelte';
  import ForumPics from './ForumPics.svelte';
  import ReportCase from './ReportCase.svelte';
  import { reportLook } from '../../lib/ux';

  // limit: the Admin sheet's own top (open Admin and decide): the first few cards, "N more" opens the
  // whole queue (more); nothing waiting shows nothing there
  let { limit = 0, more: rest }: { limit?: number; more?: () => void } = $props();
  const admin = $derived(session.me?.role === 'admin');
  $effect(() => { if (!limit) void loadInbox(true); }); // fresh on every opening; what the app loaded shows meanwhile

  // the list as shown: the server's, with the cards decided here kept in their place as slim lines (till Admin closes)
  let handled = $state<Record<string, { text: string; target?: string; it: InboxItem; at: number }>>({});
  const list = $derived.by(() => {
    const out = (data.inbox?.items ?? []).filter((x) => !handled[x.key]);
    for (const h of Object.values(handled).sort((a, b) => a.at - b.at)) out.splice(Math.min(h.at, out.length), 0, h.it);
    return out;
  });
  // a channel's draft is nobody's decision (it waits in its club's Studio): a quiet fold below, never the queue or its badge
  const queue = $derived(list.filter((x) => x.kind !== 'autoev'));
  const drafts = $derived(list.filter((x) => x.kind === 'autoev'));
  const waiting = $derived(queue.filter((x) => !handled[x.key]).length);
  // the cards shown: the decided lines in place, and up to limit still waiting
  const shown = $derived.by(() => { let n = 0; return limit ? queue.filter((x) => handled[x.key] || n++ < limit) : queue; });
  const done = $derived(data.inbox?.done ?? []);
  // a decision's own Done row (by its audit target), once the reload brings it: its Undo
  const undoOf = (target?: string) => (target ? done.find((d) => d.target === target && d.mine && d.undo) : undefined);

  /** A decision: the card folds into its line at once; the server's no puts it back (or says who came first). */
  async function decide(it: InboxItem, text: string, target: string | undefined, go: () => Promise<unknown>) {
    const at = list.indexOf(it);
    handled[it.key] = { text, target, it, at };
    haptic.ok();
    try { await go(); }
    catch (e) {
      if (e instanceof ApiErr && e.code === 'conflict' && e.message === 'decided') {
        const by = (e.data as { by?: string | null }).by;
        handled[it.key] = { text: by ? sw('adm.decided', { name: by }) : sw('adm.decidedAnon'), it, at };
      } else { delete handled[it.key]; haptic.error(); say(t('common.error'), 'warning_3d'); }
    }
    void loadInbox(); void loadMe();
    if (admin && (it.kind === 'capp' || it.kind === 'opath' || it.kind === 'claim')) void refreshAdminOrgs(); // a club opened, made official, a leader placed
  }

  async function undo(d: DoneRow) {
    haptic.select();
    try { await api.undoDone(d.id); say(sw('adm.undoneSay'), 'raising_hands_3d_default'); }
    catch (e) {
      const by = e instanceof ApiErr && e.code === 'conflict' ? (e.data as { by?: string | null }).by : undefined;
      haptic.error(); say(by ? sw('adm.decided', { name: by }) : e instanceof ApiErr && e.code === 'not_found' ? sw('adm.tooLate') : t('common.error'), 'warning_3d');
    }
    // the card it came from is waiting again: it comes back in the list
    for (const [k, h] of Object.entries(handled)) if (h.target === d.target) delete handled[k];
    void loadInbox(); void loadMe(); void loadChannel();
    if (d.action === 'event_delete') void loadAfisha(); // the event is back: the lists show it again
    if (admin) void refreshAdminOrgs();
  }

  // ---- reports ----
  const reasonList = (r: ReportItem) => (Object.entries(r.reasons) as [string, number][]).map(([k, n]) => ({ k, label: t(`rep.${k}` as Key), n }));
  const lookLabel = (r: ReportItem) => (r.target === 'tgc' || r.target === 'fpost' ? sw('adm.inChannel') : sw('adm.inPlace'));
  const canLook = (r: ReportItem) => (r.target === 'tgc' ? !!r.where.link : r.target === 'fpost' ? !!r.where.msg : true);
  // the reporters in one word: someone often right, or an account days old (never who)
  function whoReported(r: ReportItem): string {
    const l = r.reporters ?? [];
    if (l.some((x) => x.right >= 3 && x.right > x.wrong * 2)) return sw('adm.trusted');
    if (l.some((x) => x.days != null && x.days < 7)) return sw('adm.newAcc');
    return '';
  }
  const RULES: TgcRule[] = ['abuse', 'fake', 'spam', 'pdata', 'disrupt', 'other'];
  let rules = $state<Record<number, TgcRule>>({});
  const ruleOf = (r: ReportItem): TgcRule => rules[r.id] ?? r.rule ?? 'other';
  const repTarget = (r: ReportItem) => (r.target === 'fpost' ? `fchan:${r.id}` : `${r.target}:${r.id}`);
  async function resolve(it: InboxItem, r: ReportItem, remove: boolean, abuse = false) {
    // nothing brings these back (no Undo in Done): asked first, as every destructive staff tap is
    if (remove && noWayBack(r) && !(await sheets.ask({ title: sw('adm.takeDownAsk'), ok: sw('adm.takeDown'), cancel: t('common.cancel'), danger: true }))) return;
    const text = abuse ? sw('adm.abuse') : sw(remove ? (r.target === 'tgc' ? 'adm.act.tg_confirm' : 'adm.act.report_remove') : r.removed ? 'adm.act.tg_restore' : 'adm.act.report_keep');
    void decide(it, text, remove ? repTarget(r) : undefined, () => api.resolveReport(r.target, r.id, remove, abuse || undefined, r.target === 'tgc' && remove ? ruleOf(r) : undefined));
  }
  // a report's two answers, [label, action]: take it down, or leave it (a Telegram comment already out: confirm or restore)
  type Act = [string, () => void];
  const acts = (it: InboxItem, r: ReportItem): { remove: Act; keep: Act } =>
    r.target === 'tgc' && r.removed ? { remove: [sw('adm.tgcConfirm'), () => resolve(it, r, true)], keep: [sw('adm.tgcRestore'), () => resolve(it, r, false)] }
    : r.target === 'photo' && data.galleryPost ? { remove: [sw('adm.photoDelete'), () => void dropPhoto(it, r)], keep: [sw('adm.photoBack'), () => resolve(it, r, false)] }
    : { remove: [sw('adm.takeDown'), () => resolve(it, r, true)], keep: [sw('adm.keep'), () => resolve(it, r, false)] };
  const tgcMeta = (r: ReportItem) => [r.ai ? sw(`adm.tgcAi.${r.ai}`) : '', whoReported(r), sw('adm.ruleNow', { rule: t(`tgc.rule.${ruleOf(r)}`) })].filter(Boolean).join(' · ');
  // a photo with the Gallery on: Delete asks first (Done's Undo has it for 30 days); Return keeps it, for everyone again
  async function dropPhoto(it: InboxItem, r: ReportItem) {
    if (await sheets.ask({ title: sw('adm.photoDeleteAsk'), ok: sw('adm.photoDelete'), cancel: t('common.cancel'), danger: true })) resolve(it, r, true);
  }
  function look(r: ReportItem) {
    if (r.target === 'comment') sheets.comments(r.where.kind as 'post' | 'event', r.where.id, r.text);
    else if (r.target === 'event') sheets.event(r.id);
    else if (r.target === 'user') sheets.person(r.id);
    else if (r.target === 'photo' && r.where.kind === 'gallery') // a Gallery post of no event: the photo itself, full screen
      sheets.photos([{ id: r.id, url: r.text.replace(/\.t\.webp$/, '.webp'), thumb: r.text, w: 0, h: 0, blur: '', canDelete: false, by: null, mine: true }], 0);
    else if (r.target === 'photo') sheets.event(r.where.id);
    else if (r.target === 'post') sheets.comments('post', r.id, r.text.split(' · ')[0]);
    else if (r.target === 'ask') sheets.forum(r.id);
    else if (r.target === 'tgc' && r.where.link) openLink(r.where.link);
    else if (r.target === 'fpost' && r.where.msg) openLink(`https://t.me/KBTUappForum/${r.where.msg}`);
  }

  // ---- club applications: Decline asks for the reason the applicant reads ----
  // Approve makes the club and its President at once, the applicant told, no Undo: asked first
  async function approve(it: InboxItem, kind: 'capp' | 'opath', target: string | undefined, send: (ok: boolean) => Promise<unknown>) {
    if (it.kind === 'capp' && !(await sheets.ask({ title: sw('adm.cappApproveAsk', { club: it.data.name }), text: sw('adm.cappApproveText'),
      ok: sw('adm.cappApprove'), cancel: t('common.cancel') }))) return;
    void decide(it, sw(`adm.act.${kind}_yes`), target, () => send(true));
  }
  let refusing = $state<string | null>(null), why = $state('');  // the card's key (club and ✓ requests alike)
  let opened = $state<number | null>(null);

  async function sendAgain(it: InboxItem, id: number, post = false) {
    // a lost send may be in the channel or its comments already (the bot can't tell): sent again only after a look there
    if (!(await sheets.ask({ title: t(post ? 'fc.againAsk' : 'fcr.againAsk'), text: t(post ? 'fc.againText' : 'fcr.againText'),
      ok: t('fcr.again'), cancel: t('common.cancel') }))) return;
    void (post ? decide(it, sw('adm.act.fchan_release'), undefined, () => api.channelModDecide(id, true, true))
      : decide(it, sw('adm.act.fchan_reply_release'), undefined, () => api.channelReplyMod(id, true, true)));
  }

  // what a decided card was about, after its verdict on the slim line
  const what = (it: InboxItem): string => it.kind === 'report' ? it.data.text : it.kind === 'capp' ? it.data.name : it.kind === 'opath' ? it.data.org.name : it.kind === 'chat' ? it.data.title
    : it.kind === 'claim' ? it.data.name : it.kind === 'autoev' ? it.data.title : it.data.body;
  const tagOf = (it: InboxItem): string =>
    sw(it.kind === 'report' ? `adm.rep.${it.data.target}` : it.kind === 'capp' ? 'adm.cappTag' : it.kind === 'fpost' ? 'adm.rep.fpost' : `adm.k.${it.kind}`);
  // an event found in a club's channel (server autoev.py): its draft opens as any event from Admin (api staffEvents);
  // Dismiss is Admin's event delete, hidden at once with Done's Undo for a day
  function openDraft(e: AutoEvent) { haptic.tap(); staffEvents.add(e.id); sheets.editor(e.org!.id, e.id); }
  // one found in a group, nobody's yet: the admin names the org and lands in its draft, or dismisses it (the toast's Undo)
  const orgs = $derived([...(adminOrgs.list ?? [])].sort((a, b) => a.name.localeCompare(b.name)));
  $effect(() => { if (admin && draftsOpen) void untrack(loadAdminOrgs); });
  async function give(e: AutoEvent, ev: Event) {
    const el = ev.currentTarget as HTMLSelectElement, org = Number(el.value);
    el.value = '';
    try { const r = await api.foundOrg(e.id, org); staffEvents.add(r.event); sheets.editor(r.org.id, r.event); void loadInbox(true); }
    catch { haptic.error(); say(t('common.error'), 'warning_3d'); void loadInbox(true); }
  }
  async function dropFound(it: InboxItem, e: AutoEvent) {
    await decide(it, sw('adm.act.event_delete'), undefined, () => api.foundDrop(e.id, true));
    if (!handled[it.key]) return; // the server's no put it back
    say(sw('adm.act.event_delete'), 'file_cabinet_3d', async () => {
      try { await api.foundDrop(e.id, false); delete handled[it.key]; } catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
      void loadInbox(true);
    });
  }
  // the eye: the draft as students will see it once published (the editor's preview), read as the admin from Admin
  function previewDraft(e: AutoEvent) { haptic.tap(); staffEvents.add(e.id); sheets.draftPreview(e.id); }
  function more(it: InboxItem): MenuItem[] {
    if (it.kind === 'report' && it.data.target === 'tgc') {
      const r = it.data;
      return [
        ...RULES.map((k): MenuItem => ({ label: t(`tgc.rule.${k}`), checked: ruleOf(r) === k, onselect: () => (rules[r.id] = k) })),
        { label: sw('adm.abuse'), destructive: true, onselect: async () => {
          if (await sheets.ask({ title: sw('adm.abuseAsk'), text: sw('adm.abuseText'), ok: sw('adm.abuse'), cancel: t('common.cancel'), danger: true })) resolve(it, r, false, true);
        } },
      ];
    }
    if (it.kind === 'autoev') { const u = it.data.url; return u ? [{ label: sw('adm.autoevPost'), icon: ExternalLink, onselect: () => openLink(u) }] : []; }
    if (it.kind === 'capp' && it.data.applicant?.username) { const u = it.data.applicant.username; return [{ label: sw('adm.cappWrite'), icon: MessageCircle, onselect: () => openLink('https://t.me/' + u) }]; }
    return [];
  }
</script>

{#snippet head(it: InboxItem)}
  {@const items = more(it)}
  <div class="hd">
    <!-- already hidden: the kind in red with the card's red edge (one tag, so the kind reads whole at 375) -->
    <span class="kt" title={it.hidden ? sw('adm.k.hidden') : undefined}><Tag tone={it.hidden ? 'danger' : 'neutral'}>{tagOf(it)}</Tag></span>
    <span class="age">{it.at ? ago(it.at) : ''}</span>
    {#if items.length}<IconButton icon={Ellipsis} label={t('common.more')} kind="plain" size="s" menu={items} />{/if}
  </div>
{/snippet}

{#snippet two(main: string, onmain: () => void, other: string, onother: () => void)}
  <div class="btns"><Button kind="gray" size="m" onclick={onother}>{other}</Button><Button kind="primary" size="m" full onclick={onmain}>{main}</Button></div>
{/snippet}

<!-- approve, or decline with the reason the applicant reads -->
{#snippet application(it: InboxItem, kind: 'capp' | 'opath', label: string, yes: string, target: string | undefined, send: (ok: boolean, reason?: string) => Promise<unknown>)}
  {#if refusing === it.key}
    <div class="cb" transition:fold>
      <Field {label} bind:value={why} multiline rows={2} maxlength={300} />
      <div class="btns"><Button kind="gray" size="m" full onclick={() => (refusing = null)}>{t('common.cancel')}</Button>
        <Button kind="filled" size="m" full destructive disabled={why.trim().length < 3}
          onclick={() => { const w = why.trim(); refusing = null; void decide(it, sw(`adm.act.${kind}_no`), `${kind}:${it.data.id}`, () => send(false, w)); }}>{sw('adm.cappRefuse')}</Button></div>
    </div>
  {:else}
    {@render two(yes, () => approve(it, kind, target, send), sw('adm.cappRefuse'), () => { refusing = it.key; why = ''; })}
  {/if}
{/snippet}

<!-- a decision made, with Undo while it can be taken back -->
{#snippet line(title: string, subtitle: string | undefined, u: DoneRow | undefined, lead?: Snippet)}
  {#snippet trailing()}<Button kind="gray" size="s" onclick={() => u && undo(u)}>{sw('adm.undo')}</Button>{/snippet}
  <Row dense {title} {subtitle} {lead} trailing={u ? trailing : undefined} />
{/snippet}
{#snippet tick()}<span class="ok"><CircleCheck size={22} /></span>{/snippet}

{#snippet card(it: InboxItem)}
  {@const h = handled[it.key]}
  {#if h}
    <div class="slim" in:fold><Group>{@render line(h.text, what(it) || undefined, undoOf(h.target), tick)}</Group></div>
  {:else}
    <div class="card" out:fold>
      {@render head(it)}
      {@render body(it)}
    </div>
  {/if}
{/snippet}

{#snippet body(it: InboxItem)}
  {#if it.kind === 'report'}
    {@const r = it.data}
    {@const a = acts(it, r)}
    {#if reportLook}
      <ReportCase {r} v={reportLook} reasons={reasonList(r)} meta={r.target === 'tgc' ? tgcMeta(r) : ''} look={r.target === 'photo' || canLook(r) ? () => look(r) : undefined}
        lookLabel={lookLabel(r)} remove={a.remove} keep={a.keep} />
    {:else}
    <!-- a forum post: anonymous or under a name (a signed one's author) -->
    {#if r.target === 'fpost'}<ForumWho anon={!!r.anon} nick={r.nick ?? null} author={r.author} />{/if}
    <!-- the thing itself, whole, as people see it; a tap opens it where it stands -->
    <div class="ctx">
      {#if r.was}<i class="meta">{t('fc.repWas')}</i><p class="quote selectable">{r.was}</p>{/if}
      {#if r.target === 'photo'}<button class="body" onclick={() => look(r)}><img class="ph" src={r.text} alt={sw('adm.rep.photo')} /></button>
      {:else}<p class={['text', 'selectable', { 'clamp-3': r.target !== 'fpost' }]}>{r.text}</p>{/if}
      <ForumPics photos={r.photos} />
      {#if r.target !== 'photo' && canLook(r)}<button class="open" onclick={() => look(r)}>{lookLabel(r)}<ArrowUpRight size={15} strokeWidth={2.2} /></button>{/if}
    </div>
    <!-- how many reported it and why (a Telegram comment: the AI's word, the reporters' record, the rule) -->
    {#if r.target === 'tgc'}
      <i class="meta">{tgcMeta(r)}</i>
    {:else}
      <div class="why"><b>{swn('adm.reports', r.count)}</b>{#each reasonList(r) as x (x.k)}<Tag>{x.label}{x.n > 1 ? ' · ' + x.n : ''}</Tag>{/each}</div>
    {/if}
    {#each r.notes ?? [] as n, i (i)}<p class="note selectable">{n.note}</p>{/each}
    {@render two(a.remove[0], a.remove[1], a.keep[0], a.keep[1])}
    {/if}
  {:else if it.kind === 'capp'}
    {@const a = it.data}
    <button class="who" aria-expanded={opened === a.id} onclick={() => { haptic.select(); opened = opened === a.id ? null : a.id; }}>
      <OrgLogo org={{ id: 0, slug: '', name: a.name, short: a.short, emoji: a.emoji, cover: a.cover, kind: 'club', official: false }} size={44} />
      <span class="tx"><b>{a.name}</b><i>{a.applicant ? withNick(a.applicant.fullName, a.applicant.person) : '—'}{a.applicant?.course ? ' · ' + t('person.course', { n: a.applicant.course }) : ''}{a.applicant?.school ? ' · ' + schoolShort(a.applicant.school) : ''}</i></span>
      <span class="turn"><ChevronDown size={18} /></span>
    </button>
    {#if opened === a.id}
      <div class="cb" transition:fold>
        <p class="selectable">{a.description}</p>
        {#if a.why}<p class="selectable"><b>{sw('adm.cappWhy')}</b> {a.why}</p>{/if}
        {#each a.links as l (l)}<Button kind="plain" size="s" onclick={() => openLink(l)}>{l.replace('https://', '')}</Button>{/each}
      </div>
    {/if}
    {@render application(it, 'capp', sw('adm.cappReason'), sw('adm.cappApprove'), undefined, (ok, w) => api.decideClubApplication(a.id, ok, w))}
  {:else if it.kind === 'opath'}
    {@const r = it.data}
    <button class="who" onclick={() => sheets.club(r.org.id)}>
      <OrgLogo org={r.org} size={44} />
      <span class="tx"><b>{nameOf(r.org)}</b><i>{tn('studio.members', r.members)}</i></span>
    </button>
    {@render application(it, 'opath', sw('adm.opathReason'), sw('adm.opathApprove'), `opath:${r.id}`, (ok, w) => api.decideOfficial(r.id, ok, w))}
  {:else if it.kind === 'fpost'}
    {@const p = it.data as ChannelModPost}
    {@const hide = () => decide(it, sw('adm.act.fchan_hide'), `fchan:${p.id}`, () => api.channelModDecide(p.id, false))}
    <ForumWho anon={p.anon} nick={p.nick} author={p.author} />
    {#if p.why || p.edit}<i class="meta">{[p.edit ? t('fc.editTag') : '', whyLine(p.why, p.aiWhy)].filter(Boolean).join(' · ')}</i>{/if}
    <!-- an edit of a live post: the words out now above, the new ones under them; a no keeps the post as it is -->
    {#if p.edit}<p class="quote">{p.edit.was}</p>{/if}
    <p class="text selectable">{p.body}</p>
    <ForumPics photos={p.photos} />
    {#if p.own}<i class="meta">{t('fc.ownPost')}</i>
    {:else if p.edit}{@const e = p.edit}{@render two(t('fc.release'), () => decide(it, sw('adm.act.fchan_edit_release'), undefined, () => api.channelEditDecide(e.id, true)),
      t('fc.editDecline'), () => decide(it, sw('adm.act.fchan_edit_decline'), undefined, () => api.channelEditDecide(e.id, false)))}
    {:else if p.why === 'lost'}{@render two(t('fcr.again'), () => sendAgain(it, p.id, true), t('fc.takeDown'), hide)}
    {:else}{@render two(t('fc.release'), () => decide(it, sw('adm.act.fchan_release'), undefined, () => api.channelModDecide(p.id, true)), t('fc.takeDown'), hide)}{/if}
  {:else if it.kind === 'freply'}
    {@const r = it.data}
    {@const hide = () => decide(it, sw('adm.act.fchan_reply_hide'), `fchanr:${r.id}`, () => api.channelReplyMod(r.id, false))}
    <ForumWho anon={r.anon} nick={r.nick} />
    {#if r.why || r.reports}<i class="meta">{[whyLine(r.why, r.aiWhy, true), r.reports ? t('fcr.reports', { n: r.reports }) : ''].filter(Boolean).join(' · ')}</i>{/if}
    <p class="quote">{r.postBody}</p>
    <p class="text selectable">{r.body}</p>
    {#if !it.hidden}{@render two(t('fc.takeDown'), hide, t('fcr.keep'), () => decide(it, sw('adm.act.fchan_reply_keep'), undefined, () => api.channelReplyMod(r.id, true)))}
    {:else if r.why === 'lost'}{@render two(t('fcr.again'), () => sendAgain(it, r.id), t('fc.takeDown'), hide)}
    {:else}{@render two(t('fc.release'), () => decide(it, sw('adm.act.fchan_reply_release'), undefined, () => api.channelReplyMod(r.id, true)), t('fc.takeDown'), hide)}{/if}
  {:else if it.kind === 'chat'}
    {@const c = it.data}
    <!-- the link itself, so a look tells a real chat from a stray one -->
    <button class="who" onclick={() => openLink(c.url)}>
      <ChatAvatar title={c.title} photo={c.photo} kind={c.kind} size={44} />
      <span class="tx"><b>{c.title}</b><i>{c.url.replace('https://', '')} · {t(`chats.${c.kind}`)}{c.members ? ' · ' + c.members : ''}{c.org ? ' · ' + nameOf(c.org) : ''}</i></span>
      <span class="turn"><ArrowUpRight size={18} /></span>
    </button>
    {@render two(sw('adm.chatApprove'), () => decide(it, sw('adm.act.chat_approve'), undefined, () => api.approveChat(c.id)),
      sw('adm.chatDecline'), () => decide(it, sw('adm.act.chat_decline'), `chat:${c.id}`, () => api.deleteChat(c.id)))}
  {:else if it.kind === 'claim'}
    {@const r = it.data}
    <div class="who"><Avatar person={r.person} size={44} />
      <span class="tx"><b>{r.name}</b><i>{t('ro.listed', { name: r.sheetName ?? '—' })}</i>
        <i>{nameOf(r.org)} · {r.title || roleName(r.role, null)}{r.dept ? ' · ' + r.dept : ''}</i></span></div>
    {@render two(t('ro.confirm'), () => decide(it, sw('adm.act.roster_ok'), undefined, () => api.rosterDecide(r.id, true)),
      t('ro.decline'), () => decide(it, sw('adm.act.roster_no'), undefined, () => api.rosterDecide(r.id, false)))}
  {:else if it.kind === 'autoev' && !it.data.org}
    {@const e = it.data}
    <div class="who">
      <Poster item={e} size={56} radius={14} />
      <span class="tx"><b>{e.title}</b><i>{relDay(e.startsAt)}, {time(e.startsAt)}{e.place ? ' · ' + e.place : ''}</i></span>
    </div>
    <div class="btns">
      <Button kind="gray" size="m" onclick={() => dropFound(it, e)}>{sw('adm.autoevDismiss')}</Button>
      <label class="give"><select aria-label={sw('adm.foundOrg')} value="" onchange={(ev) => give(e, ev)}>
        <option value="" disabled>{sw('adm.foundOrg')}</option>{#each orgs as o (o.id)}<option value={String(o.id)}>{o.abbr || o.name}</option>{/each}</select></label>
    </div>
  {:else if it.kind === 'autoev'}
    {@const e = it.data}
    <div class="evr">
      <button class="who" onclick={() => openDraft(e)}>
        <Poster item={e} size={56} radius={14} />
        <span class="tx"><b>{e.title}</b><i>{nameOf(e.org!)} · {relDay(e.startsAt)}, {time(e.startsAt)}{e.place ? ' · ' + e.place : ''}</i></span>
      </button>
      <IconButton icon={Eye} kind="gray" size="s" label={t('ed.preview')} onclick={() => previewDraft(e)} />
    </div>
    {@render two(sw('adm.autoevOpen'), () => openDraft(e), sw('adm.autoevDismiss'),
      () => decide(it, sw('adm.act.event_delete'), `event:${e.id}`, () => api.adminDeleteEvent(e.id)))}
  {/if}
{/snippet}

{#if queue.length}
  <Section title={sw('adm.queue')} count={waiting}>
    <div class="list stagger">
      {#each shown as it (it.key)}{@render card(it)}{/each}
    </div>
    {#if limit && rest && waiting > limit}<Group><Row title={sw('adm.more', { n: waiting - limit })} accessory="chevron" onclick={() => { haptic.tap(); rest(); }} /></Group>{/if}
  </Section>
{:else if data.inbox && !limit}
  <Group><Row title={sw('adm.nothing')}>{#snippet lead()}<span class="ok"><CircleCheck size={24} /></span>{/snippet}</Row></Group>
{/if}

{#if drafts.length}
  <div class="done">
    <Group><Row title={sw('adm.drafts')} value={String(drafts.filter((x) => !handled[x.key]).length)} accessory="disclosure" open={draftsOpen} onclick={() => { haptic.select(); draftsOpen = !draftsOpen; }} /></Group>
    {#if draftsOpen}
      <div class="list" transition:fold>{#each drafts as it (it.key)}{@render card(it)}{/each}</div>
    {/if}
  </div>
{/if}

{#if done.length}
  <div class="done">
    <Group><Row title={sw('adm.doneList')} value={String(done.length)} accessory="disclosure" open={doneOpen} onclick={() => { haptic.select(); doneOpen = !doneOpen; }} /></Group>
    {#if doneOpen}
      <div transition:fold>
        <Group>
          {#each done as d (d.id)}
            {@const title = d.kind === 'photo' ? sw(`adm.act.${d.action}` as StaffKey) : d.text}
            {@const sub = `${d.kind === 'photo' ? '' : sw(`adm.act.${d.action}` as StaffKey) + ' · '}${d.mine ? sw('adm.you') : d.by ?? '—'} · ${ago(d.at)}${d.undone ? ' · ' + sw('adm.undone') : ''}`}
            {@render line(title, sub, d.undo && (d.mine || admin) ? d : undefined)}
          {/each}
        </Group>
      </div>
    {/if}
  </div>
{/if}

<style>
  .list { display: flex; flex-direction: column; gap: var(--s-3); }
  .card { position: relative; display: flex; flex-direction: column; gap: var(--s-3); padding: 14px var(--s-4) var(--s-4); border-radius: var(--r-group);
    background: var(--surface); box-shadow: var(--shadow-card); }
  /* the reported thing in its own quiet block, apart from what the staff add around it */
  .ctx { display: flex; flex-direction: column; gap: var(--s-2); padding: var(--s-3); border-radius: var(--r-m); background: var(--fill); }
  .ctx .text { font-weight: 450; }
  .open { align-self: flex-start; display: inline-flex; align-items: center; gap: 2px; min-height: 28px; font: var(--type-label); color: var(--text-2); }
  .open:active { opacity: 0.5; transform: none; }
  .why { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
  .why b { margin-right: 2px; font: 600 var(--fs-sub)/1.3 var(--font-text); color: var(--text); }
  .hd { display: flex; flex-wrap: nowrap; align-items: center; gap: 6px; min-height: 36px; margin-right: -8px; }
  /* the kind gives way first (an ellipsis), so the head stays one line at 320 */
  .kt { flex: 0 1 auto; min-width: 0; display: flex; overflow: hidden; }
  .kt :global(.chip) { flex: 0 1 auto; min-width: 0; display: block; line-height: 28px; overflow: hidden; text-overflow: ellipsis; }
  .age { flex: 1 0 auto; text-align: right; font: 500 var(--fs-sub)/1 var(--font-text); color: var(--text-3); white-space: nowrap; }
  .body { display: flex; flex-direction: column; gap: 4px; text-align: left; }
  .text { font: 600 var(--fs-body)/1.4 var(--font-text); overflow-wrap: anywhere; white-space: pre-line; }
  .meta { font: 450 var(--fs-sub)/1.3 var(--font-text); font-style: normal; color: var(--text-3); }
  .ph { width: 96px; height: 96px; border-radius: var(--r-m); object-fit: cover; background: var(--surface-2); }
  .note { padding: var(--s-2) var(--s-3); border-radius: var(--r-m); background: var(--fill); font: 450 var(--fs-sub)/1.35 var(--font-text); color: var(--text-2); overflow-wrap: anywhere; white-space: pre-wrap; }
  .quote { padding-left: var(--s-3); box-shadow: inset 2px 0 0 var(--line); font: 450 var(--fs-sub)/1.35 var(--font-text); color: var(--text-3);
    display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
  .btns { display: flex; gap: var(--s-2); margin-top: 2px; }
  .btns > :global(.btn) { flex: none; }
  .btns > :global(.btn.full) { flex: 1; width: auto; min-width: 0; } /* the main one takes what the other leaves */
  .who { display: flex; align-items: center; gap: var(--s-3); text-align: left; }
  .give { flex: 1; min-width: 0; display: flex; border-radius: var(--r-full); background: var(--fill); }
  .give select { flex: 1; min-width: 0; min-height: 44px; padding: 0 var(--s-4); border: 0; appearance: none; background: none; color: var(--text); text-align: center; text-align-last: center; text-overflow: ellipsis; font: var(--type-label); }
  .evr { display: flex; align-items: center; gap: var(--s-2); }
  .evr > .who { flex: 1; min-width: 0; }
  .tx { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .tx b { font: 600 var(--fs-body)/1.3 var(--font-text); overflow-wrap: anywhere; }
  .tx i { font: 450 var(--fs-sub)/1.3 var(--font-text); font-style: normal; color: var(--text-3); overflow-wrap: anywhere; }
  .turn { flex: none; display: flex; color: var(--text-3); opacity: 0.6; transition: transform var(--t-base) var(--ease); }
  [aria-expanded='true'] .turn { transform: rotate(180deg); }
  .cb { display: flex; flex-direction: column; align-items: flex-start; gap: var(--s-2); }
  .cb > :global(.fld), .cb > .btns { align-self: stretch; }
  .cb p { font: 450 var(--fs-body)/1.45 var(--font-text); white-space: pre-wrap; }
  .ok { display: inline-flex; color: var(--success); }
  .slim { animation: settle 260ms var(--ease-spring); }
  @keyframes settle { from { opacity: 0; transform: scale(0.98); } }
  .done { display: flex; flex-direction: column; gap: var(--s-3); }
</style>
