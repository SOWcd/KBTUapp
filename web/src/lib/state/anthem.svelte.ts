// KBTU's anthem as it plays: what the capsule and the sheet show of it (App.svelte's live status reads it at the start; the
// audio itself is anthemPlayer.ts, with the sheet's chunk).

/** fair: this play is followed from its start with nothing skipped (the award's rule); done: it ended and stands at
 *  its end (repeat off) until played again; won: the award was given in this session; bg: playing with the sheet closed */
export const anthem = $state({ on: false, waiting: false, repeat: false, cur: 0, dur: 211, bg: false, fair: false, done: false, won: false }); // 211: the file's length, shown before it loads
