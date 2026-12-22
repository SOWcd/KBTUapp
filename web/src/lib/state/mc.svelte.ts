// The Minecraft server's application: mine and, for its club's team, everyone's.
import { api } from '../api';
import { areaOn, session } from './session.svelte';
import { may } from '../perms';
import { data } from './data.svelte';

let mcRead = 0, mcOwner = '', mcHadTeam = false, mcWatching = false;
const mcAccount = () => session.me?.student && !session.banned && !session.revoked && areaOn('mc') && session.mcOrg ? `${session.me.id}:${session.mcOrg}` : '';
export const mcTeamAllowed = () => !!mcAccount() && !!session.me?.memberships.some((m) => m.org.id === session.mcOrg && may(m, 'casting'));
function syncMc() {
  const owner = mcAccount(), team = mcTeamAllowed();
  if (owner !== mcOwner) { mcRead++; data.mc = null; data.mcApps = null; }
  if (mcHadTeam && !team) { mcRead++; data.mcApps = null; }
  mcOwner = owner; mcHadTeam = team;
}
export function invalidateMc() { mcRead++; }
export async function loadMc(team = false): Promise<void> {
  if (!mcWatching && typeof window !== 'undefined') {
    mcWatching = true;
    $effect.root(() => { $effect(syncMc); });
  }
  syncMc();
  const read = ++mcRead, owner = mcAccount();
  if (!owner) return;
  team &&= mcTeamAllowed();
  data.mcFailed = false;
  try {
    const [mine, apps] = await Promise.all([api.mc(), team ? api.mcApps() : Promise.resolve(null)]);
    syncMc();
    if (read === mcRead && mcAccount() === owner) { data.mc = mine; data.mcApps = team && mcTeamAllowed() ? apps : null; }
  } catch {
    if (read === mcRead) { data.mcFailed = true; data.mcApps = null; }
  }
}
