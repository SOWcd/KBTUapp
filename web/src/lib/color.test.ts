import { describe, expect, it } from 'vitest';
import { fromHsl, logoGradient, luminance, qrInk, shade } from './color';

describe('color', () => {
  it('turns hue, saturation and lightness into hex', () => {
    expect(fromHsl(0, 1, 0.5)).toBe('#ff0000');
    expect(fromHsl(1 / 3, 1, 0.5)).toBe('#00ff00');
    expect(fromHsl(2 / 3, 1, 0.25)).toBe('#000080');
  });
  it('shades like the server', () => expect(shade('#3B6BFF')).toBe('#2c50bf'));
});

describe('ticket QR ink', () => {
  it('keeps at least 7:1 on white across the colour wheel, including pastels and greys', () => {
    for (let h = 0; h < 360; h += 5) for (const s of [0, 0.2, 0.7, 1]) for (const l of [0, 0.15, 0.5, 0.85, 1]) {
      const ink = qrInk(fromHsl(h / 360, s, l));
      expect(ink).toMatch(/^#[0-9a-f]{6}$/);
      expect(1.05 / (luminance(ink) + 0.05)).toBeGreaterThanOrEqual(7);
      // The ticket's moving white sheen peaks at 12%; even there the QR must exceed 4.5:1.
      const lit = '#' + [1, 3, 5].map((i) => Math.round(parseInt(ink.slice(i, i + 2), 16) * 0.88 + 255 * 0.12).toString(16).padStart(2, '0')).join('');
      expect(1.05 / (luminance(lit) + 0.05)).toBeGreaterThanOrEqual(4.5);
    }
  });

  it('preserves distinct ticket hues and already dark ink', () => {
    expect(qrInk('#00ffff')).toMatch(/^#00([0-9a-f]{2})\1$/);
    expect(qrInk('#ff0000')).toMatch(/^#[0-9a-f]{2}0000$/);
    const yellow = qrInk('#ffff00');
    expect(yellow.slice(1, 3)).toBe(yellow.slice(3, 5));
    expect(yellow.slice(5)).toBe('00');
    expect(qrInk('#143270')).toBe('#143270');
    expect(new Set(['#00ffff', '#ff0000', '#ffff00'].map(qrInk)).size).toBe(3);
  });

  it('uses safe dark ink for malformed colours', () => {
    for (const tint of ['', '#fff', '#zzzzzz', 'transparent', '#12345678']) {
      expect(qrInk(tint)).toBe('#0a0f24');
    }
  });
});

describe('logoGradient', () => {
  const fill = (...parts: [number, [number, number, number]][]) => parts.flatMap(([n, c]) => Array.from({ length: n }, () => [...c, 255])).flat();
  const WHITE: [number, number, number] = [255, 255, 255], BLACK: [number, number, number] = [0, 0, 0];
  const stops = (g: string | null) => g!.match(/#[0-9a-f]{6}/g)!;

  it('has nothing to say about a black, white or grey logo', () => {
    expect(logoGradient(fill([1024, WHITE]))).toBeNull();
    expect(logoGradient(fill([500, BLACK], [524, [128, 128, 128]]))).toBeNull();
  });
  it('mixes the two main colours, not the ground', () => {
    const [a, b] = stops(logoGradient(fill([700, WHITE], [200, [220, 30, 30]], [124, [30, 60, 220]])));
    expect(parseInt(a.slice(1, 3), 16)).toBeGreaterThan(parseInt(a.slice(5), 16)); // red first, the heavier one
    expect(parseInt(b.slice(5), 16)).toBeGreaterThan(parseInt(b.slice(1, 3), 16)); // then blue
  });
  it('keeps white text readable on a yellow logo', () => {
    for (const c of stops(logoGradient(fill([1024, [255, 225, 40]])))) expect(1.05 / (luminance(c) + 0.05)).toBeGreaterThanOrEqual(4.5);
  });
});
