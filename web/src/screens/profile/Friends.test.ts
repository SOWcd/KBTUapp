import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { ScriptTarget, transpileModule } from 'typescript';
import { expect, it, vi } from 'vitest';

it('keeps an acceptance and a withdrawal through a delayed opening refresh', async () => {
  const lists = readFileSync(new URL('../../lib/state/lists.ts', import.meta.url), 'utf8');
  const screen = readFileSync(new URL('./Friends.svelte', import.meta.url), 'utf8');
  const reads = lists.slice(lists.indexOf('let friendsSeq'), lists.indexOf('/** The app-wide streak board'));
  const answer = screen.slice(screen.indexOf('  async function answer('), screen.indexOf('  // People you may know'));
  const takeBack = screen.slice(screen.indexOf('  async function takeBack('), screen.indexOf('  async function hideCv'));

  const incoming = { person: { id: 1, name: 'Test friend' } };
  const outgoing = { person: { id: 2 } };
  const stale = { incoming: [incoming], outgoing: [outgoing], friends: [], going: [] };
  const fresh = { incoming: [], outgoing: [], friends: [incoming], going: [] };
  let returnStale!: (f: typeof stale) => void;
  let withdrew!: () => void;
  const h = {
    data: { friends: stale as typeof stale | typeof fresh }, session: { me: { student: true } },
    api: {
      friends: vi.fn().mockImplementationOnce(() => new Promise((resolve) => { returnStale = resolve; })).mockResolvedValueOnce(fresh),
      answerFriend: vi.fn(async () => fresh),
      takeBackRequest: vi.fn(() => new Promise<void>((resolve) => { withdrew = resolve; })),
    },
    nowTs: () => 1, warm: vi.fn(), forgetPeople: vi.fn(), loadMe: vi.fn(),
    haptic: { ok: vi.fn(), soft: vi.fn(), error: vi.fn() }, burst: vi.fn(), say: vi.fn(), t: String, phrase: String,
    load: (): Promise<void> => Promise.resolve(),
    accept: (_r: typeof incoming, _yes: boolean): Promise<void> => Promise.resolve(),
    withdraw: (_r: typeof outgoing): Promise<void> => Promise.resolve(),
  };
  runInNewContext(transpileModule(reads.replaceAll('export ', '') + answer + takeBack + '\nObject.assign(globalThis, { load: loadFriends, accept: answer, withdraw: takeBack });', {
    compilerOptions: { target: ScriptTarget.ESNext },
  }).outputText, h);
  const opening = h.load();
  const accept = h.accept(incoming, true);
  const withdraw = h.withdraw(outgoing);
  expect(h.data.friends.incoming).toEqual([]);
  expect(h.data.friends.outgoing).toEqual([]);
  await accept;
  await h.load();
  expect(h.api.friends).toHaveBeenCalledTimes(1);
  withdrew();
  await withdraw;
  returnStale(stale);
  await opening;
  expect(h.api.friends).toHaveBeenCalledTimes(2);
  expect(h.data.friends).toEqual(fresh);
});
