<script lang="ts">
  // The org's Telegram chats on its page: its Vice+ add them by @name, a link or an
  // invite link, pick the main channel (the page's Subscribe button) and add our bot, which keeps each card current.
  // Saved here at once, not with the profile's Save, like the short links.
  import Ellipsis from '@lucide/svelte/icons/ellipsis';
  import Unlink from '@lucide/svelte/icons/unlink';
  import Trash2 from '@lucide/svelte/icons/trash-2';
  import { api, ApiErr, type ChatRoles, type Id, type StudioChat, type SwearRow, type WaitingChat } from '../../lib/api';
  import { bdayApi } from '../../lib/api/bday';
  import { say, open, ui } from '../../lib/state/ui.svelte';
  import { session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t, tn } from '../../lib/i18n/index.svelte';
  import { compact, addBotLink } from '../../lib/chats';
  import { mayViceTeam } from '../../lib/perms';
  import { haptic, openLink } from '../../lib/tg';
  import { bw } from '../../lib/i18n/bday';
  import Button from '../../ui/Button.svelte';
  import ChatAvatar from '../../ui/ChatAvatar.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Pane from '../../ui/Pane.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';
  import UserCog from '@lucide/svelte/icons/user-cog';
  import IconButton from '../../ui/IconButton.svelte';
  import Field from '../../ui/Field.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import type { MenuItem } from '../../ui/menu';
  import ChatTree from './ChatTree.svelte';
  import { moved } from '../../lib/chattree';
  import type { ChatTree as Tree, TreeChat } from '../../lib/api';

  // n: how many are linked (the profile's row says it)
  let { org, n = $bindable() }: { org: Id; n?: number } = $props();
  const mayFollow = $derived(session.me?.role === 'admin' || mayViceTeam(session.me?.memberships.find((m) => m.org.id === org)));
  let chats = $state<StudioChat[]>([]);
  // chats I made our bot an admin in before opening Studio (any order works): mine to link here, ten minutes
  let waits = $state<WaitingChat[]>([]);
  const load = () => {
    void api.waitingChats(org).then((l) => (waits = l)).catch(() => {});
    return api.orgChats(org).then((l) => (chats = keep(l))).catch(() => {});
  };
  async function linkWait(w: WaitingChat) {
    if (!(await sheets.ask({ title: t('oc.waitAsk', { title: w.title }), ok: t('oc.waitLink'), cancel: t('common.cancel') }))) return;
    waits = waits.filter((x) => x !== w);
    try { chats = keep(await api.linkWaitingChat(org, w.id)); haptic.ok(); }
    catch (e) {
      haptic.error();
      const why = !(e instanceof ApiErr) ? 'common.error' : e.code === 'unavailable' ? 'chats.why.later' : e.message === 'rights' ? 'oc.why.rights'
        : e.message === 'taken' ? 'oc.why.taken' : 'common.error';
      say(t(why as 'common.error'), 'pleading_face_3d');
      void load();
    }
  }
  $effect(() => { void load(); });
  // the club's groups as a tree (lib/chattree.ts): placing one is a label only, the club's list follows its main group by its own tap (follow)
  let tree = $state<Tree | null>(null);
  const loadTree = () => api.chatTree(org).then((x) => (tree = x)).catch(() => {});
  $effect(() => { void chats.length; void loadTree(); });
  let placing = false; // one placement at a time: a later one's answer can't be undone by an earlier one's rollback
  async function setPlace(c: TreeChat, place: 'main' | 'dept' | 'other' | null, tag?: Id) {
    if (!tree || placing) return;
    placing = true;
    const was = tree;
    tree = moved(tree, c, place, tag);
    haptic.select();
    try { tree = await api.placeChat(org, c.id as Id, place, tag); }
    catch (e) {
      tree = was;
      haptic.error();
      say(t(e instanceof ApiErr && e.message === 'synced' ? 'ct.whySynced' : e instanceof ApiErr && e.message === 'main' ? 'ct.whyMain' : 'common.error'), 'warning_3d');
    } finally { placing = false; }
  }
  async function follow(c: TreeChat, on: boolean) {
    if (placing || on && !(await sheets.ask({ title: t('ct.followAsk'), text: t('ct.followText'), ok: t('ct.follow'), cancel: t('common.cancel') }))) return;
    placing = true;
    try { tree = await api.followChat(org, c.id as Id, on); haptic.ok(); }
    catch (e) { haptic.error(); say(t(e instanceof ApiErr && e.message === 'rights' ? 'oc.why.rights' : e instanceof ApiErr && e.message === 'taken' ? 'oc.why.taken' : 'common.error'), 'warning_3d'); }
    finally { placing = false; }
  }
  function placeMenu(c: TreeChat): MenuItem[] {
    if (!tree || c.id == null || placing) return [];
    if (c.by === 'sync') {
      if (!mayFollow) return [];
      return [...(c.sync === 'paused' ? [{ label: t('ct.follow'), onselect: () => follow(c, true) }] : []),
        { label: t('ct.followOff'), icon: Unlink, onselect: () => follow(c, false) }];
    }
    const g = c.guess;
    const pick = (label: string, place: 'main' | 'dept' | 'other', tag?: Id) => ({ label, place, tag, likely: g?.place === place && (place !== 'dept' || g.tag === tag) });
    const opts = [pick(t('ct.toMain'), 'main'), ...tree.depts.map((d) => pick(t('ct.toDept', { name: d.name }), 'dept', d.id)), pick(t('ct.toOther'), 'other')]
      .sort((a, b) => Number(b.likely) - Number(a.likely)); // the likely place first: one tap for the leader who added the bot
    const items: MenuItem[] = opts.map((o) => ({ label: o.likely ? t('ct.likely', { x: o.label }) : o.label, checked: c.place === o.place && (o.place !== 'dept' || c.tag === o.tag),
      onselect: () => setPlace(c, o.place, o.tag) }));
    if (mayFollow && c.bot && tree.main?.sync !== 'on') items.push({ label: t('ct.follow'), onselect: () => follow(c, true) });
    if (c.by === 'hand') items.push({ label: t('ct.unplace'), onselect: () => setPlace(c, null) });
    return items;
  }
  // back from Telegram's picker: the chat our bot was just added to shows up (the bot links it)
  $effect(() => {
    let wait: ReturnType<typeof setTimeout> | undefined; // one load per return, none after the sheet closed
    const back = () => { clearTimeout(wait); if (!document.hidden) wait = setTimeout(load, 1500); };
    document.addEventListener('visibilitychange', back);
    return () => { clearTimeout(wait); document.removeEventListener('visibilitychange', back); };
  });
  let picking = $state<'group' | 'channel' | null>(null);
  async function pick(kind: 'group' | 'channel') {
    picking = kind;
    try { const { url } = await api.pickOrgChat(org, kind); haptic.tap(); openLink(url); }
    catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
    finally { picking = null; }
  }
  let byLink = $state(false);
  // a change here shows on Studio's channel tile at once (it reads my memberships, loaded with the app)
  function keep(l: StudioChat[]): StudioChat[] {
    const mine = session.me?.memberships.find((x) => x.org.id === org);
    const c = l.find((x) => x.main);
    if (mine && mine.channel !== undefined) mine.channel = c ? { title: c.title, mirror: c.mirror && c.kind === 'channel' && !c.closed } : null;
    n = l.length;
    return l;
  }

  let link = $state('');
  let busy = $state(false);
  async function add(ev: Event) {
    ev.preventDefault();
    busy = true;
    try { chats = keep(await api.addOrgChat(org, link.trim())); link = ''; haptic.ok(); }
    catch (e) {
      haptic.error();
      const why = !(e instanceof ApiErr) ? 'common.error' : e.code === 'unavailable' ? 'chats.why.later' : e.message === 'notchat' ? 'chats.why.notchat'
        : e.message === 'taken' ? 'oc.why.taken' : e.message === 'catalog' ? 'oc.why.catalog' : e.message === 'limit' ? 'oc.why.limit' : e.code === 'bad_input' ? 'chats.why.bad' : 'common.error';
      say(t(why as 'common.error'), 'pleading_face_3d');
    } finally { busy = false; }
  }
  async function main(c: StudioChat) {
    try { chats = keep(await api.mainOrgChat(org, c.id)); haptic.select(); }
    catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
  async function mirror(c: StudioChat, on: boolean) {
    try { chats = keep(await api.mirrorOrgChat(org, c.id, on)); haptic.select(); }
    catch (e) { haptic.error(); say(t(e instanceof ApiErr && e.message === 'nobot' ? 'oc.why.nobot' : 'common.error'), 'warning_3d'); } // our bot an admin there proves the channel is the club's
  }
  // the news from a forum group's topic instead of the channel (0: the group picked, its topic not yet); the row moves at once
  const src = $derived(chats.find((c) => c.news != null));
  async function news(c: StudioChat, topic: number | null) {
    const was = chats;
    chats = chats.map((x) => ({ ...x, news: x.id === c.id ? topic : topic === null ? x.news : null }));
    haptic.select();
    try { chats = keep(await api.newsOrgChat(org, c.id, topic)); }
    catch { chats = was; haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
  // a group's swear filter (its President or Vice; the bot must be able to delete and restrict there) and 30 days of it
  let report = $state<SwearRow[]>([]);
  $effect(() => { api.swearReport(org).then((r) => (report = r)).catch(() => {}); });
  const groups = $derived(chats.filter((c) => c.bot && (c.kind === 'group' || c.kind === 'forum')));
  async function swear(c: StudioChat, on: boolean) {
    c.swear = on;
    try { chats = keep(await api.swearOrgChat(org, c.id, on)); haptic.select(); }
    catch (e) {
      c.swear = !on;
      haptic.error();
      const miss = e instanceof ApiErr && e.message === 'rights' ? (e.data.missing as StudioChat['swearMiss']) : null;
      say(miss ? lacks(miss) : t('common.error'), 'warning_3d');
    }
  }
  // birthday greetings in a group (server logic/bday.py), while the feature is on: which of them greet
  let greets = $state<Id[] | null>(null);
  $effect(() => { if (session.me?.bday) bdayApi.orgBday(org).then((l) => (greets = l)).catch(() => {}); });
  async function greet(c: StudioChat, on: boolean) {
    const was = greets ?? [];
    greets = on ? [...was, c.id] : was.filter((x) => x !== c.id);
    try { greets = await bdayApi.putOrgBday(org, c.id, on); haptic.select(); }
    catch (e) {
      greets = was;
      haptic.error();
      const why = e instanceof ApiErr ? e.message : '';
      say(why === 'rights' || why === 'taken' ? bw(why) : t('common.error'), 'warning_3d');
    }
  }
  // a group's admins against the club's roles (read-only, asked of Telegram as it opens); a person: their row in Team
  let roles = $state<ChatRoles | null>(null);
  let asked = 0; // the latest group opened: an earlier answer arriving late is dropped
  function rolesOf(c: StudioChat) {
    const mine = ++asked;
    roles = null;
    haptic.tap();
    open(Pane, { title: c.title, icon: UserCog, children: rolesPage });
    api.chatRoles(org, c.id).then((r) => { if (mine === asked) roles = r; }).catch(() => { if (mine === asked) roles = { state: 'unavailable' }; });
  }
  // who may call everyone (/all) in a group: its club roles too, or its Telegram admins alone
  const toTeam = (id: Id | null) => { ui.club = org; sheets.team(id ?? undefined); };
  const lacks = (miss: StudioChat['swearMiss']) => t('oc.swearRights', { rights: miss.map((r) => t(`oc.right.${r}`)).join(', ') });
  const mask = (s: string) => (s.length < 3 ? s : s[0] + '*'.repeat(s.length - 2) + s.at(-1));
  const why = (r: SwearRow) => [r.stems.map(mask).join(', '), r.mutes ? t('oc.swearMuted', { n: r.mutes }) : ''].filter(Boolean).join(' · ');
  async function drop(c: StudioChat) {
    if (!(await sheets.ask({ title: t('oc.dropAsk', { title: c.title }), ok: t('oc.drop'), cancel: t('common.cancel'), danger: true }))) return;
    try { chats = keep(await api.dropOrgChat(org, c.id)); haptic.warn(); }
    catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
  // a channel counts subscribers, a group members, as Telegram says
  const count = (c: StudioChat) => (c.members ? tn(c.kind === 'channel' ? 'clubs.subscribers' : 'chats.members', c.members).replace(String(c.members), compact(c.members)) : '');
  const line = (c: StudioChat) => [c.main ? t('oc.main') : t(`chats.${c.kind}`), count(c), c.closed && t('oc.closed'), c.bot && t('oc.bot')].filter(Boolean).join(' · ');
  const mainOne = $derived(chats.find((c) => c.main));
  const more = (c: StudioChat): MenuItem[] => [
    ...(c.kind === 'channel' && !c.closed && !c.main ? [{ label: t('oc.makeMain'), onselect: () => main(c) }] : []),
    { label: t('oc.drop'), icon: Trash2, destructive: true, onselect: () => drop(c) },
  ];
</script>

<div class="oc">
  {#if tree && tree.groups}
    <Group caption={t('ct.title')} footnote={t('ct.note')}><ChatTree {tree} onplace={placeMenu} /></Group>
  {/if}
  {#if waits.length}
    <Group caption={t('oc.wait')} footnote={t('oc.waitNote')}>
      {#each waits as w (w.id)}
        <Row dense title={w.title} subtitle={t(`chats.${w.kind}`)}>
          {#snippet lead()}<ChatAvatar title={w.title} photo={null} kind={w.kind} size={36} />{/snippet}
          {#snippet trailing()}<Button kind="tinted" size="s" onclick={() => linkWait(w)}>{t('oc.waitLink')}</Button>{/snippet}
        </Row>
      {/each}
    </Group>
  {/if}
  <Group footnote={t('oc.studioNote') + (chats.some((c) => !c.bot) ? ' ' + t('oc.botNote') : '') + (chats.some((c) => c.bot && c.kind === 'group') ? ' ' + t('oc.allNote') : '')}>
    {#each chats as c (c.id)}
      <Row dense title={c.title} subtitle={line(c)}>
        {#snippet lead()}<ChatAvatar title={c.title} photo={c.photo} kind={c.kind} size={36} />{/snippet}
        {#snippet trailing()}
          {#if !c.bot}<Button kind="tinted" size="s" onclick={() => openLink(addBotLink(c))}>{t('oc.addBot')}</Button>{/if}
          <IconButton icon={Ellipsis} label={t('common.more')} kind="plain" size="s" menu={more(c)} />
        {/snippet}
      </Row>
    {/each}
    <!-- Telegram's own picker: our bot is added there as an admin and links the chat (no typing @names) -->
    <Row tone="add" title={t('oc.pickGroup')} disabled={!!picking} onclick={() => pick('group')} />
    <Row tone="add" title={t('oc.pickChannel')} disabled={!!picking} onclick={() => pick('channel')} />
    {#if !byLink}<Row tone="add" title={t('oc.byLink')} onclick={() => (byLink = true)} />{/if}
  </Group>
  {#if mainOne || groups.length}
    <!-- the club's news: the main channel's posts (on by linking it, off here), or a forum group's
         announcements topic instead (server mirror.py), for clubs that have no channel -->
    <Group footnote={!src ? t('oc.mirrorNote') : src.topics.length ? t('oc.topicNote') : t('oc.topicWait')}>
      {#if groups.length}
        <Row title={t('oc.newsFrom')} value={src?.title ?? mainOne?.title} menu={[
          ...(mainOne ? [{ label: t('oc.newsChannel', { title: mainOne.title }), checked: !src, onselect: () => { if (src) void news(src, null); } }] : []),
          ...groups.map((g) => ({ label: t('oc.newsGroup', { title: g.title }), checked: g === src, onselect: () => { if (g !== src) void news(g, 0); } })),
        ]} />
      {/if}
      {#if src}
        {@const s = src}
        <Row title={t('oc.topic')} value={s.topics.find((x) => x.id === s.news)?.title ?? t('oc.topicPick')} disabled={!s.topics.length}
          menu={s.topics.map((x) => ({ label: x.title, checked: x.id === s.news, onselect: () => news(s, x.id) }))} />
      {:else if mainOne}
        <Row title={t('oc.mirror')} accessory="switch" checked={mainOne.mirror} onchange={(on) => mirror(mainOne, on)} />
      {/if}
    </Group>
  {/if}
  {#if groups.length}
    <Group caption={t('oc.swear')} footnote={t('oc.swearNote')}>
      {#each groups as c (c.id)}<Row title={c.title} subtitle={c.swear && c.swearMiss.length ? lacks(c.swearMiss) : undefined} accessory="switch" checked={c.swear} onchange={(on) => swear(c, on)} />{/each}
    </Group>
    {#if greets}
      {@const on = greets}
      <Group caption={bw('org')} footnote={bw('runNote')}>
        {#each groups as c (c.id)}<Row title={c.title} accessory="switch" checked={on.includes(c.id)} onchange={(v) => greet(c, v)} />{/each}
      </Group>
    {/if}
    <Group caption={t('oc.roles')} footnote={t('oc.rolesNote')}>
      {#each groups as c (c.id)}<Row title={c.title} accessory="chevron" onclick={() => rolesOf(c)} />{/each}
    </Group>
  {/if}
  {#if report.length}
    <Group caption={t('oc.swearLog')}>
      {#each report as r, i (i)}<Row dense title={r.person?.name ?? t('oc.swearSomeone')} subtitle={why(r)} value={String(r.warns)} />{/each}
    </Group>
  {/if}
  {#if byLink}<form class="add" onsubmit={add}>
    <!-- engine: Field's autocapitalize / spellcheck (a @username is typed as is) -->
    <Field label={t('oc.link')} bind:value={link} maxlength={200} placeholder="@kbtu_club" autocomplete="off" enterkeyhint="done" />
    <Button kind="secondary" size="m" type="submit" loading={busy} disabled={link.trim().length < 4}>{t('oc.add')}</Button>
  </form>{/if}
</div>

{#snippet rolesPage()}
  {#if !roles}<Skeleton n={3} />
  {:else if roles.state !== 'ok'}<EmptyState title={t(`oc.rolesWhy.${roles.state}`)} />
  {:else if !roles.admins?.length && !roles.others && !roles.leaders?.length}<EmptyState tone="success" title={t('oc.rolesMatch')} />
  {:else}
    <div class="oc">
      {#if roles.admins?.length || roles.others}
        <Group caption={t('oc.rolesAdmins')} footnote={roles.others ? t('oc.rolesOthers', { n: roles.others }) : undefined}>
          {#each roles.admins ?? [] as p, i (i)}<Row dense title={p.name} subtitle={p.id ? undefined : t('oc.rolesOutside')} accessory="chevron" onclick={() => toTeam(p.id)} />{/each}
        </Group>
      {/if}
      {#if roles.leaders?.length}
        <Group caption={t('oc.rolesLeaders')} footnote={roles.capped ? t('oc.rolesCapped') : undefined}>
          {#each roles.leaders as p (p.id)}<Row dense title={p.name} subtitle={t(p.inGroup ? 'oc.rolesInGroup' : 'oc.rolesNotInGroup')} accessory="chevron" onclick={() => toTeam(p.id)} />{/each}
        </Group>
      {/if}
    </div>
  {/if}
{/snippet}

<style>
  .oc { display: flex; flex-direction: column; gap: var(--gap-group); }
  .add { display: flex; flex-direction: column; gap: var(--s-2); }
</style>
