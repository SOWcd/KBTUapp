import { render } from 'svelte/server';
import { describe, expect, it, vi } from 'vitest';
import { eventDescription, eventLinks } from '../lib/eventLinks';
import Linked from './Linked.svelte';

vi.mock('../lib/tg', () => ({ openLink: vi.fn() }));

const html = (text: string, compact = true) => render(Linked, { props: { text, compact } }).body;

describe('event description links', () => {
  it('keeps a seventh long link clickable after the first six become buttons', () => {
    const url = 'https://example.org/' + 'long-path/'.repeat(15) + '?page=2#rules';
    const description = [...Array.from({ length: 6 }, (_, i) => `https://site${i}.example/rules`), url].join('\n');
    const buttons = eventLinks(description);
    const body = html(eventDescription(description, buttons.map((b) => b.url)));
    expect(buttons).toHaveLength(6);
    expect(body).toContain(`href="${url}"`);
    expect(body).toContain(`aria-label="${url}"`);
    expect(body).toContain(`title="${url}"`);
    expect(body).toContain(url.slice(0, 47) + '\u2026');
    expect(body).not.toContain(`>${url}</a>`);
  });

  it('preserves short links, punctuation and the full label outside compact mode', () => {
    const body = html('Rules: https://example.org/rules.\nRoom: http://example.org/map!');
    expect(body).toContain('href="https://example.org/rules"');
    expect(body).toContain('href="http://example.org/map"');
    expect(body.replace(/<[^>]*>/g, '')).toBe('Rules: https://example.org/rules.\nRoom: http://example.org/map!');
    const url = 'https://example.org/' + 'a'.repeat(100);
    expect(html(url, false)).toContain(`>${url}</a>`);
  });

  it('leaves script schemes, malformed links and disguised hosts inert, and escapes markup', () => {
    const text = 'javascript:alert(1) data:text/html,hello vbscript:msgbox(1) https://%zz https://trusted.example@evil.example/path <script>alert(1)</script>';
    const body = html(text);
    expect(body).not.toContain('<a ');
    expect(body).not.toContain('<script>');
    expect(body).toContain('&lt;script>');
    expect(body).toContain('javascript:alert(1)');
  });
});
