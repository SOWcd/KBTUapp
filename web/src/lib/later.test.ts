import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { later } from './later';

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

const deferred = <T>() => { let ok!: (v: T) => void, no!: (e: unknown) => void; const p = new Promise<T>((a, b) => { ok = a; no = b; }); return { p, ok, no }; };

test('a reply that lands after a newer ask is dropped', async () => {
  const got: string[] = [];
  const old = deferred<string>(), fresh = deferred<string>();
  const stop = later(250, () => old.p, (v) => got.push(v));
  vi.advanceTimersByTime(250);
  stop(); // the query changed while the old request was in flight
  later(250, () => fresh.p, (v) => got.push(v));
  vi.advanceTimersByTime(250);
  fresh.ok('new'); old.ok('old');
  await vi.runAllTimersAsync();
  expect(got).toEqual(['new']);
});

test('a cancelled wait never asks; a live failure reports, a stale one does not', async () => {
  const ask = vi.fn(() => Promise.resolve(1));
  later(250, ask, () => {})();
  vi.advanceTimersByTime(500);
  expect(ask).not.toHaveBeenCalled();
  const fail = vi.fn();
  later(0, () => Promise.reject(new Error('x')), () => {}, fail);
  const gone = deferred<number>();
  const stop = later(0, () => gone.p, () => {}, fail);
  vi.advanceTimersByTime(0); stop(); gone.no(new Error('y'));
  await vi.runAllTimersAsync();
  expect(fail).toHaveBeenCalledTimes(1);
});
