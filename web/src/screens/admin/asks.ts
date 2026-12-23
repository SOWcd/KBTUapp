// Which staff taps ask first because nothing brings them back (Done has no Undo for them)

/** A take-down with no way back: a forum request (inbox NO_UNDO_KINDS), a Telegram comment still up (Telegram can't
 * bring a deleted message back). One the AI already removed is only confirmed. */
export const noWayBack = (r: { target: string; removed?: boolean }) => r.target === 'ask' || (r.target === 'tgc' && !r.removed);

/** A new President steps the current one down to Vice (oversight.set_role): asked first, as removing someone is. */
export const stepsDown = (team: { id: number; role: string }[], r: string, who: number | null) =>
  r === 'president' && team.some((m) => m.role === 'president' && m.id !== who);
