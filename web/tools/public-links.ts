// Public pages are copied by Vite, not bundled. Keep their KBTU bytes as the template and resolve links at build time.
import { readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import type { Plugin } from 'vite';
import qrcode from 'qrcode-generator';
import { DEFAULT_LINKS, type Links } from '../src/lib/brand';

export function publicPageLinks(html: string, links: Links): string {
  const host = links.publicBaseUrl.slice('https://'.length);
  // Replace the host in displayed addresses and browser intent links as well as HTTPS URLs.
  html = html.replace(/KBTUappBot|kbtu\.sow\.kz/g, (value) => value === DEFAULT_LINKS.botUsername ? links.botUsername : host);
  if (links.publicBaseUrl === DEFAULT_LINKS.publicBaseUrl) return html;

  // install.html has a pre-rendered QR. Change its payload without shipping an encoder to the page.
  return html.replace(/<svg[^>]*aria-label="[^"/]+\/install"[^>]*>[\s\S]*?<\/svg>/, () => {
    const q = qrcode(0, 'M'); q.addData(links.publicBaseUrl + '/install'); q.make();
    const n = q.getModuleCount();
    let d = '';
    for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) if (q.isDark(y, x)) d += `M${x} ${y}h1v1h-1z`;
    return `<svg viewBox="-1 -1 ${n + 2} ${n + 2}" role="img" aria-label="${host}/install"><path fill="#07080F" d="${d}"/></svg>`;
  });
}

export function publicLinks(links: Links): Plugin | undefined {
  if (links.botUsername === DEFAULT_LINKS.botUsername && links.publicBaseUrl === DEFAULT_LINKS.publicBaseUrl) return;
  return {
    name: 'kb-public-links',
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        const name = (req.url ?? '').split('?')[0].slice(1);
        if (!/^[a-z-]+\.html$/.test(name)) return next();
        let html;
        try { html = readFileSync(join(server.config.publicDir, name), 'utf8'); } catch { return next(); }
        res.setHeader('Content-Type', 'text/html; charset=utf-8');
        res.end(publicPageLinks(html, links));
      });
    },
    writeBundle(opts) {
      for (const name of readdirSync(opts.dir!)) {
        if (!name.endsWith('.html')) continue;
        const path = join(opts.dir!, name), before = readFileSync(path, 'utf8'), after = publicPageLinks(before, links);
        if (before !== after) writeFileSync(path, after);
      }
    },
  };
}
