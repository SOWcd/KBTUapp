"""The userbot's member lists (userbot.py): a group it shares with our bot listed once, Telegram ids only."""
from __future__ import annotations

import asyncio
import logging

from .logic import chatlist

log = logging.getLogger("kbtu.userbot")

MEMBERS_CAP = 1000      # a group's members listed at most (a bigger one: those, nobody forgotten)
GROUP_GAP = 2           # between two groups' lists


class Members:
    """The part of userbot.Mirror that lists groups' members (its client, con, me, bot and guard)."""

    async def met(self, ev) -> None:
        """The userbot or our bot joined (or was added to) a group: the pair may have just met, the group listed now,
        once. No polling: Telegram's own service message is the cue; anyone else's join is dropped."""
        if not (ev.user_joined or ev.user_added) or not ({self.me, self.bot} & set(ev.user_ids or [])):
            return
        if (ent := await ev.get_chat()) is not None and (chat := self.group_id(ent)) is not None:
            await self.guard(self.list_group(chat, ent))

    async def catch_up(self) -> None:
        """Once at sign-in: each group it shares with our bot and never listed (met while it was away, or before this
        existed). Read only, one group at a time; a FloodWait slept off and the rest done after it."""
        from telethon.errors import FloodWaitError
        todo: set[int] | None = None
        while todo is None or todo:
            try:
                groups = await self.groups()
                if todo is None:
                    todo = set(groups) - chatlist.listed(self.con)
                for chat in sorted(todo):
                    if chat in groups:
                        await self.list_group(chat, groups[chat])
                        await asyncio.sleep(GROUP_GAP)
                    todo.discard(chat)
            except FloodWaitError as exc:
                log.warning("userbot: flood wait %ds", exc.seconds)
                await asyncio.sleep(exc.seconds + 5)
            except Exception:  # noqa: BLE001
                log.exception("userbot members")
                return

    @staticmethod
    def group_id(e) -> int | None:
        """A group's Bot API id: a megagroup -100<id>, a basic group -<id>; None for a broadcast channel, a user, a
        basic group gone supergroup."""
        from telethon.tl.types import Channel, Chat
        if isinstance(e, Channel) and e.megagroup:
            return int(f"-100{e.id}")
        if isinstance(e, Chat) and not e.deactivated and not getattr(e, "migrated_to", None):
            return -e.id
        return None

    async def groups(self) -> dict[int, object]:
        """The groups it is in, by their Bot API id (group_id)."""
        return {chat: d.entity async for d in self.client.iter_dialogs() if (chat := self.group_id(d.entity)) is not None}

    async def list_group(self, chat: int, ent) -> None:
        """One group's members into our bot's memory (chatlist.members), when our bot is there too: Telegram ids only.
        A capped or hidden list (fewer than Telegram's count) forgets nobody."""
        from telethon.errors import FloodWaitError, RPCError
        from telethon.tl.types import Channel, ChannelParticipantsBots
        try:
            if isinstance(ent, Channel):
                if self.bot not in {u.id for u in await self.client.get_participants(ent, filter=ChannelParticipantsBots())}:
                    return  # not listed: our bot joining later lists it (met)
                got = await self.client.get_participants(ent, limit=MEMBERS_CAP)
            else:
                got = await self.client.get_participants(ent)
                if self.bot not in {u.id for u in got}:
                    return
        except FloodWaitError:
            raise
        except RPCError as exc:  # no right to see members (hidden), kicked meanwhile: skipped, not marked
            log.warning("userbot: members of a group: %s", type(exc).__name__)
            return
        ids = {u.id for u in got if not u.bot and not u.deleted and u.id != self.me}
        chatlist.members(self.con, chat, ids, whole=len(got) >= (getattr(got, "total", None) or 0) and len(got) < MEMBERS_CAP)
