<script lang="ts" module>
  import { calm } from '../../ui/fold';
  import { homeScreen, inTelegram, onIos, openInstallGuide } from '../../lib/tg';
  const iosInstall = inTelegram && onIos;
  // the app's icon on the home screen: asked once per launch when the chunk loads (warmed at 3 s), so the row never pops
  // in while the list rises
  const home = $state({ v: 'unsupported' });
  if (!iosInstall) void homeScreen.status().then((x) => (home.v = x));
</script>

<script lang="ts">
  // Settings under my lanyard (Me's gear or my photo; Me runs the way in and out, this is the list). The phone's own
  // way (like Apple's): a short label, its value in grey, an end mark: › a page or a sheet, ⇅ a menu at
  // the row, ↗ out of the app, an accent label with no mark does it now. No subtitles; few words.
  // Language and theme are picked in place at the top; what is done once a year sits a page deeper (SettingsSheet). Sections
  // (each a unit Me animates, [data-unit]): language and theme; me (Notifications, Privacy, About me, the lanyard: its
  // editor opens here in place, under the badge: `editing`, Me runs it); power and the home screen; my timetable and
  // calendar; about (the web app's share / reload / open in Telegram are on About's page); the account: the sign-ins and
  // signing out.
  import User from '@lucide/svelte/icons/user';
  import Languages from '@lucide/svelte/icons/languages';
  import Bell from '@lucide/svelte/icons/bell';
  import CalendarDays from '@lucide/svelte/icons/calendar-days';
  import CalendarPlus from '@lucide/svelte/icons/calendar-plus';
  import BatteryMedium from '@lucide/svelte/icons/battery-medium';
  import Smartphone from '@lucide/svelte/icons/smartphone';
  import Lock from '@lucide/svelte/icons/lock';
  import IdCard from '@lucide/svelte/icons/id-card';
  import Info from '@lucide/svelte/icons/info';
  import HandHeart from '@lucide/svelte/icons/hand-heart';
  import LogOut from '@lucide/svelte/icons/log-out';
  import Monitor from '@lucide/svelte/icons/monitor';
  import Send from '@lucide/svelte/icons/send';
  import KeyRound from '@lucide/svelte/icons/key-round';
  import Trash2 from '@lucide/svelte/icons/trash-2';
  import { APPLE_CONSENT, TG_LINK, appleToken, inApp, native, nonce, telegramProof } from '../../lib/native';
  import { ApiErr } from '../../lib/api';
  import { areaOn, loadMe } from '../../lib/state/session.svelte';
  import { api, type Settings } from '../../lib/api';
  import { session } from '../../lib/state/session.svelte';
  import { data, phrase, dropSchedule } from '../../lib/state/data.svelte';
  import { say } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t, i18n, setLang, loadLang, LANGS, LANG_FULL, type Lang } from '../../lib/i18n/index.svelte';
  import { theme, chooseTheme, reveal, type Theme } from '../../lib/state/theme.svelte';
  import { power, setPowerMode, POWER_MODES } from '../../lib/state/power.svelte';
  import { haptic, openLink, on } from '../../lib/tg';
  import Segmented from '../../ui/Segmented.svelte';
  import { menu } from '../../ui/menu';
  import { onMount } from 'svelte';
  import { photoItems } from './mine';
  import { shownNotifications } from './notificationSettings';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import ThemeGlyph, { glyph } from './ThemeGlyph.svelte';
  import { lookData } from '../../lib/state/looks.svelte';
  import LookPage from './LookPage.svelte';

  let { editing = false, part = 'skin', onlanyard }: { editing?: boolean; part?: 'skin' | 'frame'; onlanyard?: () => void } = $props();
  const me = $derived(session.me);
  const go = (kind: 'me' | 'privacy' | 'notify' | 'about' | 'donate') => { haptic.tap(); sheets.settings(kind); };
  const s = $derived(me?.settings);
  const switches = $derived(shownNotifications(me));
  const bells = $derived(switches.filter(([key]) => s?.[key]).length);
  const bellsText = $derived(bells === switches.length ? t('set.on') : bells ? `${bells}/${switches.length}` : t('set.off'));
  // a guest's Privacy holds only what a supporter left with us
  const hasPrivacy = $derived(!!me && !!(me.student || data.support?.total || data.support?.receipts.length || data.support?.rev != null));
  const wornName = $derived(lookData().wornName);
  // my photo's menu at my photo on the lanyard (Me); About me has the same at its row
  export function photoMenu(at: Element, align?: 'start' | 'end') { if (me) menu(at, photoItems(), align); }

  // ---- the app ----
  // language and theme live on the phone; the server keeps them too, so the bot writes in your language
  // the other languages' dictionaries are asked for as Settings opens, a beat before the language row can be tapped,
  // not by every launch at its start (~80 KB gzip of a first launch; most students never switch)
  for (const l of LANGS) void loadLang(l).catch(() => {});
  const keep = (patch: Partial<Settings>) => { if (me) api.updateMe(patch).then((m) => (session.me = m)).catch(() => {}); };
  function lang(l: Lang) {
    if (i18n.lang === l) return;
    keep({ lang: l });
    void loadLang(l).then(() => reveal(() => { setLang(l); say(phrase('say.lang'), 'speech_balloon_3d'); }, () => {}, undefined, 'lang'));
  }
  // the theme is a snap: the thumb slides, the label's sun turns into the moon (or back) with a spring, and
  // at its peak a click and the new theme grows from that icon; the icon's tail plays in the live new snapshot, the circle opening on it
  $effect.pre(() => { glyph.dark = theme.current === 'dark'; });
  // no "as in the system" item: until a pick the app follows Telegram's scheme on its own
  function look(to: Theme, ic: Element | null) {
    if (theme.chosen === to) return;
    keep({ theme: to });
    if (to === theme.current) return chooseTheme(to); // the look stays: nothing to play
    glyph.dark = to === 'dark';
    setTimeout(() => {
      haptic.rigid();
      chooseTheme(to, ic ?? undefined);
      say(phrase(`say.theme.${to}`), to === 'dark' ? 'crescent_moon_3d' : 'sparkles_3d');
    }, calm() ? 0 : 160);
  }
  const POWER_EMOJI = { on: 'hot_beverage_3d', off: 'high_voltage_3d', auto: 'robot_3d' } as const;
  // my events in the phone's calendar, through our page (server/kbtu/calpage.py); asked on the tap: the address makes a
  // feed token on the server, and a reset kills the old link
  async function subscribe() {
    let cal: { page: string; feed: string };
    try { cal = await api.calendarFeed(); } catch { say(t('common.error'), 'warning_3d'); return; }
    openLink(cal.page);
  }
  // the calendar's address leaked (sent to someone, a shared screen): the old one stops, a new subscribe makes a new one
  async function resetCal() {
    if (!(await sheets.ask({ title: t('set.calResetAsk'), text: t('set.calResetText'), ok: t('set.calResetOk'), cancel: t('common.cancel'), danger: true }))) return;
    try { await api.resetCalendar(); haptic.ok(); say(t('set.calResetDone'), 'sparkles_3d'); }
    catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
  // my week off the server, here too and not only in the Week sheet
  async function dropWeek() {
    if (await sheets.ask({ title: t('sched.delAsk'), text: t('sched.delText'), ok: t('cm.delete'), cancel: t('common.cancel'), danger: true })) void dropSchedule();
  }

  let signingOut = $state(false);
  async function signOut(all: boolean) {
    if (signingOut) return;
    signingOut = true;
    try {
      if (all) {
        if (!(await sheets.ask({ title: t('web.signOutAll'), text: t('web.signOutAllConfirm'), ok: t('web.signOut'), cancel: t('common.cancel'), danger: true }))) return;
        await api.webLogoutAll();
      } else {
        await api.webLogout();
      }
      if (inTelegram) { haptic.ok(); say(t('web.signedOutAll'), 'sparkles_3d'); }
      else location.reload();
    } catch {
      haptic.error(); say(t('common.error'), 'warning_3d');
    } finally {
      signingOut = false;
    }
  }

  // ---- sign-ins (outside Telegram: me.logins): one account reached by Telegram or Apple (server logic/apple.py) ----
  let linking = $state(false);
  async function linkWith(fn: () => Promise<void>, done: string) {
    if (linking) return;
    linking = true;
    try { await fn(); await loadMe(); haptic.ok(); say(done, 'sparkles_3d'); }
    catch (e) {
      const why = e instanceof ApiErr ? e.message : '';
      haptic.error(); say(t(why === 'apple_taken' ? 'logins.appleTaken' : why === 'telegram_taken' ? 'logins.tgTaken' : 'common.error'), 'warning_3d');
    }
    finally { linking = false; }
  }
  // Telegram's own sign-in page, then back here (WebEntrance reads its #tgAuthResult and links it): only a return this
  // tab started, marked by a one-time state for this account, gets linked. The iPhone app: the system's sign-in sheet
  // instead, its return checked against the same state right here (native.ts telegramProof); closed: nothing to say
  async function linkTelegram() {
    haptic.tap();
    try {
      if (native.has('tglink')) {
        const state = nonce(), { url } = await api.telegramLinkStart(state, true);
        const proof = await telegramProof(url, state);
        if (proof) void linkWith(() => api.linkTelegram(proof), t('logins.tgDone'));
        return;
      }
      const state = nonce(), { url } = await api.telegramLinkStart(state);
      sessionStorage.setItem(TG_LINK, JSON.stringify({ state, uid: me?.id, at: Date.now() }));
      location.assign(url);
    } catch { say(t('common.error'), 'warning_3d'); }
  }
  // Apple's sheet closed: nothing to say
  async function linkApple() {
    const n = nonce(), token = await appleToken(n);
    if (token) void linkWith(() => api.linkApple({ token, nonce: n, consent: APPLE_CONSENT }), t('logins.appleDone'));
  }
  async function unlinkApple() {
    if (!(await sheets.ask({ title: t('logins.unlinkAsk'), ok: t('logins.unlink'), cancel: t('common.cancel'), danger: true }))) return;
    void linkWith(() => api.unlinkApple(), t('logins.unlinked'));
  }
  // an account Apple made, in the iPhone app any guest's (App Store 5.1.1(v)), deletes itself here too; a student's goes through Privacy as before
  const deleteApple = () => sheets.deleteAccount({ awards: 0, tickets: data.events.filter((e) => e.my && e.my.status !== 'cancelled').length, clubs: 0 });

  onMount(() => {
    const off = on('homeScreenAdded', () => { home.v = 'added'; clearTimeout(homeWait); say(t('set.homeDone'), 'rocket_3d'); });
    return () => { off(); clearTimeout(homeWait); }; // closed before the 4 s: no help over another screen
  });
  // Android: a launcher that forbids Telegram's shortcuts (Xiaomi, Huawei...) swallows the dialog without a word;
  // no "added" within a few seconds -> say where to allow it, never a button that seems to do nothing
  let homeWait: ReturnType<typeof setTimeout> | undefined;
  function addHome() {
    haptic.tap();
    if (iosInstall) return openInstallGuide();
    homeScreen.add();
    clearTimeout(homeWait);
    if (homeScreen.android()) homeWait = setTimeout(() => { if (home.v !== 'added') homeScreen.help(t('set.homeHelp')); }, 4000);
  }

</script>

{#snippet picks()}
  <!-- language and theme, picked in place. Set once and left (owner, Dec 23): below what a student comes for; first for a guest -->
  <div data-unit class="sec">
    <div class="card">
      <div class="pk"><span class="pl"><span class="pi"><Languages size={20} strokeWidth={2} /></span>{t('me.guestLang')}</span>
        <Segmented label={t('me.guestLang')} items={LANGS.map((l) => ({ value: l, label: LANG_FULL[l] }))} value={i18n.lang} onchange={lang} /></div>
      <div class="pk"><span class="pl"><span class="pi"><ThemeGlyph /></span>{t('me.guestTheme')}</span>
        <Segmented label={t('me.guestTheme')} items={(['light', 'dark'] as const).map((x) => ({ value: x, label: t(`theme.${x}`) }))} value={theme.current} onchange={(x) => look(x, glyph.el)} /></div>
    </div>
  </div>
{/snippet}

<div class="set-list" role="region" aria-label={t('me.settings')} tabindex="-1">
  {#if me?.student && editing}
    <div data-unit class="sec look"><LookPage {part} /></div>
  {:else}
    {#if !me?.student}<div class="spacer"></div>{/if}
    {#if !me?.student}{@render picks()}{/if}
    {#if me?.student || hasPrivacy}
      <div data-unit class="sec">
        <Group>
          {#if me?.student}<Row icon={Bell} title={t('me.notifications')} value={bellsText} accessory="chevron" onclick={() => go('notify')} />{/if}
          {#if hasPrivacy}<Row icon={Lock} title={t('set.privacy')} accessory="chevron" onclick={() => go('privacy')} />{/if}
          {#if me?.student}<Row icon={User} title={t('set.aboutMe')} value={[me.student.firstName, me.student.lastName].filter(Boolean).join(' ')} accessory="chevron" onclick={() => go('me')} />{/if}
          {#if me?.student && onlanyard}<Row icon={IdCard} title={t('look.lanyard')} value={wornName} accessory="chevron" onclick={() => { haptic.tap(); onlanyard?.(); }} />{/if}
        </Group>
      </div>
    {/if}
    <div data-unit class="sec">
      <Group>
        <Row icon={BatteryMedium} title={t('power.title')} value={t(power.why ? 'power.autoOn' : `power.${power.mode}`)} menu={POWER_MODES.map((m) => ({ label: t(`power.${m}`), checked: power.mode === m,
          onselect: () => { if (power.mode !== m) { setPowerMode(m); say(phrase(`say.power.${m}`), POWER_EMOJI[m]); } } }))} />
        {#if iosInstall || home.v === 'unknown' || home.v === 'missed'}<Row icon={Smartphone} title={t('set.homeShort')} tone="action" onclick={addHome} />{/if}
      </Group>
    </div>
    <!-- my timetable and my events in the phone's calendar -->
    {#if me?.student}
      <div data-unit class="sec">
        <Group>
          <!-- updating and deleting the timetable, subscribing and resetting the calendar: each at its own row -->
          {#if areaOn('timetable')}{#if data.schedule.length && !me.deleteAt}<Row icon={CalendarPlus} title={t('set.schedule')} menu={[{ label: t('sched.weekTitle'), onselect: () => sheets.week() }, { label: t('sched.update'), onselect: () => sheets.schedHowTo() }, { label: t('sched.del'), destructive: true, onselect: () => void dropWeek() }]} />
          {:else}<Row icon={CalendarPlus} title={t('set.schedule')} accessory="chevron" onclick={() => { haptic.tap(); sheets.schedHowTo(); }} />{/if}{/if}
          {#if me.demo}<!-- the store reviewer: made-up events have no calendar address -->
          {:else if me.deleteAt}<Row icon={CalendarDays} title={t('set.calShort')} accessory="external" onclick={() => { haptic.tap(); void subscribe(); }} />
          {:else}<Row icon={CalendarDays} title={t('set.calShort')} menu={[{ label: t('set.calSub'), onselect: () => void subscribe() }, { label: t('set.calReset'), destructive: true, onselect: () => void resetCal() }]} />{/if}
        </Group>
      </div>
    {/if}
    {#if me?.student}{@render picks()}{/if}
    <div data-unit class="sec">
      <Group>
        <Row icon={Info} title={t('set.about')} accessory="chevron" onclick={() => go('about')} />
        <!-- never in the iPhone app: a gift to the app outside Apple's in-app purchase breaks App Store rule 3.1.1 -->
        {#if me && !me.demo && !inApp}<Row icon={HandHeart} title={t('set.donate')} accessory="chevron" onclick={() => go('donate')} />{/if}
      </Group>
    </div>
    <!-- my account: how I sign in (outside Telegram: me.logins, linked and unlinked here), then signing out -->
    {#if me}
      {@const lg = me.logins}
      <div data-unit class="sec">
        <!-- bot messages come through Telegram alone: said under the group while it isn't linked -->
        <Group small caption={lg ? t('logins.title') : t('set.account')} footnote={lg && !lg.telegram ? t('logins.tgWhy') : undefined}>
          {#if !lg || lg.telegram}<Row icon={Send} title={t('logins.tg')} value={lg || !me.tg.username ? t('logins.linked') : `@${me.tg.username}`} />
          {:else}<Row icon={Send} title={t('logins.linkTg')} tone="action" disabled={linking} onclick={() => void linkTelegram()} />{/if}
          {#if lg?.apple}<Row icon={KeyRound} title={t('logins.appleName')} value={t('logins.linked')}
            menu={lg.telegram ? [{ label: t('logins.unlink'), destructive: true, onselect: () => void unlinkApple() }] : undefined} />
          {:else if lg && native.has('apple')}<Row icon={KeyRound} title={t('logins.linkApple')} tone="action" disabled={linking} onclick={() => void linkApple()} />{/if}
        </Group>
      </div>
      <div data-unit class="sec">
        <Group>
          {#if !inTelegram}<Row icon={LogOut} title={t('web.signOut')} tone="destructive" disabled={signingOut} onclick={() => void signOut(false)} />{/if}
          <Row icon={Monitor} title={t('web.signOutAll')} tone="destructive" disabled={signingOut} onclick={() => void signOut(true)} />
        </Group>
      </div>
      {#if (lg?.apple || inApp) && !me.student && !me.deleteAt && !me.demo}
        <div data-unit class="sec">
          <Group><Row icon={Trash2} title={t('logins.delete')} tone="destructive" onclick={deleteApple} /></Group>
        </div>
      {/if}
    {/if}
  {/if}
</div>

<style>
  /* Me's stagger child, but it rises by its units (Me): no second animation on top */
  .set-list { animation: none; display: flex; flex-direction: column; outline: none; }
  /* one rhythm between groups (iOS's); the first sits closer under the badge */
  .sec { margin-top: 28px; }
  .set-list > .sec:first-child { margin-top: 20px; }
  .set-list > .sec.look { margin-top: 0; } /* the editor's list starts right under the card's switch (Me) */
  .card { display: grid; gap: var(--s-5); padding: var(--s-4); border-radius: var(--r-group); background: var(--surface); box-shadow: var(--elev-1); }
  .pk { display: grid; gap: var(--s-3); }
  .pl { display: flex; align-items: center; gap: var(--s-3); font: var(--type-row); letter-spacing: var(--track-row); }
  .pi { flex: none; width: 24px; display: grid; place-items: center; color: var(--text-2); }
  .spacer { height: 36px; } /* a guest: the check sits where the student's gear does, never on the first title */
</style>
