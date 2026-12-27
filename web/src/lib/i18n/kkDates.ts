// Kazakh dates where the browser has none: Chrome and Edge on a computer (Telegram for Windows too) ship no Kazakh month
// or weekday names and write 14 March as "M03 14"; Android's Chrome and every iPhone have them. kk.ts imports this, so it
// is in memory before the first Kazakh date is drawn, and only for who reads Kazakh. A browser with the names keeps its own.
const MONTHS = ['қаңтар', 'ақпан', 'наурыз', 'сәуір', 'мамыр', 'маусым', 'шілде', 'тамыз', 'қыркүйек', 'қазан', 'қараша', 'желтоқсан'];
const DAYS = { Sun: ['жексенбі', 'жс'], Mon: ['дүйсенбі', 'дс'], Tue: ['сейсенбі', 'сс'], Wed: ['сәрсенбі', 'ср'], Thu: ['бейсенбі', 'бс'], Fri: ['жұма', 'жм'], Sat: ['сенбі', 'сб'] };
const Native = Intl.DateTimeFormat;

/** The dates the app writes (a day, a month in words, a year, a weekday), as a browser with Kazakh data writes them. */
export function kazakh(o: Intl.DateTimeFormatOptions) {
  const en = new Native('en-US', { timeZone: o.timeZone, year: 'numeric', month: 'numeric', day: 'numeric', weekday: 'short' });
  const read = (d?: Date | number) => {
    const p = Object.fromEntries(en.formatToParts(d).map((x) => [x.type, x.value])), long = MONTHS[Number(p.month) - 1];
    const month = o.month === 'short' ? long.slice(0, 3) + '.' : o.day || o.year ? long : long[0].toUpperCase() + long.slice(1);
    const date = [o.year && `${p.year} ж.`, o.day && p.day, o.month && month].filter(Boolean).join(' ');
    const weekday = o.weekday && DAYS[p.weekday as keyof typeof DAYS][o.weekday === 'long' ? 0 : 1];
    return { day: p.day, month, same: `${p.year} ${p.month}`, text: [date, weekday].filter(Boolean).join(', ') };
  };
  return {
    format: (d?: Date | number) => read(d).text,
    /** days only: "12–24 қазан", "31 тамыз – 4 қыркүйек" */
    formatRange(from: Date | number, to: Date | number) {
      const a = read(from), b = read(to);
      return a.text === b.text ? a.text : a.same === b.same ? a.text.replace(a.day, `${a.day}–${b.day}`) : `${a.text} – ${b.text}`;
    },
  };
}

if (!/қаңтар/i.test(new Native('kk', { month: 'long', timeZone: 'UTC' }).format(0))) {
  const words = (o: Intl.DateTimeFormatOptions) => (o.weekday || o.month === 'long' || o.month === 'short') && !o.hour && !o.minute;
  Object.assign(Intl, {
    DateTimeFormat: new Proxy(Native, {
      construct: (_, [lang, o = {}]: [string?, Intl.DateTimeFormatOptions?]) => (/^kk\b/.test(String(lang)) && words(o) ? kazakh(o) : new Native(lang, o)),
    }),
  });
}
