<script lang="ts">
  // The app's own card, in Settings > About (it left Profile, Dec 10; Profile keeps one Feedback row; GitHub is About's
  // own row), its name the card's own head: its channel, the bugs-and-ideas group (the people who made it: MadeRow, at Profile's bottom). Rows like every other on the page: a label, a grey value, an arrow out; what a row is for, too long for a value, is its second line, whole.
  // On Android, first: the Google Play app's row until the person has opened it (the Play Store's page).
  // Helping (an offer) and supporting (the donate page) are one row, HelpSheet (the sponsors are on Made together); the main admin is not here, Admin knows him.
  import HeartHandshake from '@lucide/svelte/icons/heart-handshake';
  import Megaphone from '@lucide/svelte/icons/megaphone';
  import MessagesSquare from '@lucide/svelte/icons/messages-square';
  import LayoutReadout from '../../ui/LayoutReadout.svelte';
  import PlayMark from '../../ui/PlayMark.svelte';
  import { fiveTaps, layoutText } from '../../lib/entranceReadout';
  import { count } from '../../lib/stats';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { haptic, inPlayApp, onAndroid, openLink, openPlayStore } from '../../lib/tg';
  import { TALK } from '../../lib/feedback';
  import { session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';

  // the app's own Telegram: news in the channel, talk in the topics group (BUGS / IDEAS / QUESTIONS)
  const TG_NEWS = 'https://t.me/KBTUappNews';
  const go = (url: string) => { haptic.tap(); openLink(url); };
  const helpRow = () => { haptic.tap(); if (session.me?.student || !session.donate) sheets.helpUs(); else sheets.settings('donate'); };
  // the Android app's lasting way in (the entry sheet comes once in three weeks): on Android, until the person has opened
  // the installed app (here: inPlayApp; in Telegram: the account's androidApp); counted drawn once a launch, and tapped
  const play = $derived(onAndroid && !inPlayApp && !!session.me && !session.me.androidApp);
  $effect(() => { if (play && !drawn) { drawn = true; count('andr.row'); } });
  const playRow = () => { haptic.tap(); count('andr.rowgo'); openPlayStore('row'); };
  // five taps on the app's name: this phone's layout numbers, for a person whose screen is cut to copy and send
  let readout = $state('');
  const measure = fiveTaps(() => void layoutText().then((text) => (readout = text)));
  const taps = (el: HTMLElement) => { el.addEventListener('click', measure); return () => el.removeEventListener('click', measure); };
</script>

<script module lang="ts">
  let drawn = false; // once a launch, however often Profile is drawn
</script>

<Group>
    <h2 class="hd" {@attach taps}>{__APP_NAME__}</h2>
    {#if play}<Row icon={PlayMark} title={t('andr.row')} value={t('andr.rowSub')} accessory="external" onclick={playRow} />{/if}
    <!-- the channel and the group only for who isn't in them yet (server logic/appchats.py: the bot hears joins and leaves) -->
    {#if !session.me?.inChannel}<Row icon={Megaphone} title={t('app.channel')} value={t('app.channelSub')} accessory="external" onclick={() => go(TG_NEWS)} />{/if}
    {#if !session.me?.inGroup}<Row icon={MessagesSquare} title={t('app.group')} value={t('app.groupSub')} accessory="external" onclick={() => go(TALK)} />{/if}
    <!-- students make the app: one row for every way to help (HelpSheet: an offer, and the donate page); a guest, who
         can't send an offer, goes straight to the donate page -->
    <Row icon={HeartHandshake} title={t('help.title')} subtitle={t('help.rowSub')} accessory="chevron" onclick={helpRow} />
  </Group>
{#if readout}{#key readout}<div class="readout"><LayoutReadout text={readout} /></div>{/key}{/if}

<style>
  .readout { margin-top: var(--s-3); }
  /* the card's own head, inside it (as Clubs' cards): nothing loose on the ground */
  .hd { touch-action: manipulation; padding: 14px var(--s-4) 2px; font: 700 var(--fs-card)/1.2 var(--font-display); letter-spacing: -0.015em; }
</style>
