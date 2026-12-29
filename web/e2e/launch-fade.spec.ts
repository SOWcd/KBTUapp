// The opening when the phone's theme is not the app's (index.html data-from): the launch picture's ground fades into the
// app's evenly, whatever the main thread is doing. Judged on the frames the screen got, in WebKit (what the page believes
// of its animations says nothing here): no single frame changes most of the screen. The app's own code never comes.
import { test, expect } from './fixtures';

test.use({ deviceScaleFactor: 1 }); // at a phone's 3x the recorder gets a frame every 150 ms, half of the fade

for (const load of ['a busy main thread', 'a free main thread']) test(`motion: the launch picture fades into the app's theme, ${load}`, async ({ page, qa }, info) => {
  const phone = info.project.metadata.theme as 'dark' | 'light', app = phone === 'dark' ? 'light' : 'dark';
  await page.route(/\.js(\?|$)/, (r) => r.abort());
  await page.addInitScript(({ app, busy }) => {
    localStorage.setItem('kb-theme', app);
    if (!busy) return;
    const until = (ms: number) => { const end = performance.now() + ms; while (performance.now() < end); };
    let left = 4;
    const task = () => { until(400); if (--left) setTimeout(task); };
    // the first long task right after the first frame, as the bundle's
    const boot = () => (document.getElementById('boot') ? requestAnimationFrame(() => setTimeout(task)) : requestAnimationFrame(boot));
    requestAnimationFrame(boot);
  }, { app, busy: load === 'a busy main thread' });
  const shots: { at: number; jpeg: string }[] = [];
  await page.goto(qa.url); // a cold browser's first page draws its first frames a sixth of a second apart
  await page.waitForTimeout(1000);
  // before the page there is the phone's own ground, as under the launch picture
  await page.setContent(`<body style="background:${phone === 'dark' ? '#000000' : '#F2F2F7'}">`);
  await page.screencast.start({ fps: 60, quality: 60, onFrame: ({ data, timestamp }) => { shots.push({ at: timestamp, jpeg: data.toString('base64') }); } });
  await page.goto(qa.url, { waitUntil: 'commit' });
  await page.waitForTimeout(2500);
  await page.screencast.stop();

  // each frame's mean light (0 black, 1 white), and how much of the screen changed by over half of it since the last one
  const all = await page.evaluate(async (shots) => {
    const c = document.createElement('canvas'), x = c.getContext('2d', { willReadFrequently: true })!;
    c.width = 94; c.height = 203;
    let last: number[] | null = null;
    const out: { at: number; light: number; jump: number }[] = [];
    for (const s of shots) {
      const img = new Image();
      img.src = `data:image/jpeg;base64,${s.jpeg}`;
      await img.decode();
      x.drawImage(img, 0, 0, c.width, c.height);
      const d = x.getImageData(0, 0, c.width, c.height).data, now: number[] = [];
      for (let i = 0; i < d.length; i += 4) now.push((d[i] + d[i + 1] + d[i + 2]) / 765);
      out.push({ at: Math.round((s.at - shots[0].at) * 10) / 10, light: Math.round(now.reduce((a, b) => a + b) / now.length * 100) / 100,
        jump: last ? Math.round(now.filter((v, i) => Math.abs(v - last![i]) > .5).length / now.length * 100) / 100 : 0 });
      last = now;
    }
    return out;
  }, shots);
  const [from, to] = phone === 'dark' ? [.15, .8] : [.8, .15], there = (l: number, end: number) => (end < .5 ? l <= end : l >= end);
  // the recorder's first frame can still be the page before: the film starts on the phone's ground
  const film = all.slice(all.findIndex((f) => there(f.light, from))).map((f, i) => (i ? f : { ...f, jump: 0 }));
  const said = JSON.stringify(film.filter((f, i) => f.light !== film[i - 1]?.light).slice(0, 60));
  await info.attach('film.json', { body: said, contentType: 'application/json' });
  console.log(`LAUNCH ${info.project.name}, ${load}: ${said}`);
  expect(there(film[0].light, from), 'the film starts on the phone\'s ground').toBe(true);
  expect(there(film.at(-1)!.light, to), 'and ends on the app\'s').toBe(true);
  expect(Math.max(...film.map((f) => f.jump)), `most of the screen in one frame: ${said}`).toBeLessThan(.5);
  expect(film.filter((f) => f.light > .15 && f.light < .75).length, `the fade is seen: ${said}`).toBeGreaterThan(3);
  // one mark to the eye: the picture's and the boot screen's stand in the same place
  const marks = await page.locator('#boot .mk').evaluateAll((all) => all.map((m) => { const r = m.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; }));
  expect(marks).toHaveLength(2);
  expect(marks[0]).toEqual(marks[1]);
});
