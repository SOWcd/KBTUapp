<script lang="ts">
  // Look B of the app's asks to come into its Telegram chats (lib/state/join.svelte.ts): a short sheet, one of the
  // launch's moments (it waits until nothing is open; none on this phone's first launch). What is there, in plain
  // rows; one button to Telegram and a "No, thanks" that is kept for good. The Forum's sheet is a choice of two rows:
  // its Telegram channel, or the phone's own notices where the app can send them (the system asks after that tap).
  // Left by Back with no answer: no "no", but the ask is spent.
  import { onMount, tick, untrack } from 'svelte';
  import Sparkles from '@lucide/svelte/icons/sparkles';
  import Vote from '@lucide/svelte/icons/vote';
  import Bug from '@lucide/svelte/icons/bug';
  import Lightbulb from '@lucide/svelte/icons/lightbulb';
  import MessageCircleQuestionMark from '@lucide/svelte/icons/message-circle-question-mark';
  import Bell from '@lucide/svelte/icons/bell';
  import TelegramMark from '../../ui/TelegramMark.svelte';
  import Sheet from '../../ui/Sheet.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Button from '../../ui/Button.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { api } from '../../lib/api';
  import { haptic, inTelegram, openLink } from '../../lib/tg';
  import { close, say, type Overlay } from '../../lib/state/ui.svelte';
  import { joinAsk } from '../../lib/state/join.svelte';
  import { JOIN_URL, joinSaid, type JoinKind } from './said';
  import { loadWebPush, pushOfferable, setWebPush } from '../../lib/webpush.svelte';

  type Chat = Exclude<JoinKind, 'forum'>;
  let { overlay, kind, kinds }: { overlay: Overlay; kind?: JoinKind; kinds?: Chat[] } = $props();
  const HEAD = { channel: ['come.channel', 'come.channelSub'], group: ['come.group', 'come.groupSub'], forum: ['come.forum', 'come.forumSub'] } as const;
  const notice = joinAsk.notice;
  onMount(() => {
    if (kinds) void api.joinSaid(undefined, 'show', true).catch(() => {});
    else if (kind === 'forum' && notice) void loadWebPush();
  });
  const phone = $derived(kind === 'forum' && !!notice && pushOfferable());

  let tapped = $state<Chat[]>([]);
  let offerRows: HTMLDivElement | undefined;
  const remaining = $derived(kinds?.filter((k) => !tapped.includes(k)));
  $effect(() => {
    if (overlay.closing && remaining?.length) untrack(() => { void api.joinSaid(undefined, 'no', true).catch(() => {}); });
  });
  function openChat(chat: Chat, event: MouseEvent) {
    if (tapped.includes(chat)) return;
    const focused = event.currentTarget === document.activeElement;
    haptic.tap();
    tapped = [...tapped, chat];
    void api.joinSaid(chat, 'go', true).catch(() => {});
    openLink(JOIN_URL[chat], !inTelegram);
    if (!remaining?.length) close(overlay.id);
    else if (focused) void tick().then(() => offerRows?.querySelector('button')?.focus({ preventScroll: true }));
  }

  function end(what: 'go' | 'no' | 'push') {
    haptic.tap();
    if (kind) joinSaid(kind, what);
    close(overlay.id);
  }
  const go = () => { if (kind) { end('go'); openLink(JOIN_URL[kind]); } };
  function push() {
    void setWebPush(true).then((ok) => { if (!ok && Notification.permission === 'denied') say(t('set.pushDenied'), 'warning_3d'); }, () => say(t('common.error'), 'warning_3d'));
    end('push');
  }
</script>

<Sheet {overlay} icon={TelegramMark} title={t('come.cap')}>
  {#if remaining}
    <div bind:this={offerRows}>
      <Group>
        {#each remaining as chat (chat)}
          <Row title={t(HEAD[chat][0])} subtitle={t(HEAD[chat][1])} accessory="external" onclick={(event) => openChat(chat, event)} />
        {/each}
      </Group>
    </div>
  {:else if kind}
    <div class="js">
      <h2 class="t-h2">{t(HEAD[kind][0])}</h2>
      {#if kind === 'forum'}
        <p class="t-callout">{t('come.forumSub')}</p>
        <Group>
          <Row icon={TelegramMark} title={t('come.forumTg')} value={t('come.forumTgSub')} accessory="external" onclick={go} />
          {#if phone}<Row icon={Bell} title={t('come.phone')} value={t('come.phoneSub')} accessory="chevron" onclick={push} />{/if}
        </Group>
      {:else if kind === 'channel'}
        <Group>
          <Row icon={Sparkles} title={t('come.channel1')} accessory="none" />
          <Row icon={Vote} title={t('come.channel2')} accessory="none" />
        </Group>
      {:else}
        <Group>
          <Row icon={Bug} title={t('come.group1')} accessory="none" />
          <Row icon={Lightbulb} title={t('come.group2')} accessory="none" />
          <Row icon={MessageCircleQuestionMark} title={t('come.group3')} accessory="none" />
        </Group>
      {/if}
    </div>
  {/if}
  {#snippet footer()}
    <div class="acts">
      {#if kind && kind !== 'forum'}<Button size="l" full lit onclick={go}>{#snippet icon()}<TelegramMark size={20} />{/snippet}{t('come.go')}</Button>{/if}
      <Button kind="plain" full onclick={() => end('no')}>{t('come.no')}</Button>
    </div>
  {/snippet}
</Sheet>

<style>
  .js { display: flex; flex-direction: column; gap: var(--s-4); padding: var(--s-1) 0 var(--s-2); }
  h2 { margin: 0 var(--s-1); }
  p { margin: calc(-1 * var(--s-2)) var(--s-1) 0; color: var(--text-2); text-wrap: pretty; }
  .acts { display: flex; flex-direction: column; gap: var(--s-1); }
</style>
