import { readFileSync, readdirSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import qrcode from 'qrcode-generator';
import { publicPageLinks } from '../../tools/public-links';
import { deploymentLinks } from './brand';
import { appParam, botUrl, publicBaseUrl, publicHost, telegramAppLink, telegramAppParam } from './links';

const client = { botUsername: 'ExampleClientBot', publicBaseUrl: 'https://client.example' };
const publicDir = new URL('../../public/', import.meta.url);
const page = (name: string) => readFileSync(new URL(name, publicDir), 'utf8');

describe('deployment links', () => {
  it('uses the exact KBTU defaults and allows per-field build overrides', () => {
    const kbtu = { botUsername: 'KBTUappBot', publicBaseUrl: 'https://kbtu.sow.kz' };
    expect(deploymentLinks(null)).toEqual(kbtu);
    expect(deploymentLinks({})).toEqual(kbtu);
    expect(deploymentLinks(client)).toEqual(client);
    expect(deploymentLinks(client, { VITE_BOT_USERNAME: '@AnotherBot' }))
      .toEqual({ ...client, botUsername: 'AnotherBot' });
    expect(deploymentLinks(client, { VITE_PUBLIC_BASE_URL: 'https://other.example/' }))
      .toEqual({ ...client, publicBaseUrl: 'https://other.example' });
  });

  it('rejects values that are unsafe to embed in the public pages', () => {
    expect(() => deploymentLinks({ botUsername: 'a/bot' })).toThrow('expected a Telegram username');
    expect(() => deploymentLinks({ publicBaseUrl: 'https://example.org/path' })).toThrow('expected an HTTPS origin');
    expect(() => deploymentLinks({ publicBaseUrl: 'https://example.org@other.example' })).toThrow('expected an HTTPS origin');
  });

  it('forms and reads the existing Telegram QR payloads for the configured bot', () => {
    expect(botUrl).toBe(`https://t.me/${__BOT_USERNAME__}`);
    expect(publicBaseUrl).toBe(__PUBLIC_BASE_URL__);
    expect(publicHost).toBe(new URL(__PUBLIC_BASE_URL__).host);
    expect(telegramAppLink()).toBe(`https://t.me/${__BOT_USERNAME__}?startapp`);
    expect(telegramAppLink('ci_session_12_sig')).toBe(`https://t.me/${__BOT_USERNAME__}?startapp=ci_session_12_sig`);
    expect(telegramAppLink('a b')).toBe(`https://t.me/${__BOT_USERNAME__}?startapp=a%20b`);
    expect(telegramAppParam(telegramAppLink('ci_session_12_sig'))).toBe('ci_session_12_sig');
    expect(telegramAppParam(` t.me/${__BOT_USERNAME__.toUpperCase()}/app?startapp=u_12-code `)).toBe('u_12-code');
    expect(telegramAppParam(`https://t.me/${__BOT_USERNAME__}_other?startapp=ci_session_12_sig`)).toBeUndefined();
  });

  it('keeps every app payload unchanged, including old printed badge and door codes', () => {
    for (const param of ['u_12_ABCDEFGHIJ', 'ci_session_12_sig', 'pres_7_token', 'bq_token_12_sig',
      'tk_123', 'ev_123', 'r_code', 'g_code', 'et_token', 'vh_token']) {
      expect(telegramAppLink(param)).toBe(`${botUrl}?startapp=${param}`);
      expect(telegramAppParam(telegramAppLink(param))).toBe(param);
    }
  });

  it('does not open another bot, a lookalike host or a payload hidden in another URL', () => {
    for (const raw of [`https://t.me.evil.example/${__BOT_USERNAME__}?startapp=ci_test`,
      `https://evil.example/?next=https://t.me/${__BOT_USERNAME__}?startapp=ci_test`,
      `https://t.me/${__BOT_USERNAME__}?startapp=ci_test&other=1`,
      `https://t.me/${__BOT_USERNAME__}?startapp=${'x'.repeat(65)}`]) {
      expect(telegramAppParam(raw)).toBeUndefined();
    }
  });

  it('preserves every byte of the default public HTML', () => {
    const defaults = deploymentLinks(null);
    for (const name of readdirSync(publicDir).filter((file) => file.endsWith('.html'))) {
      const html = page(name);
      expect(publicPageLinks(html, defaults), name).toBe(html);
    }
  });

  it('renders client bot links, instructions, browser intents and the install QR', () => {
    for (const name of readdirSync(publicDir).filter((file) => file.endsWith('.html'))) {
      expect(publicPageLinks(page(name), client), name).not.toMatch(/KBTUappBot|kbtu\.sow\.kz/);
    }
    const pitch = publicPageLinks(page('pitch.html'), client);
    expect(pitch).toContain('t.me/ExampleClientBot');
    expect(pitch).toContain("q.addData('https://t.me/ExampleClientBot')");
    expect(publicPageLinks(page('join.html'), client)).toContain('https://client.example/join');
    expect(publicPageLinks(page('android.html'), client)).toContain('Open client.example/android');

    const template = page('install.html');
    const install = publicPageLinks(template, client);
    expect(install).toContain('x-safari-https://client.example/install');
    expect(install).toContain('intent://client.example/install#Intent');
    expect(install).toContain('aria-label="client.example/install"');
    const path = install.match(/aria-label="client\.example\/install"><path [^>]*d="([^"]+)"/)?.[1] ?? '';
    const dark = new Set(path.match(/M\d+ \d+h1v1h-1z/g));
    const qr = qrcode(0, 'M');
    qr.addData('https://client.example/install');
    qr.make();
    const size = qr.getModuleCount();
    for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
      expect(dark.has(`M${x} ${y}h1v1h-1z`), `QR module ${x},${y}`).toBe(qr.isDark(y, x));
    }
  });
});

describe('event sign-up links into the app', () => {
  it('opens our own startapp links inside, any other link outside', () => {
    expect(appParam(`${botUrl}?startapp=mc`)).toBe('mc');
    expect(appParam(`${publicBaseUrl}/?startapp=mc`)).toBe('mc');
    expect(appParam(`${publicBaseUrl}?startapp=mc`)).toBe('mc');
    for (const out of ['https://forms.gle/abc', `https://evil.example/?startapp=mc`, `https://${publicHost}.evil.example/?startapp=mc`,
      `${publicBaseUrl}/x?startapp=mc`, `${botUrl}?startapp=mc&x=1`, `http://${publicHost}/?startapp=mc`]) expect(appParam(out)).toBeUndefined();
  });
});
