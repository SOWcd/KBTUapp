import { afterEach, describe, expect, it, vi } from 'vitest';
import { grow } from './grow';

// no DOM here: a textarea is its value, its style and a scrollHeight the test sets
class Area { v = ''; style = { height: '' }; scrollHeight = 0; addEventListener() {} }
Object.defineProperty(Area.prototype, 'value', { configurable: true, get(this: Area) { return this.v; }, set(this: Area, x: string) { this.v = x; } });

describe('grow', () => {
  afterEach(() => vi.unstubAllGlobals());
  it('fits what is typed, and is never locked at 0 px while hidden', () => {
    vi.stubGlobal('HTMLTextAreaElement', Area);
    const el = new Area();
    grow(el as unknown as HTMLTextAreaElement, 132);
    expect(el.style.height).toBe('auto'); // hidden: nothing measured
    el.scrollHeight = 60; (el as unknown as HTMLTextAreaElement).value = 'a\nb';
    expect(el.style.height).toBe('60px');
    el.scrollHeight = 0; (el as unknown as HTMLTextAreaElement).value = '';
    expect(el.style.height).toBe('auto');
    el.scrollHeight = 400; (el as unknown as HTMLTextAreaElement).value = 'long';
    expect(el.style.height).toBe('132px');
  });
});
