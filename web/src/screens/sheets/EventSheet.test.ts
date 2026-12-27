import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { ScriptTarget, transpileModule } from 'typescript';
import { expect, it, vi } from 'vitest';
import { ApiErr } from '../../lib/api/errors';

// Exercise the sheet's load effect without mounting its unrelated event sections.
const source = readFileSync(new URL('./EventSheet.svelte', import.meta.url), 'utf8');
const flow = source.slice(source.indexOf('  $effect(() => {'), source.indexOf('  // the shared card'));
const code = transpileModule(flow, { compilerOptions: { target: ScriptTarget.ESNext } }).outputText;

it('shows loading, then offline with retry, and loads the event on retry', async () => {
  let reject!: (error: Error) => void;
  const event = { id: 1, title: 'Test event' };
  const context = {
    session: { me: null }, preview: undefined, id: 1, retry: 0,
    loading: false, loadFailed: false, onlyFor: '', unset: false, missing: false, club: null, detail: null,
    ApiErr, eventDetails: vi.fn().mockImplementationOnce(() => new Promise((_, no) => { reject = no; })).mockResolvedValueOnce(event),
    $effect: (run: () => () => void) => { context.run = run; context.stop = run(); },
    run: () => () => {}, stop: () => {},
  };
  runInNewContext(code, context);
  expect(context.loading).toBe(true);
  reject(new Error('offline'));
  await vi.waitFor(() => expect(context.loading).toBe(false));
  expect(context.loadFailed).toBe(true);
  expect(context.detail).toBeNull();
  expect(context.missing).toBe(false);
  expect(source).toContain("<EmptyState title={t('common.offline')} onretry={() => retry++} />");
  expect(source).toMatch(/else if loading\}[\s\S]*?<Skeleton/);
  context.stop(); context.retry++; context.stop = context.run();
  expect(context.loading).toBe(true);
  expect(context.loadFailed).toBe(false);
  await vi.waitFor(() => expect(context.detail).toEqual(event));
  expect(context.eventDetails).toHaveBeenCalledTimes(2);
  expect(context.loading).toBe(false);
  context.stop();
});

it('a held paid seat can be paid for after the start', () => {
  const action = readFileSync(new URL('./event/EventAction.svelte', import.meta.url), 'utf8');
  expect(action.indexOf("{:else if st === 'hold'}")).toBeGreaterThan(0);
  expect(action.indexOf("{:else if st === 'hold'}")).toBeLessThan(action.indexOf('{:else if shut}'));
});
