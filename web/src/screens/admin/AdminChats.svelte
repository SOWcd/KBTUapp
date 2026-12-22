<script lang="ts">
  // Admin → Chats: the directory's t.me links, for everyone or for a school and/or a course; a sheet of its own
  // in the admin hub. The admin says whose a chat is (then it shows on that
  // club's or school's page too; t.me/kbtusite is SITE's). Staff set what each chat is for (its section): the AI's
  // section shows marked unchecked until someone picks one.
  import { staffOnly } from '../../lib/state/staffGate.svelte';
  import ChevronsUpDown from '@lucide/svelte/icons/chevrons-up-down';
  import X from '@lucide/svelte/icons/x';
  import { api, ApiErr, CHAT_SECTIONS, type AdminOrg, type Chat, type ChatSection } from '../../lib/api';
  import { session } from '../../lib/state/session.svelte';
  import { say, type Overlay } from '../../lib/state/ui.svelte';
  import { loadInbox, phrase } from '../../lib/state/data.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/staff';
  import { haptic, openLink } from '../../lib/tg';
  import Sheet from '../../ui/Sheet.svelte';
  import TelegramMark from '../../ui/TelegramMark.svelte';
  import Button from '../../ui/Button.svelte';
  import Segmented from '../../ui/Segmented.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import ChatAvatar from '../../ui/ChatAvatar.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Section from '../../ui/Section.svelte';
  import Field from '../../ui/Field.svelte';
  import { fold } from '../../ui/fold';
  import { menu } from '../../ui/menu';
  import { schoolShort, shortOf } from '../../lib/short';

  let { overlay }: { overlay: Overlay } = $props();
  staffOnly(() => overlay, 'staff');
  let busy = $state(false);
  // ---- the chats directory: t.me links for everyone, or for a school and/or a course ----
  let chats = $state<Chat[] | null>(null);
  // suggested by students through the bot: Add puts it in the catalog, the cross declines it
  let pending = $state<Chat[]>([]);
  $effect(() => { api.chats().then((c) => { chats = c.all; pending = c.pending ?? []; }).catch(() => (chats = [])); });
  async function approve(c: Chat) {
    try { const x = await api.approveChat(c.id); pending = pending.filter((p) => p.id !== c.id); chats = [...(chats ?? []), x]; haptic.ok(); say(phrase('say.chatApproved'), 'party_popper_3d'); void loadInbox(); }
    catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
  async function decline(c: Chat) {
    try { await api.deleteChat(c.id); pending = pending.filter((p) => p.id !== c.id); haptic.soft(); say(t('say.chatDeclined'), 'waving_hand_3d_default'); void loadInbox(); }
    catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
  const admin = $derived(session.me?.role === 'admin');
  let orgs = $state<AdminOrg[]>([]);
  $effect(() => { if (admin) api.adminOrgs().then((l) => (orgs = l.sort((a, b) => a.name.localeCompare(b.name)))).catch(() => {}); });
  async function whose(c: Chat, id: number | null) {
    if ((c.org?.id ?? null) === id) return;
    try { const x = await api.setChatOrg(c.id, id); chats = (chats ?? []).map((y) => (y.id === c.id ? x : y)); haptic.ok(); }
    catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
  async function setSection(c: Chat, s: ChatSection) {
    if (c.section === s && !c.sectionAi) return;
    const put = (x: Chat) => { chats = (chats ?? []).map((y) => (y.id === x.id ? x : y)); pending = pending.map((y) => (y.id === x.id ? { ...y, ...x } : y)); };
    put({ ...c, section: s, sectionAi: false }); haptic.ok();
    try { put(await api.setChatSection(c.id, s)); } catch { put(c); haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
  function chooseSection(e: MouseEvent, c: Chat) {
    menu(e.currentTarget as Element, CHAT_SECTIONS.map((s) => ({
      label: t(`chats.sec.${s}`), checked: c.section === s, onselect: () => void setSection(c, s),
    })));
  }
  function chooseOrg(e: MouseEvent, c: Chat) {
    const current = c.org;
    menu(e.currentTarget as Element, [
      { label: t('oc.nobody'), checked: !current, onselect: () => void whose(c, null) },
      ...orgs.map((o) => ({ label: o.abbr || o.name, checked: current?.id === o.id, onselect: () => void whose(c, o.id) })),
      ...(current && !orgs.some((o) => current.id === o.id) ? [{ label: shortOf(current), checked: true, onselect: () => {} }] : []),
    ]);
  }
  // the group chats read for announcements (server groupfind.py), each with its switch
  let groups = $state<{ id: number; title: string; name: string; on: boolean }[]>([]);
  $effect(() => { if (admin) api.readGroups().then((l) => (groups = l)).catch(() => {}); });
  async function readGroup(g: (typeof groups)[number], on: boolean) {
    g.on = on; haptic.select();
    try { await api.readGroup(g.id, on); } catch { g.on = !on; haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
  let chatForm = $state(false);
  let nch = $state({ title: '', url: '', kind: 'group' as Chat['kind'], school: '', course: 0 });
  async function addChat(ev: Event) {
    ev.preventDefault();
    busy = true;
    try {
      const c = await api.addChat({ title: nch.title.trim(), url: nch.url.trim(), kind: nch.kind, school: nch.school.trim() || null, course: nch.course || null });
      chats = [...(chats ?? []), c]; chatForm = false; nch = { title: '', url: '', kind: 'group', school: '', course: 0 };
      haptic.ok(); say(sw('adm.chatAdded'), 'raising_hands_3d_default');
    } catch (e) { haptic.error(); say(e instanceof ApiErr && e.code === 'bad_input' ? sw('adm.chatBad') : e instanceof ApiErr && e.message === 'org' ? t('chats.why.org') : t('common.error'), 'warning_3d'); }
    finally { busy = false; }
  }
  async function dropChat(c: Chat) {
    try { await api.deleteChat(c.id); chats = (chats ?? []).filter((x) => x.id !== c.id); haptic.soft(); say(t('say.chatDropped'), 'file_cabinet_3d'); void loadInbox(); }
    catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
  }

</script>

{#snippet sec(c: Chat)}
  {@const value = t(`chats.sec.${c.section ?? 'other'}`)}
  <button type="button" class="pick" aria-label={sw('adm.chatSection') + ' · ' + value} aria-haspopup="menu" onclick={(ev) => chooseSection(ev, c)}>
    <span>{value}</span><ChevronsUpDown size={12} strokeWidth={2.4} />
  </button>
  <!-- the AI's own choice is marked until staff pick -->
  {#if c.sectionAi}<em class="aimark">{sw('adm.chatAi')}</em>{/if}
{/snippet}

<Sheet {overlay} icon={TelegramMark} full title={sw('cap.chats')}>
  <div class="page">
    {#if pending.length}
      <!-- suggested by students: what waits first -->
      <Section title={sw('adm.chatPending')} count={pending.length}>
        <div class="box">
          {#each pending as c (c.id)}
            <div class="cr">
              <ChatAvatar title={c.title} photo={c.photo} kind={c.kind} size={36} />
              <span class="tx">
                <!-- the link itself, so a look tells a real chat from a stray one -->
                <a class="tt" href={c.url} onclick={(e) => { e.preventDefault(); openLink(c.url); }}>{c.title}</a>
                <span class="st">{c.org ? `${t('oc.whose')}: ${shortOf(c.org)} · ` : ''}{c.url.includes('/+') ? sw('adm.chatInvite') + ' · ' : ''}{c.url.replace('https://', '')} · {t(`chats.${c.kind}`)}{c.members ? ' · ' + c.members : ''}</span>
                <span class="picks">{@render sec(c)}</span>
                <span class="acts"><Button kind="gray" size="s" onclick={() => decline(c)}>{sw('adm.chatDecline')}</Button><Button kind="primary" size="s" onclick={() => approve(c)}>{sw('adm.chatApprove')}</Button></span>
              </span>
            </div>
          {/each}
        </div>
      </Section>
    {/if}

    <!-- the catalog: each chat, what it is for, whose it is (the admin's to say) -->
    <Group footnote={sw('adm.chatsLead')}>
      {#each chats ?? [] as c (c.id)}
        <div class="cr">
          <ChatAvatar title={c.title} photo={c.photo} kind={c.kind} size={36} />
          <span class="tx">
            <span class="tt">{c.title}</span>
            {#if c.school || c.course}<span class="st">{schoolShort(c.school)}{c.course ? ' ' + t('chats.course', { n: c.course }) : ''}</span>{/if}
            <span class="picks">{@render sec(c)}
              {#if admin}
                {@const value = c.org ? shortOf(c.org) : t('oc.nobody')}
                <button type="button" class="pick" aria-label={t('oc.whose') + ' · ' + value} aria-haspopup="menu"
                  disabled={!orgs.length && !c.org} onclick={(ev) => chooseOrg(ev, c)}>
                  <span>{value}</span><ChevronsUpDown size={12} strokeWidth={2.4} />
                </button>
              {/if}</span>
          </span>
          <IconButton icon={X} kind="gray" size="s" label={t('cm.delete')} onclick={() => dropChat(c)} />
        </div>
      {/each}
      <Row tone="add" title={sw('adm.chatAdd')} onclick={() => { haptic.select(); chatForm = !chatForm; }} />
    </Group>

    {#if chatForm}
      <form class="new" novalidate onsubmit={addChat} transition:fold>
        <!-- type url: the phone's link keyboard, no capital first letter -->
        <Field label={sw('adm.chatUrl')} type="url" bind:value={nch.url} placeholder="https://t.me/…" />
        <Field label={sw('adm.chatTitle')} bind:value={nch.title} maxlength={80} />
        <Segmented items={(['group', 'forum', 'channel'] as const).map((k) => ({ value: k, label: t(`chats.${k}`) }))} bind:value={nch.kind} />
        <Field label={sw('adm.chatSchool')} bind:value={nch.school} maxlength={40} />
        <Group><Row title={sw('adm.chatCourse')} value={nch.course ? t('chats.course', { n: nch.course }) : t('chats.everyone')}
          menu={[0, 1, 2, 3, 4, 5, 6].map((n) => ({ label: n ? t('chats.course', { n }) : t('chats.everyone'), checked: nch.course === n, onselect: () => (nch.course = n) }))} /></Group>
        <div class="btns">
          <Button kind="gray" size="m" onclick={() => (chatForm = false)}>{t('common.cancel')}</Button>
          <Button kind="primary" size="m" full type="submit" loading={busy} disabled={!nch.url.trim()}>{sw('adm.chatAdd')}</Button>
        </div>
      </form>
    {/if}

    {#if groups.length}
      <Section title={sw('adm.groupReads')} count={groups.filter((g) => g.on).length}>
        <Group footnote={sw('adm.groupReadsLead')}>
          {#each groups as g (g.id)}
            <Row title={g.title} subtitle={g.name ? '@' + g.name : undefined} accessory="switch" checked={g.on} onchange={(on) => readGroup(g, on)} />
          {/each}
        </Group>
      </Section>
    {/if}
  </div>
</Sheet>

<style>
  .page { display: flex; flex-direction: column; gap: var(--s-5); }
  .box { display: flex; flex-direction: column; overflow: hidden; border-radius: var(--r-group); background: var(--surface); box-shadow: var(--elev-1); }
  /* a chat: its picture, its name and line, the pickers under them; the hairline starts where the name does */
  .cr { position: relative; display: flex; align-items: flex-start; gap: var(--s-3); padding: var(--s-3) var(--s-3) var(--s-3) var(--s-4); }
  .cr + .cr::before, .cr + :global(.row)::before { content: ''; position: absolute; top: 0; left: calc(var(--s-4) + 36px + var(--s-3)); right: 0; height: 0.5px; background: var(--separator); }
  .tx { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; padding-right: var(--s-2); }
  .tt { font: 600 var(--fs-body)/1.3 var(--font-text); letter-spacing: -0.008em; color: var(--text); overflow-wrap: anywhere; }
  .st { font: var(--type-sub); color: var(--text-3); overflow-wrap: anywhere; }
  .picks { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 3px; }
  .pick { display: inline-flex; align-items: center; gap: 2px; max-width: 100%; min-height: var(--tap); padding: 0 8px 0 10px; border-radius: var(--r-full); background: var(--fill); color: var(--text-2); font: var(--type-label); }
  .pick span { min-width: 0; max-width: 124px; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
  .pick :global(svg) { flex: none; opacity: 0.7; pointer-events: none; }
  .aimark { font: var(--type-sub); font-style: normal; color: var(--text-3); white-space: nowrap; }
  .acts { display: flex; gap: var(--s-2); margin-top: var(--s-2); }
  .new { display: flex; flex-direction: column; gap: var(--s-3); }
  .btns { display: flex; gap: var(--s-2); }
  .btns > :global(.btn) { flex: none; }
  .btns > :global(.btn.full) { flex: 1; width: auto; min-width: 0; }
</style>
