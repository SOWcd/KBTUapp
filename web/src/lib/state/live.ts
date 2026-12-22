// The capsule's live status: a check-in running, the anthem playing in the background, an event my club hosts (an hour
// before till the end), a class within the next hour, an event today I'm going to. Read inside App's $derived.
import type { Live } from '../../ui/Capsule.svelte';
import { classesLeft } from '../classes';
import { endOf } from '../eventTime';
import { subjectOf, t } from '../i18n/index.svelte';
import { classEmoji } from '../i18n/subjects';
import { dayNo, time } from '../time';
import { anthem } from './anthem.svelte';
import { data } from './data.svelte';
import { classKey, skipped } from './skips';
import { openCheckin } from './openers';
import { runningCheckin, session } from './session.svelte';
import { sheets } from './sheets';
import { ui } from './ui.svelte';

// the anthem playing in the background (its sheet's small button): the time left, a tap opens the sheet again
function anthemLive(): Live | null {
  if (!anthem.bg) return null;
  const left = Math.max(0, Math.floor(anthem.dur) - Math.floor(anthem.cur));
  return { kind: 'class', title: t('anthem.title'), at: 0, emoji: 'headphone_3d', tint: 'var(--accent)', label: `−${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`, onopen: () => sheets.anthem() };
}

export function liveAt(now: number): Live | null {
  const running = runningCheckin(now); // wins over a class or an event while it runs
  if (running) return { kind: 'checkin', title: running.title, at: now, emoji: 'laptop_3d', tint: 'var(--accent)', label: t('cap.checkin'), onopen: () => openCheckin(running) };
  const song = anthemLive();
  if (song) return song;
  const today = dayNo(now);
  const ev = data.events.find((e) => e.my?.status === 'going' && e.status !== 'cancelled' && dayNo(e.startsAt) === today && endOf(e) > now
    && (e.endsAt ?? e.startsAt) - e.startsAt < 86400); // not one of several days (a casting over a week: owner, Nov 3)
  // my club hosts (or co-hosts) it: an hour before till the end, its card with the team's tools (scanner: EventSheet) (owner, Nov 15)
  const mine = new Set(session.me?.memberships.map((x) => x.org.id));
  const host = data.events.find((e) => e.status !== 'cancelled' && (mine.has(e.org.id) || (!!e.coHost && mine.has(e.coHost.id)))
    && e.startsAt - 3600 <= now && endOf(e) > now && (e.endsAt ?? e.startsAt) - e.startsAt < 86400);
  if (host) {
    const mins = Math.ceil((host.startsAt - now) / 60);
    return { kind: 'event', title: host.title, at: host.startsAt, emoji: host.emoji ?? host.org.emoji, tint: host.tint,
      label: mins > 0 ? t('cap.inMin', { n: mins }) : host.endsAt ? t('cap.until', { time: time(host.endsAt) }) : time(host.startsAt),
      onopen: () => sheets.event(host.id) };
  }
  const cls = classesLeft(data.schedule, now).find((x) => x.b - now <= 3600 && !skipped.has(classKey(today, x.c)));
  if (cls) {
    const mins = Math.ceil((cls.b - now) / 60);
    return { kind: 'class', title: subjectOf(cls.c) + (cls.c.room ? ' · ' + cls.c.room : ''), at: cls.b, emoji: classEmoji(cls.c), tint: '#2FBF71',
      label: mins > 0 ? t('cap.inMin', { n: mins }) : t('cap.until', { time: cls.c.ends }), onopen: () => { ui.tab = 'afisha'; } };
  }
  if (ev) return { kind: 'event', title: ev.title, at: ev.startsAt, emoji: ev.emoji ?? ev.org.emoji, tint: ev.tint, label: time(ev.startsAt), onopen: () => sheets.ticket(ev.id) };
  return null;
}
