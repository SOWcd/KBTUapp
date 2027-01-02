import { readFileSync } from 'node:fs';
import { expect, it, vi } from 'vitest';
import { attach, routes } from '../route';

it('opens the bundled server graph and finds an indoor route with no network or storage', async () => {
  const fetch = vi.fn(() => { throw Error('offline'); });
  vi.stubGlobal('fetch', fetch);
  try {
    const { graph } = await import('../../screens/map/routeGraph');
    const exit = graph.n.find((n) => n.k === 'x' && !n.b && !n.e)!;
    const room = graph.n.find((n) => n.r?.includes('305'))!;
    expect(graph.n.filter((n) => n.k === 'x').length).toBeGreaterThan(0);
    expect(graph.ver).toBe(0);
    const ar = 5930 / 6613;
    expect(routes(graph, ar, { at: attach(graph, room, ar, '305'), pt: room }, { at: [[exit.id, 0]], pt: exit }).length).toBeGreaterThan(0);
    expect((await import('../../screens/map/routeGraph')).graph).toBe(graph);
    expect(fetch).not.toHaveBeenCalled();
  } finally { vi.unstubAllGlobals(); }
});


it('the production web build receives the same graph source', () => {
  const docker = readFileSync(new URL('../../../../Dockerfile', import.meta.url), 'utf8');
  expect(docker.slice(0, docker.indexOf('RUN npm run build'))).toContain('COPY server/kbtu/map_graph_kbtu.json /server/kbtu/map_graph_kbtu.json');
});
