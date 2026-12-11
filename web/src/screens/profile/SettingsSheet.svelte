<script lang="ts">
  // A page pushed in from the right (ui/Pane) from the settings under my lanyard (Me), the phone's own way: the
  // notification switches with a footnote under each; About me (my data, each its own row: the name a page deeper,
  // the student ID, school, course, city, phone pages); Privacy (whether friends see where I'm going, my city; who
  // sees what; the policy; deleting the account), Account (the sign-ins, signing out: SettingsList's rows) and About
  // (the app's card, its anthem, the web app's own rows, the papers).
  // A row that leaves the app (the browser, Telegram) ends in ↗, one that stays in it in ›.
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
  import Copy from '@lucide/svelte/icons/copy';
  import Check from '@lucide/svelte/icons/check';
  import { fitTitle } from '../../ui/title';
  import Button from '../../ui/Button.svelte';
  import { schoolOf, shortOf, schoolShort } from '../../lib/short';
  import { CITIES, cityName } from '../../lib/i18n/cities';
  import { say, close, open, type Overlay } from '../../lib/state/ui.svelte';
  import { dateInput, nowTs } from '../../lib/time';
  import CvDatePicker from './CvDatePicker.svelte';
  import { session, loadMe, saveSwitch, areaOn } from '../../lib/state/session.svelte';
  import { onDestroy, onMount } from 'svelte';
  import { data, phrase, loadMyCard, loadCredits, loadSupport, loadFriends, loadBoard } from '../../lib/state/data.svelte';
  import { loadMedalRanking } from '../../lib/state/medalRanking.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { api, ApiErr, type Fixable } from '../../lib/api';
  import { inner } from '../../lib/perms';
  import { t, i18n, type Key } from '../../lib/i18n/index.svelte';
  import Star from '@lucide/svelte/icons/star';
  import { canStars, haptic, inTelegram, on, openInvoice, openLink, openTelegramLink, telegramAppLink } from '../../lib/tg';
  import Emoji from '../../ui/Emoji.svelte';
  import { fmtPhone, kzPhone } from '../../lib/phone';
  import Pane from '../../ui/Pane.svelte';
  import Group from '../../ui/Group.svelte';
  import SettingsList from './SettingsList.svelte';
  import SupportMedal from './SupportMedal.svelte';
  import AppCard from './AppCard.svelte';
  import Music from '@lucide/svelte/icons/music';
  import Send from '@lucide/svelte/icons/send';
  import Share from '@lucide/svelte/icons/share';
  import RotateCw from '@lucide/svelte/icons/rotate-cw';
  import CircleUserRound from '@lucide/svelte/icons/circle-user-round';
  import { inApp } from '../../lib/native';
  import { variant } from '../../lib/variant';
  import { count } from '../../lib/stats';
  import Row from '../../ui/Row.svelte';
  import Notice from '../../ui/Notice.svelte';
  import { photoItems, editNick, setNick, editBio, setBio } from './mine';
  import { notificationSettings } from './notificationSettings';
  import { loadWebPush, setWebPush, webPush } from '../../lib/webpush.svelte';
  import { answerCredits } from '../../lib/credits';
  import { setReportConsent } from '../../lib/reports';
  import { setKriGoogle } from '../../lib/kriGoogle';
  type Part = 'last' | 'first' | 'middle';
  type Typed = Exclude<Fixable, 'course' | 'school'>; // the ones typed in (fix); course and school are picked
  type Kind = 'app' | 'me' | 'notify' | 'name' | 'privacy' | 'phone' | 'city' | 'school' | 'course' | Part | 'sees' | 'about' | 'donate' | 'account' | 'device';
  let { overlay, kind }: { overlay: Overlay; kind: Kind } = $props();
  const TITLE: Record<Kind, [Key, typeof Lock]> = { app: ['me.settings', Settings], me: ['set.aboutMe', User], notify: ['me.notifications', Bell], name: ['set.name', User], privacy: ['set.privacy', Lock], phone: ['pd.phone', Phone], city: ['pd.city', MapPin],
    school: ['look.school', GraduationCap], course: ['pd.course', GraduationCap], last: ['login.lastName', User], first: ['login.firstName', User], middle: ['pd.middle', User],
    sees: ['set.whoSees', Lock], about: ['set.about', Info], donate: ['set.donate', HandHeart],
    account: ['set.account', CircleUserRound], device: ['set.app', Settings] };
  const me = $derived(session.me);
  const reportLog = $derived(session.reportLog?.owner === me?.id ? session.reportLog?.entries : undefined);
  const phone = $derived(me?.student?.phone ? (kzPhone(me.student.phone) ? fmtPhone(me.student.phone) : me.student.phone) : '');

  onMount(() => {
    void loadMe();  // my current club memberships and switches
    if (kind === 'notify') {
      void loadWebPush();
      return on('activated', () => void loadMe(true));
    }
  });

  async function pushChanged(on: boolean) {
    haptic.tap();
    try {
      if (await setWebPush(on)) void loadMe(true);
      else if (on && Notification.permission === 'denied') say(t('set.pushDenied'), 'warning_3d');
    } catch { say(t('common.error'), 'warning_3d'); }
  }

  // a switch saves at once and puts itself back if the server says no
  // (quiet: no toast, the label says it all: whether friends see where I'm going)
  let undo = $state(0); // the reports' consent switch, redrawn as it was after a "no" in its question
  async function set(k: (typeof notificationSettings)[number][0] | 'showGoing' | 'canFriend' | 'showBoard' | 'suggestMe', on: boolean, quiet = false) {
    haptic.tap();
    try {
      if (await saveSwitch(k, on) && !quiet) say(phrase(on ? 'say.notifyOn' : 'say.notifyOff'), on ? 'megaphone_3d' : 'crescent_moon_3d');
    } catch { say(t('common.error'), 'warning_3d'); }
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

  let birthdayBusy = $state(false);
  async function saveBirthday(patch: { birthDate?: string | null; birthdayNotify?: boolean }) {
    if (!me || birthdayBusy) return;
    const was = me;
    birthdayBusy = true;
    haptic.tap();
    const birthDate = 'birthDate' in patch ? patch.birthDate : me.birthDate;
    session.me = { ...me, ...patch, birthdayToday: !!birthDate && birthDate.slice(5) === dateInput(nowTs()).slice(5),
      birthdayNotify: birthDate ? patch.birthdayNotify ?? me.birthdayNotify : false };
    try { session.me = await api.updateMe({ ...patch, ...('birthDate' in patch && patch.birthDate ? { birthDateConsent: true } : {}) }); }
    catch { session.me = was; haptic.error(); say(t('common.error'), 'warning_3d'); }
    finally { birthdayBusy = false; }
  }

  function pickBirthday() {
    if (!me?.student || birthdayBusy) return;
    haptic.tap();
    open(CvDatePicker, { owner: me.id, birthday: true, initial: me.birthDate ?? undefined,
      onpick: (date?: string) => void saveBirthday({ birthDate: date ?? null }) });
  }

  // My data: the phone an event asked for, changed or deleted (null deletes it); the city from the club's
  // roster, off the profile or gone. A deleted one takes its page with it.
  async function savePhone(p: string | null, done: string) {
    try { session.me = await api.updateMe({ phone: p }); haptic.ok(); say(done, 'sparkles_3d'); if (p == null) close(overlay.id); }
    catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
  async function editPhone() {
    const p = await sheets.askText({ title: t('pd.phone'), ok: t('common.save'), cancel: t('common.cancel'), placeholder: '+7 (707) 123 45 67', max: 18, tel: true });
    if (p) await savePhone(p, t('pd.saved'));
  }
  async function dropPhone() {
    if (await sheets.ask({ title: t('pd.delAsk'), text: t('pd.delText'), ok: t('pd.del'), cancel: t('common.cancel'), danger: true })) await savePhone(null, t('pd.deleted'));
  }
  // my name and student ID: corrected once each (it came in wrong), then through support; the server holds the rules
  // (account.fix_identity: the ID's year stays, the name stays KBTU's in another spelling at most)
  // each name part one row (six rows read as duplicates): its Cyrillic and Latin forms together, both a
  // tap deeper on the part's own page
  const PARTS: [Part, Typed, Typed, Key][] = [['last', 'lastName', 'lastLat', 'pd.lastLat'], ['first', 'firstName', 'firstLat', 'pd.firstLat'],
    ['middle', 'middleName', 'middleLat', 'pd.middleLat']];
  const part = $derived(PARTS.find((p) => p[0] === kind));
  const LAT: Fixable[] = ['lastLat', 'firstLat', 'middleLat'];
  const WHY: Record<string, Key> = { sid_year: 'pd.sidYear', name_far: 'pd.nameFar', sid_taken: 'pd.sidTaken', sid_tries: 'pd.sidTries', fixed: 'pd.support' };
  async function fix(k: Typed, label: Key) {
    const was = me?.student?.[k] ?? '';
    const fill = LAT.includes(k) && !was; // an empty Latin one filled doesn't spend the once (the server's rule)
    const v = await sheets.askText({ title: t(label), text: fill ? t('pd.latFill') : undefined, ok: t('common.save'), cancel: t('common.cancel'), placeholder: was, max: 40, line: true, value: was });
    if (v == null || v.trim() === was) return;
    // a typo would spend the once: the new value read back before it's saved
    if (!fill && !(await sheets.ask({ title: t('pd.onceTitle'), text: t('pd.onceSure', { v: v.trim() }), ok: t('common.save'), cancel: t('common.cancel'), danger: true }))) return;
    try { session.me = await api.updateMe({ [k]: v }); haptic.ok(); say(t('pd.saved'), 'sparkles_3d'); }
    catch (e) {
      haptic.error();
      const why = e instanceof ApiErr ? (e.message === 'bad_input' ? (k === 'studentId' ? 'pd.badSid' : LAT.includes(k) ? 'pd.badLat' : 'pd.badName') : WHY[e.message]) : undefined;
      say(t(why ?? 'common.error'), 'pleading_face_3d');
    }
  }
  // my school over the list's, which can be wrong: KBTU's schools from the store, or none. The lanyard
  // turns at once and the page goes back to it; the server keeps the school's own name (account.update_me)
  const schools = $derived(data.orgs.filter((o) => o.kind === 'school').sort((a, b) => a.name.localeCompare(b.name, i18n.lang)));
  const mySchool = $derived(schoolOf(me?.student?.school));
  async function pickSchool(name: string | null) {
    if (!me?.student || name === me.student.school) return;
    if (me.student.school && !(await sheets.ask({ title: t('pd.onceTitle'), text: t('pd.onceSure', { v: name ?? t('look.noSchool') }), ok: t('common.save'), cancel: t('common.cancel'), danger: true }))) return;
    const was = me, card = data.myCard;
    haptic.select();
    session.me = { ...me, student: { ...me.student, school: name } };
    if (card) data.myCard = { ...card, school: name }; // the lanyard reads my card once it's loaded (Me)
    close(overlay.id);
    try { session.me = await api.updateMe({ school: name }); void loadMyCard(); }
    catch (e) { session.me = was; data.myCard = card; haptic.error(); say(t(e instanceof ApiErr && WHY[e.message] || 'common.error'), 'warning_3d'); }
  }
  // my year up from the one the ID says (a transfer's new ID reads 1st year), never below it: the server holds that
  // (account.update_me: free 1st-year seats). The lanyard turns at once, as with the school
  const courses = $derived(me?.student?.courseMin ? Array.from({ length: 7 - me.student.courseMin }, (_, i) => me.student!.courseMin! + i) : []);
  async function pickCourse(n: number) {
    if (!me?.student || n === me.student.course) return;
    if (me.student.course && !(await sheets.ask({ title: t('pd.onceTitle'), text: t('pd.onceSure', { v: t('person.course', { n }) }), ok: t('common.save'), cancel: t('common.cancel'), danger: true }))) return;
    const was = me, card = data.myCard;
    haptic.select();
    session.me = { ...me, student: { ...me.student, course: n } };
    if (card) data.myCard = { ...card, course: n };
    close(overlay.id);
    try { session.me = await api.updateMe({ course: n }); void loadMyCard(); }
    catch (e) { session.me = was; data.myCard = card; haptic.error(); say(t(e instanceof ApiErr && WHY[e.message] || 'common.error'), 'warning_3d'); }
  }
  async function cityHidden(on: boolean) {
    try { session.me = await api.updateMe({ cityHidden: on }); void loadMyCard(); haptic.select(); }
    catch { say(t('common.error'), 'warning_3d'); }
  }
  // my city, picked or typed (students set it themselves); optimistic, the card follows
  let picking = $state(false);
  async function setCity(name: string) {
    const was = me;
    if (!me || (me.city && cityName(me.city.name, i18n.lang) === name)) { picking = false; return; }
    haptic.select();
    session.me = { ...me, city: { name, hidden: me.city?.hidden ?? false } };
    picking = false;
    try { session.me = await api.updateMe({ city: name }); void loadMyCard(); }
    catch { session.me = was; haptic.error(); say(t('pd.cityBad'), 'warning_3d'); }
  }
  async function typeCity() {
    const v = await sheets.askText({ title: t('pd.cityOther'), ok: t('common.save'), cancel: t('common.cancel'), placeholder: t('pd.city'), max: 40, line: true });
    if (v?.trim()) void setCity(v.trim());
  }
  async function dropCity() {
    if (!(await sheets.ask({ title: t('pd.cityDelAsk'), ok: t('pd.del'), cancel: t('common.cancel'), danger: true }))) return;
    try { session.me = await api.updateMe({ city: null }); void loadMyCard(); say(t('pd.deleted'), 'sparkles_3d'); close(overlay.id); }
    catch { say(t('common.error'), 'warning_3d'); }
  }
  // a hand-added staff row's student ID is made up: never shown as a real one
  const real = $derived(me?.student?.consent !== 'staff' && me?.student?.consent !== 'admin');
  // the course is picked a tap deeper while it can still be (the ID's year up to the 6th), else it's just shown
  const courseFix = $derived(!!me?.student?.fixable?.includes('course') && (me.student.courseMin ?? 6) < 6);
  // what goes, then a week to change one's mind (a President's club passes on at the deletion: the sheet says so)
  function deleteData() {
    const a = data.myCard?.awards;
    const tickets = data.events.filter((e) => e.my && e.my.status !== 'cancelled' && !inner(e)).length;
    sheets.deleteAccount({ awards: a ? a.achievements.filter((x) => x.level > 0).length + a.badges.length : 0, tickets, clubs: me?.memberships.length ?? 0 });
  }
  // what we keep about a student first
  const SEES = [['set.portal', 'set.portalText'], ['set.allSee', 'set.allSeeText'], ['set.orgSee', 'set.orgSeeText'],
    ['set.teamSee', 'set.teamSeeText'], ['set.youSee', 'set.youSeeText'], ['set.never', 'set.neverText']] as const;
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
  // Support stays voluntary. Confirmed payments contribute to the private total and sponsor medal.
  const donate = $derived(session.donate ? fmtPhone(session.donate) : '');
  let paymentTimer: ReturnType<typeof setTimeout> | undefined;
  let live = true;
  onDestroy(() => { live = false; clearTimeout(paymentTimer); });
  async function paymentArrived(before: number, tries = 0) {
    if (!live) return;
    await loadSupport();
    if (!live) return;
    if ((data.support?.total ?? 0) > before) { void loadMyCard(); void loadMe(); }
    else if (tries < 10) paymentTimer = setTimeout(() => { void paymentArrived(before, tries + 1); }, 1500);
  }
  // a transfer inside one bank is free, so the page lists every bank the number has (the same number in
  // each); a tap copies it and opens that bank's app (the app itself, not its store page). Each link is the
  // bank's own universal / app link, checked in its apple-app-site-association and assetlinks.json: the bank's
  // domain or its AppsFlyer OneLink, which falls back to the bank's store page when the app isn't installed (Forte's
  // falls to a 404 on its site, Kaspi's and Halyk's to the site). It opens the app's home only: never a transfer link
  // with a number or an amount (Telegram's rules), and nothing of ours is in it.
  const BANKS = [['kaspi', 'Kaspi', 'https://kaspi.kz/'], ['halyk', 'Halyk', 'https://homebank.kz/'],
    ['freedom', 'Freedom', 'https://freedombank.onelink.me/PcDG/'], ['forte', 'Forte', 'https://forte.kz/app/'],
    ['bereke', 'Bereke', 'https://berekebank.onelink.me/lyyx/'], ['bcc', 'BCC', 'https://bcc-kz.onelink.me/DHqP/'],
    ['homecredit', 'Home Credit', 'https://homekz.onelink.me/vrwF/'], ['alatau', 'Alatau', 'https://app.alataucitybank.kz/sFFz/']] as const;
  // Telegram Stars beside the banks: the server makes the invoice, Telegram's own window confirms it.
  // Cancelled or failed: nothing to say. An old client has no such row (canStars).
  const stars = canStars();
  let giving = $state<number | null>(null); // lit in the tap's own frame, until Telegram's window closes
  let own = $state('');
  const ownStars = $derived(+own >= 1 && +own <= 10000 ? +own : 0);
  async function give(n: number) {
    giving = n;
    try {
      const before = data.support?.total ?? 0;
      const { url } = await api.starsInvoice(n);
      openInvoice(url, (status) => {
        giving = null;
        if (status === 'paid') { haptic.ok(); own = ''; say(t('don.thanks'), 'blue_heart_3d'); void paymentArrived(before); }
      });
    } catch { giving = null; haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
  async function toBank(url: string) {
    await copyDonate();
    openLink(url);
  }
  // the page names itself in its own centred heading, so the capsule shows the icon alone (the title twice)
  $effect(() => { overlay.mark = kind === 'donate'; });
  let copied = $state(false);
  let copiedT: ReturnType<typeof setTimeout> | undefined;
  $effect(() => () => clearTimeout(copiedT));
  async function copyDonate() {
    // the plain digits ("+77001234567"): Kaspi's search takes it as is
    if (!(await copyText(session.donate, t('pay.copied')))) return; // the number is selectable too
    copied = true; clearTimeout(copiedT); copiedT = setTimeout(() => (copied = false), 2000);
  }
  void loadCredits(60000); // Made together's switch below shows only once the list is known (it isn't loaded at launch)
</script>

<!-- in the app: ›; out of it (out = true): ↗ -->
{#snippet link(title: string, go: () => void, value = '', out = false)}
  <Row {title} {value} accessory={out ? 'external' : 'chevron'} onclick={() => { haptic.tap(); go(); }} />
{/snippet}
{#snippet act(title: string, go: () => void, red = false)}
  <Row {title} tone={red ? 'destructive' : 'action'} onclick={() => { haptic.tap(); go(); }} />
{/snippet}
<!-- a name part: Cyrillic over Latin at the row's end (one line when they're the same) -->
{#snippet two(a: string | null, b: string | null)}
  <span class="two"><span>{a || b}</span>{#if a && b && a !== b}<span class="sub">{b}</span>{/if}</span>
{/snippet}
<!-- a correction that can't be undone: said once, above the choices (the final confirm says it again) -->
{#snippet once()}<div class="once"><Notice tone="danger" title={t('pd.onceTitle')} text={t('pd.onceBig')} /></div>{/snippet}

<Pane {overlay} title={t(TITLE[kind][0])} icon={TITLE[kind][1]} bare={kind === 'donate'}>
  {#if kind === 'app'}
    <SettingsList />
  {:else if kind === 'account' || kind === 'device'}
    <SettingsList only={kind} />
  {:else if kind === 'notify' && me}
    {@const deviceSwitch = !!webPush.key || webPush.on}
    {@const both = me.notify?.app && me.canDm}
    {#if deviceSwitch}
      <Group footnote={t('set.pushConsent')}>
        <Row title={t('set.pushDevice')} accessory="switch" checked={webPush.on} disabled={webPush.busy} onchange={pushChanged} />
      </Group>
    {/if}
    <!-- both ways open (a live app token, the bot may write): one picked, never both; else the one there is -->
    {#if both}
      <div class:sw={deviceSwitch}><Group footnote={t('set.viaHint')}>
        <Row title={t('set.via')} value={t(me.notify.via === 'app' ? 'set.viaApp' : 'set.viaTg')} menu={[
          { label: t('set.viaApp'), checked: me.notify.via === 'app', onselect: () => void pickVia('app') },
          { label: t('set.viaTg'), checked: me.notify.via === 'telegram', onselect: () => void pickVia('telegram') }]} />
      </Group></div>
    {/if}
    {#each notificationSettings as [k, title, hint], i (k)}
      <div class={{ sw: i > 0 || both || deviceSwitch }}><Group footnote={t(hint)}><Row title={t(title)} accessory="switch" checked={me.settings[k]} onchange={(on) => set(k, on)} /></Group></div>
    {/each}
    <p class="foot always">{t('set.always')}</p>
  {:else if kind === 'me' && me?.student}
    {@const st = me.student}
    <!-- About me: what I gave the app and can see, nothing of anyone else's, no roles. Who I am; KBTU's facts (the ID,
         email, school, course: corrected once, then support); how to reach me; my card -->
    <Group footnote={t('look.nickFoot')}>
      <Row title={t('look.photo')} value={me.photo.telegram ? 'Telegram' : t('look.own')} menu={photoItems()} />
      {@render link(t('set.name'), () => sheets.settings('name'), [st.firstName, st.lastName].filter(Boolean).join(' '))}
      {#if me.nick}<Row title={t('look.nick')} value={me.nick} menu={[{ label: t('look.nickEdit'), onselect: () => void editNick() }, { label: t('look.dropNick'), destructive: true, onselect: () => setNick(null) }]} />
      {:else}{@render link(t('look.nick'), () => void editNick(), t('look.noNick'))}{/if}
      {#if me.bio}<Row title={t('look.bio')} value={me.bio} menu={[{ label: t('look.nickEdit'), onselect: () => void editBio() }, { label: t('look.dropBio'), destructive: true, onselect: () => void setBio('') }]} />
      {:else}{@render link(t('look.bio'), () => void editBio(), t('look.noNick'))}{/if}
    </Group>
    <div class="gap"><Group footnote={t('birthday.consent')}>
      <Row title={t('birthday.date')} value={me.birthDate ? me.birthDate.split('-').reverse().join('.') : t('look.noNick')}
        accessory="chevron" disabled={birthdayBusy} onclick={pickBirthday} />
    </Group></div>
    {#if me.birthDate}<div class="gap"><Group footnote={t('birthday.notifyHint')}>
      <Row title={t('birthday.notify')} accessory="switch" checked={me.birthdayNotify === true}
        disabled={birthdayBusy} onchange={(on) => void saveBirthday({ birthdayNotify: on })} />
    </Group></div>{/if}
    <div class="gap">
      <Group footnote={real && !st.fixable?.includes('studentId') ? t('pd.support') : undefined}>
        {#if real}
          {#if st.fixable?.includes('studentId')}{@render link(t('pd.sid'), () => void fix('studentId', 'pd.sid'), st.studentId)}
          {:else}<Row title={t('pd.sid')} value={st.studentId} />{/if}
        {/if}
        <!-- the email is the Microsoft login, never edited; whole, on two lines if it must -->
        {#if st.email}<Row title={t('pd.email')}>{#snippet detail()}<span class="wide">{st.email}</span>{/snippet}</Row>{/if}
        {@render link(t('look.school'), () => sheets.settings('school'), schoolShort(st.school) || t('look.noSchool'))}
        {#if courseFix}{@render link(t('pd.course'), () => sheets.settings('course'), String(st.course ?? ''))}
        {:else if st.course}<Row title={t('pd.course')} value={String(st.course)} />{/if}
      </Group>
    </div>
    <div class="gap"><Group>
      {@render link(t('pd.city'), () => sheets.settings('city'), me.city ? cityName(me.city.name, i18n.lang) : t('pd.cityNone'))}
      {#if phone}{@render link(t('pd.phoneShort'), () => sheets.settings('phone'), phone)}
      {:else}{@render link(t('pd.phoneShort'), () => void editPhone(), t('pd.phoneAdd'))}{/if}
      {#if me.tg.username}<Row title="Telegram" value="@{me.tg.username}" />{/if}
    </Group></div>
    <!-- the card's number as the lanyard shows it: the order of the first KBTU sign-in, the Creator's 0 -->
    {#if me.no != null}<div class="gap"><Group><Row title={t('pd.cardNo')} value="№ {String(me.no).padStart(5, '0')}" /></Group></div>{/if}
  {:else if kind === 'name' && me?.student}
    {@const st = me.student}
    <!-- who I am: each name part one row, its Latin form under it; correctable once (›), then a plain row -->
    <Group footnote={st.consent !== 'staff' && PARTS.some(([, c, l]) => !st.fixable?.includes(c) || !st.fixable?.includes(l)) ? t('pd.support') : undefined}>
      {#each PARTS as [p, cyr, lat] (p)}
        {@const can = st.fixable?.includes(cyr) || st.fixable?.includes(lat)}
        {#if can}<Row title={t(TITLE[p][0])} accessory="chevron" onclick={() => { haptic.tap(); sheets.settings(p); }}>{#snippet detail()}{@render two(st[cyr], st[lat])}{/snippet}</Row>
        {:else if st[cyr] || st[lat]}<Row title={t(TITLE[p][0])}>{#snippet detail()}{@render two(st[cyr], st[lat])}{/snippet}</Row>{/if}
      {/each}
    </Group>
  {:else if kind === 'privacy'}
    <!-- what others see of me (my data: About me) -->
    {#if me?.student}
      <!-- friends only: my profile's events, Afisha's faces, "bring a friend" (the server's showGoing); and off, nobody can
           send me a friend request (my friends and the requests waiting stay) -->
      <div class="gap"><Group>
        <Row title={t('set.showGoing')} accessory="switch" checked={me.settings.showGoing} onchange={(on) => set('showGoing', on, true)} />
        <Row title={t('set.canFriend')} accessory="switch" checked={me.settings.canFriend} onchange={(on) => set('canFriend', on, true)} />
        <Row title={t('set.showBoard')} accessory="switch" checked={me.settings.showBoard} onchange={async (on) => {
          await set('showBoard', on, true); void loadBoard(); void loadMedalRanking();
        }} />
        <!-- People you may know (lib/pymk.ts), its own consent: on shows its words first, off takes me out both ways at once; the Friends page follows -->
        {#key undo}<Row title={t('set.suggestMe')} accessory="switch" checked={me.settings.suggestMe}
          onchange={async (on) => { if (on && !(await sheets.ask({ title: t('pymk.askTitle'), text: t('pymk.askText'), ok: t('pymk.on'), cancel: t('common.cancel') }))) { undo++; return; }
            await set('suggestMe', on, true); void loadFriends(); }} />{/key}
        {#if me.city}<Row title={t('set.hideCity')} accessory="switch" checked={me.city.hidden} onchange={(on) => cityHidden(on)} />{/if}
        <!-- Made together (lib/credits.ts): shown unless I hid; only while something there is mine, or my yes stands.
             The switch shows what is SAVED: a tap on goes back at once and opens the sheet (what everyone would see, the
             yes or the no), and it turns on only when the server kept the yes; off: at once, my name gone from the list -->
        {#if data.credits?.mine}{#key undo}<Row title={t('cr.setRow')} accessory="switch" checked={data.credits.mine.consent === true}
          onchange={(on) => { undo++; if (on) sheets.creditAsk(); else void answerCredits(false); }} />{/key}{/if}
        <!-- clubs' event reports, my own consent (lib/reports.ts): one for all my clubs; its text points here -->
        {#if me.reports}{#key undo}<Row title={t('evr.mine')} accessory="switch" checked={me.reports.consent}
          onchange={async (on) => { if (!(await setReportConsent(on))) undo++; }} />{/key}{/if}
        {#if me.reports?.legacy}<Row title={t('evr.withdrawOld')} tone="destructive" onclick={() => setReportConsent(false)} />{/if}
        <!-- Gemini in the assistant, my own yes (lib/kriGoogle.ts): only where Google is open to me; on shows the
             assistant card's words first, off takes it back at once -->
        {#if me.kriGoogle != null}{#key undo}<Row title={t('kri.gRow')} accessory="switch" checked={me.kriGoogle}
          onchange={async (on) => { if (!(on ? await sheets.ask({ title: t('kri.gT'), text: t('kri.gText'), ok: t('kri.gOn'), cancel: t('common.cancel') }) && await setKriGoogle(true) : await setKriGoogle(false))) undo++; }} />{/key}{/if}
        <!-- the assistant's 👎 sends its words, my own yes (given at the first 👎): here only to take it back -->
        {#if me.kriDislike}<Row title={t('kri.dRow')} accessory="switch" checked onchange={() => { me.kriDislike = null; api.kriDislikeOff().catch(() => { me.kriDislike = true; }); }} />{/if}
        <!-- the assistant's voice input, my own yes (given at the mic's first tap): here only to take it back -->
        {#if me.kriVoice}<Row title={t('kri.vRow')} accessory="switch" checked onchange={() => { me.kriVoice = false; api.kriVoiceOff().catch(() => { me.kriVoice = true; }); }} />{/if}
      </Group></div>
    {/if}
    <!-- my marks in clubs' event reports (lib/reports.ts), while my consent stands: read here, never on Profile -->
    {#if me?.reports?.consent && reportLog}<div class="gap"><Group caption={t('evr.log')}>
      {#each reportLog as entry (`${entry.event}:${entry.org}`)}
        <article class="log-entry">
          <p class="t-body"><b>{dateInput(entry.date)} · {entry.title}</b></p>
          <p class="t-foot">{entry.club} · {t(`evr.${entry.status}`)}</p>
          {#if entry.comment}<p class="log-comment">{entry.comment}</p>{/if}
        </article>
      {:else}
        <Row dense title={t('evr.logEmpty')} />
      {/each}
    </Group></div>{/if}
    <div class={{ gap: !!me?.student || !!reportLog }}><Group>
      {@render link(t('set.whoSees'), () => sheets.settings('sees'))}
      {@render link(t('set.policy'), () => page('privacy'), '', true)}
    </Group></div>
    {#if me && !me.deleteAt && (me.student || me.consentAccepted || data.support?.total || data.support?.receipts.length || data.support?.rev != null)}
      <div class="gap"><Group>{@render act(t('me.deleteData'), deleteData, true)}</Group></div>
    {/if}
  {:else if kind === 'phone'}
    <Group footnote={t('pd.note')}><Row title={phone} /></Group>
    <div class="gap"><Group>{@render act(t('pd.phoneEdit'), editPhone)}{@render act(t('pd.phoneDel'), dropPhone, true)}</Group></div>
  {:else if kind === 'city' && me?.city && !picking}
    <Group footnote={t('pd.cityNote')}>
      <Row title={cityName(me.city.name, i18n.lang)} />
      <Row title={t('pd.cityHide')} accessory="switch" checked={me.city.hidden} onchange={(on) => cityHidden(on)} />
    </Group>
    <div class="gap"><Group>{@render act(t('pd.cityChange'), () => (picking = true))}{@render act(t('pd.cityDel'), dropCity, true)}</Group></div>
  {:else if kind === 'city' && me}
    <!-- the big cities in my language, any other typed in -->
    <Group>
      {#each CITIES as c (c.en)}
        {@const name = c[i18n.lang]}
        <Row title={name} accessory="check" checked={!!me.city && cityName(me.city.name, i18n.lang) === name} onclick={() => void setCity(name)} />
      {/each}
    </Group>
    <div class="gap"><Group footnote={t('pd.cityNote')}>{@render act(t('pd.cityOther'), () => void typeCity())}</Group></div>
  {:else if part && me?.student}
    {@const st = me.student}
    {@const [, cyr, lat, latKey] = part}
    {@const can = st.fixable?.includes(cyr) || st.fixable?.includes(lat)}
    <!-- the part's two spellings, each correctable once -->
    {#if can}{@render once()}{/if}
    <Group footnote={can ? undefined : t('pd.support')}>
      {#if st.fixable?.includes(cyr)}{@render link(t('pd.cyr'), () => void fix(cyr, TITLE[part[0]][0]), st[cyr] ?? '')}
      {:else}<Row title={t('pd.cyr')} value={st[cyr] ?? ''} />{/if}
      {#if st.fixable?.includes(lat)}{@render link(t('pd.lat'), () => void fix(lat, latKey), st[lat] ?? '')}
      {:else}<Row title={t('pd.lat')} value={st[lat] ?? ''} />{/if}
    </Group>
  {:else if kind === 'course' && me?.student}
    {#if me.student.fixable?.includes('course')}
      {@render once()}
      <Group>
        {#each courses as n (n)}
          <Row title={t('person.course', { n })} accessory="check" checked={me.student.course === n} onclick={() => void pickCourse(n)} />
        {/each}
      </Group>
    {:else}
      <Group footnote={t('pd.support')}><Row title={t('person.course', { n: me.student.course ?? 0 })} /></Group>
    {/if}
  {:else if kind === 'school' && me?.student && !me.student.fixable?.includes('school')}
    <!-- the once spent: my school alone, then support; a mis-tap undone: the one before comes back, free, once (else
         everyone writes to support) -->
    {@const undo = me.student.undo && 'school' in me.student.undo}
    <Group footnote={undo ? undefined : t('pd.support')}><Row title={mySchool?.name ?? me.student.school ?? t('look.noSchool')}>{#snippet detail()}{#if mySchool}<span class="short">{shortOf(mySchool)}</span>{/if}{/snippet}</Row></Group>
    {#if undo}{@const was = me.student.undo?.school ?? null}
      <div class="gap"><Group footnote={t('pd.undoFoot')}>{@render act(t('pd.undo', { v: schoolOf(was)?.name ?? was ?? t('look.noSchool') }), () => void pickSchool(was))}</Group></div>{/if}
  {:else if kind === 'school' && me?.student}
    {#if me.student.school}{@render once()}{/if}
    <Group>
      {#each schools as o (o.id)}
        <Row title={o.name} accessory="check" checked={mySchool?.id === o.id} onclick={() => void pickSchool(o.orig?.name ?? o.name)}>{#snippet detail()}<span class="short">{shortOf(o)}</span>{/snippet}</Row>
      {/each}
    </Group>
    <!-- no "no school" here: two students cleared theirs by mistake, and the once went with it -->
  {:else if kind === 'sees'}
    <!-- who sees what: read rather than tapped -->
    <Group>{#each SEES.filter(([h]) => h !== 'set.portal' || areaOn('portal')) as [h, text] (h)}<Row title={t(h)} subtitle={t(text)} />{/each}</Group>
  {:else if kind === 'about'}
    <!-- the app's card (channel, group, helping; Google Play on Android) and KBTU's anthem; outside Telegram, the web
         app's own rows (open in Telegram, share, reload); then the papers -->
    <AppCard />
    <div class="gap"><Group><Row icon={Music} title={t('anthem.title')} accessory="chevron" onclick={() => { count('do.anthem'); sheets.anthem(); }} />
      <!-- the "hub" look (lib/variant.ts `set`) keeps Support here, not on the list; never in the iPhone app (App Store rule 3.1.1) -->
      {#if variant('set') === 'hub' && me && !inApp}<Row icon={HandHeart} title={t('set.donate')} accessory="chevron" onclick={() => { haptic.tap(); sheets.settings('donate'); }} />{/if}
    </Group></div>
    {#if !inTelegram}<div class="gap"><Group>
      <Row icon={Send} title={t('tgo.open')} accessory="external" onclick={() => openTelegramLink(telegramAppLink())} />
      <Row icon={Share} title={t('web.share')} tone="action" onclick={() => void share()} />
      <Row icon={RotateCw} title={t('web.reload')} tone="action" onclick={() => location.reload()} />
    </Group></div>{/if}
    <div class="gap"><Group>
      {@render link(t('set.terms'), () => page('terms'), '', true)}
      {@render link(t('set.policy'), () => page('privacy'), '', true)}
      {@render link(t('set.write'), () => openLink('https://t.me/Sowers'), '@Sowers', true)}
      {@render link(t('set.code'), () => openLink('https://github.com/SOWcd/KBTUapp'), 'GitHub', true)}
    </Group></div>
  {:else if kind === 'donate'}
    <!-- one centred column, the title once; the number in one card with its copy as a plain line under
         it; the banks on the page itself; "not a purchase" and "never in DMs" as quiet lines -->
    <div class="don">
      <Emoji name="blue_heart_3d" size={56} />
      <h1 class="don-h" use:fitTitle>{t('set.donate')}</h1>
      <p class="fs-body dim">{t('don.text')}</p>
      <span class="pill">{t('don.head')}</span>
      {#if donate}<div class="num-card">
        <small class="fs-sub faint">{t('don.bank')}</small>
        <b class="num selectable">{donate}</b>
        <button class={['cp', { on: copied }]} onclick={copyDonate}>
          {#if copied}<Check size={17} strokeWidth={2.4} />{t('pay.copied')}{:else}<Copy size={17} strokeWidth={2.2} />{t('pay.copy')}{/if}
        </button>
      </div>
      <p class="fs-sub faint banks-h">{t('don.banks')}</p>
      <div class="banks">
        {#each BANKS as [id, name, url] (id)}
          <button class="bank" onclick={() => { haptic.tap(); void toBank(url); }}><img src="banks/{id}.webp" alt="" width="46" height="46" /><small>{name}</small></button>
        {/each}
      </div>
      {/if}
      {#if stars}
        <p class="fs-sub faint banks-h">{t('don.stars')}</p>
        <p class="fs-sub dim">{t('sp.starsData')}</p>
        <form class="stars" onsubmit={(e) => { e.preventDefault(); if (ownStars) void give(ownStars); }}>
          {#each [50, 100, 500] as n (n)}
            <button type="button" class={['st', { on: giving === n }]} disabled={giving !== null} onclick={() => give(n)}><Star size={15} fill="currentColor" strokeWidth={0} aria-hidden="true" />{n}</button>
          {/each}
          <input class="st own" bind:value={() => own, (v) => { if (/^\d{0,5}$/.test(v)) own = v; }} inputmode="numeric" enterkeyhint="send" autocomplete="off" placeholder={t('don.own')} aria-label={t('don.own')} />
          {#if ownStars}
            <button class={['send', { on: giving === ownStars }]} disabled={giving !== null}>{t('don.give')}<Star size={15} fill="currentColor" strokeWidth={0} aria-hidden="true" />{ownStars}</button>
          {/if}
        </form>
      {/if}
      <SupportMedal />
      <p class="fs-sub faint dfoot">{t('don.safe')}</p>
    </div>
  {/if}
</Pane>

<style>
  .sw { margin-top: 22px; }
  .gap, .always { margin-top: 26px; }
  .log-entry { display: grid; gap: var(--s-1); padding: var(--s-3) var(--s-4); overflow-wrap: anywhere; }
  .log-entry + .log-entry { border-top: 0.5px solid var(--separator); }
  .log-comment { font-size: var(--fs-sub); white-space: pre-wrap; }
  .once { margin-bottom: var(--s-4); }
  .foot { margin-inline: var(--s-4); font: 450 var(--fs-sub)/1.4 var(--font-text); color: var(--text-3); } /* Group's footnote, alone */
  /* a name part's end: its Cyrillic over its Latin, each cut with … rather than wrapped */
  .two { display: flex; flex-direction: column; align-items: flex-end; max-width: 50vw; line-height: 1.25; color: var(--text-3); }
  .two > span { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .two > .sub { font-size: var(--fs-sub); }
  /* a school's short name stays whole; its long name wraps beside it */
  .short { color: var(--text-3); }
  /* the donate page: one centred column that fits 375x812 without a scroll */
  .don { display: flex; flex-direction: column; align-items: center; padding: 0 var(--s-2); text-align: center; }
  .don-h { margin: var(--s-3) 0 var(--s-2); font: 800 var(--fs-t1)/1.1 var(--font-display); letter-spacing: -0.03em; text-wrap: balance; }
  .don > p { max-width: 320px; text-wrap: balance; }
  .pill { margin-top: var(--s-3); padding: 4px 12px; border-radius: var(--r-full); background: var(--surface-2); font: 600 var(--fs-cap)/1.4 var(--font-text); color: var(--text-2); }
  .num-card { align-self: stretch; display: flex; flex-direction: column; align-items: center; margin-top: var(--s-5); padding: var(--s-4) var(--s-4) 0;
    border-radius: var(--r-l); background: var(--surface); }
  .num { margin-top: 2px; font: 700 var(--fs-sec)/1.2 var(--font-display); letter-spacing: -0.01em; font-variant-numeric: tabular-nums; white-space: nowrap; }
  /* the copy: a plain tinted line across the card's foot, as iOS does it; it says "copied" for a moment */
  .cp { align-self: stretch; display: flex; align-items: center; justify-content: center; gap: 6px; margin-top: var(--s-3); min-height: 48px;
    border-top: 0.5px solid var(--separator); font: 600 var(--fs-body)/1 var(--font-text); color: var(--accent-text); transition: color var(--t-fast) var(--ease); }
  .cp.on { color: var(--success-text); }
  .cp:active { opacity: 0.6; }
  .banks-h { margin: var(--s-5) 0 var(--s-3); }
  .banks { align-self: stretch; display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--s-4) var(--s-2); }
  .bank { display: flex; flex-direction: column; align-items: center; gap: 6px; min-width: 0; }
  .bank:active { transform: scale(0.95); }
  .bank img { width: 46px; height: 46px; border-radius: var(--r-s); box-shadow: var(--shadow-thumb); }
  /* "Home Credit" whole at 320 too */
  .bank small { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font: 500 clamp(var(--fs-tab), 3.3vw, var(--fs-cap))/1.2 var(--font-text); letter-spacing: -0.01em; color: var(--text-2); }
  .stars { align-self: stretch; display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--s-2); }
  .st { display: flex; align-items: center; justify-content: center; gap: 4px; min-width: 0; min-height: var(--ctl-l); border-radius: var(--r-m); background: var(--surface);
    font: 600 var(--fs-body)/1 var(--font-text); font-variant-numeric: tabular-nums; color: var(--text); transition: transform var(--t-fast) var(--ease), opacity var(--t-fast) var(--ease); }
  .st :global(svg), .send :global(svg) { flex: none; color: var(--gold); }
  .st:active:not(:disabled), .send:active:not(:disabled) { transform: scale(0.96); }
  .st.on, .send.on { opacity: 0.55; }
  /* --fs-row, 17 px: iOS doesn't zoom in on the field */
  .own { width: 100%; padding: 0 var(--s-1); text-align: center; font-size: var(--fs-row); }
  .own::placeholder { color: var(--text-2); }
  .own:focus { box-shadow: var(--field-focus); }
  .send { grid-column: 1 / -1; display: flex; align-items: center; justify-content: center; gap: 6px; min-height: var(--ctl-l); border-radius: var(--r-m);
    background: var(--surface); font: 600 var(--fs-body)/1 var(--font-text); font-variant-numeric: tabular-nums; color: var(--accent-text); }
  .dfoot { margin-top: var(--s-5); max-width: 280px; text-wrap: balance; }
  .wide { max-width: 60vw; color: var(--text-3); overflow-wrap: anywhere; text-align: right; }
</style>
