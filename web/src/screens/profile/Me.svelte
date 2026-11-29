<script lang="ts">
  // Profile, one screen. Guest: the sign-in card.
  // Student: my badge (the same hero as everyone else sees), two squares: my friends (the Friends sheet: requests,
  // everyone, Add) and my invite (RefSheet), then groups of rows; my tickets and saved events are on Afisha's list, not repeated here, the term (a strip of its weeks, the academic calendar behind it); in a group of its own KBTU's psychologist
  // (one row, a small button to their own booking page) and KBTU's anthem, and the app's card (AppCard; it stays
  // on Me, not Settings).
  // Top left, the creator's alone: his AI accounts and their limits (screens/admin/AiLimits), one tap from the tab he opens most.
  // Top right: the admin panel's shield, the Student Government's panel and the gear (a guest's too). Settings open in place under the lanyard
  // (settings-spec-final.md): the gear or my photo; the blocks below leave ([data-away]), the list (SettingsList, its own
  // chunk) rises under the badge, the gear turns into a check; the check, Telegram's Back (SettingsMode, an overlay) or
  // Escape take it back.
  import Check from '@lucide/svelte/icons/check';
  import Plus from '@lucide/svelte/icons/plus';
  import HeartHandshake from '@lucide/svelte/icons/heart-handshake';
  import Gauge from '@lucide/svelte/icons/gauge';
  import ShieldCheck from '@lucide/svelte/icons/shield-check';
  import SettingsIcon from '@lucide/svelte/icons/settings';
  import CalendarDays from '@lucide/svelte/icons/calendar-days';
  import MessageCircleHeart from '@lucide/svelte/icons/message-circle-heart';
  import ArrowUpRight from '@lucide/svelte/icons/arrow-up-right';
  import Music from '@lucide/svelte/icons/music';
  import Gamepad2 from '@lucide/svelte/icons/gamepad-2';
  import MonitorUp from '@lucide/svelte/icons/monitor-up';
  import Megaphone from '@lucide/svelte/icons/megaphone';
  import Armchair from '@lucide/svelte/icons/armchair';
  import Landmark from '@lucide/svelte/icons/landmark';
  import MessageCircleQuestion from '@lucide/svelte/icons/message-circle-question-mark';
  import { session, loadMe } from '../../lib/state/session.svelte';
  import { setReportConsent } from '../../lib/reports';
  import { data, loadMyCard } from '../../lib/state/data.svelte';
  import { untrack, flushSync, type Component } from 'svelte';
  import { say, ui, open, close, removeOverlay, overlays } from '../../lib/state/ui.svelte';
  import { calm } from '../../ui/fold';
  import SettingsMode from './SettingsMode.svelte';
  import Avatar from '../../ui/Avatar.svelte';
  import { photosFirst } from '../../lib/faces';
  import { sheets } from '../../lib/state/sheets';
  import { api, type PersonCard } from '../../lib/api';
  import { nextUp, nameOf, whenOf, semester, termsOf, MASTER, PSYCHOLOGIST } from '../../lib/academic';
  import { t, tn, i18n } from '../../lib/i18n/index.svelte';
  import { dateInput, dayMonth, dayNo, nowTs, time as clock } from '../../lib/time';
  import { helpDone, helpDue, helpSeen } from '../../lib/helpus';
  import ActionCard from '../../ui/ActionCard.svelte';
  import { onMount } from 'svelte';
  import { haptic, on, openLink } from '../../lib/tg';
  import { may } from '../../lib/perms';
  import Hero from './Hero.svelte';
  import { myShown } from '../../lib/state/looks.svelte';
  import { isArchived } from '../../lib/awards';
  import Invite from './Invite.svelte';
  import Streak from './Streak.svelte';
  import AppCard from './AppCard.svelte';
  import Button from '../../ui/Button.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import KbtuMark from '../../ui/KbtuMark.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Notice from '../../ui/Notice.svelte';

  // today: Me stays mounted and the app can stay open for days, so it moves on when the app comes back
  let today = $state(dateInput(nowTs()));
  onMount(() => on('activated', () => (today = dateInput(nowTs()))));
  // my calendar by my student ID's letter (master's: M)
  const terms = $derived(termsOf(session.me?.student?.studentId));
  const up = $derived(nextUp(today, terms)), sem = $derived(semester(today, terms));
  // the strip's month under its first week, in the app's language
  const semFrom = $derived(sem ? new Intl.DateTimeFormat(i18n.lang, { month: 'short', timeZone: 'UTC' }).format(new Date(sem.start)).replace('.', '') : '');
  const me = $derived(session.me);
  const reportLog = $derived(session.reportLog?.owner === me?.id ? session.reportLog?.entries : undefined);
  const card = $derived(data.myCard); // loaded with the app (and kept for the next launch); coming into view refreshes it
  $effect(() => { if (ui.tab === 'profile' && me?.student) void untrack(() => loadMyCard(true)); });
  const shown = $derived(myShown()); // at once from what the app knows (looks.svelte.ts)

  // the Friends row: a few faces, how many, and the requests waiting (the tab's dot too)
  const friends = $derived(data.friends?.friends ?? []);
  const streak = $derived(card?.awards.achievements.find((a) => a.code === 'streak'));
  const asked = $derived(me?.counters.friendRequests ?? 0);
  // the faces' cluster: [width, left, top] in % of its box (132 × 104; ~130 px wide on a phone, so a face is ~1.3 × width px), the first face the biggest, the rest around it
  // packed so seventeen faces fill the box without holes (as many faces as fit, the whole tile above its name); fewer friends take the biggest
  const SPOTS = [[36, 2, 27], [29, 39, 32], [26, 27, 1], [23, 28, 66], [21, 53, 68], [20, 6, 75], [18, 7, 2], [17, 55, 10], [17, 68, 50], [16, 68, 28], [15, 73, 8], [14, 76, 72], [14, 84, 38], [13, 86, 57], [12, 88, 21], [11, 88, 1], [11, 88, 86]];
  // which friends: shuffled once per app open (not always the same A-names first), the ones with a photo first
  const faces = $derived(photosFirst(friends));
  const staff = $derived(me?.role === 'admin' || me?.role === 'moderator');
  const asks = $derived(staff ? me!.counters.inbox : 0);
  // the Student Government's people (appeals.sg): their own panel, with the appeals nobody took yet
  const sg = $derived(!!me?.appeals?.sg), sgNew = $derived(sg ? data.sg?.items.filter((a) => a.status === 'new').length ?? 0 : 0);
  const hd = $derived(!!me?.ask?.staff), hdNew = $derived(hd ? data.helpq?.items.filter((a) => a.status === 'new').length ?? 0 : 0);

  let page = $state<HTMLDivElement>();

  // built in two steps: the badge (and the gears) in the first task, the blocks under it in the next one, or, built
  // while the tab is away, in the next idle moment. Unseen either way: those blocks fade in on the page's stagger, from
  // 80 ms after the badge.
  let rest = $state(false);
  // the one-time "students make this app" card (lib/helpus): an engaged student's, on one day, gone after a tap
  let helpTapped = $state(false);
  const helpAsk = $derived(rest && !helpTapped && helpDue(dayNo(nowTs()))); // read with the deferred blocks, not before the first paint
  $effect(() => { if (helpAsk && rest && ui.tab === 'profile' && session.me?.student) helpSeen(dayNo(nowTs())); });
  onMount(() => {
    if (ui.tab !== 'profile' && 'requestIdleCallback' in window) { const h = requestIdleCallback(() => (rest = true), { timeout: 1000 }); return () => cancelIdleCallback(h); }
    let k = 0;
    const f = requestAnimationFrame(() => (k = setTimeout(() => (rest = true)) as unknown as number));
    return () => { cancelAnimationFrame(f); clearTimeout(k); };
  });

  // ---- settings in place (the motion: settings-spec-final.md). Phases run on timers, never on onfinish (a hidden
  // webview stalls it); WAAPI with transform and opacity only (iOS 15) ----
  const listChunk = () => import('./SettingsList.svelte'); // warmed with the app (App.svelte warmPages)
  let phase = $state<'idle' | 'entering' | 'on' | 'leaving'>('idle');
  let set = $state(false);   // after the swap: the away blocks gone, the list in
  let hold = $state(false);  // a fade runs: the page takes no taps
  let List = $state<Component<{ editing: boolean; onlanyard: () => void }, { photoMenu: (at: Element) => void }> | null>(null);
  // the lanyard's editor in place of the list (its first row), under the same badge: a second overlay over the
  // settings' (etok), so Back returns to the list; the check saves and leaves the settings
  let edit = $state(false), etok = 0;
  let list = $state<{ photoMenu: (at: Element) => void }>();
  let lift = $state<HTMLDivElement>(), gear = $state<HTMLSpanElement>(), shield = $state<HTMLSpanElement>();
  let tok = 0, run = 0, pending = false, liftA: Animation | undefined, fades: Animation[] = [];
  const SPRING = 'cubic-bezier(.32,.72,0,1)', EASE = 'cubic-bezier(.2,.9,.22,1)', IN = 'cubic-bezier(.4,0,1,1)', BOUNCE = 'cubic-bezier(.34,1.45,.5,1)';
  const all = (q: string) => [...(page?.querySelectorAll<HTMLElement>(q) ?? [])];
  const clamp = (d: number) => Math.max(-240, Math.min(240, d));
  const top = () => lift?.getBoundingClientRect().top ?? 0;
  const ty = (el: Element) => { const m = getComputedStyle(el).transform; return m && m !== 'none' ? new DOMMatrixReadOnly(m).m42 : 0; };
  const fade = (el: Element, show: boolean, opts: KeyframeAnimationOptions) => el.animate([{ opacity: show ? 0 : 1 }, { opacity: show ? 1 : 0 }], opts);

  // the gear's circle: the gear turns away and the check springs in, or back (their rest is CSS: .gear.done)
  function icons(check: boolean, q: boolean) {
    const [g, c] = gear ? [...gear.querySelectorAll('.gi')] : [];
    if (!g || !c) return;
    if (q) { fade(check ? g : c, false, { duration: 150 }); fade(check ? c : g, true, { duration: 150 }); return; }
    if (check) {
      g.animate([{ transform: 'none', opacity: 1 }, { transform: 'rotate(60deg)', opacity: 0 }], { duration: 140, easing: IN });
      c.animate([{ transform: 'scale(.6)', opacity: 0 }, { transform: 'none', opacity: 1 }], { duration: 260, delay: 60, easing: BOUNCE, fill: 'backwards' });
    } else {
      c.animate([{ transform: 'none', opacity: 1 }, { transform: 'scale(.6)', opacity: 0 }], { duration: 140, easing: IN });
      g.animate([{ transform: 'rotate(60deg)', opacity: 0 }, { transform: 'none', opacity: 1 }], { duration: 200, delay: 40, easing: EASE, fill: 'backwards' });
    }
  }

  function enter() {
    if (phase !== 'idle' || !page) return;
    const r = ++run, q = calm();
    haptic.tap();
    phase = 'entering'; hold = true; pending = false;
    if (!rest) { rest = true; flushSync(); } // the blocks under the badge, if still to come, are there to fade out with the rest
    tok = open(SettingsMode, { onclose: leave });
    icons(true, q);
    if (shield) fade(shield, false, { duration: 120 });
    fades = all('[data-away]').map((el, i) => el.animate(q ? [{ opacity: 1 }, { opacity: 0 }] : [{ opacity: 1, transform: 'none' }, { opacity: 0, transform: 'translateY(16px)' }],
      { duration: 150, delay: q ? 0 : Math.min(i, 3) * 20, easing: IN, fill: 'forwards' }));
    if (lift && !q) liftA = lift.animate([{ transform: 'none' }, { transform: 'translateY(-6px)' }], { duration: 320, easing: SPRING, fill: 'forwards' });
    // the swap waits for the fade and for the list's chunk, whichever is later; a chunk that can't come undoes it all
    let time = false;
    const go = () => { if (r === run && time && List && !set) swapIn(r); };
    if (!List) listChunk().then((m) => { List = m.default; go(); }).catch(() => { if (r === run) { reset(); say(t('common.offline'), 'pleading_face_3d'); } });
    setTimeout(() => { time = true; go(); }, 150);
  }
  // one frame: the blocks go, the list comes, the page goes to the top; the lanyard slides from where it was (FLIP)
  function swapIn(r: number) {
    const q = calm(), y0 = top();
    set = true; hold = false;
    flushSync();
    if (page) page.scrollTop = 0;
    fades.forEach((a) => a.cancel()); fades = [];
    const d = y0 - top();
    if (lift && !q && d) {
      const cur = ty(lift);
      liftA?.cancel();
      liftA = lift.animate([{ transform: `translateY(${cur + clamp(d)}px)` }, { transform: 'translateY(-6px)' }], { duration: 380, easing: SPRING, fill: 'forwards' });
    }
    rise(q);
    page?.querySelector<HTMLElement>('.set-list')?.focus({ preventScroll: true });
    if (pending) { out(); return; }
    setTimeout(() => { if (r === run) phase = 'on'; }, q ? 150 : 515);
  }
  const rise = (q: boolean) => all('[data-unit]').forEach((u, i) => u.animate(q ? [{ opacity: 0 }, { opacity: 1 }] : [{ opacity: 0, transform: 'translateY(18px)' }, { opacity: 1, transform: 'none' }],
    { duration: q ? 150 : 380, delay: q ? 0 : 45 * i, easing: EASE, fill: 'backwards' }));
  // the list and the editor swap in one frame, the new one rising as the list did
  function swapEdit(on: boolean) {
    edit = on;
    flushSync();
    if (page) page.scrollTop = 0;
    rise(calm());
  }
  function lanyard() {
    if (phase !== 'on' || edit || !me) return;
    ui.look = { skin: me.skin, frame: me.frame ?? null };
    etok = open(SettingsMode, { title: 'look.lanyard', onclose: unedit });
    swapEdit(true);
  }
  const dirty = () => !!ui.look && !!me && (ui.look.skin !== me.skin || ui.look.frame !== (me.frame ?? null));
  // a locked lanyard tried on: said it isn't mine, and mine turns back
  function untry() {
    if (ui.tryOn) { say(t(isArchived(ui.tryOn.id) ? 'look.archived' : ui.tryOn.school ? (session.me?.student?.school ? 'look.lockedSchool' : 'look.noSchoolYet') : 'look.locked', { name: ui.tryOn.name }), 'locked_3d'); ui.tryOn = null; }
  }
  // Back (or Escape) in the editor: to the list; a change not saved asks first (iOS's "Discard changes?")
  async function unedit() {
    if (dirty()) {
      const o = overlays.find((x) => x.id === etok);
      if (o) o.closing = false;
      if (!(await sheets.ask({ title: t('look.discard'), ok: t('look.discardGo'), cancel: t('common.cancel'), danger: true })) || !edit) return;
    }
    haptic.soft();
    ui.tryOn = null; ui.look = null;
    removeOverlay(etok); etok = 0;
    swapEdit(false);
  }
  // the check in the editor: saved at once (back on a failure), and the settings close onto the profile
  function save() {
    const was = session.me, next = ui.look;
    if (was && next && dirty()) {
      session.me = { ...was, ...next };
      api.updateMe(next).then((m) => (session.me = m), () => { session.me = was; haptic.error(); say(t('common.error'), 'warning_3d'); });
    }
    ui.look = null;
    removeOverlay(etok); etok = 0;
    close(tok, true);
  }
  // the check, Back or Escape (SettingsMode's onclose); Back in the enter's fade waits for its swap, never reverses mid-fade
  function leave() {
    if (phase === 'entering' && !set) pending = true;
    else if (phase === 'entering' || phase === 'on') out();
  }
  function out() {
    const r = ++run, q = calm();
    phase = 'leaving'; hold = true; pending = false;
    haptic.soft();
    untry();
    icons(false, q);
    fades = all('[data-unit]').map((u) => u.animate(q ? [{ opacity: 1 }, { opacity: 0 }] : [{ opacity: 1, transform: 'none' }, { opacity: 0, transform: 'translateY(8px)' }],
      { duration: q ? 150 : 140, easing: IN, fill: 'forwards' }));
    setTimeout(() => { if (r === run) swapOut(); }, q ? 150 : 140);
  }
  // always back at the top: the lanyard stays put, or slides down from under the capsule when the list was scrolled
  function swapOut() {
    const q = calm(), y0 = top();
    set = false; edit = false; fades = [];
    flushSync();
    if (page) page.scrollTop = 0;
    const d = y0 - top(); // measured with the -6 lift still on: the layout's shift alone
    liftA?.cancel(); liftA = undefined;
    if (lift && !q) lift.animate([{ transform: `translateY(${-6 + clamp(d)}px)` }, { transform: 'none' }], { duration: 380, easing: SPRING });
    // the page's own blocks replay their stagger by themselves (display back on); the badge's bio and shelf aren't its
    // children, so they rise here. Calm: kb-stagger is off (lowfx) or 1 ms, so every block fades back here
    for (const el of all(q ? '[data-away]' : '.lift [data-away]')) {
      el.animate(q ? [{ opacity: 0 }, { opacity: 1 }] : [{ opacity: 0, transform: 'translateY(12px)' }, { opacity: 1, transform: 'none' }],
        { duration: q ? 150 : 460, delay: q ? 0 : 40, easing: EASE, fill: 'backwards' });
    }
    if (shield) fade(shield, true, { duration: q ? 150 : 200 });
    removeOverlay(tok); tok = 0;
    phase = 'idle'; hold = false;
    gear?.querySelector('button')?.focus({ preventScroll: true });
  }
  // at once, no motion: another tab took the screen (only code can: the nav is hidden), or the chunk failed
  function reset() {
    run++;
    fades.forEach((a) => a.cancel()); fades = []; liftA?.cancel(); liftA = undefined;
    set = false; hold = false; pending = false; phase = 'idle';
    edit = false; ui.look = null; ui.tryOn = null;
    if (etok) { removeOverlay(etok); etok = 0; }
    if (tok) { removeOverlay(tok); tok = 0; }
  }
  $effect(() => { if (ui.tab !== 'profile') untrack(() => { if (phase !== 'idle') reset(); }); });

  async function keepAccount() {
    try { session.me = await api.keepMe(); haptic.ok(); say(t('del.kept'), 'raising_hands_3d_default'); }
    catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
</script>

<div class="page scroll stagger" class:set class:mode={phase !== 'idle'} class:hold bind:this={page}>
  {#if me?.founder && me.role === 'admin'}<span class="ai"><IconButton icon={Gauge} size="s" label={t('me.ai')} onclick={() => sheets.aiLimits()} /></span>{/if}
  <div class="gears" class:out={!me?.student && !set} class:theme-dark={!me?.student && !set}>
    {#if me?.student && (staff || sg || hd)}
      <!-- the panels (the only staff things on a normal tab), each with what waits for it: the admin's (a moderator's
        is the content part) and the Student Government's (its queue of appeals) -->
      <span class="shield" bind:this={shield}>
        {#if staff}<IconButton icon={ShieldCheck} size="s" label={t('me.admin')} badge={asks} onclick={() => sheets.admin()} />{/if}
        {#if sg}<IconButton icon={Landmark} size="s" label={t('apl.sg')} badge={sgNew} onclick={() => sheets.sgQueue()} />{/if}
        {#if hd}<IconButton icon={MessageCircleQuestion} size="s" label={t('ask.queue')} badge={hdNew} onclick={() => sheets.helpQueue()} />{/if}
      </span>
    {/if}
    <!-- settings in place; in them, the check that ends them (a tap while the motion runs is ignored). The round
      Button itself (IconButton draws one icon; this one crossfades two); a guest's sits on the sign-in card: glass -->
    <span class="gear" class:done={phase === 'entering' || phase === 'on'} bind:this={gear}>
      <Button kind={!me?.student && !set ? 'glass' : 'gray'} size="s" round label={t(phase === 'entering' || phase === 'on' ? 'me.done' : 'me.settings')}
        onclick={() => { if (phase === 'idle') enter(); else if (phase === 'on') { if (edit) save(); else close(tok, true); } }}>
        {#snippet icon()}<span class="gi"><SettingsIcon size={18} strokeWidth={2} /></span><span class="gi c"><Check size={18} strokeWidth={2.4} /></span>{/snippet}
      </Button></span>
  </div>
  {#if me?.student}
    <!-- my photo: settings, or in them the photo's menu at it -->
    {#if shown}<div class="lift" bind:this={lift}><Hero p={shown} qr={me.qr} live={ui.tab === 'profile'}
      onphoto={(el) => { if (phase === 'idle') enter(); else if (phase === 'on' && !edit) list?.photoMenu(el); }} /></div>{/if}
    <!-- my weeks in a row, my friends' beside it (both already loaded with the app) -->
    {#if rest && streak}<Streak a={streak} mine {friends} />{/if}
    <!-- two squares: my friends as a cluster of faces, and my invite -->
    {#if rest}<div class="duo" data-away>
      <!-- its name reads as it shows ("Friends 3"), then the requests (the badge drawn in the corner, last in the DOM) -->
      <button class="sq fr surface" onclick={() => { haptic.tap(); sheets.friends(); }}
        aria-label={asked ? `${t('page.friends')} ${friends.length ? friends.length : t('fr.add')} ${asked}, ${t('fr.requests')}` : undefined}>
        {#if friends.length}
          <span class="cluster" aria-hidden="true">{#each faces.slice(0, SPOTS.length) as r, i (r.person.id)}
            {@const [w, x, y] = SPOTS[i]}<span class="spot" style="--i:{i};width:{w}%;left:{x}%;top:{y}%"><Avatar person={r.person} size={Math.round(w * 1.3)} tappable={false} /></span>{/each}</span>
        {:else}<span class="cluster ghost" aria-hidden="true">{#each SPOTS.slice(0, 9) as [w, x, y], i (i)}<span class="spot" style="--i:{i};width:{w}%;left:{x}%;top:{y}%">{#if !i}<Plus size={22} strokeWidth={2.4} />{/if}</span>{/each}</span>{/if}
        <span class="ft"><b>{t('page.friends')}</b> {#if friends.length}<span class="num fn">{friends.length}</span>{:else}<i>{t('fr.add')}</i>{/if}</span>
        {#if asked}<b class="req num">{asked}</b>{/if}
      </button>
      {#if me.referrals}<Invite r={me.referrals} ach={card?.awards.achievements.find((a) => a.code === 'referral')} />{/if}
    </div>{/if}
  {:else if session.failed}
    <!-- the app couldn't reach us (a bad network at start): not the guest card, which reads as being signed out -->
    <section class="failed surface" data-away>
      <p class="t-body">{t('common.offline')}</p>
      <Button kind="secondary" size="m" onclick={() => { haptic.tap(); void loadMe(false, true); }}>{t('me.retry')}</Button>
    </section>
  {:else if session.ready}
    <section class="guest" data-away>
      <div class="mark"><KbtuMark /></div>
      <h1 class="t-h1">{t('guest.title')}</h1>
      <p class="t-body">{t('guest.text')}</p>
      <Button kind="primary" size="l" full onclick={() => sheets.login()}>{t('guest.button')}</Button>
    </section>
  {/if}
  {#if rest}
  {#if helpAsk && me?.student}
    <div data-away><ActionCard icon={HeartHandshake} title={t('help.ask')} action={t('help.go')} onclick={() => { haptic.tap(); helpDone(); helpTapped = true; sheets.helpUs(); }} /></div>
  {/if}
  {#if me?.deleteAt}
    <!-- the week to change my mind (DeleteSheet), with the way back -->
    <div data-away><Notice tone="danger" text={t('del.soon', { date: dayMonth(me.deleteAt) })} action={{ label: t('del.keep'), onclick: keepAccount }} /></div>
  {/if}

  <!-- the term: a strip of its weeks, the academic calendar behind it; out of term the row
       names what comes next. Under it KBTU's psychologist and the anthem -->
  <div data-away><Group>
    {#if sem}
      <!-- one track with the term filled to this week and a glowing dot on it,
           the midterm a gold band, the exams red at the end; the next calendar day its own row, never cut -->
      {@const at = (w: number) => `${((w - 0.5) / (sem.weeks + 1)) * 100}%`}
      <!-- engine: Group takes Rows alone; kb-row (Row's own mark) gives the strip the line under it -->
      <button class="sem kb-row" onclick={() => sheets.academic()}>
        <span class="sem-h"><b>{sem.over ? t('sem.over') : t('sem.week', { n: sem.week, of: sem.weeks })}</b>
          <span class="left">{sem.toExams ? tn('sem.toExams', sem.toExams) : t('sem.examsNow')}</span></span>
        <span class="track" aria-hidden="true">
          <i class="band" style="left:{((sem.mid[0] - 1) / (sem.weeks + 1)) * 100}%;width:{((sem.mid[1] - sem.mid[0] + 1) / (sem.weeks + 1)) * 100}%"></i>
          <i class="exam"></i>
          <i class="fill" style="width:{sem.over ? '100%' : at(sem.week)}"></i>
          {#if !sem.over}<i class="dot" style="left:{at(sem.week)}"></i>{/if}
        </span>
        <span class="sem-l"><span>{semFrom}</span><span style="left:{at((sem.mid[0] + sem.mid[1]) / 2)}">{t('sem.mid')}</span><span>{t('sem.exams')}</span></span>
      </button>
      {#if up}<Row icon={CalendarDays} title={nameOf(up)} subtitle={whenOf(up)} accessory="chevron" onclick={() => sheets.academic()} />{/if}
    {:else}
      <Row icon={CalendarDays} title={t('acad.title')} subtitle={up ? `${nameOf(up)} · ${whenOf(up)}` : t(terms === MASTER ? 'acad.subM' : 'acad.sub')} accessory="chevron" onclick={() => sheets.academic()} />
    {/if}
  </Group></div>

  {#if me?.reports && (me.student || reportLog?.length) && (!me.reports.consent || reportLog)}
    <div data-away><Group caption={t('evr.log')}>
      {#if !me.reports.consent}
        <Row title={t('evr.mine')} accessory="chevron" onclick={() => setReportConsent(true)} />
      {:else if reportLog}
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
    </Group></div>
  {/if}

  <!-- KBTU's own: its psychologist, the anthem, and the big screen / appeals where they show -->
  <div data-away><Group>
    <!-- KBTU's psychologist: one quiet row, a small button to their own booking page (nothing else) -->
    <Row icon={MessageCircleHeart} title={t('psy.kbtu')}>{#snippet trailing()}
      <Button kind="secondary" size="s" onclick={() => openLink(PSYCHOLOGIST)}><span class="bk">{t('me.psychBook')}<ArrowUpRight size={14} strokeWidth={2.4} /></span></Button>{/snippet}</Row>
    <!-- the check-in page lives in Studio; here only for whom Studio doesn't lead there (a door handed over, the app's
         admin, while a session is open: server account.me) and a helper's own QR -->
    {#if session.me?.bigScreen === 'qr' || (session.me?.bigScreen === 'pair' && !session.me.memberships.some((m) => may(m, 'events')))}<Row icon={MonitorUp} title={t('scr.page')} accessory="chevron" onclick={() => sheets.bigScreen()} />{/if}
    <!-- KBTU's anthem: the words and the song -->
    <Row icon={Music} title={t('anthem.title')} accessory="chevron" onclick={() => sheets.anthem()} />
    <!-- games played together, each on their own phone (Spy) -->
    <Row icon={Gamepad2} title={t('games.title')} accessory="chevron" onclick={() => sheets.spy()} />
    <!-- appeals to the Student Government (APPEALS): their entry is the Forum tab's card under the composer;
         here only for a person without that tab, so nobody loses it (SG's queue is its panel, top right) -->
    {#if session.me?.appeals && !session.channel}<Row icon={Megaphone} title={t('apl.row')} accessory="chevron" onclick={() => { haptic.tap(); sheets.appeals(); }} />{/if}
    <!-- library seats (LIBRARY): my seat at a glance, else the free ones -->
    {#if session.me?.library}{@const lib = data.library}
      <Row icon={Armchair} title={t('lib.title')} accessory="chevron" onclick={() => { haptic.tap(); sheets.library(); }}
        subtitle={lib?.mine ? t('lib.mineLine', { table: lib.mine.table, seat: lib.mine.seat, until: clock(lib.mine.until) }) : lib?.rooms.length ? t('lib.freeLine', { n: lib.rooms.reduce((s, r) => s + r.free, 0) }) : undefined} />
    {/if}
  </Group></div>

  <AppCard />
  {/if}
  <!-- last before the tail, so no block's stagger delay shifts -->
  <!-- a failure inside the list shows itself instead of a blank page (Settings came up empty on phones) -->
  {#if set && List}<svelte:boundary onerror={(e) => console.error(e)}><List bind:this={list} editing={edit} onlanyard={lanyard} />
    {#snippet failed(error, retry)}<p class="t-foot crash">{String((error as Error)?.message ?? error).slice(0, 300)} <button class="t-foot" onclick={retry}>↻</button></p>{/snippet}
  </svelte:boundary>{/if}
  <div class="tail"></div>
</div>

<style>
  .page { position: absolute; inset: 0; padding: var(--page-top) var(--gutter) 0; display: flex; flex-direction: column; gap: 16px; }
  .page > :global(*) { flex-shrink: 0; }
  .log-entry { display: grid; gap: 4px; padding: var(--s-3) var(--s-4); overflow-wrap: anywhere; }
  .log-entry + .log-entry { border-top: 0.5px solid var(--separator); }
  .log-comment { font-size: var(--fs-sub); white-space: pre-wrap; }
  /* settings in place: what leaves is gone after the swap; the panels' buttons step aside; no taps while a fade runs */
  .page.set :global([data-away]) { display: none; }
  .shield { display: flex; gap: 8px; }
  .mode .shield { opacity: 0; pointer-events: none; }
  .ai { position: absolute; top: calc(var(--page-top) - 6px); left: var(--gutter); z-index: 1; display: flex; transition: opacity var(--t-fast); }
  .mode .ai { opacity: 0; pointer-events: none; }
  .hold { pointer-events: none; }


  .guest { display: flex; flex-direction: column; gap: 12px; padding: 22px 18px 18px; border-radius: var(--r-xl); background: radial-gradient(90% 80% at 20% 0%, rgba(124, 77, 255, 0.55), transparent 60%), linear-gradient(160deg, #2443B8, #101633); color: #fff; }
  .guest p { color: rgba(255, 255, 255, 0.82); }
  .failed { display: flex; flex-direction: column; align-items: center; gap: 12px; padding: 24px 18px; text-align: center; }
  .failed p { color: var(--text-2); }
  .mark { color: #fff; width: 64px; height: 64px; border-radius: 20px; background: rgba(255, 255, 255, 0.14); display: flex; align-items: center; justify-content: center; box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.2); }

  /* my friends and my invite: two squares under the badge (Invite.svelte is the right one) */
  .duo { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  .sq { position: relative; overflow: hidden; aspect-ratio: 1; display: flex; flex-direction: column; justify-content: space-between; padding: 14px; border-radius: var(--r-l); text-align: left; }
  .sq:active { transform: scale(0.97); }
  .fr { background: radial-gradient(90% 70% at 15% 0%, var(--accent-soft), transparent 70%), var(--surface); }
  .cluster { position: relative; display: block; width: 100%; aspect-ratio: 132 / 104; }
  .spot { position: absolute; aspect-ratio: 1; display: flex; border-radius: 50%; box-shadow: 0 0 0 2px var(--surface-solid), 0 6px 14px -8px rgba(0, 0, 0, 0.45);
    z-index: calc(10 - var(--i)); animation: pop 520ms cubic-bezier(.2, .9, .25, 1.2) backwards; animation-delay: calc(120ms + var(--i) * 55ms); }
  .spot :global(.av) { width: 100% !important; height: 100% !important; }
  .spot :global(.seal) { display: none; }
  :global(html.lowfx) .spot { animation: none; }
  @keyframes pop { from { opacity: 0; transform: scale(0.6); } }
  /* no friends yet: the places waiting for them, the biggest with a plus (not a waving hand) */
  .ghost .spot { align-items: center; justify-content: center; background: var(--fill); box-shadow: none; color: var(--accent); }
  .ghost .spot:not(:first-child) { opacity: 0.55; }
  .ft { display: flex; align-items: baseline; gap: 8px; }
  .ft b { font: 700 var(--fs-body)/1.2 var(--font-text); }
  .ft i { font: 500 var(--fs-sub)/1.3 var(--font-text); font-style: normal; color: var(--text-2); }
  .fn { font: 700 var(--fs-body)/1 var(--font-text); color: var(--text-3); }
  .sq .req { position: absolute; top: 12px; right: 12px; z-index: 11; }
  .req { min-width: 22px; height: 22px; padding: 0 7px; border-radius: 11px; background: var(--danger); color: #fff; font: 700 12px/22px var(--font-text); text-align: center; }
  /* the shield and the gear: in the lanyard's gap right of its strap */
  .gears { position: absolute; top: calc(var(--page-top) - 6px); right: var(--gutter); z-index: 1; display: flex; gap: 8px; }
  /* a guest's gear sits over the sign-in card's corner: in it, on its glass */
  /* 320 px with all three (shield, SG, gear): clear of the strap */
  @media (max-width: 340px) { .gears, .shield { gap: 6px; } }
  .gears.out { top: calc(var(--page-top) + 12px); right: calc(var(--gutter) + 12px); }
  .gear { display: flex; }
  /* the gear and the check stacked in one circle, crossfading (icons()) */
  .gi { position: absolute; inset: 0; display: grid; place-items: center; }
  .gi.c, .done .gi:not(.c) { opacity: 0; }
  .done .gi.c { opacity: 1; color: var(--accent-text); }

  /* the term's strip of weeks, the first block of its group */
  .sem { display: flex; flex-direction: column; gap: 12px; padding: 16px 16px 14px; text-align: left; }
  /* a <button> doesn't stretch its flex children on older iOS WebKit: the track had no width and every label sat on the
     left ("3midterms", Oct 31) */
  .sem > * { width: 100%; }
  .sem-h { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; }
  .sem-h b { font: 700 var(--fs-t3)/1.15 var(--font-display); letter-spacing: -0.02em; color: var(--text); }
  @media (max-width: 359px) { .sem-h b { font-size: var(--fs-card); white-space: nowrap; } } /* 320 px: the week on one line beside what's left */
  .left { flex: none; font: 600 var(--fs-cap)/1 var(--font-text); color: var(--text-3); }
  .track { position: relative; height: 10px; margin: 6px 0 2px; border-radius: 5px; background: var(--surface-3); }
  .track i { position: absolute; top: 0; bottom: 0; border-radius: 5px; }
  .band { background: rgba(245, 177, 61, 0.38); }
  .exam { right: 0; width: calc(100% / 16); background: rgba(240, 82, 74, 0.75); }
  .fill { left: 0; background: var(--accent); }
  .dot { top: 50% !important; bottom: auto !important; width: 16px; height: 16px; translate: -50% -50%; border-radius: 50% !important;
    background: #fff; box-shadow: 0 0 0 3px var(--accent), 0 2px 6px rgba(0, 0, 0, 0.25); }
  .sem-l { position: relative; display: flex; justify-content: space-between; font: 600 var(--fs-cap)/1 var(--font-text); color: var(--text-3); }
  .sem-l span:nth-child(2) { position: absolute; translate: -50% 0; color: var(--warning-text); }
  .sem-l span:last-child { color: var(--danger-text); }
  .bk { display: inline-flex; align-items: center; gap: 3px; } /* the word and its ↗ on one line */

  .tail { flex: none; height: calc(var(--bottom) + 12px); }
  .crash { padding: 16px; color: var(--danger-text); word-break: break-word; }
</style>
