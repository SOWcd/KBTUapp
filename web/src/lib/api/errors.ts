import type { ApiError } from './types';

export class ApiErr extends Error {
  constructor(public code: ApiError['error'], message?: string, public data: Record<string, unknown> = {}, public status?: number) { super(message || code); }
}

/** The request never reached the server (no network, the server down). */
export const unreachable = (e: unknown): boolean => e instanceof ApiErr && e.code === 'unavailable' && e.message === 'network';

type Kind = import('../stats').ApiKind;
/** What a failed call is, in the classes the client counts (lib/stats.ts ApiKind). */
export function kindOf(e: unknown): Kind | null {
  if (!(e instanceof ApiErr)) return null;
  if (e.code === 'unavailable' && e.message === 'network') return 'network';
  if (e.code === 'unavailable' && e.message === 'aborted') return 'away';
  if ((e.status ?? 0) >= 500) return 'server';
  if (e.code === 'forbidden' && (e.message === 'init_data' || e.message === 'consent')) return e.message === 'init_data' ? 'expired' : 'consent';
  return e.code;
}

/** The toast for a failure: what happened and what to do next. null: a sheet or nothing answers it (consent, ban, the
 *  app hidden mid-call), or a code whose meaning only its screen knows (full, closed, guest_list: data.errorText). */
export function failKey(kind: Kind | null): 'common.offline' | 'common.server' | 'common.tooFast' | 'common.expired' | 'common.gone' | 'common.noAccess' | 'common.badInput' | 'common.changed' | 'common.studentsOnly' | null {
  switch (kind) {
    case 'network': return 'common.offline';
    case 'server': case 'unavailable': return 'common.server';
    case 'rate_limited': return 'common.tooFast';
    case 'expired': case 'unauthorized': return 'common.expired';
    case 'not_found': return 'common.gone';
    case 'forbidden': return 'common.noAccess';
    case 'bad_input': return 'common.badInput';
    case 'conflict': return 'common.changed';
    case 'need_student': return 'common.studentsOnly';
    default: return null;
  }
}

/** The last failed call, so a bare "Something went wrong" toast right after it can say why (state/ui.svelte.ts say). */
export const lastFail: { kind: Kind | null; at: number } = { kind: null, at: 0 };
