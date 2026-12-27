"""The userbot's joining (userbot.py): one step every few minutes, a channel or a club's source group joined or left,
muted and archived, a group's topics listed."""
from __future__ import annotations

import asyncio
import contextlib
import logging
import time

from . import logic, mirror

log = logging.getLogger("kbtu.userbot")

JOIN_GAP = 240          # one join or leave every 4 minutes at most (fresh joins in a row get an account limited)


class Joins:
    """The part of userbot.Mirror that joins and leaves (its client, con, retry and first)."""

    async def entity(self, ref):
        """The chat behind a name or a peer, or None (no such name, not among its dialogs)."""
        with contextlib.suppress(ValueError, TypeError):
            return await self.client.get_entity(ref)
        return None

    async def joins(self) -> None:
        """Every few minutes one step: leave a channel that stopped being a mirror, or join the next one and take its
        last few posts. Public channels only (mirror.wanted); a megagroup or a dead name is skipped for a day. Then a
        club's source group (mirror.groups_to_join), by its link."""
        from telethon.errors import FloodWaitError, RPCError
        from telethon.tl.functions.channels import JoinChannelRequest, LeaveChannelRequest
        from telethon.tl.types import Channel, PeerChannel
        skip: dict[str, float] = {}
        aliases: dict[str, int] = {}
        try:  # Mute and archive the rest too so joining outside the sync cannot leave a chat loud or in the main list.
            async for d in self.client.iter_dialogs():
                ns = getattr(d.dialog, "notify_settings", None)
                loud = not (ns and ns.mute_until and ns.mute_until.timestamp() > time.time())
                if (d.is_group or d.is_channel) and (loud or d.folder_id != 1):
                    await self.mute(d.entity)
                    await asyncio.sleep(1)
        except FloodWaitError as exc:
            log.warning("userbot: mute sweep, flood wait %ds", exc.seconds)
        except Exception:  # noqa: BLE001
            log.exception("userbot mute sweep")
        while True:
            key = label = None  # the channel or group this step joins: an RPCError skips it for a day
            try:
                if out := mirror.to_leave(self.con):
                    channel, name = out[0]
                    if not mirror.stays(self.con, channel):  # a group it was added to by hand stays as it was
                        try:
                            await self.client(LeaveChannelRequest(await self.client.get_input_entity(PeerChannel(channel))))
                        except FloodWaitError:
                            raise
                        except (ValueError, TypeError, RPCError):
                            pass  # not in it any more: forget it all the same
                    mirror.left(self.con, channel)
                    for alias in [n for n, peer in aliases.items() if peer == channel]:
                        del aliases[alias]
                        skip.pop(alias, None)
                    self.retry.difference_update({key for key in self.retry if key[0] == channel})
                    log.warning("userbot: left @%s", name)
                elif todo := [n for n in mirror.to_join(self.con) if skip.get(n, 0) < time.time()]:
                    key = name = todo[0]
                    label = f"@{name}"
                    ent = await self.entity(name)
                    if not isinstance(ent, Channel) or not ent.broadcast:
                        skip[name] = time.time() + 86400  # no such channel, or a group: the bot keeps its card, nothing to mirror
                    elif logic.one(self.con, "SELECT 1 FROM tg_channels WHERE id = ?", ent.id):
                        aliases[name] = ent.id
                        skip[name] = time.time() + 86400  # another username of a channel we already mirror
                    else:
                        await self.client(JoinChannelRequest(ent))
                        await self.mute(ent)
                        mirror.joined(self.con, ent.id, name)
                        log.warning("userbot: joined @%s", name)
                        await self.first(ent)
                elif todo := [g for g in mirror.groups_to_join(self.con) if skip.get(f"#{g[0]}", 0) < time.time()]:
                    group, url = todo[0]
                    key, label = f"#{group}", f"group {group}"
                    if not await self.join_group(group, url):
                        mirror.unpick(self.con, group)
                        log.warning("userbot: group %d can't be a source, unpicked", group)
            except FloodWaitError as exc:  # the account's backoff still applies to every channel
                log.warning("userbot: flood wait %ds", exc.seconds)
                await asyncio.sleep(exc.seconds + 5)
            except RPCError as exc:
                if key is None:
                    log.exception("userbot joins")
                else:
                    skip[key] = time.time() + 86400
                    log.warning("userbot: skipping %s for a day (%s)", label, type(exc).__name__)
            except Exception:  # noqa: BLE001
                log.exception("userbot joins")
            await asyncio.sleep(JOIN_GAP)

    async def join_group(self, group: int, url: str) -> bool:
        """A club's source group: found by its invite link or name, joined unless it is in it already (then it stays
        when the club picks another source), muted, its topics listed. False: not that forum group, or it asks to be
        let in (a join request is never sent)."""
        from telethon.tl.functions.channels import JoinChannelRequest, LeaveChannelRequest
        from telethon.tl.functions.messages import CheckChatInviteRequest, ImportChatInviteRequest
        from telethon.tl.types import Channel, ChatInviteAlready, PeerChannel
        ent = await self.entity(PeerChannel(group))  # among its dialogs already (added by hand before it signed in): no link needed, even a revoked one
        inside, now = isinstance(ent, Channel) and not ent.left, False
        if not inside:
            ent = None
            if code := mirror.invite(url):
                r = await self.client(CheckChatInviteRequest(code))
                if isinstance(r, ChatInviteAlready):
                    ent, inside = r.chat, True
                elif getattr(r, "megagroup", False) and not getattr(r, "request_needed", False):
                    ent = next((c for c in (await self.client(ImportChatInviteRequest(code))).chats if isinstance(c, Channel)), None)
                    now = True
            elif name := mirror.username(url):
                ent = await self.entity(name)  # none: not a group, False below
                inside = isinstance(ent, Channel) and not ent.left
                if isinstance(ent, Channel) and ent.id == group and ent.megagroup and ent.forum and not inside:
                    await self.client(JoinChannelRequest(ent))
                    now = True
        if not isinstance(ent, Channel) or ent.id != group or not ent.megagroup or not ent.forum:
            if now and isinstance(ent, Channel):
                await self.client(LeaveChannelRequest(ent))  # joined, but not the forum group the club linked
            return False
        await self.mute(ent)
        mirror.joined(self.con, group, f"#{group}", stay=inside)
        log.warning("userbot: joined group %d%s", group, " (already in)" if inside else "")
        await self.list_topics(ent, group)
        return True

    async def list_topics(self, ent, group: int) -> None:
        """A source group's topics for Studio's picker (titles only), one call."""
        from telethon.tl.functions.messages import GetForumTopicsRequest
        from telethon.tl.types import ForumTopic
        r = await self.client(GetForumTopicsRequest(peer=ent, offset_date=None, offset_id=0, offset_topic=0, limit=100))
        mirror.topics(self.con, group, [(t.id, t.title) for t in r.topics if isinstance(t, ForumTopic)])

    async def mute(self, ent) -> None:
        """Silence a chat it's in for good and move it to the archive: the account's phone stays quiet and its main
        chat list stays for people."""
        from telethon.tl.functions.account import UpdateNotifySettingsRequest
        from telethon.tl.types import InputNotifyPeer, InputPeerNotifySettings
        await self.client(UpdateNotifySettingsRequest(InputNotifyPeer(await self.client.get_input_entity(ent)),
                                                      InputPeerNotifySettings(mute_until=2**31 - 1)))
        await self.client.edit_folder(ent, 1)
