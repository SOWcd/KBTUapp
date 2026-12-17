import { beforeEach, describe, expect, it, vi } from 'vitest';
import Ellipsis from '@lucide/svelte/icons/ellipsis';
import Flag from '@lucide/svelte/icons/flag';
import { open } from '../lib/state/ui.svelte';
import { menu, menuAction, warmMenu } from './menu';

vi.mock('../lib/state/ui.svelte', () => ({ open: vi.fn() }));
vi.mock('../lib/i18n/index.svelte', () => ({ t: () => 'More' }));
vi.mock('./Menu.svelte', () => ({ default: vi.fn() }));

const anchor = { isConnected: true } as Element;
const click = { currentTarget: anchor } as unknown as MouseEvent;
const report = { label: 'Report', icon: Flag, onselect: vi.fn() };
const remove = { label: 'Remove', onselect: vi.fn() };

beforeEach(async () => {
  vi.clearAllMocks();
  warmMenu();
  await import('./Menu.svelte');
});

describe('context menus', () => {
  it('have no trigger for an empty list and never open with fewer than two items', () => {
    expect(menuAction([])).toBeNull();
    menu(anchor, []);
    menu(anchor, [report]);
    expect(open).not.toHaveBeenCalled();
    expect(report.onselect).not.toHaveBeenCalled();
  });

  it('uses the sole action’s icon and name and runs it in the tap', () => {
    const action = menuAction([report], { label: 'More' })!;
    expect(action).toMatchObject({ icon: Flag, label: 'Report', haspopup: undefined });
    action.run(click);
    expect(report.onselect).toHaveBeenCalledExactlyOnceWith(anchor);
    expect(open).not.toHaveBeenCalled();
  });

  it('keeps a disabled sole action disabled', () => {
    const action = menuAction([{ ...report, disabled: true }])!;
    expect(action.disabled).toBe(true);
    action.run(click);
    expect(report.onselect).not.toHaveBeenCalled();
    expect(open).not.toHaveBeenCalled();
  });

  it('opens the shared popover for two choices and preserves its anchor and look', async () => {
    const items = [report, remove];
    const action = menuAction(items, { label: 'More', align: 'end', look: 'tiles' })!;
    expect(action).toMatchObject({ icon: Ellipsis, label: 'More', haspopup: 'menu' });
    action.run(click);
    await vi.waitFor(() => expect(open).toHaveBeenCalledExactlyOnceWith(expect.any(Function), { anchor, items, align: 'end', look: 'tiles' }));
    expect(report.onselect).not.toHaveBeenCalled();
    expect(remove.onselect).not.toHaveBeenCalled();
  });
});
