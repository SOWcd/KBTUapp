<script lang="ts">
  // A page pushed in from the right (ui/Pane) from the settings under my lanyard (Me), the phone's own way: short
  // groups under small captions, several rows to a card, one line under a group only where its labels do not say it.
  // Notifications (where they arrive and this device, then the switches group by group); About me (my data, each its own row: the name a page deeper,
  // the student ID, school, course, city, phone pages); Privacy (whether friends see where I'm going, my city; who
  // sees what; the policy; deleting the account) and About
  // (the app's card, the web app's own rows, the papers).
  // A row that leaves the app (the browser, Telegram) ends in ↗, one that stays in it in ›.
  import SettingsIdentity from './SettingsIdentity.svelte';
  import SettingsDonate from './SettingsDonate.svelte';
  import { copyText } from '../../ui/copy';
  import Lock from '@lucide/svelte/icons/lock';
  import Settings from '@lucide/svelte/icons/settings';
  import Bell from '@lucide/svelte/icons/bell';
  import Info from '@lucide/svelte/icons/info';
  import Phone from '@lucide/svelte/icons/phone';
  import MapPin from '@lucide/svelte/icons/map-pin';
  import GraduationCap from '@lucide/svelte/icons/graduation-cap';
  import User from '@lucide/svelte/icons/user';
  import HandHeart from '@lucide/svelte/icons/hand-heart';
  import { say, type Overlay } from '../../lib/state/ui.svelte';
  import { dateInput } from '../../lib/time';
  import { session, loadMe, saveSwitch, areaOn } from '../../lib/state/session.svelte';
  import { onMount } from 'svelte';
  import { data, phrase } from '../../lib/state/data.svelte';
  import { loadMyCard, loadCredits, loadFriends, loadBoard } from '../../lib/state/lists';
  import { loadMedalRanking } from '../../lib/state/medalRanking.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { api, ApiErr, type MyMark, type MyMarks } from '../../lib/api';
  import { qualityName } from '../../lib/marks';
  import { inner } from '../../lib/perms';
  import { t, i18n, type Key } from '../../lib/i18n/index.svelte';
  import { cw } from '../../lib/i18n/club';
  import { MAIL } from '../../lib/feedback';
  import { inApp } from '../../lib/native';
  import { haptic, inTelegram, on, openLink, openTelegramLink, telegramAppLink } from '../../lib/tg';
  import Pane from '../../ui/Pane.svelte';
  import Group from '../../ui/Group.svelte';
  import SettingsList from './SettingsList.svelte';
  import AppCard from './AppCard.svelte';
  import Send from '@lucide/svelte/icons/send';
  import Share from '@lucide/svelte/icons/share';
  import RotateCw from '@lucide/svelte/icons/rotate-cw';
  import Row from '../../ui/Row.svelte';
  import { shownNotifications, notificationGroups, cityShown, gpaQuestKinds, type notificationSettings } from './notificationSettings';
  import { loadWebPush, setWebPush, offerWebPush, webPush } from '../../lib/webpush.svelte';
  import { answerCredits } from '../../lib/credits';
  import { setReportConsent } from '../../lib/reports';
  import { setKriGoogle } from '../../lib/kriGoogle';
  type Part = 'last' | 'first' | 'middle';
  type Kind = 'app' | 'me' | 'notify' | 'gq' | 'name' | 'privacy' | 'phone' | 'city' | 'school' | 'course' | Part | 'sees' | 'about' | 'donate';
  let { overlay, kind }: { overlay: Overlay; kind: Kind } = $props();
  const TITLE: Record<Kind, [Key, typeof Lock]> = { app: ['me.settings', Settings], me: ['set.aboutMe', User], notify: ['me.notifications', Bell], gq: ['gq.name', Bell], name: ['set.name', User], privacy: ['set.privacy', Lock], phone: ['pd.phone', Phone], city: ['pd.city', MapPin],
    school: ['look.school', GraduationCap], course: ['pd.course', GraduationCap], last: ['login.lastName', User], first: ['login.firstName', User], middle: ['pd.middle', User],
    sees: ['cap.visibility', Lock], about: ['cap.about', Info], donate: ['cap.support', HandHeart] };
  const me = $derived(session.me);
  const reportLog = $derived(session.reportLog?.owner === me?.id ? session.reportLog?.entries : undefined);

  // what my clubs note about me (lib/marks.ts), each with my switch: off, nobody else sees it; and my yes to showing them
  // to clubs I apply to (server marks.CONSENT), off unless I said yes
  let marks = $state<MyMarks>({ marks: [], shown: null });
  const student = $derived(!!session.me?.student); // known once /api/me is in (a cold deep link opens here before it)
  $effect(() => { if (kind === 'privacy' && student) api.myMarks().then((x) => (marks = x)).catch(() => {}); });
  async function hideMark(x: MyMark, shown: boolean) {
    haptic.tap();
    x.hidden = !shown;
    try { marks = await api.hideMark(x.org.id, x.quality, !shown); }
    catch { x.hidden = shown; say(t('common.error'), 'warning_3d'); }
  }
  async function showMarks(on: boolean) {
    haptic.tap();
    const was = marks.shown;
    marks.shown = on;
    try { marks = await api.showMarks(on); }
    catch { marks.shown = was; say(t('common.error'), 'warning_3d'); }
  }
  onMount(() => {
    void loadMe();  // my current club memberships and switches
    if (kind === 'notify') {
      void loadWebPush();
      return on('activated', () => void loadMe(true));
    }
  });

  // this device's push: on asks the consent's own words first (the question's yes is the tap that subscribes), off is
  // at once. The switch shows what is saved
  async function pushChanged(on: boolean) {
    haptic.tap();
    if (on) {
      undo++;
      if (typeof Notification !== 'undefined' && Notification.permission === 'denied') say(t('set.pushDenied'), 'warning_3d');
      else await offerWebPush(t('set.pushAsk'));
      return;
    }
    try { if (await setWebPush(false)) void loadMe(true); }
    catch { say(t('common.error'), 'warning_3d'); }
  }

  // a switch saves at once and puts itself back if the server says no
  // (quiet: no toast, the label says it all: whether friends see where I'm going)
  let undo = $state(0); // the reports' consent switch, redrawn as it was after a "no" in its question
  // a yes to a site taken back at once (its row goes); the server refusing: it comes back
  function takeBack(id: string) {
    const m = session.me;
    if (!m?.signins) return;
    const was = { signins: m.signins, gq: m.gqConsent };
    m.signins = m.signins.filter((s) => s.id !== id);
    if (id === 'gpaquest') delete m.gqConsent;
    api.signinWithdraw(id).catch(() => { m.signins = was.signins; if (was.gq != null) m.gqConsent = was.gq; });
  }

  async function set(k: (typeof notificationSettings)[number][0] | (typeof gpaQuestKinds)[number][0] | 'nGpaQuest' | 'showGoing' | 'friendsWrite' | 'canFriend' | 'showBoard' | 'suggestMe' | 'mutualNames', on: boolean, quiet = false) {
    haptic.tap();
    try {
      if (await saveSwitch(k, on) && !quiet) say(phrase(on ? 'say.notifyOn' : 'say.notifyOff'), on ? 'megaphone_3d' : 'crescent_moon_3d');
    } catch (e) { say(t(e instanceof ApiErr && e.message === 'contact_session' ? 'fr.writeSignIn' : 'common.error'), 'warning_3d'); }
  }

  // one channel for my notifications (server push.py): the pick shows at once, back if the server says no
  async function pickVia(via: 'app' | 'telegram') {
    if (!me || me.notify.via === via) return;
    const was = me;
    haptic.select();
    session.me = { ...me, notify: { ...me.notify, via } };
    try { session.me = await api.updateMe({ notifyVia: via }); }
    catch { session.me = was; haptic.error(); say(t('common.error'), 'warning_3d'); }
  }

  let citySaving = $state(false);
  async function cityHidden(on: boolean) {
    const city = me?.city;
    if (citySaving || !city) return;
    const was = city.hidden;
    city.hidden = on;
    citySaving = true;
    try { session.me = await api.updateMe({ cityHidden: on }); void loadMyCard(); haptic.select(); }
    catch { if (me?.city === city) city.hidden = was; say(t('common.error'), 'warning_3d'); }
    finally { citySaving = false; }
  }
  // what goes, then a week to change one's mind (a President's club passes on at the deletion: the sheet says so)
  function deleteData() {
    const a = data.myCard?.awards;
    const tickets = data.events.filter((e) => e.my && e.my.status !== 'cancelled' && !inner(e)).length;
    sheets.deleteAccount({ awards: a ? a.achievements.filter((x) => x.level > 0).length + a.badges.length : 0, tickets, clubs: me?.memberships.length ?? 0 });
  }
  // what we keep about a student first
  const SEES = [['set.portal', 'set.portalText'], ['set.allSee', 'set.allSeeText'], ['set.orgSee', 'set.orgSeeText'],
    ['set.teamSee', 'set.teamSeeText'], ['set.friendsSee', 'set.friendsSeeText'], ['set.youSee', 'set.youSeeText'], ['set.never', 'set.neverText']] as const;
  // the web app's own rows on About (they were the bar's ⋯ menu, then Settings' own group)
  async function share() {
    const url = telegramAppLink();
    try {
      if (navigator.share) await navigator.share({ url });
      else if (!(await copyText(url, t('sl.copied')))) say(t('common.error'), 'warning_3d');
    } catch (e) {
      if (!(e instanceof DOMException && e.name === 'AbortError')) say(t('common.error'), 'warning_3d');
    }
  }
  const page = (path: string) => openLink(`${location.origin}/${path}?lang=${i18n.lang}`);
  void loadCredits(60000); // Made together's switch below shows only once the list is known (it isn't loaded at launch)
</script>

<!-- in the app: ›; out of it (out = true): ↗ -->
{#snippet link(title: string, go: () => void, value = '', out = false)}
  <Row {title} {value} accessory={out ? 'external' : 'chevron'} onclick={() => { haptic.tap(); go(); }} />
{/snippet}
<!-- GPA Quest's notices (me.gqNotices): on the Notifications page, and alone as the page the game opens over itself -->
{#snippet gqGroup()}
  {#if me?.gqNotices}<Group small caption={t('gq.name')} footnote={t('gq.nFoot')}>
    <Row title={t('gq.nMain')} accessory="switch" checked={me.settings.nGpaQuest} onchange={(on) => set('nGpaQuest', on)} />
    {#each gpaQuestKinds as [k, title] (k)}<Row title={t(title)} accessory="switch" checked={me.settings[k]} disabled={!me.settings.nGpaQuest} onchange={(on) => set(k, on)} />{/each}
  </Group>{/if}
{/snippet}
{#snippet act(title: string, go: () => void, red = false)}
  <Row {title} tone={red ? 'destructive' : 'action'} onclick={() => { haptic.tap(); go(); }} />
{/snippet}
<Pane {overlay} title={t(TITLE[kind][0])} icon={TITLE[kind][1]} bare={kind === 'donate'}>
  {#if kind === 'app'}
    <SettingsList />
  {:else if kind === 'notify' && me}
    {@const deviceSwitch = !!webPush.key || webPush.on}
    {@const both = me.notify?.app && me.canDm}
    <div class="stack">
      <!-- where they arrive. Both ways open (a live app token, the bot may write): one picked, never both; else the one
           there is. Then this device's own push -->
      {#if both || deviceSwitch}
        <Group small caption={t('set.gWhere')} footnote={both ? t('set.viaHint') : undefined}>
          {#if both}<Row title={t('set.via')} whole value={t(me.notify.via === 'app' ? 'set.viaApp' : 'set.viaTg')} menu={[
            { label: t('set.viaApp'), checked: me.notify.via === 'app', onselect: () => void pickVia('app') },
            { label: t('set.viaTg'), checked: me.notify.via === 'telegram', onselect: () => void pickVia('telegram') }]} />{/if}
          {#if deviceSwitch}{#key undo}<Row title={t('set.pushDevice')} accessory="switch" checked={webPush.on} disabled={webPush.busy} onchange={pushChanged} />{/key}{/if}
        </Group>
      {/if}
      {#each notificationGroups as [caption, foot, all] (caption)}
        {@const rows = shownNotifications(me, all)}
        {#if rows.length}<Group small caption={t(caption)} footnote={foot ? t(foot) : undefined}>
          {#each rows as [k, title] (k)}<Row title={t(title)} accessory="switch" checked={me.settings[k]} onchange={(on) => set(k, on)} />{/each}
        </Group>{/if}
      {/each}
      {@render gqGroup()}
      <p class="foot">{t('set.always')}</p>
    </div>
  {:else if kind === 'gq' && me}
    <div class="stack">{@render gqGroup()}</div>
  {:else if ['me', 'name', 'phone', 'city', 'last', 'first', 'middle', 'course', 'school'].includes(kind)}
    <SettingsIdentity {overlay} {kind} {link} {act} {cityHidden} {citySaving} title={(p) => TITLE[p][0]} />
  {:else if kind === 'privacy'}
    <!-- what others see of me (my data: About me), group by group: who sees me, friends, the assistant, my marks, the
         papers. Every switch reads the same way: on is shown or allowed -->
    <div class="stack">
    {#if me?.student}
      <Group small caption={t('set.gSeen')}>
        <!-- friends only: my profile's events, Afisha's faces, "bring a friend" (the server's showGoing) -->
        <Row title={t('set.showGoing')} accessory="switch" checked={me.settings.showGoing} onchange={(on) => set('showGoing', on, true)} />
        <Row title={t('set.showBoard')} accessory="switch" checked={me.settings.showBoard} onchange={async (on) => {
          await set('showBoard', on, true); void loadBoard(); void loadMedalRanking();
        }} />
        <!-- the server keeps "hidden"; the switch says "shown" (notificationSettings cityShown) -->
        {#if me.city}<Row title={t('set.showCity')} accessory="switch" checked={cityShown(me.city)} disabled={citySaving} onchange={(on) => cityHidden(!on)} />{/if}
        <!-- Made together (lib/credits.ts): shown unless I hid; only while something there is mine, or my yes stands.
             The switch shows what is SAVED: a tap on goes back at once and opens the sheet (what everyone would see, the
             yes or the no), and it turns on only when the server kept the yes; off: at once, my name gone from the list -->
        {#if data.credits?.mine}{#key undo}<Row title={t('cr.setRow')} accessory="switch" checked={data.credits.mine.consent === true}
          onchange={(on) => { undo++; if (on) sheets.creditAsk(); else void answerCredits(false); }} />{/key}{/if}
      </Group>
      {#if me.timetablePhoto}<Group>
        <Row title={t('tt.row')} accessory="switch" checked onchange={() => { me.timetablePhoto = false; api.timetablePhotoOff().catch(() => { me.timetablePhoto = true; }); }} />
      </Group>{/if}
      <!-- the sites I signed in to with the app (GPA Quest's frame too), my own yes given on their screen: here only to take
           it back, that site's number with it; shown whatever is switched on -->
      {#if me.signins?.length}<Group small caption={t('si.apps')} footnote={t('si.foot')}>
        {#each me.signins as s (s.id)}<Row title={s.name} accessory="switch" checked onchange={() => takeBack(s.id)} />{/each}
      </Group>{/if}
      <Group small caption={t('set.gFriends')} footnote={t('set.suggestFoot')}>
        <!-- off, nobody can send me a friend request (my friends and the requests waiting stay) -->
        <Row title={t('set.canFriend')} accessory="switch" checked={me.settings.canFriend} onchange={(on) => set('canFriend', on, true)} />
        <!-- People you may know (lib/pymk.ts), its own consent: on shows its words first, off takes me out both ways at once; the Friends page follows -->
        {#key undo}<Row title={t('set.suggestMe')} accessory="switch" checked={me.settings.suggestMe}
          onchange={async (on) => { if (on && !(await sheets.ask({ title: t('pymk.askTitle'), text: t('pymk.askText'), ok: t('pymk.on'), cancel: t('common.cancel') }))) { undo++; return; }
            await set('suggestMe', on, true); void loadFriends(); }} />{/key}
        <!-- named as a mutual friend in my friends' suggestions (server pymk.NAMES), its own consent: on shows its words
             first. Its label is that consent's own text: never reworded here -->
        {#if areaOn('mutualNames') && me.settings.canFriend}{#key undo}<Row title={t('set.mutualNames')} accessory="switch" checked={me.settings.mutualNames}
          onchange={async (on) => { if (on && !(await sheets.ask({ title: t('pymk.namesAskTitle'), text: t('pymk.namesAskText'), ok: t('pymk.on'), cancel: t('common.cancel') }))) { undo++; return; }
            await set('mutualNames', on, true); }} />{/key}{/if}
      </Group>
      {#if me.friendWrite || me.settings.friendsWrite}<!-- a permission given is turned off here whatever the server's switch -->
        <Group footnote={t('fr.writeSettingText')}>
          <Row title={t('fr.writeSetting')} accessory="switch" checked={me.settings.friendsWrite} onchange={(on) => set('friendsWrite', on, true)} />
        </Group>
      {/if}
      {#if me.kriGoogle != null || me.kriDislike || me.kriVoice}
        <Group small caption={t('as.title')}>
          <!-- Gemini in the assistant, my own yes (lib/kriGoogle.ts): only where Google is open to me; on shows the
               assistant card's words first, off takes it back at once -->
          {#if me.kriGoogle != null}{#key undo}<Row title={t('kri.gRow')} accessory="switch" checked={me.kriGoogle}
            onchange={async (on) => { if (!(on ? await sheets.ask({ title: t('kri.gT'), text: t('kri.gText'), ok: t('kri.gOn'), cancel: t('common.cancel') }) && await setKriGoogle(true) : await setKriGoogle(false))) undo++; }} />{/key}{/if}
          <!-- the assistant's voice input, my own yes (given at the mic's first tap): here only to take it back. Named
               by its card's own title -->
          {#if me.kriVoice}<Row title={t('kri.vT')} accessory="switch" checked onchange={() => { me.kriVoice = false; api.kriVoiceOff().catch(() => { me.kriVoice = true; }); }} />{/if}
          <!-- the assistant's 👎 sends its words, my own yes (given at the first 👎): here only to take it back -->
          {#if me.kriDislike}<Row title={t('kri.dRow')} accessory="switch" checked onchange={() => { me.kriDislike = null; api.kriDislikeOff().catch(() => { me.kriDislike = true; }); }} />{/if}
        </Group>
      {/if}
    {/if}
    <!-- clubs' event reports, my own consent (lib/reports.ts): one for all my clubs; its text points here. Under it, while
         the consent stands, my marks in those reports: read here, never on Profile -->
    {#if me?.reports && (me.student || (me.reports.consent && reportLog))}<Group small caption={t('evr.log')}>
      {#if me.student}
        {#key undo}<Row title={t('evr.mine')} accessory="switch" checked={me.reports.consent}
          onchange={async (on) => { if (!(await setReportConsent(on))) undo++; }} />{/key}
        {#if me.reports.legacy}<Row title={t('evr.withdrawOld')} tone="destructive" onclick={() => setReportConsent(false)} />{/if}
      {/if}
      {#if me.reports.consent && reportLog}
        {#each reportLog as entry (`${entry.event}:${entry.org}`)}
          <article class="log-entry">
            <p class="t-body"><b>{dateInput(entry.date)} · {entry.title}</b></p>
            <p class="t-foot">{entry.club} · {t(`evr.${entry.status}`)}</p>
            {#if entry.comment}<p class="log-comment">{entry.comment}</p>{/if}
          </article>
        {:else}
          <Row dense title={t('evr.logEmpty')} />
        {/each}
      {/if}
    </Group>{/if}
    {#if marks.marks.length || marks.shown !== null}<Group small caption={cw('qual.mine')} footnote={cw('qual.mineHint')}>
      <Row title={cw('qual.share')} accessory="switch" checked={!!marks.shown} onchange={showMarks} />
      {#each marks.marks as x (`${x.org.id}:${x.quality}`)}
        <Row title={qualityName(x.quality)} subtitle={x.org.abbr || x.org.name} accessory="switch" checked={!x.hidden} onchange={(on) => hideMark(x, on)} />
      {/each}
    </Group>{/if}
    <Group small caption={t('set.gDocs')}>
      {@render link(t('set.whoSees'), () => sheets.settings('sees'))}
      {@render link(t('set.policy'), () => page('privacy'), '', true)}
    </Group>
    {#if me && !me.deleteAt && (me.student || me.consentAccepted || data.support?.total || data.support?.receipts.length || data.support?.rev != null)}
      <Group>{@render act(t('me.deleteData'), deleteData, true)}</Group>
    {/if}
    </div>
  {:else if kind === 'sees'}
    <!-- who sees what: read rather than tapped -->
    <Group>{#each SEES.filter(([h]) => h === 'set.portal' ? areaOn('portal') : h !== 'set.friendsSee' || me?.friendWrite) as [h, text] (h)}<Row title={t(h)} subtitle={t(text)} />{/each}</Group>
  {:else if kind === 'about'}
    <!-- the app's card (channel, group, helping; Google Play on Android); outside Telegram, the web
         app's own rows (open in Telegram, share, reload); then the papers -->
    <AppCard />
    {#if !inTelegram}<div class="gap"><Group>
      {#if !inApp}<Row icon={Send} title={t('tgo.open')} accessory="external" onclick={() => openTelegramLink(telegramAppLink())} />{/if}
      <Row icon={Share} title={t('web.share')} tone="action" onclick={() => void share()} />
      {#if !inApp}<Row icon={RotateCw} title={t('web.reload')} tone="action" onclick={() => location.reload()} />{/if}
    </Group></div>{/if}
    <div class="gap"><Group>
      {@render link(t('set.terms'), () => page('terms'), '', true)}
      {@render link(t('set.policy'), () => page('privacy'), '', true)}
      {@render link(t('set.write'), () => openLink(inApp ? `mailto:${MAIL}` : 'https://t.me/Sowers'), inApp ? MAIL : '@Sowers', true)}
      {@render link(t('set.code'), () => openLink('https://github.com/SOWcd/KBTUapp'), 'GitHub', true)}
    </Group></div>
  {:else if kind === 'donate'}
    <SettingsDonate />
  {/if}
</Pane>

<style>
  /* one rhythm between a page's groups */
  .stack { display: flex; flex-direction: column; gap: var(--s-6); }
  .gap { margin-top: var(--s-6); }
  .log-entry { display: grid; gap: var(--s-1); padding: var(--s-3) var(--s-4); overflow-wrap: anywhere; }
  .log-entry:not(:first-child) { border-top: 0.5px solid var(--separator); }
  .log-comment { font-size: var(--fs-sub); white-space: pre-wrap; }
  .foot { margin-inline: var(--s-4); font: 450 var(--fs-sub)/1.4 var(--font-text); color: var(--text-3); } /* Group's footnote, alone */
</style>
