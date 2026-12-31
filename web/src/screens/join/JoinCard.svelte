<script lang="ts">
  // Look A of the app's asks to come into its Telegram chats (lib/state/join.svelte.ts): one quiet card in the page's
  // own flow, at the top of the Afisha (the channel, the group) or of the Forum (its channel, and where the app can
  // send them, the phone's notices). It covers nothing. On the Afisha it is put in only while the Afisha is away or
  // under a sheet, so nothing on the screen jumps and it is never the launch's first sight; on the Forum it is there
  // before the tab is first opened. Counted as drawn once the person is looking at its page. Either answer ends it.
  import TelegramMark from '../../ui/TelegramMark.svelte';
  import Button from '../../ui/Button.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { haptic, openLink } from '../../lib/tg';
  import { overlays, say, ui } from '../../lib/state/ui.svelte';
  import { joinAsk } from '../../lib/state/join.svelte';
  import { JOIN_URL, joinDrawn, joinSaid, type JoinKind } from './said';
  import { loadWebPush, pushOfferable, setWebPush } from '../../lib/webpush.svelte';

  let { kind }: { kind: JoinKind } = $props();
  const home = $derived(kind === 'forum' ? 'forum' : 'afisha');
  const WORDS = { channel: ['come.channel', 'come.channelSub'], group: ['come.group', 'come.groupSub'], forum: ['come.forum', 'come.forumSub'] } as const;
  let on = $state(false), gone = $state(false), drawn = $state(false), claiming = false;
  $effect(() => { if (!on && (kind === 'forum' || ui.tab !== home || overlays.length)) on = true; });
  const visible = () => ui.tab === home && !overlays.length && !ui.gate && !document.hidden;
  $effect(() => {
    if (on && !claiming && visible()) {
      claiming = true;
      void joinDrawn(kind, visible).then((ok) => { drawn = ok; gone = !ok; });
    }
  });
  // the phone's own notices: only where the server offers them and this app can send them (the home-screen app, push off)
  const notice = joinAsk.notice;
  $effect(() => { if (kind === 'forum' && notice) void loadWebPush(); });
  const phone = $derived(kind === 'forum' && !!notice && pushOfferable());

  function end(what: 'go' | 'no' | 'push') { haptic.tap(); joinSaid(kind, what); gone = true; }
  const go = () => { end('go'); openLink(JOIN_URL[kind]); };
  // the system's question comes with this tap, never before it
  function push() {
    void setWebPush(true).then((ok) => { if (!ok && Notification.permission === 'denied') say(t('set.pushDenied'), 'warning_3d'); }, () => say(t('common.error'), 'warning_3d'));
    end('push');
  }
</script>

{#if on && !gone}
  <section class="jc" aria-label={t(WORDS[kind][0])} style:visibility={drawn ? undefined : 'hidden'} inert={!drawn}>
    <span class="ic"><TelegramMark size={20} /></span>
    <div class="tx">
      <h2>{t(WORDS[kind][0])}</h2>
      <p>{t(WORDS[kind][1])}</p>
      <div class="acts">
        <Button kind="secondary" size="s" onclick={go}>{t(kind === 'forum' ? 'come.forumTg' : 'come.go')}</Button>
        {#if phone}<Button kind="secondary" size="s" onclick={push}>{t('come.phone')}</Button>{/if}
        <Button kind="plain" size="s" onclick={() => end('no')}>{t('come.no')}</Button>
      </div>
    </div>
  </section>
{/if}

<style>
  /* content, so solid: a card's surface and rim, the mark in a neutral circle (never a coloured tile) */
  .jc { display: flex; gap: var(--s-3); margin: 0 0 var(--s-3); padding: var(--s-4); border-radius: var(--r-l); background: var(--surface); box-shadow: var(--elev-1); color: var(--text);
    text-align: start; animation: jc-in var(--t-base) var(--ease) backwards; }
  @keyframes jc-in { from { opacity: 0; transform: translateY(-4px); } }
  .ic { flex: none; display: grid; place-items: center; width: var(--s-10); height: var(--s-10); border-radius: var(--r-full); background: var(--fill); }
  .tx { flex: 1; min-width: 0; }
  h2 { margin: 0; font: 600 var(--fs-body)/1.3 var(--font-text); letter-spacing: var(--track-body); }
  p { margin: 2px 0 0; font: var(--type-sub); color: var(--text-2); text-wrap: pretty; }
  .acts { display: flex; flex-wrap: wrap; align-items: center; gap: var(--s-2); margin-top: var(--s-3); }
  @media (prefers-reduced-motion: reduce) { .jc { animation: none; } }
</style>
