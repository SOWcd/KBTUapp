import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { beforeAll, expect, it } from 'vitest';
import qrcode from 'qrcode-generator';
import { prepareZXingModule, readBarcodes } from 'zxing-wasm/reader';
import { qrInk } from './color';

// QrCam's iPhone decoder (barcode-detector/ponyfill uses this exact reader and these options).
// Load its installed WASM locally: a unit test must never fetch the CDN.
beforeAll(() => {
  const require = createRequire(import.meta.url);
  prepareZXingModule({ overrides: { wasmBinary: Uint8Array.from(readFileSync(require.resolve('zxing-wasm/reader/zxing_reader.wasm'))).buffer } });
});

// Palette/encoding round-trip with the ticket's version, correction level and a covered centre.
// The actual Svelte dots, rounded eyes and logo are decoded from screenshots in e2e/ticket-qr.spec.ts.
function pixels(text: string, tint: string): ImageData {
  const qr = qrcode(4, 'Q');
  qr.addData(text, 'Alphanumeric'); qr.make();
  const n = qr.getModuleCount(), size = n * 6 + 24, mid = Math.floor(n / 2);
  const ink = qrInk(tint), rgb = [1, 3, 5].map((i) => parseInt(ink.slice(i, i + 2), 16));
  const data = new Uint8ClampedArray(size * size * 4).fill(255);
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    if (!qr.isDark(y, x) || (Math.abs(x - mid) <= 4 && Math.abs(y - mid) <= 4)) continue;
    for (let dy = 0; dy < 6; dy++) for (let dx = 0; dx < 6; dx++) data.set([...rgb, 255], ((12 + y * 6 + dy) * size + 12 + x * 6 + dx) * 4);
  }
  return { data, width: size, height: size, colorSpace: 'srgb' } as ImageData;
}

for (const tint of ['#16a394', '#e85476', '#ffe45c', '#c4b5fd', '#ffffff', '#143270']) {
  it(`reads ${tint} ticket ink with the door decoder`, async () => {
    for (const text of ['KBTUAB23', 'KBTU7Z9W4Q', 'KBTUABCDEFGH']) {
      const found = await readBarcodes(pixels(text, tint), { formats: ['QRCode'], textMode: 'Plain' });
      expect(found.map((r) => r.text)).toEqual([text]);
    }
  });
}
