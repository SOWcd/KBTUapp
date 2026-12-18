import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { ScriptTarget, transpileModule } from 'typescript';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

// Run the sheet's actual action guard and success callbacks without mounting the profile's unrelated sections.
const source = readFileSync(new URL('./PersonSheet.svelte', import.meta.url), 'utf8');
const flow = source.slice(source.indexOf('  let acting ='), source.indexOf('  const accept ='));
const code = transpileModule(`${flow}\nglobalThis.actions = { ask, addByLink };`, { compilerOptions: { target: ScriptTarget.ESNext } }).outputText;

beforeEach(() => vi.useFakeTimers());
afterEach(() => { vi.clearAllTimers(); vi.useRealTimers(); });

function setup(alreadyRegistered = true) {
  const context = {
    setTimeout,
    id: 2, p: { name: 'Test student' }, shown: { name: 'Test student' }, next: null,
    invite: { code: 'ABCDEFGHIJ', alreadyRegistered },
    session: { me: { id: 1, student: {} } }, cvDrafts: { current: null },
    $state: <T>(value: T) => value, $derived: <T>(value: T) => value,
    singleAction: <T>(fn: T) => fn,
    ApiErr: class extends Error {},
    api: {
      askFriend: vi.fn(async () => ({ friendship: 'requested' })),
      addByLink: vi.fn(async () => ({ friendship: 'friends', created: true })),
      person: vi.fn(async () => ({ name: 'Test student' })),
    },
    count: vi.fn(), say: vi.fn(), t: (key: string) => key,
    haptic: { tap: vi.fn(), ok: vi.fn(), error: vi.fn() }, burst: vi.fn(),
    friendsChanged: vi.fn(), keepPerson: vi.fn(), askDm: vi.fn(),
    pending: Promise.resolve(false),
    asStudent: (action: () => Promise<boolean>) => { context.pending = action(); },
    actions: {} as { ask: () => Promise<boolean>; addByLink: () => void },
  };
  runInNewContext(code, context);
  return context;
}

it.each([true, false])('counts a new friendship through an invite once (already registered: %s)', async (registered) => {
  const h = setup(registered);
  let finish!: (result: { friendship: string; created: boolean }) => void;
  h.api.addByLink.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
  h.actions.addByLink();
  const pending = h.pending;
  h.actions.addByLink(); // the second tap while the request is in flight is ignored
  await h.pending;
  expect(h.count).not.toHaveBeenCalled();
  expect(h.api.addByLink).toHaveBeenCalledExactlyOnceWith('ABCDEFGHIJ');
  finish({ friendship: 'friends', created: true });
  await pending;
  expect(h.count).toHaveBeenCalledExactlyOnceWith('do.friend');
  expect(h.say).toHaveBeenCalledWith(registered ? 'ref.alreadyRegistered' : 'fr.accepted', 'partying_face_3d');
});

it('does not count an invite that was already used', async () => {
  const h = setup();
  h.api.addByLink.mockResolvedValue({ friendship: 'friends', created: false });
  h.actions.addByLink();
  await h.pending;
  expect(h.count).not.toHaveBeenCalled();
});

it.each(['ask', 'addByLink'] as const)('does not count a failed %s', async (action) => {
  const h = setup();
  (action === 'ask' ? h.api.askFriend : h.api.addByLink).mockRejectedValue(new Error('offline'));
  await h.actions[action]();
  await h.pending;
  expect(h.count).not.toHaveBeenCalled();
});

it('counts one successful profile request despite a second tap in flight', async () => {
  const h = setup();
  let finish!: (result: { friendship: string }) => void;
  h.api.askFriend.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
  const pending = h.actions.ask();
  await h.actions.ask();
  expect(h.count).not.toHaveBeenCalled();
  finish({ friendship: 'requested' });
  await pending;
  expect(h.api.askFriend).toHaveBeenCalledExactlyOnceWith(2);
  expect(h.count).toHaveBeenCalledExactlyOnceWith('do.friend');
});
