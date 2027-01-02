// The same graph the server serves, shipped in the lazy map chunk so routes never wait for the network.
import source from '../../../../server/kbtu/map_graph_kbtu.json';
import type { Graph } from '../../lib/route';
export const graph = { ...source, ver: 0 } as Graph;
