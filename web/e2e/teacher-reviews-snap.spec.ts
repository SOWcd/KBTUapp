// A subject's review in taps (screens/forum/ReviewAsk inside the Forum's composer), at 375 and 320 px in both themes
// (the snap-* projects): the way in from Reviews, a card with a review written in taps and an older free one, the
// form with a few answers, a card with no review yet. The answers are the post's own lines: put away and opened
// again, the draft keeps them. Compared with e2e/snapshots/ in the Linux browser (PW_WS), as snap.spec.ts does.
import { writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { test, expect, settled, type Phone } from './fixtures';
import ru from '../src/lib/i18n/ru';

const s = (k: keyof typeof ru) => ru[k] as string;
const CALC = '\u041c\u0430\u0442\u0435\u043c\u0430\u0442\u0438\u0447\u0435\u0441\u043a\u0438\u0439 \u0430\u043d\u0430\u043b\u0438\u0437 2';
const PHYS = '\u0424\u0438\u0437\u0438\u043a\u0430 1';
const TEACHER = '\u0418\u0432\u0430\u043d\u043e\u0432\u0430 \u0410. \u0411.';
const OLD = '\u041b\u0435\u043a\u0446\u0438\u0438 \u043f\u043e\u043d\u044f\u0442\u043d\u044b\u0435, \u043d\u043e \u0434\u043e\u043c\u0430\u0448\u043a\u0438 \u043a\u0430\u0436\u0434\u0443\u044e \u043d\u0435\u0434\u0435\u043b\u044e. \u0413\u043e\u0442\u043e\u0432\u044c\u0442\u0435\u0441\u044c \u043a \u0442\u0435\u0441\u0442\u0430\u043c \u0437\u0430\u0440\u0430\u043d\u0435\u0435.';
const FREE = '\u0420\u0430\u0437\u0431\u0438\u0440\u0430\u0439\u0442\u0435 \u0441\u0442\u0430\u0440\u044b\u0435 \u0432\u0430\u0440\u0438\u0430\u043d\u0442\u044b \u0444\u0438\u043d\u0430\u043b\u0430, \u0437\u0430\u0434\u0430\u0447\u0438 \u043f\u043e\u0445\u043e\u0436\u0438\u0435.';
// a review as the form writes it (lib/subjects withAnswer), under the subject's line the server puts on top
const NEW = [`${s('rq.teacher')}: ${TEACHER}`, `${s('rq.grade')}: ${s('rq.grade.2')}`, `${s('rq.attend')}: ${s('rq.attend.1')}`,
  `${s('rq.exams')}: ${s('rq.exams.1')}, ${s('rq.exams.2')}`, `${s('rq.pass')}: ${s('rq.pass.2')}`, FREE].join('\n');
const sq = (x: string) => `'${x.replace(/'/g, "''")}'`;

/** the way in a student takes: the Forum, its places, Reviews (after the Afisha is in: the clock's jump in shot() would
 *  call a half-loaded app offline) */
async function reviews(open: (who: 'Ali') => Promise<Phone>) {
  const p = await settled(await open('Ali')), page = p.page;
  await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s('tab.forum')}`) }).click();
  await page.getByRole('button', { name: s('fc.places'), exact: true }).click();
  await page.getByRole('menuitem', { name: s('rv.title'), exact: true }).click();
  return { p, list: page.getByRole('dialog', { name: s('cap.reviews'), exact: true }) };
}

async function shot(p: Phone, name: string) {
  await p.look(name);
  if (!process.env.PW_WS) return;
  await p.page.clock.fastForward(5000);
  await expect(p.page).toHaveScreenshot(`${name}.png`, { style: '* { --gx: 0 !important; --gy: 0 !important; }' });
}

for (const [width, height] of [[375, 812], [320, 640]] as const) {
  test(`teacher reviews, ${width}`, async ({ open, page, qa }) => {
    writeFileSync(join(dirname(qa.db), 'subjects.json'), JSON.stringify({ subjects: [
      { id: 'c0ffee0001', codes: ['MATH1102'], names: { ru: CALC, kk: CALC, en: 'Calculus 2' }, alt: [], credits: 5, school: null },
      { id: 'c0ffee0002', codes: ['PHYS1101'], names: { ru: PHYS, kk: PHYS, en: 'Physics 1' }, alt: [], credits: 5, school: null },
    ] }));
    qa.sql(`INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at, posted_at, reactions, nick_a, nick_n, topic)
      SELECT 900, 1, ${sq(`\u{1F4DA} ${CALC}\n\n${OLD}`)}, 1, 'live', 900, t - 86400 * 40, t - 86400 * 40, NULL, 3, 7, 'sj:c0ffee0001' FROM (SELECT MAX(created_at) AS t FROM fchan_posts);
      INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at, posted_at, reactions, nick_a, nick_n, topic)
      SELECT 901, 3, ${sq(`\u{1F4DA} ${CALC}\n\n${NEW}`)}, 1, 'live', 901, t - 7200, t - 7200, NULL, 5, 11, 'sj:c0ffee0001' FROM (SELECT MAX(created_at) AS t FROM fchan_posts);`);
    await page.setViewportSize({ width, height });

    // the way in: Reviews, the subject, its card with the new review and the old one
    const { p, list } = await reviews(open);
    await list.getByRole('button', { name: new RegExp(CALC) }).first().click();
    await expect(page.locator('p.rt', { hasText: FREE })).toBeVisible(); // the card's, not the Forum's under it
    await expect(page.locator('p.rt', { hasText: OLD })).toBeVisible();
    await shot(p, `teacher-reviews-card-${width}`);

    // the form: the teacher typed, a few taps; an answer is said by its chip, the field keeps the free words alone
    await page.getByRole('button', { name: s('rv.write') }).click();
    const write = page.getByRole('dialog', { name: s('fc.new'), exact: true });
    await write.getByRole('textbox', { name: s('rq.teacher') }).fill(TEACHER);
    await write.getByRole('group', { name: s('rq.grade') }).getByRole('button', { name: s('rq.grade.2') }).click();
    await write.getByRole('group', { name: s('rq.exams') }).getByRole('button', { name: s('rq.exams.1') }).click();
    await write.getByRole('group', { name: s('rq.exams') }).getByRole('button', { name: s('rq.exams.2') }).click();
    const box = write.getByRole('textbox', { name: s('fc.ph') });
    await expect(box).toHaveValue('');
    await box.fill(FREE);
    await expect(box).toHaveValue(FREE);
    await expect(write.getByRole('group', { name: s('rq.grade') }).getByRole('button', { name: s('rq.grade.2') })).toHaveAttribute('aria-pressed', 'true');
    await expect(write.getByText(s('rq.fair'))).toBeVisible();
    // the taps scrolled their rows to the tapped chip: every row and the card from their start, the same every time
    await write.evaluate((w) => { for (const el of w.querySelectorAll('.chips, .words')) el.scrollTo(0, 0); });
    await shot(p, `teacher-reviews-form-${width}`);

    // put away and opened again: nothing typed is lost
    await p.back.press();
    await expect(write).toHaveCount(0);
    await page.getByRole('button', { name: s('rv.write') }).click();
    await expect(write.getByRole('textbox', { name: s('fc.ph') })).toHaveValue(FREE);
    await expect(write.getByRole('group', { name: s('rq.exams') }).getByRole('button', { name: s('rq.exams.2') })).toHaveAttribute('aria-pressed', 'true');
    await expect(write.getByRole('textbox', { name: s('rq.teacher') })).toHaveValue(TEACHER);
  });

  test(`a subject with no review yet, ${width}`, async ({ open, page, qa }) => {
    writeFileSync(join(dirname(qa.db), 'subjects.json'), JSON.stringify({ subjects: [
      { id: 'c0ffee0002', codes: ['PHYS1101'], names: { ru: PHYS, kk: PHYS, en: 'Physics 1' }, alt: [], credits: 5, school: null },
    ] }));
    await page.setViewportSize({ width, height });
    const { p, list } = await reviews(open);
    await list.getByRole('searchbox').fill(PHYS.slice(0, 4));
    await list.getByRole('button', { name: new RegExp(PHYS) }).first().click();
    await expect(page.getByText(s('rv.none'))).toBeVisible();
    await expect(page.getByRole('button', { name: s('rv.write') })).toBeVisible();
    await shot(p, `teacher-reviews-empty-${width}`);
  });
}
