<script lang="ts">
  // Add a friend. My invite QR uses the same link as sharing (lib/friends): a friend points
  // the camera, taps "Add as a friend" on my card and we're friends. While the sheet is open it watches for a new friend,
  // shows them and celebrates. The same invite goes out as our bot's card (a line and a button; no bare links). Or:
  // look someone up by @username and send a request they answer.
  import { onDestroy } from 'svelte';
  import TelegramMark from '../../ui/TelegramMark.svelte';
  import { api, ApiErr, type FoundStudent, type PersonRef } from '../../lib/api';
  import { say, type Overlay } from '../../lib/state/ui.svelte';
  import { friendsChanged } from '../../lib/state/lists';
  import { t } from '../../lib/i18n/index.svelte';
  import { haptic } from '../../lib/tg';
  import { inviteUrl, shareInvite, watchFriends } from '../../lib/friends';
  import { session } from '../../lib/state/session.svelte';
  import { burst } from '../../ui/burst';
  import Sheet from '../../ui/Sheet.svelte';
  import UserPlus from '@lucide/svelte/icons/user-plus';
  import Button from '../../ui/Button.svelte';
  import Qr from '../../ui/Qr.svelte';
  import '../../lib/qrnow'; // its code in the first frame (lib/qr.svelte.ts)
  import Avatar from '../../ui/Avatar.svelte';
  import Field from '../../ui/Field.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import { schoolShort } from '../../lib/short';

  let { overlay, share = false, find: asked = '', replaces }: { overlay: Overlay; share?: boolean; find?: string; replaces?: number } = $props();

  const code = $derived(session.me?.referrals?.code ?? null);
  let joined = $state<PersonRef | null>(null); // who has just become my friend: on the plate for a few seconds
  // svelte-ignore state_referenced_locally
  if (share) void send(); // opened to share at once (the Friends sheet's invite)

  let quiet: ReturnType<typeof setTimeout> | undefined;
  const stop = watchFriends((person) => {
    joined = person;
    haptic.ok(); burst(); say(t('fr.accepted', { name: person.name }), 'partying_face_3d');
    friendsChanged();
    quiet = setTimeout(() => { joined = null; }, 3200);
  }, () => !!joined || overlay.closing);
  onDestroy(() => { stop(); clearTimeout(quiet); });

  async function send() {
    try { if (code) await shareInvite(); } catch { say(t('common.error'), 'warning_3d'); }
  }

  // ---- by @username ----
  // svelte-ignore state_referenced_locally
  let q = $state(asked);
  let found = $state<FoundStudent | null>(null);
  let miss = $state('');
  let looking = $state(false);
  let asking = $state(false);
  const line = $derived(found ? [found.course ? t('person.course', { n: found.course }) : '', schoolShort(found.school)].filter(Boolean).join(' · ') : '');
  async function find(ev?: SubmitEvent) {
    ev?.preventDefault();
    if (!q.trim()) { (ev?.currentTarget as HTMLFormElement | undefined)?.querySelector('input')?.focus(); return; }
    if (looking) return;
    looking = true; miss = ''; found = null;
    try { found = await api.findFriend(q.trim()); }
    catch (e) { miss = e instanceof ApiErr && e.code === 'bad_input' ? t('fr.badName') : e instanceof ApiErr && e.code === 'not_found' ? t('fr.notFound') : t('common.error'); }
    finally { looking = false; }
  }
  // svelte-ignore state_referenced_locally
  if (asked) void find(); // typed in the Friends sheet's search: its answer comes with the sheet
  // the row answers first (the speed rule): friends, or the request sent; an error puts it back
  async function ask() {
    const was = found;
    if (!was || asking) return;
    asking = true;
    const incoming = was.friendship === 'incoming';
    found = { ...was, friendship: incoming ? 'friends' : 'requested' };
    haptic.tap();
    try {
      const now = incoming ? (await api.answerFriend(was.person.id, true), 'friends' as const) : (await api.askFriend(was.person.id)).friendship;
      if (found?.person.id === was.person.id) found = { ...was, friendship: now };
      if (now === 'friends') { haptic.ok(); burst(); say(t('fr.accepted', { name: was.person.name }), 'partying_face_3d'); }
      else { haptic.ok(); say(t('person.requestSent'), 'raising_hands_3d_default'); }
      friendsChanged();
    } catch (e) {
      const closed = e instanceof ApiErr && e.code === 'closed';
      if (found?.person.id === was.person.id) found = { ...was, closed };
      haptic.error(); say(e instanceof ApiErr && e.code === 'rate_limited' ? t('fr.tooMany') : closed ? t('fr.closed') : t('common.error'), 'warning_3d');
    } finally { asking = false; }
  }
</script>

<Sheet {overlay} {replaces} icon={UserPlus} title={t('cap.addFriend')}>
  <div class="invite">
    <div class="plate theme-light">
      {#if joined}
        <span class="joined"><Avatar person={joined} size={72} tappable={false} /><b>{joined.name}</b><i>{t('fr.nowFriend')}</i></span>
      {:else if code}
        <Qr text={inviteUrl(code)} />
      {:else}
        <span class="wait" aria-hidden="true"></span>
      {/if}
    </div>
    <p class="cap fs-sub">{t('ref.qr')}</p>
    <Button kind="primary" size="l" onclick={send}>{#snippet icon()}<TelegramMark size={18} />{/snippet}{t('fr.send')}</Button>
  </div>

  <form class="find" onsubmit={find}>
    <Field label={t('fr.orUsername')} bind:value={q} placeholder="@username" autocomplete="off" enterkeyhint="search" maxlength={33} error={miss || undefined} exact>
      {#snippet trailing()}<Button kind="secondary" size="m" type="submit" loading={looking}>{t('fr.find')}</Button>{/snippet}
    </Field>
  </form>
  {#if found}
    {@const st = found.me ? t('fr.isMe') : found.friendship === 'friends' ? t('fr.already') : found.friendship === 'requested' ? t('person.requestSent') : found.closed ? t('fr.closed') : ''}
    <div class="hit"><Group>
      {#if st}<Row dense title={found.person.name} subtitle={line} value={st}>{#snippet lead()}<Avatar person={found!.person} size={40} />{/snippet}</Row>
      {:else}<Row dense title={found.person.name} subtitle={line}>{#snippet lead()}<Avatar person={found!.person} size={40} />{/snippet}
        {#snippet trailing()}<Button kind="secondary" size="s" loading={asking} onclick={ask}>{found!.friendship === 'incoming' ? t('fr.accept') : t('fr.add')}</Button>{/snippet}</Row>{/if}
    </Group></div>
  {/if}
</Sheet>

<style>
  .invite { display: grid; justify-items: center; gap: var(--s-3); padding-block: var(--s-2) var(--s-5); }
  /* The white quiet zone is part of the code's scanning surface in both themes. */
  .plate { width: min(100%, 184px); aspect-ratio: 1; padding: var(--s-5); border-radius: var(--r-l); background: var(--on-accent);
    box-shadow: var(--elev-1); display: grid; place-items: center; }
  .wait { width: 100%; height: 100%; border-radius: var(--r-xs); background: var(--fill); }
  .joined { display: grid; justify-items: center; gap: var(--s-2); color: var(--text); text-align: center; overflow-wrap: anywhere; }
  .joined b { font: var(--type-heading); letter-spacing: var(--track-heading); }
  .joined i { font: var(--type-sub); font-style: normal; color: var(--success-text); }
  .cap { color: var(--text-2); text-align: center; text-wrap: balance; }
  .find { border-top: 0.5px solid var(--separator); padding-top: var(--s-4); }
  .hit { margin-top: var(--s-3); }
</style>
