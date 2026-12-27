// An assistant's answer as the server writes it (logic/assistant.py): the answer in the first line, a fact a line (some
// led by one emoji), the source last, alone in brackets. Split for drawing (screens/assistant): the emoji apart, so a
// wrapped line hangs beside it; the source apart, a caption without its brackets. Nothing else is touched.
/** rows: a table the model drew with pipes ("| Place | Floor |"), its first row the head; e and t are then empty */
export type AnswerLine = { e: string; t: string; rows?: string[][] };

// one leading emoji with its tail (a keycap, a flag, a joined family, a skin tone), then the words
let LEAD: RegExp | null = null;
try {
  LEAD = new RegExp('^((?:[0-9#*]\\uFE0F?\\u20E3|\\p{Regional_Indicator}{2}|\\p{Extended_Pictographic})(?:[\\uFE0F\\u200D]|\\p{Emoji_Modifier}|\\p{Extended_Pictographic})*)\\s*(\\S.*)$', 'u');
} catch { /* an engine without Unicode properties: the line stays whole */ }

/** the whole line is one bracketed group: "(Handbook (2026), p. 3)" yes; "(a) and (b)" or "see (p. 3)" no */
function bracketed(s: string): boolean {
  if (!s.startsWith('(') || !s.endsWith(')')) return false;
  let depth = 0;
  for (let i = 0; i < s.length; i++) {
    if (s[i] === '(') depth++;
    else if (s[i] === ')' && --depth === 0 && i < s.length - 1) return false;
  }
  return depth === 0;
}

/** An answer still being written: its last line waits until whole when it is a table's row or the source (a row
 *  would grow cell by cell, the source would show as a fact and then jump down into its caption). */
export const written = (text: string): string => {
  const at = text.lastIndexOf('\n') + 1;
  return at && /^\s*[|(]/.test(text.slice(at)) ? text.slice(0, at) : text;
};

export function answer(text: string): { lines: AnswerLine[]; source: string } {
  const rows = text.split('\n').map((r) => r.trim()).filter(Boolean);
  // an answer of one line is the answer, whatever its brackets
  const source = rows.length > 1 && bracketed(rows[rows.length - 1]) ? rows.pop()!.slice(1, -1).trim() : '';
  const lines: AnswerLine[] = [];
  for (const r of rows) {
    if (r.length > 1 && r.startsWith('|') && r.endsWith('|')) {
      const cells = r.slice(1, -1).split('|').map((c) => c.trim()), last = lines[lines.length - 1];
      if (cells.every((c) => /^:?-+:?$/.test(c))) continue; // the rule under the head
      if (last?.rows) last.rows.push(cells); else lines.push({ e: '', t: '', rows: [cells] });
    } else { const m = LEAD?.exec(r); lines.push(m ? { e: m[1], t: m[2] } : { e: '', t: r }); }
  }
  return { source, lines };
}
