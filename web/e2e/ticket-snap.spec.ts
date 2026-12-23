// The ticket on three unlike events (a wide cover, no cover, a tall poster), 375x812 and 320x568, both themes: the QR is
// read from the whole screen's pixels by the door's decoder (the ZXing reader QrCam uses), so the dots, the plate and
// the dark glass round it are all in the test. The pictures are for a person to look at (e2e/results/ux), never compared.
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { prepareZXingModule, readBarcodes } from 'zxing-wasm/reader';
import { test, expect } from './fixtures';
import ru from '../src/lib/i18n/ru';

const tr = (k: keyof typeof ru) => ru[k] as string;
const require = createRequire(import.meta.url);
prepareZXingModule({ overrides: { wasmBinary: Uint8Array.from(readFileSync(require.resolve('zxing-wasm/reader/zxing_reader.wasm'))).buffer } });

const svg = (w: number, h: number, body: string) => `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">${body}</svg>`;
const blocks = Array.from({ length: 25 }, (_, i) => { const y = 520 + ((i * 7) % 5) * 64;
  return `<rect x="${i * 64}" y="${y}" width="64" height="64" fill="#5d9c3a"/><rect x="${i * 64}" y="${y + 64}" width="64" height="600" fill="${i % 3 ? '#7a5534' : '#6b4a2d'}"/>`; }).join('');
const PICS: Record<string, { w: number; h: number; body: string }> = {
  wide: { w: 1600, h: 900, body: `<rect width="1600" height="900" fill="#79b8ff"/><rect x="1180" y="110" width="150" height="150" fill="#fff2b0"/><rect x="200" y="160" width="320" height="64" fill="#fff"/><rect x="264" y="96" width="192" height="64" fill="#fff"/>${blocks}` },
  tall: { w: 900, h: 1200, body: `<rect width="900" height="1200" fill="#fbfaf5"/><circle cx="450" cy="420" r="300" fill="#e5322d"/><text x="450" y="900" text-anchor="middle" font-family="sans-serif" font-weight="800" font-size="190" fill="#111">WINTER</text><text x="450" y="1060" text-anchor="middle" font-family="sans-serif" font-weight="800" font-size="150" fill="#111">CONCERT</text>` },
  logo: { w: 200, h: 200, body: '<rect width="200" height="200" fill="#fff4f2"/><circle cx="100" cy="100" r="62" fill="none" stroke="#d5544e" stroke-width="26"/>' },
};
const media = (name: string) => ({ url: `fx/${name}.svg`, thumb: `fx/${name}.svg`, w: PICS[name].w, h: PICS[name].h, blur: '' });
const OTE = '\u00f3te entertainment';
type Ev = { id: number; org: object; my: object };
const EVENTS: Record<string, { org: { name: string; [k: string]: unknown }; ev: object; my?: object }> = {
  smp: { org: { name: OTE, short: OTE, slug: 'teentertainmentkbtu', logo: 'fx/logo.svg' }, ev: { title: 'KBTU SMP: season opening on our Minecraft server', color: '#D5544E', tint: '#A03F3A', place: '', online: true, cover: media('wide') } },
  meeting: { org: { name: 'Debate Club', short: 'Debate Club', slug: 'debate-qa', emoji: 'microphone_3d' }, ev: { title: 'Weekly club meeting', meeting: true, cover: null } },
  concert: { org: { name: 'Student Government', short: 'Student Government', slug: 'sg-qa', emoji: 'party_popper_3d' }, ev: { title: 'The big winter concert: orchestra, choir and guests from four universities', color: '#C2185B', tint: '#921244', price: 2000, place: 'Assembly hall', cover: media('tall') } },
  used: { org: { name: 'Debate Club', short: 'Debate Club', slug: 'debate-qa', emoji: 'microphone_3d' }, ev: { title: 'Weekly club meeting', meeting: true, cover: null }, my: { checkedInAt: 1795582000 } },
};

test.use({ deviceScaleFactor: 2 });
for (const [size, viewport] of [['375', { width: 375, height: 812 }], ['320', { width: 320, height: 568 }]] as const) test.describe(size, () => {
  test.use({ viewport });
  for (const [name, sample] of Object.entries(EVENTS)) test(`ticket ${name}`, async ({ qa, page, open }, info) => {
    qa.sql("UPDATE registrations SET ticket_code = '2-AB23' WHERE event_id = 2 AND user_id = 2"); // made up
    await page.route((u) => /\/fx\/\w+\.svg$/.test(u.pathname), (route) => { const p = PICS[/(\w+)\.svg$/.exec(route.request().url())![1]]; return route.fulfill({ contentType: 'image/svg+xml', body: svg(p.w, p.h, p.body) }); });
    const change = (e: Ev) => (e.id === 2 ? { ...e, ...sample.ev, org: { ...e.org, logo: null, ...sample.org }, my: { ...e.my, ...sample.my } } : e);
    await page.route((u) => /^\/api\/events(\/2)?$/.test(u.pathname), async (route) => {
      const r = await route.fetch(), j = await r.json();
      await route.fulfill({ response: r, json: Array.isArray(j) ? j.map(change) : change(j) });
    });
    const phone = await open('Ali', { path: '/?startapp=tk_2' });
    const ticket = page.getByRole('group', { name: tr('event.ticket') }), plate = ticket.locator('.qrbox');
    await expect(plate.locator('.qr > svg')).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    await expect.poll(() => ticket.evaluate((el) => [...el.querySelectorAll('img')].every((i) => i.complete))).toBe(true);
    await page.clock.fastForward(5000);
    await phone.look(`ticket-${name}`);
    const png = await page.screenshot({ path: `e2e/results/ux/ticket-${name}-${size}-${info.project.name}.png`, animations: 'disabled' });

    if (sample.my) return void await expect(plate.locator('.stamp')).toBeVisible();
    // nothing to scroll at the door: the whole code is on the screen as the ticket opens
    const box = (await plate.boundingBox())!;
    expect(box.y).toBeGreaterThanOrEqual(0);
    expect(box.y + box.height).toBeLessThanOrEqual(viewport.height);
    expect((await readBarcodes(png, { formats: ['QRCode'], textMode: 'Plain' })).map((r) => r.text)).toEqual(['KBTUAB23']);
    // the club is named once
    await expect(ticket.getByText(sample.org.name)).toHaveCount(1);
  });
});

test('a cover that does not load leaves the ticket as with none', async ({ page, open, faults }) => {
  faults.allow.push(/broken\.svg|Failed to load resource/);
  await page.route((u) => u.pathname.endsWith('/fx/broken.svg'), (route) => route.fulfill({ status: 404, body: '' }));
  await page.route((u) => u.pathname === '/api/events', async (route) => {
    const r = await route.fetch();
    await route.fulfill({ response: r, json: ((await r.json()) as Ev[]).map((e) => ({ ...e, cover: { ...media('wide'), url: 'fx/broken.svg', thumb: 'fx/broken.svg' } })) });
  });
  await open('Ali', { path: '/?startapp=tk_2' });
  const ticket = page.getByRole('group', { name: tr('event.ticket') });
  await expect(ticket.locator('.qrbox .qr > svg')).toBeVisible();
  await expect(ticket.locator('.art')).toHaveCount(0);
});
