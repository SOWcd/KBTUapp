import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { expect, it, vi } from 'vitest';

const source = readFileSync(new URL('./PaySheet.svelte', import.meta.url), 'utf8');
const transfer = source.match(/const transfer = \$derived\((.*)\);/)?.[1];
it.each(['hold', 'going', 'cancelled', 'waitlist'])('offers transfer only for a live hold: %s', (status) => {
  expect(transfer).toBeTruthy();
  for (const eventStatus of ['published', 'cancelled']) {
    expect(runInNewContext(transfer!, { e: { status: eventStatus, my: { status } } }))
      .toBe(eventStatus === 'published' && status === 'hold');
  }
  expect(source).toContain('{:else if e && transfer}');
});
it('opens the ticket when a refresh approves a flagged receipt', () => {
  const effect = source.match(/\$effect\(\(\) => \{\n    if \(!busy[^]*?\n  \}\);/)?.[0];
  expect(effect).toBeTruthy();
  const onward = vi.fn();
  const context = { $effect: (f: () => void) => f(), busy: false, checking: true, uploadOnly: false, overlay: { closing: false },
    e: { status: 'published', my: { status: 'going', receipt: 'accepted' } }, doubt: [] as string[], onward };
  runInNewContext(effect!, context);
  context.checking = false; context.doubt = ['amount'];
  runInNewContext(effect!, context);
  expect(onward).not.toHaveBeenCalled();
  context.doubt = [];
  runInNewContext(effect!, context);
  expect(onward).toHaveBeenCalledOnce();
  context.e.status = 'cancelled';
  runInNewContext(effect!, context);
  expect(onward).toHaveBeenCalledOnce();
  expect(source).toContain("if (busy || !transfer) return;");
});
