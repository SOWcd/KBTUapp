// "Something's wrong here" on the campus map (CampusMap.svelte): a long press in place marks the spot (the map's
// flaws marked in the app, not by screenshots), with a line of text, to the admin's list with its floor and the plan's
// units. Only my own open ones show, as small pins; never anyone else's (the admin's list has all of them). A pin at
// the pressed point while the note is written, a check on it once saved; a tap on one shows its words.
import { api, ApiErr } from '../../lib/api';
import { t } from '../../lib/i18n/index.svelte';
import { whenLine } from '../../lib/time';
import { haptic } from '../../lib/tg';
import { say } from '../../lib/state/ui.svelte';
import { session } from '../../lib/state/session.svelte';
import { sheets } from '../../lib/state/sheets';
import type { Ver } from '../../lib/mapgl';
import { fromPlan, toPlan } from './planUnits';

export type Flaw = { id: number; ver: string; floor: number; u: number; v: number; px: number | null; py: number | null; body: string };

/** mine on this floor of this map: its own spot, or on another map through the 2023 plan's units */
export function flawsOn(mine: Flaw[], cur: number, ver: Ver) {
  return mine.flatMap((m) => {
    if (m.floor !== cur) return [];
    const [u, v] = m.ver === ver ? [m.u, m.v] : m.px != null && m.py != null ? fromPlan(ver, m.px, m.py) : [-1, -1];
    return u >= 0 && u <= 1 && v >= 0 && v <= 1 ? [{ id: m.id, u, v, body: m.body }] : [];
  });
}

/** the note's sheet, then the spot sent: the flaw as mine (the server answers 204: a negative id until the next visit
 *  lists it with its own), or null when cancelled or it failed (said) */
export function sendFlaw(spot: { ver: Ver; floor: number; u: number; v: number; px: number; py: number }): Promise<Flaw | null> {
  return sheets.askText({ title: t('map.flawTitle'), text: t('map.flawText', { floor: spot.floor }), ok: t('map.flawSend'), cancel: t('common.cancel'), placeholder: t('map.flawPh'), max: 300 })
    .then((body) => body ? api.mapFlaw({ ...spot, body }).then(() => {
      haptic.ok(); say(t('map.flawThanks'), 'sparkles_3d');
      return { id: -Date.now(), ...spot, body };
    }) : null)
    .catch((e: unknown) => {
      const retry = e instanceof ApiErr && e.code === 'rate_limited' && e.message === 'map_flaws_daily' ? e.data.retry : undefined;
      // The toast shows minutes: round up so the displayed time never precedes an available slot.
      say(typeof retry === 'number' && Number.isFinite(retry)
        ? t('map.flawLimit', { when: whenLine(Math.ceil(retry / 60) * 60) }) : t('common.error'), 'warning_3d');
      return null;
    });
}

type Pt = { x: number; y: number };
/** The map's flaws (CampusMap): mine on this floor, the one being written, the check on a saved one, the one whose
 *  words show. hold(): a long press in place, true when it took it */
export function mapFlaws(o: { ver: () => Ver; cur: () => number; uvAt: (x: number, y: number) => number[]; gone: () => boolean;
  lift: (at: Pt) => void; held: () => void }) {
  let mine = $state<Flaw[]>([]);
  let draft = $state<{ ver: Ver; f: number; u: number; v: number } | null>(null);
  let okId = $state(0), seen = $state(0), okT = 0;
  const can = () => !!session.me?.student && session.board; // where the policy's section 12 is in force (BOARD), for everyone it covers
  $effect(() => { if (can()) api.mapFlawsMine().then((l) => (mine = l), () => {}); });
  const here = $derived(flawsOn(mine, o.cur(), o.ver()));
  return {
    get here() { return here; },
    get draft() { return draft; },
    get okId() { return okId; },
    get seen() { return seen; },
    set seen(v: number) { seen = v; },
    stop: () => clearTimeout(okT),
    hold(at: Pt): boolean {
      const [u, v] = o.uvAt(at.x, at.y);
      if (o.gone() || !(u >= 0 && u <= 1 && v >= 0 && v <= 1) || !can()) return false; // a hold that fired as the map closed
      haptic.soft(); o.held(); seen = 0;
      const [px, py] = toPlan(o.ver(), u, v), f = o.cur(), vr = o.ver();
      draft = { ver: vr, f, u, v };
      o.lift(at); // zoomed in, a spot low on the screen comes up above the sheet the note is written in
      void sendFlaw({ ver: vr, floor: f, u, v, px, py }).then((m) => {
        if (!m || o.gone()) return; // cancelled, failed, or sent as the map closed: nothing of it to mark
        mine = [...mine, m];
        okId = m.id; clearTimeout(okT); okT = window.setTimeout(() => (okId = 0), 1400);
      }).finally(() => (draft = null));
      return true;
    },
  };
}
