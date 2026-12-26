import { expect, it } from 'vitest';
import { headOf, readSpot, spotOf, spotText } from './build';

it('reads what a player types or pastes', () => {
  expect(readSpot('120 64 -340')).toEqual({ x: 120, y: 64, z: -340 });
  expect(readSpot(' 120, 64,-340 ')).toEqual({ x: 120, y: 64, z: -340 });
  expect(readSpot('x 120 y 64 z −340')).toEqual({ x: 120, y: 64, z: -340 });
  expect(readSpot('-0.5 64.9 -340.2')).toEqual({ x: -1, y: 64, z: -341 }); // whole blocks, as the game counts them
  expect(readSpot('/execute in minecraft:the_nether run tp @s 120.50 64.00 -340.25 90.00 0.00')).toEqual({ x: 120, y: 64, z: -341, world: 'nether' });
  expect(readSpot('/execute in minecraft:overworld run tp @s 1 2 3 0 0')?.world).toBe('overworld');
  for (const bad of ['', '120 64', '120 64 -340 7', 'here', '30000001 64 0']) expect(readSpot(bad), bad).toBeNull();
});

it('reads a post’s place back from the line the server wrote', () => {
  const spot = { x: 120, y: 64, z: -340, world: 'nether' } as const;
  expect(headOf(spot)).toBe('⛏ KBTU SMP · X 120 Y 64 Z -340 · \u041d\u0435\u0437\u0435\u0440');
  expect(spotOf(`${headOf(spot)}\n\nMy castle`)).toEqual({ spot, words: 'My castle' });
  expect(spotOf(headOf({ ...spot, world: 'overworld' }))).toEqual({ spot: { ...spot, world: 'overworld' }, words: '' });
  expect(spotOf('My castle at 120 64 -340')).toBeNull();
  expect(spotText(spot)).toBe('120 64 -340');
});
