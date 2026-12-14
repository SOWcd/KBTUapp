// The Gallery's looks (lib/variant.ts `gallery`: the one that shipped and three new) as pictures for the owner to pick
// from (e2e/results/gallery, the gallery workflow's artifact): the Gallery, further down it, the photo viewer and an
// event's album, at 375 px in both themes. Nothing is compared. qa.py's photos are plain gradients and it has one
// album, which shows no look at its best: each photo is drawn here in its place as a small landscape (never a real
// person's photo), and the feed is told that some of the album's photos are two more events'. Goes, with the `gallery-*`
// Playwright projects and the workflow, once he has picked.
import { mkdirSync } from 'node:fs';
import { test, expect, settled } from './fixtures';
import ru, { type Key } from '../src/lib/i18n/ru';

const OUT = 'e2e/results/gallery';
const tr = (k: Key) => ru[k] as string;
type Pic = { id: number; url: string; thumb: string; w: number; h: number; event?: { id: number; title: string } };
type Album = { id: number; title: string; n: number; at: number; cover: Pic };

// a landscape per photo: a sky, a sun or a moon, three ridges; every fourth is a night, every fifth a pale noon
function scene(n: number, w: number, h: number): string {
  const hue = (n * 47) % 360, night = n % 4 === 3, pale = n % 5 === 4;
  const sky = night ? [`hsl(${hue}, 45%, 9%)`, `hsl(${hue + 30}, 50%, 24%)`] : pale ? [`hsl(${hue}, 40%, 92%)`, `hsl(${hue + 20}, 55%, 80%)`] : [`hsl(${hue}, 60%, 62%)`, `hsl(${hue + 45}, 80%, 82%)`];
  const ridge = (k: number) => {
    const y = h * (0.5 + k * 0.13), a = h * 0.09, s = (n * 13 + k * 29) % 100 / 100;
    const land = `hsl(${hue + 150 + k * 12}, ${night ? 30 : 38}%, ${night ? 16 - k * 4 : 46 - k * 11}%)`;
    return `<path fill="${land}" d="M0 ${y} C ${w * (0.2 + s * 0.2)} ${y - a * (1 + s)}, ${w * (0.45 + s * 0.2)} ${y + a}, ${w * 0.7} ${y - a * s} S ${w} ${y - a}, ${w} ${y} V ${h} H 0 Z"/>`;
  };
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}"><defs><linearGradient id="s" x2="0" y2="1"><stop stop-color="${sky[0]}"/><stop offset="1" stop-color="${sky[1]}"/></linearGradient></defs>`
    + `<rect width="${w}" height="${h}" fill="url(#s)"/><circle cx="${w * (0.2 + ((n * 31) % 60) / 100)}" cy="${h * (0.2 + ((n * 17) % 20) / 100)}" r="${Math.min(w, h) * 0.07}" fill="${night ? 'hsl(50, 30%, 88%)' : 'hsl(45, 100%, 96%)'}"/>`
    + ridge(0) + ridge(1) + ridge(2) + '</svg>';
}

for (const look of ['classic', 'library', 'mosaic', 'days']) {
  test(`gallery ${look}`, async ({ page, open, qa }, info) => {
    test.setTimeout(180_000);
    const theme = info.project.metadata.theme as string;
    await page.addInitScript((v) => { localStorage.setItem('kbtu.variants', v); localStorage.removeItem('kb-film'); }, `gallery:${look}`);
    // the feed as the server gives it, some of the one album's photos said to be two more events'
    const pics = new Map<string, { n: number; w: number; h: number }>();
    let inAlbum: Pic | undefined;
    await page.route('**/api/gallery*', async (route) => {
      if (route.request().method() !== 'GET') return route.fallback();
      const res = await route.fetch();
      const body = (await res.json()) as { photos: Pic[]; albums?: Album[] };
      const own = body.photos.filter((p) => p.event);
      if (body.albums?.length && own.length > 12) {
        const real = body.albums[0];
        const more: Album[] = [{ ...real, id: 900001, title: 'Volunteers day', at: real.at - 4 * 86400, n: 0, cover: own[own.length - 1] }, { ...real, id: 900002, title: 'Open mic', at: real.at - 9 * 86400, n: 0, cover: own[own.length - 2] }];
        own.forEach((p, i) => { const a = i < 9 ? real : more[i % 2]; if (a !== real) { p.event = { id: a.id, title: a.title }; a.n++; } });
        real.n = 9;
        body.albums.push(...more);
        inAlbum = own[2];
      }
      for (const p of body.photos) for (const u of [p.url, p.thumb]) pics.set(new URL(u, qa.url).pathname, { n: p.id, w: p.w, h: p.h });
      await route.fulfill({ response: res, json: body });
    });
    await page.route((u) => pics.has(u.pathname), (route) => {
      const p = pics.get(new URL(route.request().url()).pathname)!;
      return route.fulfill({ contentType: 'image/svg+xml', body: scene(p.n, p.w, p.h) });
    });

    const p = await settled(await open('Ali'));
    mkdirSync(OUT, { recursive: true });
    const shot = async (name: string) => {
      await page.waitForTimeout(900); // the pictures in, the page at rest
      await page.clock.fastForward(5000); // the capsule and the toasts at rest
      await page.screenshot({ path: `${OUT}/${look}-${theme}-${name}.png`, animations: 'disabled' });
    };
    const tile = new RegExp(`^${tr('fc.photo')} \\d+$`);

    await page.locator('[data-more]:visible').first().click();
    await page.getByRole('menuitem', { name: tr('gallery.title'), exact: true }).click();
    const view = page.getByRole('region', { name: tr('gallery.title'), exact: true });
    await expect(view.getByRole('button', { name: tile }).first()).toBeVisible();
    await shot('1-gallery');
    await view.evaluate((el) => { el.scrollTop = 560; });
    await shot('2-further');

    // the viewer, on a photo of the album: its event and who added it under it
    expect(inAlbum, 'the feed has an album').toBeTruthy();
    await view.locator(`[data-id="${inAlbum!.id}"]`).click();
    await expect(page.locator('.viewer .film')).toBeVisible();
    await shot('3-viewer');
    await p.back.press();
    await expect(page.locator('.viewer')).toHaveCount(0);

    // the event's own album, over its sheet
    await view.evaluate((el) => { el.scrollTop = 0; });
    await view.getByRole('button', { name: /Karaoke night/ }).first().click();
    const album = page.getByRole('region', { name: look === 'classic' ? new RegExp(`^${tr('album.title')}`) : 'Karaoke night' }).last();
    await expect(album.getByRole('button', { name: tile }).first()).toBeVisible();
    await shot('4-album');
  });
}
