// The opening when the phone's theme is not the app's (index.html data-from). iOS dissolves its launch picture (the
// phone's ground, the mark in the phone's colour) in about 0.3 s, the status bar's strip (theme-color) with it: over
// the page when the page is there (an iPhone: within 0.1 s), else over the bare window, and the page then lands whole
// (the Simulator, 0.3 s and more into the page's clock). The screen is put together here as the phone shows it, the
// picture over the page's frame at each moment, for a page seen at once and 0.1 s into its clock, and the page alone
// (LATE: the dissolve is over), and judged on its pixels:
//   the ground's light only ever moves towards the app's;
//   the strip has the colour of the page's top edge in every frame;
//   the mark stands out from what is around it in every frame.
// The page's frames are exact: its animations are held from their first frame and set to each moment.
import { test, expect } from './fixtures';

test.use({ deviceScaleFactor: 1 });

const W = 375, H = 812, DISSOLVE = 300, STEP = 50, END = 1000, LATE = -1000, SEEN = [0, 100, LATE];

test('motion: the launch picture turns into the app\'s theme in one move', async ({ page, qa }, info) => {
  const phone = info.project.metadata.theme as 'dark' | 'light', app = phone === 'dark' ? 'light' : 'dark';
  await page.setViewportSize({ width: W, height: H });
  await page.route(/\.js(\?|$)/, (r) => r.abort()); // the boot screen alone
  await page.addInitScript((app) => {
    localStorage.setItem('kb-theme', app);
    const hold = () => { for (const a of document.getAnimations()) a.pause(); requestAnimationFrame(hold); };
    requestAnimationFrame(hold);
  }, app);
  await page.goto(qa.url);
  await page.locator('#boot .mk').first().waitFor();
  const shots: string[] = [];
  for (let t = 0; t <= END; t += STEP) {
    await page.evaluate((t) => { for (const a of document.getAnimations()) { a.pause(); a.currentTime = t; } }, t);
    shots.push((await page.screenshot()).toString('base64'));
  }
  const strip = await page.evaluate(() => {
    const c = document.querySelector<HTMLMetaElement>('meta[name="theme-color"]')!.content;
    return [1, 3, 5].reduce((s, i) => s + parseInt(c.slice(i, i + 2), 16), 0) / 765;
  });

  const rows = await page.evaluate(async ({ shots, picture, W, H, DISSOLVE, STEP, strip, SEEN }) => {
    const c = document.createElement('canvas'), x = c.getContext('2d', { willReadFrequently: true })!;
    c.width = W; c.height = H;
    // light (0 black, 1 white) of the ground above the emblem, of the top edge, and of the mark's own box
    const cy = Math.round(H * .45), boxes = [[20, 60, W - 40, 120], [20, 0, W - 40, 3], [W / 2 - 28, cy - 24, 56, 48]];
    const read = async (src: string) => {
      const img = new Image();
      img.src = src;
      await img.decode();
      x.drawImage(img, 0, 0, W, H);
      return boxes.map(([l, t, w, h]) => {
        const d = x.getImageData(l, t, w, h).data, out: number[] = [];
        for (let i = 0; i < d.length; i += 4) out.push((d[i] + d[i + 1] + d[i + 2]) / 765);
        return out;
      });
    };
    const was = await read(picture), frames = [];
    for (const s of shots) frames.push(await read(`data:image/png;base64,${s}`));
    const at = (v: number[], p: number) => [...v].sort((a, b) => a - b)[Math.round((v.length - 1) * p)], r = (n: number) => Math.round(n * 100) / 100;
    const out: { seen: number; t: number; ground: number; edge: number; strip: number; mark: number }[] = [];
    for (const seen of SEEN) frames.forEach((f, i) => {
      const t = i * STEP, a = Math.min(1, Math.max(0, (t - seen) / DISSOLVE)), mix = (k: number) => f[k].map((v, j) => was[k][j] * (1 - a) + v * a);
      const mark = mix(2);
      out.push({ seen, t, ground: r(at(mix(0), .5)), edge: r(at(mix(1), .5)), strip: r(at(was[1], .5) * (1 - a) + strip * a), mark: r(at(mark, .95) - at(mark, .05)) });
    });
    return out;
  }, { shots, picture: `/splash/${W}x${H}-3x-${phone}.png`, W, H, DISSOLVE, STEP, strip, SEEN });

  const said = JSON.stringify(rows.map((f) => [f.seen, f.t, f.ground, f.edge, f.strip, f.mark]));
  await info.attach('film.json', { body: said, contentType: 'application/json' });
  console.log(`LAUNCH ${info.project.name} [seen, t, ground, edge, strip, mark]: ${said}`);
  const up = phone === 'dark' ? 1 : -1;
  for (const seen of SEEN) {
    const film = rows.filter((f) => f.seen === seen);
    if (seen !== LATE) expect(Math.abs(film[0].ground - (phone === 'dark' ? 0 : .95)), 'the film starts on the phone\'s ground').toBeLessThan(.06);
    expect(Math.abs(film.at(-1)!.ground - (app === 'dark' ? 0 : .95)), 'and ends on the app\'s').toBeLessThan(.06);
    film.forEach((f, i) => {
      if (i) expect((f.ground - film[i - 1].ground) * up, `the ground goes back at ${f.t} ms (page seen at ${seen}): ${said}`).toBeGreaterThan(-.02);
      expect(Math.abs(f.edge - f.strip), `the strip is not the page's colour at ${f.t} ms (page seen at ${seen}): ${said}`).toBeLessThan(.04);
      expect(f.mark, `the mark is lost at ${f.t} ms (page seen at ${seen}): ${said}`).toBeGreaterThan(.3);
    });
  }
  // one mark to the eye: the picture's and the boot screen's stand in the same place
  const marks = await page.locator('#boot .mk').evaluateAll((all) => all.map((m) => { const r = m.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; }));
  expect(marks).toHaveLength(2);
  expect(marks[0]).toEqual(marks[1]);
});

test('motion: with less motion the app\'s own mark is there at once', async ({ page, qa }, info) => {
  const phone = info.project.metadata.theme as 'dark' | 'light';
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.route(/\.js(\?|$)/, (r) => r.abort());
  await page.addInitScript((app) => localStorage.setItem('kb-theme', app), phone === 'dark' ? 'light' : 'dark');
  await page.goto(qa.url);
  await page.locator('#boot .mk').first().waitFor();
  await expect(page.locator('#boot .was')).toBeHidden();
});
